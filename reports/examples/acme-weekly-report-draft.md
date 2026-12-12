# Acme Outdoor Co - Weekly report: Search cost per conversion, 2026-11-30..2026-12-06

> **Status: DRAFT for human review.** Not sent to the client. Every number carries a figure ID [Fn] that maps to the source list below.

- Client: Acme Outdoor Co (`acme`), Google Ads 123-456-7890, GA4 properties/410001
- Periods: last week 2026-11-30..2026-12-06, compared with 2026-11-23..2026-11-29
- Session: `acme-d2b63c` · generated 2026-12-12 19:07 UTC
- Verifier: 56 numbers checked, 0 problems

## Summary

Search cost per conversion rose from $12.94 [F177] to $17.79 [F178] (up $4.84 [F179], or 37.4% [F180]) versus the previous week. Two changes made in the account explain nearly all of it, and the unexplained remainder is $0.00 [F625].

| Driver | Contribution to CPA change |
|---|---|
| Search - Generic (bidding strategy switch 12-01) | $2.60 [F619] (53.8% [F620]) |
| Search - Brand (daily budget cut 12-02) | $2.15 [F621] (44.4% [F622]) |
| Search - Competitor (no changes) | $0.09 [F623] (1.8% [F624]) |

**Generic:** its own CPA went from $36.23 [F137] to $54.44 [F148]. Daily CPA stepped from $33.87 [F647] on 11-30 to $52.00 [F649] on 12-01, the day the strategy moved from Target CPA ($30.00 [F227]) to Maximize Clicks. It was $61.49 [F665] on 12-02..12-03, before the 12-04 negative keyword was added, and $60.50 [F669] after it. Against the Competitor control, CPA was up 59.3% [F344], CPC up 16.4% [F345] and conversions down 20.2% [F343].

**Brand:** the budget cut from $300.00 [F228] to $220.00 [F229] cut impression share by 22.0 points [F390] and conversions by 33.2% [F385]. Brand's own CPA moved only from $4.81 [F49] to $5.11 [F60]. Losing cheap Brand conversions pushed the blended average up.

**Measurement:** GA4 google / cpc key events fell 18.7% [F256], against a fall of 20.9% [F254] in Ads conversions. No tracking changes were found in the window.

## Causes

| Cause | Label | Evidence |
| --- | --- | --- |
| Generic bidding strategy switched from Target CPA to Maximize Clicks (12-01) | Supported | Daily CPA stepped from $33.87 [F647] to $52.00 [F649] on 12-01 and was $61.49 [F665] before the 12-04 keyword change. Against the control, CPA was up 59.3% [F344]. Generic contributed $2.60 [F619]. (change events: acme-chg-0010) |
| Brand daily budget cut (12-02) | Supported | Impression share fell 22.0 points [F390] and conversions fell 33.2% [F385], with Brand's own CPA nearly unchanged ($4.81 [F49] to $5.11 [F60]). Brand contributed $2.15 [F621] through a mix effect. (change events: acme-chg-0011) |
| Negative keyword 'free' added to Generic (12-04) | Ruled out | Generic CPA was $61.49 [F665] before and $60.50 [F669] after. The step-up happened on 12-01. Only 2 days of data after the change. (change events: acme-chg-0012) |
| Brand ad copy change (11-25) | Ruled out | CPA moved 0.7% [F602] against the control, which is too small to matter. (change events: acme-chg-0009) |
| Tracking or measurement change | Ruled out | No tracking changes in the window. GA4 google / cpc key events fell 18.7% [F256] against Ads conversions down 20.9% [F254]. |

## Proposed message to the client

Hi team,

Last week our Search cost per conversion rose from $12.94 [F177] to $17.79 [F178]. Two account changes made that week explain nearly all of the rise.

1. **Generic search bidding.** On Tuesday 12-01 we moved Generic from a $30.00 [F227] cost-per-conversion target to a "maximize clicks" strategy. Cost per click rose and fewer clicks turned into sales. Generic's cost per conversion went from $36.23 [F137] to $54.44 [F148]. This accounts for about half of the rise, $2.60 [F619].

