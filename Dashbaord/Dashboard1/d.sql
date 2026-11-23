WITH latest_store AS (
    SELECT DISTINCT ON (app_id)
        app_id,
        score
    FROM app_metrics
    ORDER BY app_id, scraped_at DESC
)
SELECT
    a.title AS "برنامه",
    ls.score AS "امتیاز کلی برنامه"
FROM applications a
JOIN latest_store ls ON ls.app_id = a.id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
ORDER BY a.category, ls.score DESC;

--------------------------------

SELECT
    a.title AS "برنامه",
    ROUND(AVG(r.score)::numeric, 2) AS "میانگین امتیاز نقدها"
FROM applications a
JOIN reviews r ON r.app_id = a.id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
  AND r.score IS NOT NULL
GROUP BY a.category, a.title
ORDER BY a.category, "میانگین امتیاز نقدها" DESC;


--------------------------------

SELECT
    DATE_TRUNC('day', r.review_at) AS "تاریخ ثبت نقد",
    a.category AS "دسته‌بندی",
    ROUND(AVG(r.score)::numeric, 2) AS "میانگین امتیاز نقدها"
FROM reviews r
JOIN applications a ON a.id = r.app_id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
  AND r.score IS NOT NULL
  AND r.review_at >= TIMESTAMPTZ '2026-11-01 00:00:00+00'
GROUP BY DATE_TRUNC('day', r.review_at), a.category
ORDER BY "تاریخ ثبت نقد", a.category;




----------------------------------

WITH first_store AS (
    SELECT DISTINCT ON (app_id) app_id, score AS first_score
    FROM app_metrics ORDER BY app_id, scraped_at ASC
),
latest_store AS (
    SELECT DISTINCT ON (app_id) app_id, score AS latest_score
    FROM app_metrics ORDER BY app_id, scraped_at DESC
),
rev_stats AS (
    SELECT
        app_id,
        COUNT(*) AS review_count,
        ROUND(AVG(score)::numeric, 2) AS avg_review_score,
        MIN(review_at) AS first_review_at,
        MAX(review_at) AS last_review_at
    FROM reviews
    WHERE score IS NOT NULL
    GROUP BY app_id
)
SELECT
    a.category AS "دسته‌بندی",
    a.title AS "برنامه",
    fs.first_score AS "امتیاز کلی (ابتدا)",
    ls.latest_score AS "امتیاز کلی (انتها)",
    rs.avg_review_score AS "میانگین حسابی نقدها",
    rs.review_count AS "تعداد نقد در میانگین",
    rs.first_review_at AS "شروع بازه نقدها (review_at)",
    rs.last_review_at AS "پایان بازه نقدها (review_at)"
FROM applications a
JOIN first_store fs ON fs.app_id = a.id
JOIN latest_store ls ON ls.app_id = a.id
JOIN rev_stats rs ON rs.app_id = a.id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
ORDER BY a.category, a.title;


------------------------------


WITH latest_store AS (
    SELECT DISTINCT ON (app_id)
        app_id,
        score AS store_score
    FROM app_metrics
    ORDER BY app_id, scraped_at DESC
),
rev_stats AS (
    SELECT
        app_id,
        AVG(score) AS rev_avg,
        ROUND((100.0 * COUNT(*) FILTER (WHERE score <= 2) / NULLIF(COUNT(*), 0))::numeric, 1) AS neg_rate
    FROM reviews
    WHERE score IS NOT NULL
    GROUP BY app_id
)
SELECT
    ROUND(ls.store_score::numeric, 2) AS "امتیاز کلی استور",
    ROUND(rs.rev_avg::numeric, 2) AS "میانگین امتیاز نقدها",
    rs.neg_rate AS "نرخ نارضایتی ۱-۲★ (%)",
    a.category AS "دسته‌بندی",
    a.title AS "برنامه"
FROM applications a
JOIN latest_store ls ON ls.app_id = a.id
JOIN rev_stats rs ON rs.app_id = a.id

WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
  [[AND a.category = {{category}}]]
  [[AND a.title = {{app}}]]
ORDER BY a.category, a.title;


