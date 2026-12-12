# Ads investigation agent

An agent that answers a marketing client's questions ("Why did CPA go up last week?") from Google Ads and GA4
data, and shows where every number came from. Each conversation is bound to one client. Tools enforce that in
code, every figure in an answer is checked against tool output before it is shown, and causes are labelled
**supported**, **ruled out** or **cannot be determined** with the contribution of each one adding up to the total.

- `POST http://localhost:8080/chat` streams the agent's progress and answer.
- A small web chat page at `http://localhost:8080/`, and a terminal client.
- Saved transcripts: [`transcripts/`](transcripts/README.md) (a real cause, a cause that cannot be determined, cross-client attempts,
  a redirect, and the verifier catching a wrong number). Example client-report draft: [`reports/examples/`](reports/examples/acme-weekly-report-draft.md).
- Design and trade-offs: [`WRITEUP.md`](WRITEUP.md). Evaluation against a single-prompt baseline: [`evals/`](evals/README.md).
  On 36 generated held-out clients, every number the agent wrote traced back to the data (the same model in one
  prompt: 95% and 89%), and it never blamed a change that was not the cause.

## Run it (about 5 minutes)

Needs Python 3.11 or newer.

**macOS / Linux**

```bash
git clone https://github.com/MSR-DE/spike-ads-agent.git && cd spike-ads-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export LLM_BASE_URL=https://litellm.internal.getspike.co
export LLM_API_KEY=sk-...            # your key
export LLM_MODEL=claude-sonnet-5-5

python -m adsagent.server            # serves http://localhost:8080
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/MSR-DE/spike-ads-agent.git; cd spike-ads-agent
py -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:LLM_BASE_URL = "https://litellm.internal.getspike.co"
$env:LLM_API_KEY  = "sk-..."
$env:LLM_MODEL    = "claude-sonnet-5-5"

python -m adsagent.server
```

Instead of exporting variables you can copy `.env.example` to `.env` and fill it in (`.env` is git-ignored).

### Ask a question

```bash
curl -N http://localhost:8080/chat -H "Content-Type: application/json" \
  -d '{"client_id":"acme","session_id":"demo-1","message":"Cost per conversion on the Search campaigns rose sharply last week. What happened?"}'
```

Follow-ups reuse the same `session_id`. Sending a message while a turn is still running redirects it (the agent
switches to the new request at its next step instead of starting a second run).

PowerShell: `Invoke-WebRequest` buffers streams, so use `curl.exe` (ships with Windows 10+) and single-quoted JSON:

```powershell
curl.exe -N http://localhost:8080/chat -H "Content-Type: application/json" -d '{\"client_id\":\"acme\",\"session_id\":\"demo-1\",\"message\":\"What happened to CPA last week?\",\"format\":\"text\"}'
```

Or use the terminal client, which needs no server:

```bash
python -m adsagent.cli --client acme --session demo-2                       # interactive
python -m adsagent.cli --client globex --session demo-3 -m "Why did conversions drop last week?" --save transcripts/my-run.md
```

## The endpoint

`POST /chat` with `{"client_id": "...", "session_id": "...", "message": "..."}`.

| optional field | values | |
|---|---|---|
| `format` | `sse` (default), `ndjson`, `text` | SSE sends `event: <type>` / `data: <json>`; `ndjson` one JSON event per line; `text` readable lines for curl |

Event types, in order of appearance: `status`, `thinking` (model call started), `narration`, `tool_call`,
`tool_result`, `refused` (a permission refusal, also written to the audit log), `verifier` (what the verifier
checked and anything it caught), `redirected`, `answer` (final markdown, cause labels, sources), `done` (token use and cost).

Other routes: `GET /health` (data folder, clients, model), `GET /sessions/{id}/transcript` (markdown transcript),
`GET /sessions/{id}/figures/{F#}` (full provenance of one figure), `GET /` (web chat).

## Point it at another data folder

```bash
export FIXTURES_DIR=/path/to/data        # PowerShell: $env:FIXTURES_DIR = "C:\path\to\data"
```

