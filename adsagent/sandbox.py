"""Run model-written Python in an isolated child process that can only see one client's data.

Layers, all enforced in code:
1. Static check: code that names another client id, the data directory, or path traversal is refused.
2. Staging: the child gets a fresh temp directory holding a copy of THIS client's files only.
3. Clean environment: no FIXTURES_DIR, no API keys, isolated interpreter (-I), cwd = temp dir.
4. Audit hook (PEP 578) installed before the code runs: file opens and directory listings outside the
   temp dir and the Python install are refused; sockets, subprocesses, ctypes, code-object tampering,
   frame and GC introspection are refused. The hook's allow-list is baked into its code as constants,
   so there is no mutable state the sandboxed code could edit.
5. Time and output limits (and CPU / file-size rlimits on POSIX).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

from adsagent.data.repository import FILES, ClientData

MAX_OUTPUT = 6000
RESULT_MARKER = "__SANDBOX_RESULT__"

HARNESS_TEMPLATE = r'''
import sys, os, json, io, contextlib
# Pre-import heavy libraries before the hook goes in, so their own start-up file reads are not blocked.
import math, statistics, collections, itertools, functools, datetime, decimal, re
try:
    import numpy, pandas  # optional
    HAVE_PANDAS = True
except Exception:
    HAVE_PANDAS = False

_DATA = {data_dir!r}
_WORK = {work_dir!r}
_FILES = {files!r}

def load(name):
    """Rows of one dataset for this client, e.g. load('ads_campaign_daily')."""
    if name not in _FILES:
        raise KeyError(f"unknown dataset {{name!r}}; options: {{sorted(_FILES)}}")
    with open(os.path.join(_DATA, _FILES[name]), encoding='utf-8') as fh:
        doc = json.load(fh)
    return doc if name == 'meta' else doc.get('rows', [])

def load_df(name):
    if not HAVE_PANDAS:
        raise RuntimeError('pandas is not installed; use load()')
    return pandas.DataFrame(load(name))

_user_code = open(os.path.join(_WORK, 'user_code.py'), encoding='utf-8').read()

exec(compile({hook_src!r}, '<sandbox-hook>', 'exec'), {{'sys': sys}})

_ns = {{'load': load, 'load_df': load_df, 'json': json, 'math': math, 'statistics': statistics,
        'collections': collections, 'datetime': datetime, 'pd': pandas if HAVE_PANDAS else None,
        'np': numpy if HAVE_PANDAS else None, '__name__': '__sandbox__'}}
_buf = io.StringIO()
_err = None
try:
    with contextlib.redirect_stdout(_buf):
        exec(compile(_user_code, '<agent-code>', 'exec'), _ns)
except BaseException as e:
    _err = f"{{type(e).__name__}}: {{e}}"
_res = _ns.get('result')
def _clean(o):
    if isinstance(o, dict):
        return {{str(k): _clean(v) for k, v in o.items()}}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if HAVE_PANDAS and isinstance(o, (numpy.integer,)):
        return int(o)
    if HAVE_PANDAS and isinstance(o, (numpy.floating,)):
        return float(o)
    if isinstance(o, (int, float, str, bool)) or o is None:
        return o
    return str(o)
sys.__stdout__.write({marker!r} + json.dumps({{'stdout': _buf.getvalue()[-{max_out}:], 'result': _clean(_res), 'error': _err}}) + "\n")
sys.__stdout__.flush()
'''

# The hook source is generated with the allow-list as literal constants (no closures, no globals).
HOOK_TEMPLATE = r'''
def _make():
    import os as _os
    _realpath = _os.path.realpath
    _fsdecode = _os.fsdecode
    def hook(event, args):
        if event == "open":
            p = args[0]
            if isinstance(p, int):
                return
            mode = args[1] if len(args) > 1 and isinstance(args[1], str) else "r"
            rp = _realpath(_fsdecode(p))
            if rp.startswith({deny!r}):
                raise PermissionError("sandbox: access to the data directory is refused")
            if any(c in mode for c in "wax+"):
                if not rp.startswith({work!r}):
                    raise PermissionError("sandbox: writes are only allowed in the sandbox work dir")
                return
            if not rp.startswith({allow!r}):
                raise PermissionError("sandbox: reading " + rp + " is refused (only this client's staged data)")
            return
        if event in ("os.listdir", "os.scandir"):
            p = args[0] if args and args[0] is not None else "."
            if isinstance(p, int):
                raise PermissionError("sandbox: listing by fd refused")
            rp = _realpath(_fsdecode(p))
            if not rp.startswith({work!r}):
                raise PermissionError("sandbox: listing " + rp + " is refused")
            return
        if event.startswith({blocked_prefixes!r}) or event in {blocked_events!r}:
            raise PermissionError("sandbox: " + event + " is refused")
        if event == "import" and args and str(args[0]).split(".")[0] in {blocked_modules!r}:
            raise PermissionError("sandbox: importing " + str(args[0]) + " is refused")
        if event == "object.__setattr__" and len(args) > 1 and args[1] in ("__code__", "__globals__", "__closure__"):
            raise PermissionError("sandbox: code tampering refused")
    return hook
sys.addaudithook(_make())
del _make
'''

BLOCKED_PREFIXES = ("socket.", "subprocess.", "os.exec", "os.spawn", "os.posix_spawn", "os.fork", "ctypes.",
                    "sqlite3.", "urllib.", "http.", "ftplib.", "smtplib.", "webbrowser.", "winreg.", "msvcrt.",
                    "_winapi.", "os.symlink", "os.link", "os.chdir", "os.chmod", "os.chown", "os.remove",
                    "os.rename", "os.rmdir", "os.unlink", "shutil.")
BLOCKED_EVENTS = ("os.system", "os.forkpty", "pty.spawn", "sys.addaudithook", "sys._getframe", "sys.settrace",
                  "sys.setprofile", "gc.get_objects", "gc.get_referrers", "gc.get_referents", "code.__new__",
                  "function.__new__", "sys._current_frames", "cpython.PyInterpreterState_New", "marshal.loads",
                  "pickle.find_class", "builtins.input", "os.putenv", "os.unsetenv", "resource.setrlimit")
BLOCKED_MODULES = ("ctypes", "_ctypes", "cffi", "socket", "_socket", "subprocess", "_posixsubprocess",
                   "multiprocessing", "_multiprocessing", "asyncio", "ssl", "_ssl", "urllib", "http", "requests",
                   "httpx", "pty", "signal", "importlib", "zipimport", "pickle", "marshal", "shelve", "sqlite3",
                   "_winapi", "winreg", "nt", "posix", "_thread", "threading", "concurrent")


class SandboxRefused(Exception):
    pass


def _python_roots() -> tuple[str, ...]:
    roots = set()
    for key in ("stdlib", "platstdlib", "purelib", "platlib"):
        p = sysconfig.get_paths().get(key)
        if p:
            roots.add(os.path.realpath(p))
    for p in sys.path:
        if p and os.path.isdir(p) and ("site-packages" in p or "dist-packages" in p or "lib-dynload" in p or p.endswith(("lib/python" + sys.version[:4], "Lib"))):
            roots.add(os.path.realpath(p))
    return tuple(sorted(roots))


def static_check(code: str, client_id: str, other_clients: list[str], data_root: Path) -> None:
    low = code.lower()
    for other in other_clients:
        if other.lower() != client_id.lower() and other.lower() in low:
            raise SandboxRefused(f"Refused: the code references another client ('{other}'). This session is scoped to '{client_id}'.")
    if str(data_root).lower() in low or "fixtures" in low:
        raise SandboxRefused("Refused: the code references the data directory. Use load('<dataset>') for this client's data.")
    if "../" in code or "..\\" in code:
        raise SandboxRefused("Refused: path traversal is not allowed in sandboxed code.")


def run_python(code: str, data: ClientData, *, other_clients: list[str], data_root: Path, timeout_s: int = 20) -> dict:
    static_check(code, data.scope.client_id, other_clients, data_root)
    tmp = Path(tempfile.mkdtemp(prefix="sbx-")).resolve()
    try:
        data_dir = tmp / "data"
        data_dir.mkdir()
        for name, fname in FILES.items():
            src = data.file_path(name)
            if src.exists():
                shutil.copyfile(src, data_dir / fname)
        (tmp / "user_code.py").write_text(code, encoding="utf-8")
        work = str(tmp) + os.sep
        allow = (work,) + tuple(r + os.sep if not r.endswith(os.sep) else r for r in _python_roots())
        hook_src = HOOK_TEMPLATE.format(
            deny=str(Path(data_root).resolve()) + os.sep, work=work, allow=allow,
            blocked_prefixes=BLOCKED_PREFIXES, blocked_events=BLOCKED_EVENTS, blocked_modules=BLOCKED_MODULES,
        )
        harness = HARNESS_TEMPLATE.format(
            data_dir=str(data_dir), work_dir=str(tmp), files=FILES, hook_src=hook_src,
            marker=RESULT_MARKER, max_out=MAX_OUTPUT,
        )
        (tmp / "harness.py").write_text(harness, encoding="utf-8")
        env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "PATH": os.environ.get("PATH", "")}
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", r"C:\Windows")

        preexec = None
        if os.name == "posix":
            def preexec():  # pragma: no cover - runs in the child
                import resource
                resource.setrlimit(resource.RLIMIT_CPU, (timeout_s, timeout_s))
                resource.setrlimit(resource.RLIMIT_FSIZE, (20_000_000, 20_000_000))
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(tmp / "harness.py")], cwd=str(tmp), env=env, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=timeout_s, preexec_fn=preexec,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"timed out after {timeout_s}s", "stdout": "", "result": None}
        payload = None
        for line in proc.stdout.splitlines():
            if line.startswith(RESULT_MARKER):
                payload = json.loads(line[len(RESULT_MARKER):])
        if payload is None:
            return {"ok": False, "error": (proc.stderr or "sandbox produced no result")[-2000:], "stdout": proc.stdout[-2000:], "result": None}
        return {"ok": payload.get("error") is None, **payload}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def code_digest(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()[:12]