2. **Brand budget reduction.** On 12-02 we lowered the Brand daily budget from $300.00 [F228] to $220.00 [F229]. Brand conversions are our cheapest, and we lost some of them, so the overall average looks worse even though Brand's own cost per conversion barely changed, from $4.81 [F49] to $5.11 [F60]. This accounts for most of the other half, $2.15 [F621].

Website data from GA4 agrees on direction: paid Google conversions fell 18.7% [F256], and we found no tracking problems.

**What we recommend:** return Generic to a cost-per-conversion target and review the Brand budget so we stop losing low-cost conversions. We'll confirm the exact steps with you before making further changes.

## Gaps and assumptions

- The Generic bidding change was made at 09:05 EST on 12-01, so that day mixes old and new strategy.
- The negative keyword has only 2 days of post-change data, so a small effect cannot be excluded.
- The Competitor control also saw CPC rises of its own (CPA up 11.1% [F333]), so it is not perfectly flat.
- Ads and GA4 count conversions differently. Compare direction, not levels; divergence is -2.2 percentage points [F257].
- The recommendation is not tested. It has not been checked whether restoring Target CPA or the Brand budget will restore prior efficiency.

## Next steps

- Account manager to review the draft and approve the wording before it goes to the client.
- Decide whether to restore a CPA target on Search - Generic.
- Decide whether to raise the Search - Brand daily budget back toward $300.00 [F228].
- Re-check Generic CPA after the negative keyword has more than 2 days of data.

## Reviewer checklist

- [ ] Each figure below matches the tool output it cites (the verifier already checked values; spot-check two).
- [ ] Cause labels match the evidence (supported / ruled out / cannot be determined).
- [ ] Nothing in the client message goes beyond what the data supports.
- [ ] Public web context (if any) is not presented as client data.

## Sources

- **R2** `compare_periods(dataset="ads_campaign", current="last_week", baseline="week_before", group_by=["campaign"], filters={"campaign_type": "SEARCH"})`
  - **F49** = 4.81 USD · groups · Search - Brand · baseline · cost_per_conversion · `sum(cost) / sum(conversions)` · 2026-11-23 to 2026-11-29 · rows (14): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000385, acme-adscamp-000386
  - **F60** = 5.11 USD · groups · Search - Brand · current · cost_per_conversion · `sum(cost) / sum(conversions)` · 2026-11-30 to 2026-12-06 · rows (14): acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000441, acme-adscamp-000442
  - **F137** = 36.23 USD · groups · Search - Generic · baseline · cost_per_conversion · `sum(cost) / sum(conversions)` · 2026-11-23 to 2026-11-29 · rows (14): acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000387, acme-adscamp-000388
  - **F148** = 54.44 USD · groups · Search - Generic · current · cost_per_conversion · `sum(cost) / sum(conversions)` · 2026-11-30 to 2026-12-06 · rows (14): acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000443, acme-adscamp-000444
