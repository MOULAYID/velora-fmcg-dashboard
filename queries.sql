-- Every figure on every page comes from a named query in this file.
-- Parameters: :territory / :category ('All' = no filter),
-- :start/:end current window, :prev_start/:prev_end same window last year,
-- :start_month/:end_month/:prev_start_month/:prev_end_month (YYYY-MM),
-- :year / :prev_year.

-- name: territories
SELECT name FROM dim_territory ORDER BY territory_id;

-- name: categories
SELECT name FROM dim_category ORDER BY category_id;

-- name: hero
WITH sales AS (
    SELECT o.territory_id, SUM(l.revenue) AS revenue
    FROM fact_order o
    JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
    GROUP BY o.territory_id
),
targets AS (
    SELECT tg.territory_id, SUM(tg.target_revenue) AS target
    FROM fact_target tg
    JOIN dim_territory t ON t.territory_id = tg.territory_id
    JOIN dim_category c ON c.category_id = tg.category_id
    WHERE tg.month BETWEEN :start_month AND :end_month
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
    GROUP BY tg.territory_id
)
SELECT
    (SELECT COALESCE(SUM(revenue), 0) FROM sales) AS revenue,
    (SELECT COALESCE(SUM(target), 0) FROM targets) AS target,
    (SELECT COUNT(*) FROM sales s JOIN targets tg ON tg.territory_id = s.territory_id
      WHERE s.revenue >= tg.target) AS territories_on_target,
    (SELECT COUNT(*) FROM sales) AS territories_total,
    (SELECT COUNT(*) FROM (SELECT s.product_id FROM fact_stock s
      JOIN dim_warehouse w ON w.warehouse_id = s.warehouse_id
      JOIN dim_territory t ON t.territory_id = w.territory_id
      JOIN dim_product p ON p.product_id = s.product_id
      JOIN dim_category c ON c.category_id = p.category_id
      WHERE s.month = :end_month
        AND (s.stock_cases < s.reorder_point OR s.stock_cases > 3 * s.reorder_point)
        AND (:territory = 'All' OR t.name = :territory)
        AND (:category = 'All' OR c.name = :category)
      GROUP BY s.product_id
      HAVING SUM(s.stock_cases < s.reorder_point) >= 3
          OR SUM(s.stock_cases > 3 * s.reorder_point) >= 3)) AS alert_products;

-- name: kpis
WITH cur AS (
    SELECT SUM(l.revenue) AS revenue, SUM(l.qty_cases) AS units, SUM(l.cost) AS cost
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
),
prev AS (
    SELECT SUM(l.revenue) AS revenue, SUM(l.qty_cases) AS units, SUM(l.cost) AS cost
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :prev_start AND :prev_end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
),
mkt AS (
    SELECT SUM(m.market_value) AS value FROM fact_market m
    JOIN dim_territory t ON t.territory_id = m.territory_id
    JOIN dim_category c ON c.category_id = m.category_id
    WHERE m.month BETWEEN :start_month AND :end_month
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
),
mkt_prev AS (
    SELECT SUM(m.market_value) AS value FROM fact_market m
    JOIN dim_territory t ON t.territory_id = m.territory_id
    JOIN dim_category c ON c.category_id = m.category_id
    WHERE m.month BETWEEN :prev_start_month AND :prev_end_month
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
),
coverage AS (
    SELECT
      (SELECT 100.0 * SUM(v.completed) / SUM(v.planned) FROM fact_visit v
        JOIN dim_territory t ON t.territory_id = v.territory_id
        WHERE v.visited_on BETWEEN :start AND :end
          AND (:territory = 'All' OR t.name = :territory)) AS coverage,
      (SELECT 100.0 * SUM(v.completed) / SUM(v.planned) FROM fact_visit v
        JOIN dim_territory t ON t.territory_id = v.territory_id
        WHERE v.visited_on BETWEEN :prev_start AND :prev_end
          AND (:territory = 'All' OR t.name = :territory)) AS coverage_prev
)
SELECT cur.revenue, prev.revenue AS revenue_prev,
       cur.units, prev.units AS units_prev,
       100.0 * cur.revenue / mkt.value AS share,
       100.0 * prev.revenue / mkt_prev.value AS share_prev,
       100.0 * (cur.revenue - cur.cost) / cur.revenue AS margin,
       100.0 * (prev.revenue - prev.cost) / prev.revenue AS margin_prev,
       coverage.coverage, coverage.coverage_prev
