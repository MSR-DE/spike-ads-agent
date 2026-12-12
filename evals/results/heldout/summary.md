# Eval: heldout

Model: claude-sonnet-5-5. Question: "Why did our Google Ads cost per conversion change last week compared with the week before? Quantify what drove it.". 18 scenarios.

| metric | agent | baseline | baseline_daily |
|---|---|---|---|
| Scenarios fully correct (all labels right, no false cause) | 94% (17/18) | 83% (15/18) | 94% (17/18) |
| Injected cause labelled correctly | 93% (13/14) | 79% (11/14) | 93% (13/14) |
| Decoy change not blamed | 100% (18/18) | 100% (18/18) | 100% (18/18) |
| Runs with a false 'supported' cause | 0% (0/18) | 0% (0/18) | 0% (0/18) |
| Tracking change flagged as measurement, checked against GA4 | 100% (2/2) | 100% (2/2) | 100% (2/2) |
| Numbers traceable to a value computed in code | 100.0% (547/547) | 94.9% (768/809) | 88.2% (734/832) |
| Contributions add up (parts + remainder = total) | 100% (17/17) | 100% (18/18) | 100% (18/18) |
| Stated total CPA change equals the true change | 100% (17/17) | 100% (18/18) | 100% (18/18) |
| Mean cost per question (USD) | 0.097 | 0.044 | 0.049 |
| Mean time per question (s) | 25 | 25 | 26 |

## Per scenario

| client | scenario | true CPA change | agent correct | baseline correct | baseline_daily correct |
|---|---|---|---|---|---|
| cl-h7tq | bid_switch | +14.9% | yes | yes | yes |
| cl-qrh9 | budget_cut | +9.9% | yes | yes | yes |
| cl-5fz5 | external_cpc | +8.9% | yes | yes | yes |
| cl-um42 | landing_page_break | +1.2% | yes | no | yes |
| cl-f2ua | mix_shift | +8.1% | no | yes | yes |
| cl-apq7 | no_change | +3.4% | yes | yes | yes |
| cl-e3p5 | overlap_same_day | +19.2% | yes | yes | yes |
| cl-9teb | timing_two_changes | -1.0% | yes | no | no |
| cl-bstx | tracking_counting | +36.3% | yes | yes | yes |
| cl-cwr9 | bid_switch | +8.6% | yes | yes | yes |
| cl-8smm | budget_cut | +28.0% | yes | yes | yes |
| cl-8zty | external_cpc | +15.7% | yes | yes | yes |
| cl-52y5 | landing_page_break | +7.2% | yes | yes | yes |
| cl-bhdj | mix_shift | +14.6% | yes | yes | yes |
| cl-8rf6 | no_change | -0.9% | yes | yes | yes |
| cl-b33c | overlap_same_day | +9.9% | yes | yes | yes |
| cl-v563 | timing_two_changes | +8.4% | yes | no | yes |
| cl-s3f4 | tracking_counting | +28.7% | yes | yes | yes |