The folder holds one sub-folder per client, named by `client_id`, with the same six files as [`fixtures/`](fixtures/README.md)
(`meta.json`, `ads_campaign_daily.json`, `ads_keyword_daily.json`, `ads_change_history.json`,
`ga4_source_medium.json`, `ga4_landing_page.json`). Nothing in the code depends on the sample client names, IDs,
campaign names, dates, currency or timezone: "last week" is computed from each client's data range and change
dates use each client's timezone. The eval suite runs on generated clients with random IDs, names, timezones,
currencies and date ranges to check exactly that.

## Configuration

| variable | default | |
|---|---|---|
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | `LLM_MODEL=claude-sonnet-5-5` | LiteLLM proxy (OpenAI-compatible) |
| `FIXTURES_DIR` | `./fixtures` | data folder |
| `STATE_DIR` | `./var` | SQLite session store and permission audit log |
| `REPORTS_DIR` | `./reports` | client-report drafts |
| `LLM_SEARCH_MODEL` | `claude-haiku-5-5` | model used for web search summaries |
| `WEB_SEARCH` | `llm` | `off` disables web search |
| `MAX_USD_PER_SESSION` | `1.50` | the agent stops calling tools and answers with what it has |
| `MAX_STEPS_PER_TURN` | `14` | tool-calling steps before a final answer is required |
| `LLM_CALLS_PER_MINUTE` | `9` | client-side limit, under the proxy's 10 per minute |
| `PORT` | `8080` | |

A typical investigation makes 4 to 7 model calls and costs about $0.05 to $0.10 with Sonnet (prompt caching on).

## Tests

```bash
python -m pytest -q
```

No API key needed: the agent-loop tests use a scripted model. They cover permissions (every tool refuses other
clients, Ads customer IDs and GA4 properties, with audit entries), sandbox isolation (other clients' files,
absolute and relative paths, sockets, subprocesses, `ctypes`, frame introspection), the verifier (invented,
rounded or mis-cited numbers are caught), the Shapley decomposition (contributions sum to the total), redirects,
sessions surviving a restart, and the HTTP stream.

## Evals

```bash
python -m evals.generate --out evals/generated/heldout --seeds 100 101
python -m evals.run --data evals/generated/heldout --systems agent baseline baseline_daily --name heldout
```

About $3.50 and 40 minutes for 18 clients and all three systems, mostly waiting on the 10 calls per minute limit.

See [`evals/README.md`](evals/README.md) for the scenarios, scoring and results.

## Decisions on ambiguous points

- **Last week** is the latest complete Monday to Sunday week on or before the client's last data day; "the week
  before" is the seven days before that. With the sample data: 2026-11-30..2026-12-06 vs 2026-11-23..2026-11-29.
- **Change dates** are converted from UTC to the account timezone before comparing with daily data, and the change
  day itself is left out of before/after windows (it is a partial day).
- **CPA** is Google Ads cost / conversions for the rows in scope. Rates (CTR, conversion rate, impression share)
  change in percentage points, reported separately from percent changes.
- **Ads vs GA4.** Google Ads conversions are compared only with GA4 `google / cpc` traffic. Organic, direct, email,
  other paid sources are reported separately and never added to Ads numbers. Disagreements are reported, not reconciled.
- **Contributions** to a ratio change (CPA, CPC, conversion rate) are exact Shapley values per segment, so they add
  up to the total with no interaction term; what the named causes do not cover is shown as an explicit remainder.
- **A session belongs to one client** from its first message. A request that names another client on that session
  is refused; start a new session for another client.
- **Web search** results are labelled public context and shown apart from client data. They are never used as figures.
- **Report drafts** are saved as markdown files marked DRAFT for a human to review; nothing is sent to a client.

## Layout

```
adsagent/
  agent.py        session service and tool-calling loop (streaming, redirects, final-answer verification)
  tools.py        the tools the model can call; client scope checked before every call
  analytics.py    metrics, period comparison, Shapley decomposition, change-event categorisation
  figures.py      figure registry: every number a tool prints gets an ID and its provenance
  verifier.py     deterministic check of every number, label, change-event ID and contribution sum
  sandbox.py      isolated Python for ad-hoc calculations (only this client's data, no network)
  permissions.py  client scope and audit log
  data/           fixture loading with per-file client checks
  store.py        SQLite persistence for sessions, figures and events
  render.py, report.py, transcript.py   answer, report-draft and transcript rendering
  server.py, cli.py, web/index.html
evals/            scenario generator, single-prompt baseline, runner and scoring
tests/
fixtures/         sample data (acme, globex, initech)
```