FROM cur, prev, mkt, mkt_prev, coverage;

-- name: monthly_kpis
SELECT CAST(strftime('%m', o.ordered_on) AS INTEGER) AS month,
       SUM(l.revenue) AS revenue,
       SUM(l.qty_cases) AS units,
       100.0 * (SUM(l.revenue) - SUM(l.cost)) / SUM(l.revenue) AS margin
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE strftime('%Y', o.ordered_on) = :year AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY month ORDER BY month;

-- name: monthly_sales
SELECT m.month,
       COALESCE(cur.revenue, 0) AS revenue,
       COALESCE(prev.revenue, 0) AS revenue_prev,
       COALESCE(tgt.target, 0) AS target
FROM (SELECT 1 AS month UNION SELECT 2 UNION SELECT 3 UNION SELECT 4
      UNION SELECT 5 UNION SELECT 6 UNION SELECT 7 UNION SELECT 8
      UNION SELECT 9 UNION SELECT 10 UNION SELECT 11 UNION SELECT 12) m
LEFT JOIN (
    SELECT CAST(strftime('%m', o.ordered_on) AS INTEGER) AS month, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE strftime('%Y', o.ordered_on) = :year AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
    GROUP BY month
) cur ON cur.month = m.month
LEFT JOIN (
    SELECT CAST(strftime('%m', o.ordered_on) AS INTEGER) AS month, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE strftime('%Y', o.ordered_on) = :prev_year AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
    GROUP BY month
) prev ON prev.month = m.month
LEFT JOIN (
    SELECT CAST(substr(tg.month, 6, 2) AS INTEGER) AS month, SUM(tg.target_revenue) AS target
    FROM fact_target tg
    JOIN dim_territory t ON t.territory_id = tg.territory_id
    JOIN dim_category c ON c.category_id = tg.category_id
    WHERE substr(tg.month, 1, 4) = :year
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
    GROUP BY month
) tgt ON tgt.month = m.month
ORDER BY m.month;

-- name: sales_by_territory
SELECT t.name, SUM(l.revenue) AS revenue
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:category = 'All' OR c.name = :category)
GROUP BY t.name ORDER BY revenue DESC;

-- name: sales_by_category
SELECT c.name, SUM(l.revenue) AS revenue
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY c.name ORDER BY revenue DESC;

-- name: rep_leaderboard
SELECT r.name, t.name AS territory,
       SUM(l.revenue) AS revenue,
       100.0 * SUM(l.revenue) / NULLIF((
           SELECT SUM(rt.target_revenue) FROM fact_rep_target rt
           WHERE rt.rep_id = r.rep_id AND rt.month BETWEEN :start_month AND :end_month
       ), 0) AS target_pct
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_rep r ON r.rep_id = o.rep_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY r.name, t.name
ORDER BY target_pct DESC LIMIT 9;

-- name: sales_kpis
SELECT
  (SELECT COUNT(*) FROM fact_order o JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :start AND :end
      AND (:territory = 'All' OR t.name = :territory)) AS orders,
  (SELECT COUNT(*) FROM fact_order o JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :prev_start AND :prev_end
      AND (:territory = 'All' OR t.name = :territory)) AS orders_prev,
  (SELECT SUM(l.revenue) / COUNT(DISTINCT o.order_id)
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)) AS avg_order,
  (SELECT 100.0 * SUM(l.revenue * l.discount / (1 - l.discount)) / SUM(l.revenue / (1 - l.discount))
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)) AS discount_pct,
  (SELECT 100.0 * AVG(o.status = 'Returned') FROM fact_order o
    JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :start AND :end
      AND (:territory = 'All' OR t.name = :territory)) AS return_rate,
  (SELECT 100.0 * AVG(o.status = 'Partial') FROM fact_order o
    JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :start AND :end
      AND (:territory = 'All' OR t.name = :territory)) AS partial_rate;

-- name: sales_by_channel
SELECT o.channel AS name, SUM(l.revenue) AS revenue
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY o.channel ORDER BY revenue DESC;

-- name: top_products
SELECT p.name, c.name AS category, SUM(l.revenue) AS revenue,
       SUM(l.qty_cases) AS units,
       100.0 * (SUM(l.revenue) - SUM(l.cost)) / SUM(l.revenue) AS margin
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY p.name, c.name ORDER BY revenue DESC LIMIT 12;

