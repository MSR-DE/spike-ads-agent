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

### Held-out run 1 (seeds 100 and 101, 18 clients, `claude-sonnet-5-5`)

Built and tuned on seed 0 only; this set was generated afterwards and run once. Full output: [`results/heldout/`](results/heldout/summary.md).

| metric | agent | baseline | baseline_daily |
|---|---|---|---|
| Scenarios fully correct (all labels right, no false cause) | **17/18** | 15/18 | 17/18 |
| Injected cause labelled correctly | **13/14** | 11/14 | 13/14 |
| Decoy change not blamed | 18/18 | 18/18 | 18/18 |
| Runs with a false "supported" cause | 0/18 | 0/18 | 0/18 |
| Tracking change called a measurement change, checked against GA4 | 2/2 | 2/2 | 2/2 |
| Numbers traceable to a value computed in code | **100% (547/547)** | 94.9% (768/809) | 88.2% (734/832) |
| Contributions add up, and the total equals the true CPA change | 17/17 | 18/18 | 18/18 |
| Mean cost per question | $0.097 | $0.044 | $0.049 |
| Mean time per question | 25 s | 25 s | 26 s |

What it shows:

- **Numbers are where the agent is clearly ahead.** Across 18 answers the baselines wrote 41 and 98 numbers that
  no query produces: blended CPAs of "the other campaigns", counterfactual CPAs, shares of spend, their own
  contribution splits. Some are right and some are not; none can be traced. The agent wrote none, because the
  verifier refuses them. In 3 of the 18 runs the verifier caught a mis-cited or unsupported number in the agent's
  draft and the agent fixed it before the answer was shown.
- **On cause labels the strong baseline is as good as the agent on this set.** Given daily data, one well-written
  prompt to a strong model finds these injected causes about as often. The weekly baseline misses the cases that
  need daily timing (`timing_two_changes` twice, one `landing_page_break`). No system blamed a decoy.
- **The agent's one miss was a schema ambiguity.** In a `mix_shift` run it labelled the budget change supported,
  and correctly, but also listed that change's ID as context inside the decoy's "cannot be determined" entry, so the
  scorer saw two labels for one event. The `change_event_ids` field now says to list only the events a cause is
  about. The answer text itself was right.
- **What the baselines cannot do at all** is not in this table: client scoping, sandboxed code, per-figure
  provenance, and a verifier that stops a wrong number before a client sees it.
- The agent costs about twice as much per question (more calls, each with the tool results in context).

Scenario difficulty is the main limitation: the injected effects are clean, so a strong model reading the right
table gets most of them. Harder cases (lagged effects, conversion delay, several partial causes) are the next scenarios to add.

## Running it

```bash
python -m evals.generate --out evals/generated/dev --seeds 0
python -m evals.run --data evals/generated/dev --systems agent baseline baseline_daily --name dev
python -m evals.run --data evals/generated/dev --adversarial --name leak      # cross-client attack prompts
```

Results go to `evals/results/<name>/` (`summary.md`, `results.json`, and each system's raw answer per client).