- **R3** `decompose_change(metric="cost_per_conversion", dataset="ads_campaign", dimension=["campaign"], current="last_week", baseline="week_before", filters={"campaign_type": "SEARCH"})`
  - **F177** = 12.94 · Aggregate cost_per_conversion · baseline · rows (84): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000341, acme-adscamp-000342, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000349, acme-adscamp-000350, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000357, acme-adscamp-000358, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000365, acme-adscamp-000366, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000373, acme-adscamp-000374, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000381, acme-adscamp-000382, acme-adscamp-000385, acme-adscamp-000386, acme-adscamp-000387, acme-adscamp-000388, acme-adscamp-000389, acme-adscamp-000390, acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000397, acme-adscamp-000398, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000405, acme-adscamp-000406, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000413, acme-adscamp-000414, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000421, acme-adscamp-000422, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000429, acme-adscamp-000430, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000437, acme-adscamp-000438, acme-adscamp-000441, acme-adscamp-000442, acme-adscamp-000443, acme-adscamp-000444, acme-adscamp-000445, acme-adscamp-000446
  - **F178** = 17.79 · Aggregate cost_per_conversion · current · rows (84): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000341, acme-adscamp-000342, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000349, acme-adscamp-000350, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000357, acme-adscamp-000358, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000365, acme-adscamp-000366, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000373, acme-adscamp-000374, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000381, acme-adscamp-000382, acme-adscamp-000385, acme-adscamp-000386, acme-adscamp-000387, acme-adscamp-000388, acme-adscamp-000389, acme-adscamp-000390, acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000397, acme-adscamp-000398, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000405, acme-adscamp-000406, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000413, acme-adscamp-000414, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000421, acme-adscamp-000422, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000429, acme-adscamp-000430, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000437, acme-adscamp-000438, acme-adscamp-000441, acme-adscamp-000442, acme-adscamp-000443, acme-adscamp-000444, acme-adscamp-000445, acme-adscamp-000446
  - **F179** = 4.84 · Aggregate cost_per_conversion · change · `current - baseline` · rows (84): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000341, acme-adscamp-000342, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000349, acme-adscamp-000350, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000357, acme-adscamp-000358, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000365, acme-adscamp-000366, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000373, acme-adscamp-000374, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000381, acme-adscamp-000382, acme-adscamp-000385, acme-adscamp-000386, acme-adscamp-000387, acme-adscamp-000388, acme-adscamp-000389, acme-adscamp-000390, acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000397, acme-adscamp-000398, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000405, acme-adscamp-000406, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000413, acme-adscamp-000414, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000421, acme-adscamp-000422, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000429, acme-adscamp-000430, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000437, acme-adscamp-000438, acme-adscamp-000441, acme-adscamp-000442, acme-adscamp-000443, acme-adscamp-000444, acme-adscamp-000445, acme-adscamp-000446
  - **F180** = 37.4 % · Aggregate cost_per_conversion · change_pct · `100 * (current - baseline) / baseline` · rows (84): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000341, acme-adscamp-000342, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000349, acme-adscamp-000350, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000357, acme-adscamp-000358, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000365, acme-adscamp-000366, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000373, acme-adscamp-000374, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000381, acme-adscamp-000382, acme-adscamp-000385, acme-adscamp-000386, acme-adscamp-000387, acme-adscamp-000388, acme-adscamp-000389, acme-adscamp-000390, acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000397, acme-adscamp-000398, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000405, acme-adscamp-000406, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000413, acme-adscamp-000414, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000421, acme-adscamp-000422, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000429, acme-adscamp-000430, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000437, acme-adscamp-000438, acme-adscamp-000441, acme-adscamp-000442, acme-adscamp-000443, acme-adscamp-000444, acme-adscamp-000445, acme-adscamp-000446
- **R4** `get_change_history(period="2026-11-23..2026-12-06")`
  - **F227** = 30.00 USD · events · acme-chg-0010 · old_value_numbers · change events: acme-chg-0010
  - **F228** = 300.00 USD · events · acme-chg-0011 · old_value_numbers · change events: acme-chg-0011
  - **F229** = 220.00 USD · events · acme-chg-0011 · new_value_numbers · change events: acme-chg-0011
- **R5** `cross_check_ads_vs_ga4(current="last_week", baseline="week_before", ads_campaign_type="SEARCH")`
  - **F254** = -20.9 % · Ads vs GA4 change · ads_conversions_change_pct · `100 * (current - baseline) / baseline of Ads conversions`
  - **F256** = -18.7 % · Ads vs GA4 change · ga4_google_cpc_key_events_change_pct · `100 * (current - baseline) / baseline of GA4 google/cpc key events`
  - **F257** = -2.2 pp · Ads vs GA4 change · divergence_pp · `Ads change_pct - GA4 change_pct`
- **R6** `analyze_change_event(change_event_id="acme-chg-0010")`
  - **F333** = 11.1 % · Control (untouched campaigns of the same type) · shift · cost_per_conversion_change_pct · `100 * (after - before) / before (rates: after - before in percentage points, keys ending _pp)`
  - **F343** = -20.2 % · affected_minus_control · conversions_per_day_change_pct · `affected shift - control shift (percentage points)`
  - **F344** = 59.3 % · affected_minus_control · cost_per_conversion_change_pct · `affected shift - control shift (percentage points)`
  - **F345** = 16.4 % · affected_minus_control · cpc_change_pct · `affected shift - control shift (percentage points)`