-- name: territory_table
WITH cur AS (
    SELECT o.territory_id, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:category = 'All' OR c.name = :category)
    GROUP BY o.territory_id
),
prev AS (
    SELECT o.territory_id, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :prev_start AND :prev_end AND o.status != 'Returned'
      AND (:category = 'All' OR c.name = :category)
    GROUP BY o.territory_id
),
tgt AS (
    SELECT tg.territory_id, SUM(tg.target_revenue) AS target
    FROM fact_target tg JOIN dim_category c ON c.category_id = tg.category_id
    WHERE tg.month BETWEEN :start_month AND :end_month
      AND (:category = 'All' OR c.name = :category)
    GROUP BY tg.territory_id
),
mkt AS (
    SELECT m.territory_id, SUM(m.market_value) AS value
    FROM fact_market m JOIN dim_category c ON c.category_id = m.category_id
    WHERE m.month BETWEEN :start_month AND :end_month
      AND (:category = 'All' OR c.name = :category)
    GROUP BY m.territory_id
)
SELECT t.name, t.manager, cur.revenue, tgt.target,
       100.0 * cur.revenue / tgt.target AS target_pct,
       100.0 * (cur.revenue - prev.revenue) / prev.revenue AS growth,
       100.0 * cur.revenue / mkt.value AS share,
       (SELECT COUNT(*) FROM dim_customer cu WHERE cu.territory_id = t.territory_id) AS outlets,
       (SELECT 100.0 * SUM(v.completed) / SUM(v.planned) FROM fact_visit v
         WHERE v.territory_id = t.territory_id
           AND v.visited_on BETWEEN :start AND :end) AS coverage
FROM dim_territory t
JOIN cur ON cur.territory_id = t.territory_id
JOIN prev ON prev.territory_id = t.territory_id
JOIN tgt ON tgt.territory_id = t.territory_id
JOIN mkt ON mkt.territory_id = t.territory_id
ORDER BY cur.revenue DESC;

-- name: team_table
SELECT r.name, t.name AS territory, r.role,
       COALESCE(s.revenue, 0) AS revenue,
       100.0 * COALESCE(s.revenue, 0) / NULLIF(rt.target, 0) AS target_pct,
       COALESCE(v.planned, 0) AS planned,
       COALESCE(v.completed, 0) AS completed,
       100.0 * COALESCE(v.completed, 0) / NULLIF(v.planned, 0) AS completion,
       100.0 * COALESCE(v.orders, 0) / NULLIF(v.completed, 0) AS conversion,
       (SELECT COUNT(*) FROM dim_customer cu WHERE cu.rep_id = r.rep_id) AS outlets
FROM dim_rep r
JOIN dim_territory t ON t.territory_id = r.territory_id
LEFT JOIN (
    SELECT o.rep_id, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:category = 'All' OR c.name = :category)
    GROUP BY o.rep_id
) s ON s.rep_id = r.rep_id
LEFT JOIN (
    SELECT rep_id, SUM(target_revenue) AS target FROM fact_rep_target
    WHERE month BETWEEN :start_month AND :end_month GROUP BY rep_id
) rt ON rt.rep_id = r.rep_id
LEFT JOIN (
    SELECT rep_id, SUM(planned) AS planned, SUM(completed) AS completed,
           SUM(order_taken) AS orders
    FROM fact_visit WHERE visited_on BETWEEN :start AND :end GROUP BY rep_id
) v ON v.rep_id = r.rep_id
WHERE (:territory = 'All' OR t.name = :territory)
ORDER BY target_pct DESC;

-- name: category_table
SELECT c.name, SUM(l.revenue) AS revenue, SUM(l.qty_cases) AS units,
       100.0 * (SUM(l.revenue) - SUM(l.cost)) / SUM(l.revenue) AS margin,
       COUNT(DISTINCT p.product_id) AS skus
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
JOIN dim_product p ON p.product_id = l.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY c.name ORDER BY revenue DESC;

-- name: market_monthly
SELECT CAST(substr(m.month, 6, 2) AS INTEGER) AS month,
       SUM(m.market_value) AS market_value,
       COALESCE(s.revenue, 0) AS revenue,
       100.0 * COALESCE(s.revenue, 0) / SUM(m.market_value) AS share
