---
---

# Zippto Night Owl: decision report

**Decision date:** 25 Dec 2026 · **Measurement window:** 28 Sep–22 Nov 2026 (8 complete launch weeks) · **Currency:** INR

## Executive decision

Night delivery currently loses **₹21.52 per delivered night order** after allocating the full fixed cost of all enabled stores, including store-nights with no orders. Day orders contribute **₹97.17/order** under the same cost sheet. The free-delivery arm generated **14.85% more night orders per assigned user**, but contribution per assigned user was **₹14.07 lower**; AOV and user-level conversion did not move detectably, and the order lift decayed to zero in week 8.

**Recommendation:** stop blanket free delivery. Keep night delivery only as a tightly managed service while reducing coverage or improving economics in Gurugram and Hyderabad first. Bengaluru is near break-even (−₹1.77/order); Mumbai is −₹9.41/order. Reassess after a fee/coverage test with a defined contribution target. The experiment supports incremental night frequency, but not durable habit formation or positive economics.

## Data quality and cleaning (M1)

| Issue | Before | Fix | After / retained |
|---|---:|---|---:|
| Duplicate order rows | 340,249 raw rows; 3,702 extra rows across repeated `order_id`s | Keep one row per order ID after normalizing time and using `store_id` as the canonical city key. Repeated IDs had consistent order attributes and status. | 336,547 rows; 3,702 removed (1,133 byte-for-byte raw duplicates + 2,569 cross-source duplicates). |
| City spellings | 102,359 raw rows disagree with the canonical city on their store dimension | Map each order to the city on `stores.csv` by `store_id`; this resolves aliases and whitespace/case variants. | 101,216 alias rows among deduplicated records normalized; 4 canonical cities; 0 unmapped store IDs. |
| UTC and IST timestamps | 102,224 `Z`-stamped rows from `legacy_pos` are UTC; 238,025 app timestamps have no zone and are IST | Convert `Z` timestamps to IST (+05:30); localize app timestamps as IST. Apply the night window only after conversion. | All 340,249 raw rows have an IST timestamp; 0 unresolved timestamps. |
| Refunds as negative rows | 10,128 `REFUNDED` rows, negative GMV, separate IDs ending in `-R` | Deduplicate, strip `-R` to link to the parent delivered order, and attribute refund GMV to the parent order’s city and placed-time band. Never count refund rows as delivered orders. | 10,005 unique refund rows; all 10,005 link to a non-test delivered order. Refund GMV is −₹3,374,553.45 over all weeks. |
| Test orders | 917 flagged raw rows (886 delivered, 31 cancelled) | Deduplicate first, then remove every `is_test=true` row. | 900 unique tests removed (870 delivered, 30 cancelled); 0 retained. |
| Non-delivered orders | 8,793 cancelled raw rows | Exclude cancellations from delivered-order metrics. | 8,661 unique non-test cancellations excluded. |

After deduplication and test removal, the dataset contains 316,981 delivered orders, 10,005 refund rows and 8,661 cancellations. All business metrics below use the 316,981 cleaned delivered orders; linked refunds are joined only where net GMV or refund rate is required. Raw city labels were not used to assign geography when a store key was available.

## 12 business answers (M3)