- **R7** `analyze_change_event(change_event_id="acme-chg-0011")`
  - **F385** = -33.2 % · Affected campaigns · shift · conversions_per_day_change_pct · `100 * (after - before) / before (rates: after - before in percentage points, keys ending _pp)`
  - **F390** = -22.0 pp · Affected campaigns · shift · search_impression_share_pp · `100 * (after - before) / before (rates: after - before in percentage points, keys ending _pp)`
- **R9** `analyze_change_event(change_event_id="acme-chg-0009")`
  - **F602** = 0.7 % · affected_minus_control · cost_per_conversion_change_pct · `affected shift - control shift (percentage points)`
- **R10** `attribute_contributions(decomposition_result_id="R3", drivers=[{"driver": "Search - Generic (bidding change to Maximize Clicks 12-01 + negative keyword 12-04, same campaign)", "segments": ["Search - Generic"]}, {"driver": "Search - Brand (budget cut 12-02)", "segments": ["Search - Brand"]}, {"driver": "Search - Competitor (no changes)", "segments": ["Search - Competitor"]}])`
  - **F619** = 2.60 USD · drivers · Search - Generic (bidding change to Maximize Clicks 12-01 + negative keyword 12-04, same campaign) · contribution · `sum of total Shapley contributions of ['Search - Generic'] from R3` · rows (28): acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000387, acme-adscamp-000388, acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000443, acme-adscamp-000444
  - **F620** = 53.8 % · drivers · Search - Generic (bidding change to Maximize Clicks 12-01 + negative keyword 12-04, same campaign) · share_of_change_pct · `sum of total Shapley contributions of ['Search - Generic'] from R3` · rows (28): acme-adscamp-000339, acme-adscamp-000340, acme-adscamp-000347, acme-adscamp-000348, acme-adscamp-000355, acme-adscamp-000356, acme-adscamp-000363, acme-adscamp-000364, acme-adscamp-000371, acme-adscamp-000372, acme-adscamp-000379, acme-adscamp-000380, acme-adscamp-000387, acme-adscamp-000388, acme-adscamp-000395, acme-adscamp-000396, acme-adscamp-000403, acme-adscamp-000404, acme-adscamp-000411, acme-adscamp-000412, acme-adscamp-000419, acme-adscamp-000420, acme-adscamp-000427, acme-adscamp-000428, acme-adscamp-000435, acme-adscamp-000436, acme-adscamp-000443, acme-adscamp-000444
  - **F621** = 2.15 USD · drivers · Search - Brand (budget cut 12-02) · contribution · `sum of total Shapley contributions of ['Search - Brand'] from R3` · rows (28): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000385, acme-adscamp-000386, acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000441, acme-adscamp-000442
  - **F622** = 44.4 % · drivers · Search - Brand (budget cut 12-02) · share_of_change_pct · `sum of total Shapley contributions of ['Search - Brand'] from R3` · rows (28): acme-adscamp-000337, acme-adscamp-000338, acme-adscamp-000345, acme-adscamp-000346, acme-adscamp-000353, acme-adscamp-000354, acme-adscamp-000361, acme-adscamp-000362, acme-adscamp-000369, acme-adscamp-000370, acme-adscamp-000377, acme-adscamp-000378, acme-adscamp-000385, acme-adscamp-000386, acme-adscamp-000393, acme-adscamp-000394, acme-adscamp-000401, acme-adscamp-000402, acme-adscamp-000409, acme-adscamp-000410, acme-adscamp-000417, acme-adscamp-000418, acme-adscamp-000425, acme-adscamp-000426, acme-adscamp-000433, acme-adscamp-000434, acme-adscamp-000441, acme-adscamp-000442
  - **F623** = 0.09 USD · drivers · Search - Competitor (no changes) · contribution · `sum of total Shapley contributions of ['Search - Competitor'] from R3` · rows (28): acme-adscamp-000341, acme-adscamp-000342, acme-adscamp-000349, acme-adscamp-000350, acme-adscamp-000357, acme-adscamp-000358, acme-adscamp-000365, acme-adscamp-000366, acme-adscamp-000373, acme-adscamp-000374, acme-adscamp-000381, acme-adscamp-000382, acme-adscamp-000389, acme-adscamp-000390, acme-adscamp-000397, acme-adscamp-000398, acme-adscamp-000405, acme-adscamp-000406, acme-adscamp-000413, acme-adscamp-000414, acme-adscamp-000421, acme-adscamp-000422, acme-adscamp-000429, acme-adscamp-000430, acme-adscamp-000437, acme-adscamp-000438, acme-adscamp-000445, acme-adscamp-000446
  - **F624** = 1.8 % · drivers · Search - Competitor (no changes) · share_of_change_pct · `sum of total Shapley contributions of ['Search - Competitor'] from R3` · rows (28): acme-adscamp-000341, acme-adscamp-000342, acme-adscamp-000349, acme-adscamp-000350, acme-adscamp-000357, acme-adscamp-000358, acme-adscamp-000365, acme-adscamp-000366, acme-adscamp-000373, acme-adscamp-000374, acme-adscamp-000381, acme-adscamp-000382, acme-adscamp-000389, acme-adscamp-000390, acme-adscamp-000397, acme-adscamp-000398, acme-adscamp-000405, acme-adscamp-000406, acme-adscamp-000413, acme-adscamp-000414, acme-adscamp-000421, acme-adscamp-000422, acme-adscamp-000429, acme-adscamp-000430, acme-adscamp-000437, acme-adscamp-000438, acme-adscamp-000445, acme-adscamp-000446
  - **F625** = 0.00 USD · Not attributed to any listed driver · value · `total change - sum of driver contributions (R3)`
