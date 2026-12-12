# Write-up: ads investigation agent

## Architecture

```
POST /chat · CLI · web page ──► AgentService: one session = one client (bound on first message, SQLite, survives restarts)
                                 │  streams events; a message sent mid-run redirects the run at its next step
                                 ▼
               tool-calling loop (LiteLLM proxy, prompt caching, rate limit, step and cost caps)
                                 │
               Toolbox: client scope checked before every call, refusals written to an audit log
                                 │
               figure registry: every number a tool returns gets an ID (F12) and its source
                                 │
               final_answer ──► deterministic verifier ──► rejected: problems go back to the model (3 tries)
                                                     └──► accepted: answer, cause labels, contribution check, sources
```

The loop is plain Python, not a framework. The guarantees live in code outside the model (scope checks, registry,
verifier), so the loop only calls tools and passes results back. Every step shows in the stream, and the loop is
tested with a scripted model.

## Tools and why

- **Data:** campaign and keyword metrics, change history (with account-local time, a category and data-quality
  flags), GA4 by source/medium and by landing page. Every row keeps its ID.
- **Analysis in code, so the model never does arithmetic:** `compare_periods`; `decompose_change` (exact Shapley
  split of a ratio like CPA across segments, then into CPC vs conversion rate); `attribute_contributions` (named
  drivers plus an explicit remainder, so parts + remainder = total); `analyze_change_event` (affected vs untouched
  campaigns before and after a change, overlapping changes, GA4 trend, old vs new landing page);
  `cross_check_ads_vs_ga4` (Ads vs GA4 google/cpc only); `check_data_quality`.
- **`run_python`** for anything else, sandboxed with only this client's files. Its outputs become figures, and the code is shown in the sources.
- **`web_search`**, returned as public context. It never produces figures.
- **`save_report_draft`** and **`final_answer`**.

A few high-level tools keep an investigation to 4 to 7 model calls, about $0.10.

## How figures are kept honest

Tools return numbers already tagged (`"17.79 [F12]"`). The registry stores each figure's tool, parameters, client,
row IDs, change-event IDs, formula and period. Before an answer is shown, the verifier finds every number in it
and checks it against the cited figure at the precision written, with unit checks. It also checks cause labels,
change-event IDs, and that contributions plus remainder equal the total. Rejected drafts go back with the exact
problems: it caught "$4.85" where the model subtracted rounded values (the true change is $4.84). After three
failures the unverifiable numbers are removed and the answer says so. Each answer lists its sources, and
`GET /sessions/{id}/figures/{F#}` returns any figure's full provenance.

## Restrictions: code or prompt

| restriction | enforced by |
|---|---|
| One client per session; other clients, Ads customer IDs and GA4 properties refused | **Code**: session binding, scope check on every tool, per-file client check, audit log. Tested |
| Generated code cannot reach other clients or the network | **Code**: sandbox has a copy of this client's files only; an audit hook blocks other files, sockets, subprocesses and `ctypes`; isolated interpreter; timeout. Tested with escape attempts |
| No invented or model-calculated numbers | **Code**: verifier, and analysis tools that do the arithmetic |
| Labels from the fixed set, with evidence; contributions add up | **Code**: verifier and `attribute_contributions` |
| Ads compared only with GA4 google/cpc; paid and organic apart | **Code** in the cross-check tool and channel labels; **prompt** for everything else |
| Which label a cause deserves | **Prompt** rubric on top of code evidence. This is judgement, so the evals measure it |
| Web results kept apart | **Code**: no figures, separate section. **Prompt**: when to search |
| Spend | **Code**: rate limit, step cap, per-session cost cap |

## Evaluation

Generated clients with a known cause (bid switch, budget cut, conversion-counting change, broken landing page, two
changes the same day, no change, market-wide CPC rise, two changes in one week, mix shift), each with a decoy
change, random IDs, timezones and currencies. Compared with the same model given the data in one prompt, scored
deterministically. Two held-out runs, 36 clients:

| | agent | one prompt, weekly data | one prompt, plus daily data |
|---|---|---|---|
| Scenarios fully correct | 34/36 | 31/36 | 35/36 |
| Runs blaming a change that was not the cause | **0** | 2 | 0 |
| Numbers traceable to a value computed in code | **100%** | 95.1% | 88.7% |
| Cost per question | $0.100 | $0.044 | $0.051 |

On cause labels the agent and the strong baseline are level; the agent's two misses were cautious ("cannot be
determined"), never a wrong cause. The clear difference is traceability: the baselines wrote 81 and 193 numbers that
nobody can trace, the agent none. Details and error analysis: [`evals/README.md`](evals/README.md).

## Next

Run the sandbox in a container with no network (today's isolation is tested but in-process); confidence intervals
for event studies; real Ads and GA4 connectors with per-client OAuth and API authentication; harder eval scenarios
(conversion lag, seasonality, several partial causes) run in CI.

## What not to trust without a human

- **Cause labels.** "Supported" means timing and the affected-vs-control comparison line up. It is not an experiment.
- **Client wording.** The numbers are verified, but tone and emphasis are not. Report drafts are marked DRAFT.
- **Ads vs GA4 gaps.** Which system is right needs someone who knows the tracking setup.
- **Web context** and **short windows** after a change. Check the source, and decide whether to wait for more data.