| # | Answer | Query used (DuckDB SQL in [`queries.sql`](queries.sql)) |
|---:|---|---|
| 1 | **316,981** cleaned delivered orders | `SELECT COUNT(*) FROM clean_delivered;` |
| 2 | **Bengaluru ₹32,123,771.74**; **Mumbai ₹29,164,027.49**; **Gurugram ₹17,017,372.66**; **Hyderabad ₹16,815,852.52** net GMV | `SELECT city, SUM(gmv + refund_gmv) AS net_gmv FROM launch_orders GROUP BY city ORDER BY net_gmv DESC;` |
| 3 | **16.89%** of launch-period delivered orders were night orders (29,343 / 173,726) | `SELECT 100.0 * AVG(CASE WHEN night THEN 1.0 ELSE 0.0 END) FROM launch_orders;` |
| 4 | Average GMV/order: **night ₹475.08**, **day ₹575.30** | `SELECT night, AVG(gmv) FROM launch_orders GROUP BY night;` |
| 5 | On time (delivered minutes ≤ promised): **night 80.31%**, **day 66.58%** | `SELECT night, 100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END) FROM launch_orders GROUP BY night;` |
| 6 | Contribution/order: **night −₹21.52**, **day +₹97.17** | `SELECT night, AVG(contribution_margin) FROM launch_orders GROUP BY night;` |
| 7 | Most negative night contribution/order: **Hyderabad, −₹52.14** | `SELECT city, AVG(contribution_margin) FROM launch_orders WHERE night GROUP BY city ORDER BY 2 LIMIT 1;` |
| 8 | Night repeat rate: **85.72%** (7,687 of 8,968 night customers placed 2+ orders) | `WITH n AS (SELECT customer_id, COUNT(*) c FROM launch_orders WHERE night GROUP BY customer_id) SELECT 100.0 * AVG(CASE WHEN c >= 2 THEN 1.0 ELSE 0.0 END) FROM n;` |
| 9 | Refunded GMV / GMV: **night 2.72%**, **day 1.81%** | `SELECT night, 100.0 * -SUM(refund_gmv) / SUM(gmv) FROM launch_orders GROUP BY night;` |
| 10 | **3,702 duplicate order rows removed** | `SELECT SUM(n - 1) FROM (SELECT COUNT(*) n FROM raw_orders GROUP BY order_id);` |
| 11 | **102,224 raw rows** were stamped UTC (`Z`) | `SELECT COUNT(*) FROM raw_orders WHERE ends_with(created_at, 'Z');` |
| 12 | Night orders per assigned user: **free delivery 0.7467**, **control 0.6501**; **+14.85% lift** | `WITH u AS (SELECT a.customer_id, a.experiment_group, COUNT(d.order_id) FILTER (WHERE d.night) n FROM assignments a LEFT JOIN launch_orders d ON d.customer_id = a.customer_id GROUP BY 1, 2) SELECT AVG(n) FILTER (WHERE experiment_group = 'free_delivery'), AVG(n) FILTER (WHERE experiment_group = 'control'), 100.0 * (AVG(n) FILTER (WHERE experiment_group = 'free_delivery') / AVG(n) FILTER (WHERE experiment_group = 'control') - 1) FROM u;` |

## Unit economics (M2)

The cost sheet defines net revenue as `22% × (GMV − discount) + delivery fee`. Contribution then subtracts rider cost by local hour, ₹7 packaging/order, and night store cost. There are **16 night-enabled stores (4/city) × 56 nights × ₹2,300 = ₹2,060,800** in fixed night cost. The full amount is included even when a store-night has no orders; within each city-week over that week’s night orders, so week-filtered margins retain that week’s complete fixed cost. Refunds are shown in Q2/Q9 and are not included in the cost sheet’s stated contribution formula.

| City | Band | Orders | GMV | Discounts | Delivery fees | Net revenue | Rider cost | Packaging | Night store cost | Contribution/order |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Bengaluru | Night | 10,070 | ₹4,806,626 | ₹108,175 | ₹118,275 | ₹1,151,934 | ₹584,060 | ₹70,490 | ₹515,200 | **−₹1.77** |
| Bengaluru | Day | 48,679 | ₹27,962,302 | ₹569,551 | ₹730,185 | ₹6,756,590 | ₹1,694,742 | ₹340,753 | ₹0 | **₹96.98** |
| Mumbai | Night | 8,973 | ₹4,243,681 | ₹96,642 | ₹101,675 | ₹1,014,023 | ₹520,434 | ₹62,811 | ₹515,200 | **−₹9.41** |
| Mumbai | Day | 44,353 | ₹25,506,509 | ₹515,595 | ₹665,295 | ₹6,163,296 | ₹1,544,258 | ₹310,471 | ₹0 | **₹97.14** |
| Gurugram | Night | 5,239 | ₹2,469,619 | ₹57,209 | ₹59,625 | ₹590,355 | ₹303,862 | ₹36,673 | ₹515,200 | **−₹50.65** |
| Gurugram | Day | 25,770 | ₹14,882,048 | ₹306,093 | ₹386,550 | ₹3,593,260 | ₹897,068 | ₹180,390 | ₹0 | **₹97.63** |
| Hyderabad | Night | 5,061 | ₹2,420,229 | ₹56,052 | ₹60,150 | ₹580,269 | ₹293,538 | ₹35,427 | ₹515,200 | **−₹52.14** |
| Hyderabad | Day | 25,581 | ₹14,712,791 | ₹301,868 | ₹383,715 | ₹3,554,118 | ₹890,202 | ₹179,067 | ₹0 | **₹97.14** |
| **All cities** | **Night** | **29,343** | **₹13,940,154** | **₹318,079** | **₹339,725** | **₹3,336,582** | **₹1,701,894** | **₹205,401** | **₹2,060,800** | **−₹21.52** |
| **All cities** | **Day** | **144,383** | **₹83,063,651** | **₹1,693,107** | **₹2,165,745** | **₹20,067,265** | **₹5,026,270** | **₹1,010,681** | **₹0** | **₹97.17** |