FROM fact_market m
JOIN dim_territory t ON t.territory_id = m.territory_id
JOIN dim_category c ON c.category_id = m.category_id
LEFT JOIN (
    SELECT strftime('%Y-%m', o.ordered_on) AS month, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t2 ON t2.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c2 ON c2.category_id = p.category_id
    WHERE strftime('%Y', o.ordered_on) = :year AND o.status != 'Returned'
      AND (:territory = 'All' OR t2.name = :territory)
      AND (:category = 'All' OR c2.name = :category)
    GROUP BY month
) s ON s.month = m.month
WHERE substr(m.month, 1, 4) = :year
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY m.month ORDER BY m.month;

-- name: market_by_category
WITH cur AS (
    SELECT c.name, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
    GROUP BY c.name
),
mkt AS (
    SELECT c.name, SUM(m.market_value) AS value
    FROM fact_market m
    JOIN dim_territory t ON t.territory_id = m.territory_id
    JOIN dim_category c ON c.category_id = m.category_id
    WHERE m.month BETWEEN :start_month AND :end_month
      AND (:territory = 'All' OR t.name = :territory)
    GROUP BY c.name
)
SELECT cur.name, cur.revenue, mkt.value AS market_value,
       100.0 * cur.revenue / mkt.value AS share
FROM cur JOIN mkt ON mkt.name = cur.name ORDER BY share DESC;

-- name: customer_kpis
SELECT
  (SELECT COUNT(*) FROM dim_customer cu JOIN dim_territory t ON t.territory_id = cu.territory_id
    WHERE (:territory = 'All' OR t.name = :territory)) AS outlets,
  (SELECT COUNT(DISTINCT o.customer_id) FROM fact_order o
    JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)) AS active_outlets,
  (SELECT SUM(l.revenue) / COUNT(DISTINCT o.customer_id)
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)) AS revenue_per_outlet,
  (SELECT COUNT(*) FROM dim_customer cu
    JOIN dim_territory t ON t.territory_id = cu.territory_id
    WHERE (:territory = 'All' OR t.name = :territory)
      AND EXISTS (SELECT 1 FROM fact_order o WHERE o.customer_id = cu.customer_id
                   AND o.ordered_on BETWEEN :prev_start AND :prev_end)
      AND NOT EXISTS (SELECT 1 FROM fact_order o WHERE o.customer_id = cu.customer_id
                   AND o.ordered_on BETWEEN :start AND :end)) AS at_risk;

-- name: customer_by_type
SELECT cu.type AS name, SUM(l.revenue) AS revenue, COUNT(DISTINCT cu.customer_id) AS outlets
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_customer cu ON cu.customer_id = o.customer_id
JOIN dim_territory t ON t.territory_id = o.territory_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY cu.type ORDER BY revenue DESC;

-- name: customer_by_segment
SELECT cu.segment AS name, SUM(l.revenue) AS revenue
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_customer cu ON cu.customer_id = o.customer_id
JOIN dim_territory t ON t.territory_id = o.territory_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY cu.segment ORDER BY revenue DESC;

-- name: top_customers
SELECT cu.name, cu.type, cu.segment, t.name AS territory,
       SUM(l.revenue) AS revenue, COUNT(DISTINCT o.order_id) AS orders
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_customer cu ON cu.customer_id = o.customer_id
JOIN dim_territory t ON t.territory_id = o.territory_id
WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY cu.name, cu.type, cu.segment, t.name
ORDER BY revenue DESC LIMIT 12;

-- name: visit_kpis
SELECT SUM(v.planned) AS planned, SUM(v.completed) AS completed,
       100.0 * SUM(v.completed) / SUM(v.planned) AS completion,
       100.0 * SUM(v.order_taken) / NULLIF(SUM(v.completed), 0) AS conversion,
       AVG(CASE WHEN v.completed = 1 THEN v.duration_min END) AS avg_duration,
       COUNT(DISTINCT CASE WHEN v.completed = 1 THEN v.customer_id END) AS outlets_visited
FROM fact_visit v JOIN dim_territory t ON t.territory_id = v.territory_id
WHERE v.visited_on BETWEEN :start AND :end
  AND (:territory = 'All' OR t.name = :territory);

-- name: visit_monthly
SELECT CAST(strftime('%m', v.visited_on) AS INTEGER) AS month,
       SUM(v.planned) AS planned, SUM(v.completed) AS completed,
       100.0 * SUM(v.completed) / SUM(v.planned) AS completion,
       100.0 * SUM(v.order_taken) / NULLIF(SUM(v.completed), 0) AS conversion
FROM fact_visit v JOIN dim_territory t ON t.territory_id = v.territory_id
WHERE strftime('%Y', v.visited_on) = :year
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY month ORDER BY month;

