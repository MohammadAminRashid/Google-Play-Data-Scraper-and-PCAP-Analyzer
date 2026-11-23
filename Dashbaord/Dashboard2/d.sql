SELECT
    a.title AS "برنامه",
    ROUND(((MAX(m.real_installs) - MIN(m.real_installs)) * 100.0 / NULLIF(MIN(m.real_installs), 0))::numeric, 4) AS "درصد تغییر نصب (%)"
FROM app_metrics m
JOIN applications a ON a.id = m.app_id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
  AND m.real_installs IS NOT NULL
GROUP BY a.title
ORDER BY "درصد تغییر نصب (%)" DESC;


---------------------------------

SELECT
    COUNT(DISTINCT m.store_updated_at) AS "تعداد تاریخ به‌روزرسانی ثبت‌شده",
    ROUND(((MAX(m.real_installs) - MIN(m.real_installs)) * 100.0 / NULLIF(MIN(m.real_installs), 0))::numeric, 4) AS "درصد تغییر نصب (%)",
    a.title AS "برنامه"
FROM app_metrics m
JOIN applications a ON a.id = m.app_id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
  AND m.real_installs IS NOT NULL
  AND m.store_updated_at IS NOT NULL
GROUP BY a.title
ORDER BY "تعداد تاریخ به‌روزرسانی ثبت‌شده" DESC, "درصد تغییر نصب (%)" DESC;


------------------------------------


SELECT
    a.title AS "برنامه",
    COUNT(DISTINCT m.store_updated_at) AS "تعداد تاریخ به‌روزرسانی ثبت‌شده"
FROM app_metrics m
JOIN applications a ON a.id = m.app_id
WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
  AND m.store_updated_at IS NOT NULL
GROUP BY a.title
ORDER BY "تعداد تاریخ به‌روزرسانی ثبت‌شده" DESC, a.title ASC;



----------------------------------------

WITH app_growth AS (
    SELECT
        a.id,
        CASE
            WHEN COUNT(DISTINCT m.store_updated_at) > 1 THEN 'دارای به‌روزرسانی جدید (۳ برنامه)'
            ELSE 'بدون تغییر نسخه و آپدیت (۱۳ برنامه)'
        END AS update_status,
        ((MAX(m.real_installs) - MIN(m.real_installs)) * 100.0 / NULLIF(MIN(m.real_installs), 0)) AS pct_growth
    FROM app_metrics m
    JOIN applications a ON a.id = m.app_id
    WHERE a.package_name NOT IN ('ir.nasim', 'ir.eitaa.messenger')
      AND m.real_installs IS NOT NULL
      AND m.store_updated_at IS NOT NULL
    GROUP BY a.id
)
SELECT
    update_status AS "وضعیت به‌روزرسانی برنامه",
    ROUND(AVG(pct_growth)::numeric, 4) AS "میانگین درصد تغییر نصب (%)"
FROM app_growth
GROUP BY update_status
ORDER BY "میانگین درصد تغییر نصب (%)" DESC;



---------------------------------------------