All four night cities are margin-negative. Bengaluru is closest to break-even; Hyderabad and Gurugram are the largest losses per night order. AOV is lower at night and free-delivery exposure further reduces realized fees.

## Experiment readout (M4)

**Method.** Intent-to-treat by the 42,000 assigned customers, including assigned users with zero orders. Assignment was close to even (21,098 free delivery; 20,902 control). City mix was balanced (χ² p=0.492); pre-launch delivered-order count difference was −0.0065/user (95% CI −0.0648 to 0.0517, p=0.826) and pre-launch GMV difference was −₹11.13/user (95% CI −₹46.19 to ₹23.93, p=0.534). CIs for user-level means use Welch intervals; AOV CIs use a 1,500-replicate, user-cluster bootstrap.

| Outcome | Free delivery | Control | Difference / lift (95% CI) | p |
|---|---:|---:|---:|---:|
| Any delivered order/user (“conversion”) | 89.50% | 89.46% | +0.041 pp (−0.546, +0.628 pp) | 0.891 |
| Night-order buyer/user | 21.53% | 21.18% | +0.353 pp (−0.431, +1.137 pp) | 0.377 |
| All delivered orders/user | 4.201 | 4.071 | +0.129 ( +0.064, +0.195) | 0.00012 |
| Night orders/user | 0.7467 | 0.6501 | +0.0966; **+14.85%** (difference CI +0.0670 to +0.1262) | <0.001 |
| All-order AOV | ₹558.59 | ₹558.15 | +₹0.44 (−₹2.26, +₹3.09) | 0.777 |
| Night AOV | ₹475.54 | ₹474.54 | +₹0.99 (−₹4.30, +₹6.04) | 0.704 |
| Contribution/user, all orders | ₹312.02 | ₹326.09 | **−₹14.07** (−₹20.30, −₹7.85) | <0.001 |
| Contribution/user, night orders only | −₹24.53 | −₹5.45 | −₹19.08 (−₹20.39, −₹17.78) | <0.001 |

“Conversion” here means at least one delivered order per assigned user. There is no visit/session denominator in the supplied data, so this is not session conversion. AOV is conditional on orders; the user-cluster bootstrap accounts for repeated orders per assigned customer. The experiment is randomized, but this readout covers only 8 weeks and one half of users received the subsidy.

**Novelty check.** Free-vs-control night orders/user/week lift falls from **36.6% in week 1** to **27.2% in week 2**, **7.5% in week 7**, and **approximately 0% in week 8**. Night delivery fee compliance was clear: mean fee was ₹0/order in free delivery and ₹25/order in control. A user-level comparison of average weeks 7–8 against weeks 1–2 gives a free-minus-control change of **−0.0222 night orders/user/week** (95% CI −0.0279 to −0.0165, p<0.001). The initial boost is not persisting at the end of the observed window.

## Dashboard (M5)

The filterable dashboard is [`dashboard.html`](dashboard.html). It provides city, day/night band, launch week and experiment-group filters, with orders, GMV, AOV, contribution/order, repeat rate, on-time %, a weekly trend and a drill-down table. `dashboard_data.js` contains aggregate cells only, no customer identifiers. Serve this folder with `py -3 -m http.server 8000` and open `http://localhost:8000/dashboard.html`. To publish it, enable GitHub Pages for the repository root.

## CFO memo (M6)

See [`memo.md`](memo.md) for the one-page recommendation and evidence.

## AI judgment (M7)

AI helped draft cleaning logic, SQL and the experiment summary. I checked every key count against source-row totals and status counts, tied all 10,005 retained refund rows to a delivered parent, reconciled fixed store cost to 16 enabled stores × 56 nights, and compared the final query outputs with an independent aggregation. One first-pass margin calculation allocated night cost only on store-nights with orders. That understated cost because empty store-nights still incur ₹2,300. I corrected it by charging the complete ₹2,060,800 fixed-cost total before dividing by night orders; this changes the conclusion from a misleadingly less-negative margin to **−₹21.52/order**.

## Bonus

Night users placed **3.439 daytime orders/user** during the launch window, versus **3.437** among users without a night order. This is descriptive and nearly zero difference, not evidence that night ordering creates daytime demand.

A simple linear trend on the 8 weekly night-order totals (3,946; 3,766; 3,791; 3,560; 3,538; 3,637; 3,567; 3,538) forecasts **3,436; 3,384; 3,332; 3,281** night orders for the next four weeks. Approximate 95% prediction ranges are 3,162–3,710; 3,091–3,678; 3,017–3,648; and 2,942–3,620. This short-history forecast is a planning baseline, not a seasonal model.