-- name: visit_by_territory
SELECT t.name, SUM(v.planned) AS planned, SUM(v.completed) AS completed,
       100.0 * SUM(v.completed) / SUM(v.planned) AS completion
FROM fact_visit v JOIN dim_territory t ON t.territory_id = v.territory_id
WHERE v.visited_on BETWEEN :start AND :end
GROUP BY t.name ORDER BY completion DESC;

-- name: stock_kpis
SELECT COUNT(*) AS combos,
       SUM(s.stock_cases < s.reorder_point) AS low,
       SUM(s.stock_cases > 3 * s.reorder_point) AS excess,
       SUM(s.expiry_cases) AS expiry_cases,
       SUM(s.stock_cases * p.unit_cost) AS stock_value,
       COUNT(DISTINCT s.product_id) AS skus
FROM fact_stock s
JOIN dim_warehouse w ON w.warehouse_id = s.warehouse_id
JOIN dim_territory t ON t.territory_id = w.territory_id
JOIN dim_product p ON p.product_id = s.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE s.month = :end_month
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category);

-- name: stock_by_warehouse
SELECT w.name, SUM(s.stock_cases * p.unit_cost) AS stock_value,
       SUM(s.stock_cases < s.reorder_point) AS low,
       SUM(s.stock_cases) AS cases
FROM fact_stock s
JOIN dim_warehouse w ON w.warehouse_id = s.warehouse_id
JOIN dim_territory t ON t.territory_id = w.territory_id
JOIN dim_product p ON p.product_id = s.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE s.month = :end_month
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY w.name ORDER BY stock_value DESC;

-- name: stock_alerts
SELECT p.name AS product, c.name AS category, w.name AS warehouse,
       s.stock_cases, s.reorder_point, s.expiry_cases,
       CASE WHEN s.stock_cases < s.reorder_point THEN 'Low'
            WHEN s.stock_cases > 3 * s.reorder_point THEN 'Excess'
            ELSE 'Expiry risk' END AS status
FROM fact_stock s
JOIN dim_warehouse w ON w.warehouse_id = s.warehouse_id
JOIN dim_territory t ON t.territory_id = w.territory_id
JOIN dim_product p ON p.product_id = s.product_id
JOIN dim_category c ON c.category_id = p.category_id
WHERE s.month = :end_month
  AND (s.stock_cases < s.reorder_point OR s.stock_cases > 3 * s.reorder_point
       OR s.expiry_cases > 0)
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
ORDER BY (s.stock_cases < s.reorder_point) DESC, s.expiry_cases DESC
LIMIT 12;

-- name: finance_kpis
WITH sales AS (
    SELECT SUM(l.revenue) AS revenue, SUM(l.cost) AS cogs
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
),
exp AS (
    SELECT SUM(e.logistics + e.salaries + e.marketing + e.overhead) AS opex,
           SUM(e.logistics) AS logistics, SUM(e.salaries) AS salaries,
           SUM(e.marketing) AS marketing, SUM(e.overhead) AS overhead
    FROM fact_expense e JOIN dim_territory t ON t.territory_id = e.territory_id
    WHERE e.month BETWEEN :start_month AND :end_month
      AND (:territory = 'All' OR t.name = :territory)
)
SELECT sales.revenue, sales.cogs, sales.revenue - sales.cogs AS gross_profit,
       100.0 * (sales.revenue - sales.cogs) / sales.revenue AS gross_margin,
       exp.opex, sales.revenue - sales.cogs - exp.opex AS net_profit,
       100.0 * (sales.revenue - sales.cogs - exp.opex) / sales.revenue AS net_margin,
       exp.logistics, exp.salaries, exp.marketing, exp.overhead
FROM sales, exp;

-- name: finance_monthly
SELECT CAST(strftime('%m', o.ordered_on) AS INTEGER) AS month,
       SUM(l.revenue) AS revenue,
       SUM(l.revenue - l.cost) AS gross_profit
FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
JOIN dim_territory t ON t.territory_id = o.territory_id
WHERE strftime('%Y', o.ordered_on) = :year AND o.status != 'Returned'
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY month ORDER BY month;

