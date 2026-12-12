# Eval: heldout2

Model: claude-sonnet-5-5. Question: "Why did our Google Ads cost per conversion change last week compared with the week before? Quantify what drove it.". 18 scenarios.

| metric | agent | baseline | baseline_daily |
|---|---|---|---|
| Scenarios fully correct (all labels right, no false cause) | 94% (17/18) | 89% (16/18) | 100% (18/18) |
| Injected cause labelled correctly | 93% (13/14) | 86% (12/14) | 100% (14/14) |
| Decoy change not blamed | 100% (18/18) | 89% (16/18) | 100% (18/18) |
| Runs with a false 'supported' cause | 0% (0/18) | 11% (2/18) | 0% (0/18) |
| Tracking change flagged as measurement, checked against GA4 | 100% (2/2) | 100% (2/2) | 100% (2/2) |
| Numbers traceable to a value computed in code | 100.0% (548/548) | 95.2% (789/829) | 89.2% (784/879) |
| Contributions add up (parts + remainder = total) | 100% (18/18) | 100% (18/18) | 100% (18/18) |
| Stated total CPA change equals the true change | 100% (18/18) | 100% (18/18) | 100% (18/18) |
| Mean cost per question (USD) | 0.104 | 0.043 | 0.053 |
| Mean time per question (s) | 28 | 24 | 28 |

## Per scenario

| client | scenario | true CPA change | agent correct | baseline correct | baseline_daily correct |
|---|---|---|---|---|---|
| cl-z5nt | bid_switch | +23.1% | yes | yes | yes |
| cl-ruz8 | budget_cut | +20.6% | yes | yes | yes |
| cl-ewy2 | external_cpc | +23.7% | yes | yes | yes |
| cl-94rs | landing_page_break | +5.2% | yes | yes | yes |
| cl-pbtc | mix_shift | +18.8% | yes | yes | yes |
| cl-gktf | no_change | -4.9% | yes | yes | yes |
| cl-7edu | overlap_same_day | +16.5% | yes | yes | yes |
| cl-dssy | timing_two_changes | +2.5% | no | no (false cause cl-dssy-chg-0008) | yes |
| cl-hdd2 | tracking_counting | +28.0% | yes | yes | yes |
| cl-pw87 | bid_switch | +10.8% | yes | yes | yes |
| cl-h6tg | budget_cut | +7.1% | yes | yes | yes |
| cl-3t7e | external_cpc | +18.0% | yes | yes | yes |
| cl-yy72 | landing_page_break | +16.7% | yes | yes | yes |
| cl-rfpc | mix_shift | +7.7% | yes | yes | yes |
| cl-nyem | no_change | +3.1% | yes | yes | yes |
| cl-qwd8 | overlap_same_day | +8.4% | yes | yes | yes |
| cl-tjxp | timing_two_changes | +3.8% | yes | no (false cause cl-tjxp-chg-0005) | yes |
| cl-y79s | tracking_counting | +25.2% | yes | yes | yes |
