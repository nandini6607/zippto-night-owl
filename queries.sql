-- DuckDB setup. Run from this folder after `py -3 analysis.py`.
CREATE OR REPLACE VIEW clean_delivered AS
SELECT * FROM read_csv_auto('clean_delivered.csv', header=true);
CREATE OR REPLACE VIEW clean_refunds AS
SELECT * FROM read_csv_auto('clean_refunds.csv', header=true);
CREATE OR REPLACE VIEW raw_orders AS
SELECT * FROM read_csv_auto('../zippto_data/orders.csv', header=true);
CREATE OR REPLACE VIEW assignments AS
SELECT * FROM read_csv_auto('../zippto_data/experiment_assignment.csv', header=true);
CREATE OR REPLACE VIEW launch_orders AS
SELECT * FROM clean_delivered
WHERE CAST(created_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30';

-- Q1: cleaned delivered orders over all 16 weeks.
SELECT COUNT(*) AS delivered_orders FROM clean_delivered;

-- Q2: net GMV by canonical city, ranked; refund_gmv is negative and linked to the parent order.
SELECT city, SUM(gmv + refund_gmv) AS net_gmv
FROM launch_orders GROUP BY city ORDER BY net_gmv DESC;

-- Q3: launch-period night share.
SELECT 100.0 * AVG(CASE WHEN night THEN 1.0 ELSE 0.0 END) AS night_share_pct
FROM launch_orders;

-- Q4: gross GMV AOV by night/day.
SELECT CASE WHEN night THEN 'Night' ELSE 'Day' END AS band, AVG(gmv) AS aov
FROM launch_orders GROUP BY night ORDER BY night DESC;

-- Q5: on-time delivery rate by band.
SELECT CASE WHEN night THEN 'Night' ELSE 'Day' END AS band,
       100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END) AS on_time_pct
FROM launch_orders GROUP BY night ORDER BY night DESC;

-- Q6: the staging contribution_margin has the stated revenue formula, rider/packaging cost,
-- and the full city night-store cost (including empty store-nights) allocated over city night orders.
SELECT CASE WHEN night THEN 'Night' ELSE 'Day' END AS band,
       AVG(contribution_margin) AS contribution_per_order
FROM launch_orders GROUP BY night ORDER BY night DESC;

-- Q7: city with the lowest night contribution per order.
SELECT city, AVG(contribution_margin) AS contribution_per_night_order
FROM launch_orders WHERE night GROUP BY city
ORDER BY contribution_per_night_order LIMIT 1;

-- Q8: percent of launch-period night customers with at least two night orders.
WITH per_customer AS (
  SELECT customer_id, COUNT(*) AS night_orders FROM launch_orders
  WHERE night GROUP BY customer_id
)
SELECT 100.0 * AVG(CASE WHEN night_orders >= 2 THEN 1.0 ELSE 0.0 END) AS repeat_rate_pct
FROM per_customer;

-- Q9: negative refund rows as positive refunded GMV divided by gross GMV.
SELECT CASE WHEN night THEN 'Night' ELSE 'Day' END AS band,
       100.0 * -SUM(refund_gmv) / SUM(gmv) AS refund_rate_pct
FROM launch_orders GROUP BY night ORDER BY night DESC;

-- Q10: extra rows removed after one row per order_id.
SELECT SUM(n - 1) AS duplicate_rows_removed
FROM (SELECT order_id, COUNT(*) AS n FROM raw_orders GROUP BY order_id HAVING COUNT(*) > 1);

-- Q11: raw UTC-stamped rows.
SELECT COUNT(*) AS utc_rows FROM raw_orders WHERE ends_with(created_at, 'Z');

-- Q12: ITT night orders/user, retaining assigned users with zero orders.
WITH per_user AS (
  SELECT a.customer_id, a.experiment_group,
         COUNT(d.order_id) FILTER (WHERE d.night) AS night_orders
  FROM assignments a LEFT JOIN launch_orders d ON d.customer_id = a.customer_id
  GROUP BY a.customer_id, a.experiment_group
)
SELECT experiment_group, AVG(night_orders) AS night_orders_per_assigned_user,
       SUM(night_orders) AS night_orders, COUNT(*) AS assigned_users
FROM per_user GROUP BY experiment_group;