-- name: finance_by_territory
WITH sales AS (
    SELECT o.territory_id, SUM(l.revenue) AS revenue, SUM(l.cost) AS cogs
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
    GROUP BY o.territory_id
),
exp AS (
    SELECT e.territory_id, SUM(e.logistics + e.salaries + e.marketing + e.overhead) AS opex
    FROM fact_expense e
    WHERE e.month BETWEEN :start_month AND :end_month
    GROUP BY e.territory_id
)
SELECT t.name, sales.revenue, sales.revenue - sales.cogs AS gross_profit,
       exp.opex, sales.revenue - sales.cogs - exp.opex AS net_profit,
       100.0 * (sales.revenue - sales.cogs - exp.opex) / sales.revenue AS net_margin
FROM dim_territory t
JOIN sales ON sales.territory_id = t.territory_id
JOIN exp ON exp.territory_id = t.territory_id
ORDER BY net_profit DESC;

-- name: marketing_kpis
SELECT COUNT(*) AS campaigns, SUM(cp.spend) AS spend,
       SUM(cp.outlets_reached) AS outlets_reached,
       SUM(cp.attributed_revenue) AS attributed,
       SUM(cp.attributed_revenue) / NULLIF(SUM(cp.spend), 0) AS roi
FROM fact_campaign cp
JOIN dim_territory t ON t.territory_id = cp.territory_id
JOIN dim_category c ON c.category_id = cp.category_id
WHERE cp.month BETWEEN :start_month AND :end_month
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category);

-- name: campaign_table
SELECT cp.name, cp.month, t.name AS territory, c.name AS category, cp.channel,
       cp.spend, cp.outlets_reached, cp.attributed_revenue,
       cp.attributed_revenue / cp.spend AS roi
FROM fact_campaign cp
JOIN dim_territory t ON t.territory_id = cp.territory_id
JOIN dim_category c ON c.category_id = cp.category_id
WHERE cp.month BETWEEN :start_month AND :end_month
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
ORDER BY roi DESC LIMIT 12;

-- name: marketing_by_category
SELECT c.name, SUM(cp.spend) AS spend, SUM(cp.attributed_revenue) AS attributed
FROM fact_campaign cp
JOIN dim_territory t ON t.territory_id = cp.territory_id
JOIN dim_category c ON c.category_id = cp.category_id
WHERE cp.month BETWEEN :start_month AND :end_month
  AND (:territory = 'All' OR t.name = :territory)
GROUP BY c.name ORDER BY spend DESC;

-- name: marketing_monthly
SELECT CAST(substr(cp.month, 6, 2) AS INTEGER) AS month,
       SUM(cp.spend) AS spend, SUM(cp.attributed_revenue) AS attributed
FROM fact_campaign cp
JOIN dim_territory t ON t.territory_id = cp.territory_id
JOIN dim_category c ON c.category_id = cp.category_id
WHERE substr(cp.month, 1, 4) = :year
  AND (:territory = 'All' OR t.name = :territory)
  AND (:category = 'All' OR c.name = :category)
GROUP BY month ORDER BY month;

-- name: plan_by_category
WITH cur AS (
    SELECT c.name, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN :start AND :end AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
    GROUP BY c.name
),
tgt AS (
    SELECT c.name, SUM(tg.target_revenue) AS target
    FROM fact_target tg
    JOIN dim_territory t ON t.territory_id = tg.territory_id
    JOIN dim_category c ON c.category_id = tg.category_id
    WHERE tg.month BETWEEN :start_month AND :end_month
      AND (:territory = 'All' OR t.name = :territory)
    GROUP BY c.name
)
SELECT cur.name, cur.revenue, tgt.target,
       100.0 * cur.revenue / tgt.target AS target_pct,
       cur.revenue - tgt.target AS gap
FROM cur JOIN tgt ON tgt.name = cur.name ORDER BY target_pct DESC;

-- name: plan_forecast
SELECT AVG(revenue) * 1.03 AS forecast_next_month,
       AVG(revenue) AS avg_last_3_months
FROM (
    SELECT strftime('%Y-%m', o.ordered_on) AS month, SUM(l.revenue) AS revenue
    FROM fact_order o JOIN fact_order_line l ON l.order_id = o.order_id
    JOIN dim_territory t ON t.territory_id = o.territory_id
    JOIN dim_product p ON p.product_id = l.product_id
    JOIN dim_category c ON c.category_id = p.category_id
    WHERE o.ordered_on BETWEEN '2026-10-01' AND '2026-12-31' AND o.status != 'Returned'
      AND (:territory = 'All' OR t.name = :territory)
      AND (:category = 'All' OR c.name = :category)
    GROUP BY month
);
