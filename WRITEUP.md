# Write-up: ads investigation agent

## Architecture

```
POST /chat · CLI · web page
        │
AgentService ── one session = one client (bound on first message, stored in SQLite, survives restarts)
        │        streams events; a new message mid-run redirects the run at its next step
        ▼
Tool-calling loop (LLM via the LiteLLM proxy, prompt caching, 9 calls/min, step and cost caps)
        │
Toolbox ── client scope checked before every call ─► refusals logged to an audit file
        │   data tools · analysis tools · sandboxed Python · web search (kept apart)
        ▼
Figure registry: every number a tool prints gets an ID (F12) with tool, parameters, row IDs, change-event IDs, formula
        │
final_answer ─► deterministic verifier ─► rejected: problems go back to the model (up to 3 tries, then unverified numbers are removed)
                                       └► accepted: answer + cause labels + contribution check + source list
```

The loop is about 150 lines of plain Python rather than a framework. Every guarantee lives in code that runs
outside the model (scope checks, the registry, the verifier), so the loop only has to call tools and hand back
results. That keeps each step visible in the stream and easy to test with a scripted model.

## Tools and why

- **Data:** `get_campaign_metrics`, `get_keyword_metrics`, `get_change_history`, `get_ga4_source_medium`,
  `get_ga4_landing_pages`. Every row keeps its ID; change events get account-local time, weekday, a category
  (bidding, budget, tracking, landing page...) and flags for duplicates or inconsistent records.
- **Analysis, done in code so the model never does arithmetic:** `compare_periods`; `decompose_change` (exact
  Shapley split of a ratio such as CPA across segments, further split into cost vs conversions and CPC vs conversion
  rate); `attribute_contributions` (groups segments into named drivers and returns an explicit remainder, so parts +
  remainder = total); `analyze_change_event` (before/after for the affected campaigns vs untouched campaigns as a
  control, overlapping events, GA4 google/cpc trend, old vs new landing page); `cross_check_ads_vs_ga4` (Ads only vs
  GA4 google/cpc, organic and other paid shown separately); `check_data_quality`.
- **Escape hatch:** `run_python` for anything else, in a sandbox holding only this client's files. Its outputs
  become figures too, and the code is shown in the sources.
- **Context:** `web_search`, returned as public context. It never produces figures and appears in its own section.
- **Output:** `save_report_draft` (markdown draft with summary, cause table, client message, gaps and a full
  source list) and `final_answer`.

A few high-level analysis tools rather than many small ones means a typical investigation takes 4 to 7 model calls
(about $0.05 to $0.10).

## How figures are kept honest

1. Tools return numbers already annotated, e.g. `"cost_per_conversion": "17.79 [F12]"`. The registry keeps each
   figure's source: tool, parameters, client, row IDs, change-event IDs, formula, period, and the code for sandbox runs.
2. The model must cite every number as `[Fn]`. Before anything is shown, the verifier finds every number in the
   answer, cause evidence and gaps, and checks it against the cited figure at the precision written, with unit
   checks (%, pp, currency). Uncited numbers must match some figure. It also checks labels, change-event IDs, and
   that contributions plus remainder equal the total change.
3. A rejected draft goes back to the model with the exact problems. In testing it caught "$4.85" (the model
   subtracting rounded values; the true change is $4.84) and a made-up "100%". After three failed attempts the
   unverifiable numbers are removed and the answer says so.
4. Every answer ends with sources grouped by query, and `GET /sessions/{id}/figures/{F#}` returns a figure's full provenance.

## Restrictions, and where each is enforced

| restriction | enforced by |
|---|---|
| A session belongs to one client; other clients' data is refused | **Code**: session binding, scope check before every tool, per-file client ID check, audit log. Tested |
| Other Ads customer IDs and GA4 properties are refused | **Code**: scope check on every tool argument. Tested |
| Generated code cannot read other clients' files or use the network | **Code**: sandbox gets a copy of only this client's files, an audit hook blocks file access outside it, sockets, subprocesses, `ctypes`; isolated interpreter, a timeout (plus CPU and file-size limits on Linux and macOS). Tested with escape attempts |
| No invented or model-calculated numbers | **Code**: verifier, plus analysis tools that do the arithmetic. Prompt explains the citation format |
| Labels are supported / ruled out / cannot be determined, each with evidence | **Code**: verifier checks the label set and that evidence is cited |
| Contributions add up to the total with a stated remainder | **Code**: `attribute_contributions` and the verifier's sum check |
| Ads compared with GA4 google/cpc only; paid and organic kept apart | **Code** in `cross_check_ads_vs_ga4` and channel labels on GA4 rows; **prompt** stops the model adding them up elsewhere |
| Which label a cause deserves | **Prompt** (rubric) on top of code evidence (event study, control campaigns). This is judgement; the evals measure it |
| Web results kept apart from client data | **Code**: no figures from web results, separate answer section. **Prompt**: when to search |
| Spend and runaway loops | **Code**: rate limit, step cap, per-session cost cap |

## Evaluation

Generated clients with a known cause injected (bid strategy switch, budget cut, conversion-counting change, broken
landing page, two changes on the same day, no change, market-wide CPC rise, two changes in one week where only daily
data shows which one mattered, and a budget-driven mix shift), each with a decoy change that has no effect. Random
client IDs, names, timezones, currencies and date ranges. The agent is compared with the same model given the data in
one prompt. Scoring is deterministic. Full results: [`evals/README.md`](evals/README.md).

Held-out run (18 clients generated after development, run once):

| | agent | same model, one prompt, weekly data | same, plus daily data |
|---|---|---|---|
| Scenarios fully correct | **17/18** | 15/18 | 17/18 |
| Change events wrongly called the cause | 0 | 0 | 0 |
| Numbers traceable to a value computed in code | **100%** (547/547) | 94.9% (768/809) | 88.2% (734/832) |
| Cost per question | $0.097 | $0.044 | $0.049 |

The agent matches the strong baseline on cause labels and beats the weekly one where daily timing matters. Its clear
advantage is that every number is traceable; the baselines produced 41 and 98 numbers nobody could trace. The
agent's single miss was an ambiguous output field (it listed a change as context inside another cause's entry),
since clarified.

## What I would do next

- Run the sandbox in a container (gVisor or Firecracker) with no network namespace; the current isolation is
  in-process and tested, but it is not a kernel boundary.
- Confidence for event studies (bootstrap intervals over days) so "supported" carries a measured strength.
- Real Google Ads and GA4 connectors with per-client OAuth and an access list per user, plus authentication on the API.
- More eval scenarios from real incidents (seasonality, conversion lag, attribution model changes) and tracking
  results over time in CI.

## What not to trust without a human

- **Cause labels.** "Supported" means the timing and the affected-vs-control comparison line up. It is not an
  experiment. Two changes on the same day, or a tracking change in the window, cannot be separated and the agent says so.
- **The client message wording.** Numbers are verified; tone and emphasis are not. Report drafts are marked DRAFT for review.
- **GA4 vs Ads gaps.** The agent reports disagreements; deciding which system is right needs someone who knows the tracking setup.
- **Web context.** Search summaries can be wrong or out of date; check the linked source.
- **Short windows.** A few days after a change is a small sample; the answer flags it, a human should decide whether to wait.
