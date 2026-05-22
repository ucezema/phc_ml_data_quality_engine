-- ============================================================================
-- XtraVal — ePHC SQL Views (5 indicators: BCG, Penta3, ANC1, ANC4, Deliveries)
-- File: sql/create_ephc_views.sql
-- ============================================================================
-- Run via SSH + psql:
--   ssh -i your-key.pem ubuntu@your-ec2-ip
--   psql -h ephc-db.cwvaog2aokyy.us-east-1.rds.amazonaws.com -U zemadata -d ephc_db
-- Then paste below.
-- ============================================================================

CREATE OR REPLACE VIEW ml_facility_list AS
SELECT 
    p.id, p.name, l.name AS lga, p.phc_type,
    p.latitude, p.longitude, p.enrollees, p.is_pilot
FROM core_phc p
LEFT JOIN core_lga l ON p.lga_id = l.id
ORDER BY l.name, p.name;

CREATE OR REPLACE VIEW ml_monthly_summary AS
SELECT
    wr.phc_id                                   AS facility_id,
    p.name                                      AS facility_name,
    l.name                                      AS lga,
    DATE_TRUNC('month', wr.report_date)::date   AS month,
    SUM(wr.bcg_count)                           AS bcg,
    SUM(wr.penta3_count)                        AS penta3,
    SUM(wr.anc1_count)                          AS anc1,
    SUM(wr.anc4_count)                          AS anc4,
    SUM(wr.deliveries)                          AS deliveries,
    COUNT(*)                                    AS weeks_reported
FROM core_weeklyreport wr
JOIN core_phc p ON wr.phc_id = p.id
LEFT JOIN core_lga l ON p.lga_id = l.id
GROUP BY wr.phc_id, p.name, l.name, DATE_TRUNC('month', wr.report_date);

-- Quick verification
SELECT month, COUNT(*) AS phcs, SUM(bcg) AS total_bcg, SUM(anc1) AS total_anc1
FROM ml_monthly_summary WHERE month >= '2025-01-01'
GROUP BY month ORDER BY month DESC LIMIT 12;