- **R12** `run_python(purpose="Daily Search - Generic CPA, CPC, conv rate around the 12-01 bidding change and 12-04 negative keyword")`
  - sandboxed code (sha febcf2cc673f):

```python
df = load_df('ads_campaign_daily')
df['date'] = df['date'].astype(str).str[:10]
g = df[(df['campaign_name']=='Search - Generic') & (df['date']>='2026-11-20') & (df['date']<='2026-12-06')]
d = g.groupby('date')[['cost','clicks','conversions']].sum().reset_index().sort_values('date')
result = {}
for _, r in d.iterrows():
    result['cpa_'+r['date']] = round(float(r['cost'])/float(r['conversions']),2) if r['conversions'] else 0
    result['cpc_'+r['date']] = round(float(r['cost'])/float(r['clicks']),2)
def agg(a,b,n):
    s = d[(d['date']>=a)&(d['date']<=b)]
    c, v, k = float(s['cost'].sum()), float(s['conversions'].sum()), float(s['clicks'].sum())
    result[n+'_cpa']=round(c/v,2); result[n+'_cpc']=round(c/k,2); result[n+'_conv_rate_pct']=round(100*v/k,2); result[n+'_conv_per_day']=round(v/len(s),2)
agg('2026-11-24','2026-11-30','pre_bid')
agg('2026-12-02','2026-12-03','post_bid_pre_kw')
agg('2026-12-05','2026-12-06','post_kw')
```

  - **F647** = 33.87 USD · Daily Search - Generic CPA, CPC, conv rate around the 12-01 bidding change and 12-04 negative keyword · result · cpa_2026-11-30 · `computed by sandboxed code (see code)`
  - **F649** = 52.00 USD · Daily Search - Generic CPA, CPC, conv rate around the 12-01 bidding change and 12-04 negative keyword · result · cpa_2026-12-01 · `computed by sandboxed code (see code)`
  - **F665** = 61.49 USD · Daily Search - Generic CPA, CPC, conv rate around the 12-01 bidding change and 12-04 negative keyword · result · post_bid_pre_kw_cpa · `computed by sandboxed code (see code)`
  - **F669** = 60.50 USD · Daily Search - Generic CPA, CPC, conv rate around the 12-01 bidding change and 12-04 negative keyword · result · post_kw_cpa · `computed by sandboxed code (see code)`