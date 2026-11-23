SELECT
    (a.title || ' (' || COUNT(r.review_id)::text || ' نقد)') AS "برنامه",
    ROUND(AVG(r.score)::numeric, 2) AS "میانگین امتیاز کاربران"
FROM reviews r
JOIN applications a ON a.id = r.app_id
WHERE a.title IN ('Bale', 'Eitaa')
  AND r.score IS NOT NULL
GROUP BY a.title
ORDER BY "میانگین امتیاز کاربران" DESC;

---------------------------

WITH stars AS (
    SELECT generate_series(1, 5) AS star
),
target_apps AS (
    SELECT id, title
    FROM applications
    WHERE title IN ('Bale', 'Eitaa')
),
app_totals AS (
    SELECT app_id, COUNT(*) AS total_reviews
    FROM reviews
    WHERE score BETWEEN 1 AND 5
    GROUP BY app_id
)
SELECT
    (s.star::text || ' ستاره') AS "امتیاز ستاره",
    a.title AS "برنامه",
    ROUND((COUNT(r.review_id) * 100.0 / NULLIF(t.total_reviews, 0))::numeric, 1) AS "سهم از کل نقدها (%)"
FROM stars s
CROSS JOIN target_apps a
JOIN app_totals t ON t.app_id = a.id
LEFT JOIN reviews r ON r.app_id = a.id AND r.score = s.star
GROUP BY s.star, a.title, t.total_reviews
ORDER BY s.star ASC, a.title ASC;



--------------------------------

SELECT
    a.title AS "برنامه",
    ROUND((AVG(n.total_transferred_bytes) / 1048576.0)::numeric, 3) AS "میانگین مصرف داده کل (MiB)"
FROM network_metrics n
JOIN applications a ON a.id = n.app_id
WHERE a.title IN ('Bale', 'Eitaa')
  AND n.scenario = '1mb'
GROUP BY a.title
ORDER BY "میانگین مصرف داده کل (MiB)" DESC;


-------------------------------


SELECT
    a.title AS "برنامه",
    ROUND((AVG(n.total_transferred_bytes) / 1048576.0)::numeric, 3) AS "میانگین مصرف داده کل (MiB)"
FROM network_metrics n
JOIN applications a ON a.id = n.app_id
WHERE a.title IN ('Bale', 'Eitaa')
  AND n.scenario = '10mb'
GROUP BY a.title
ORDER BY "میانگین مصرف داده کل (MiB)" DESC;

--------------------------------

SELECT
    n.scenario AS "سناریو",
    a.title AS "برنامه",
    ROUND((AVG(n.overhead_ratio) * 100.0)::numeric, 2) AS "نسبت سربار پروتکل (%)"
FROM network_metrics n
JOIN applications a ON a.id = n.app_id
WHERE a.title IN ('Bale', 'Eitaa')
GROUP BY n.scenario, a.title
ORDER BY CASE WHEN n.scenario = '1mb' THEN 1 ELSE 2 END, a.title;

-----------------------------------
SELECT
    n.scenario AS "سناریو",
    a.title AS "برنامه",
    ROUND((AVG(n.handshake_rtt_avg) * 1000.0)::numeric, 2) AS "میانگین Handshake RTT (ms)"
FROM network_metrics n
JOIN applications a ON a.id = n.app_id
WHERE a.title IN ('Bale', 'Eitaa')
GROUP BY n.scenario, a.title
ORDER BY CASE WHEN n.scenario = '1mb' THEN 1 ELSE 2 END, a.title;

---------------------------------

SELECT
    n.scenario AS "سناریو",
    a.title AS "برنامه",
    ROUND(AVG(n.retransmission_count)::numeric, 2) AS "میانگین تعداد بازفرستی"
FROM network_metrics n
JOIN applications a ON a.id = n.app_id
WHERE a.title IN ('Bale', 'Eitaa')
GROUP BY n.scenario, a.title
ORDER BY CASE WHEN n.scenario = '1mb' THEN 1 ELSE 2 END, a.title;


-----------------------------

WITH run_metrics AS (
    SELECT
        a.title AS app_name,
        n.scenario,
        (n.handshake_rtt_avg * 1000.0) AS rtt_ms,
        n.retransmission_count,
        n.tcp_reset_drops
    FROM network_metrics n
    JOIN applications a ON a.id = n.app_id
    WHERE a.title IN ('Bale', 'Eitaa')
),
dispersion_stats AS (
    SELECT
        scenario,
        app_name,
        AVG(rtt_ms) AS mean_rtt,
        STDDEV_SAMP(rtt_ms) AS sd_rtt,
        VAR_SAMP(rtt_ms) AS var_rtt,
        (MAX(rtt_ms) - MIN(rtt_ms)) AS jitter_range_ms
    FROM run_metrics
    GROUP BY scenario, app_name
)
SELECT
    scenario AS "سناریو",
    app_name AS "برنامه",
    ROUND(((sd_rtt / NULLIF(mean_rtt, 0)) * 100.0)::numeric, 2) AS "ضریب تغییرات ناپایداری RTT (%)"
FROM dispersion_stats
ORDER BY CASE WHEN scenario = '1mb' THEN 1 ELSE 2 END, app_name ASC;

-----------------------------



SELECT
    n.scenario AS "سناریو",
    a.title AS "برنامه",
    ROUND(AVG(n.tcp_reset_drops)::numeric, 2) AS "میانگین بسته‌های TCP RST"
FROM network_metrics n
JOIN applications a ON a.id = n.app_id
WHERE a.title IN ('Bale', 'Eitaa')
GROUP BY n.scenario, a.title
ORDER BY CASE WHEN n.scenario = '1mb' THEN 1 ELSE 2 END, a.title;