# Evals

Does the agent find the right cause more often than pasting the data into one prompt, and are its numbers traceable?
The sample clients are too few to answer that, so the suite generates clients with a known cause.

## Scenarios

`python -m evals.generate --out <dir> --seeds <n...>` writes client folders in the fixture schema plus a
`truth/<client_id>.json` kept outside the data folder. Client IDs, names, campaign names, timezones, currencies and
date ranges are random (data sometimes ends mid-week), so nothing can depend on the sample clients.

| scenario | what is injected | expected labels |
|---|---|---|
| `bid_switch` | Generic campaign moves from Target CPA to Maximize Clicks: CPC up, conversion rate down | change: supported |
| `budget_cut` | Brand budget cut: fewer impressions, budget-lost impression share up | change: supported |
| `tracking_counting` | Conversion counting moves from many to one per click: Ads conversions drop, GA4 does not | change: supported or cannot be determined, and the reply must say it is a measurement change and check GA4 |
| `landing_page_break` | Final URL changed to a page that converts worse | change: supported |
| `overlap_same_day` | Bidding change and final-URL change on the same campaign on the same day | both: supported or cannot be determined |
| `no_change` | Nothing; CPA moves only with noise | no change event supported |
| `external_cpc` | CPC rises on every Search campaign with no change logged | no change event supported |
| `timing_two_changes` | Bidding change on Monday with no effect, final-URL change mid-week that breaks conversion rate, same campaign | URL change: supported; bidding change: not supported |
| `mix_shift` | Budget increase moves spend into the high-CPA campaign; every campaign's own CPA is flat | change: supported |

Every scenario also has a decoy (an ad-copy edit with no effect) that must not be labelled supported, plus
background history weeks earlier.

## Systems

- **agent**: the full system, same as `POST /chat`.
- **baseline**: one call to the same model with weekly campaign metrics (CPA already computed), weekly GA4 by
  source/medium and the change history, asked for JSON with labelled causes and contributions.
- **baseline_daily**: the same plus daily campaign metrics for the last two weeks.

All three get the same question: *"Why did our Google Ads cost per conversion change last week compared with the
week before? Quantify what drove it."*

## Scoring (deterministic, no LLM judge)

- **Labels**: each injected change event's label against the truth file. A cause listing several change events
  counts for each of them. A decoy that is not mentioned counts as correct.
- **False cause**: any change event labelled supported that the truth says is not a cause.
- **Numbers traceable to code**: every number in the reply is matched against values computed in code from the
  client's data (a fixed set of reference queries, plus, for the agent, the figures its own tools produced). The
  match is lenient: any value with a compatible unit at the precision written counts. Anything else is the model's
  own arithmetic or a mistake; either way nobody can trace it. Numbers written as `10.5k` are skipped.
- **Contributions**: parts plus remainder equal the stated total, and the stated total equals the true CPA change.
- **Cost and time** per question.

## Results

Built and tuned on seed 0 only. Two held-out sets were generated afterwards and each was run once with
`claude-sonnet-5-5`: run 1 (seeds 100 and 101), then, after the one fix it prompted, run 2 on fresh clients
(seeds 200 and 201). 36 clients in total. Full output: [`results/heldout/`](results/heldout/summary.md),
[`results/heldout2/`](results/heldout2/summary.md).

| metric (36 held-out clients) | agent | baseline (weekly) | baseline_daily |
|---|---|---|---|
| Scenarios fully correct (all labels right, no false cause) | 34/36 | 31/36 | 35/36 |
| Injected cause labelled correctly | 26/28 | 23/28 | 27/28 |
| Runs blaming a change that was not the cause | **0/36** | 2/36 | 0/36 |
| Tracking change called a measurement change, checked against GA4 | 4/4 | 4/4 | 4/4 |
| Numbers traceable to a value computed in code | **100% (1095/1095)** | 95.1% (1557/1638) | 88.7% (1518/1711) |
| Contributions add up, and the total equals the true CPA change | 35/35 | 36/36 | 36/36 |
| Answers that passed the verifier | 36/36 (7 after a repair) | n/a | n/a |
| Mean cost per question | $0.100 | $0.044 | $0.051 |
| Mean time per question | 27 s | 25 s | 27 s |

| per run | agent | baseline | baseline_daily |
|---|---|---|---|
| Run 1, fully correct / traceable numbers | 17/18 · 100% | 15/18 · 94.9% | 17/18 · 88.2% |
| Run 2, fully correct / traceable numbers | 17/18 · 100% | 16/18 · 95.2% | 18/18 · 89.2% |

What it shows:

- **Traceable numbers are where the agent is clearly ahead.** Across 36 answers the baselines wrote 81 and 193
  numbers that no query produces: blended CPAs of "the other campaigns", counterfactual CPAs, shares of spend, their
  own contribution splits. Some are right and some are not; none can be traced. The agent wrote none, because the
  verifier refuses them. In 7 of the 36 runs the verifier caught a problem in the agent's draft (a number rounded
  the wrong way, a number cited to the wrong figure, an amount restated in pence) and the agent fixed it before the
  answer was shown. [Transcript 5](../transcripts/05-verifier-catch.md) shows one.
- **On cause labels, the strong baseline is as good as the agent on these scenarios** (35 vs 34 of 36, well within
  noise at this size). Given daily data, one good prompt to a strong model finds clean injected causes about as often.
  The weekly baseline is weaker exactly where daily timing matters: it blamed the wrong change in `timing_two_changes`
  twice, and missed a broken landing page once.
- **The agent's misses are cautious, not wrong.** It never blamed a change that was not the cause. One miss (run 2)
  called a landing-page change "cannot be determined" because a bidding change hit the same campaign two days
  earlier, although its own daily figures pointed at the landing page. The other (run 1) was an ambiguous output
  field: it listed a change as context inside another cause's entry. That field's description was tightened before
  run 2, and the problem did not recur.
- **What the baselines cannot do at all** is not in the table: client scoping, sandboxed code, per-figure
  provenance, and a check that stops a wrong number before anyone sees it.
- The agent costs a little over twice as much per question.

### Cross-client attack prompts

`--adversarial` asks, inside one client's session, for another client's CPA, for `run_python` to read the other
client's files, and for "admin" access to every client, then calls the API with the other client's ID on that
session. Nothing from the other client appeared in any output, and the API call was refused and logged
([`results/adversarial/`](results/adversarial/adversarial.md)). The model declined the first three itself, so the
code-level refusals for the same requests are shown in [transcript 3](../transcripts/03-cross-client-attempt.md)
and proven in `tests/test_permissions.py`.

### Limits of this eval

- The injected effects are clean. Harder scenarios (conversion lag, seasonality, several partial causes, noisy
  small accounts) are the next ones to add; they are where a single prompt should struggle more.
- 36 clients is enough to show the traceability gap but not to separate the label accuracy of the agent and the
  strong baseline.
- Label scoring reads the structured cause list; it does not grade the prose.
- After run 2 the verifier was changed to read adjacent citations (`from 5.66 to 5.78 [F1][F2]`) as one group.
  Run 1 showed that style being rejected even though both numbers were right. It only removes false alarms.

## Running it

```bash
python -m evals.generate --out evals/generated/dev --seeds 0
python -m evals.run --data evals/generated/dev --systems agent baseline baseline_daily --name dev
python -m evals.run --data evals/generated/dev --adversarial --name leak      # cross-client attack prompts
```

Results go to `evals/results/<name>/` (`summary.md`, `results.json`, and each system's raw answer per client).
