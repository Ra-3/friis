-- 0002 · Data quality: the schema half of data fixes D4–D8 (Tracker Task 17).
-- The dataset half (D2, D3, D6–D9) is the fixed generator,
-- data/generator/generate_friis_data.py, loaded by `python -m friis.db load-data`.
-- The vocabulary is FRIIS-DOC-007 §6; the tier bands are DOC-007 §2; the flag
-- threshold is ADR-002 P5 (flag from Tier 4, score 66).

-- E5 needs to know which assets carry a compliance flag (restricted jurisdiction,
-- investigation, sanctions, AML/KYC); the pack's tables have no such field.
ALTER TABLE assets
    ADD COLUMN compliance_flag VARCHAR(40)
        CONSTRAINT assets_compliance_flag CHECK (compliance_flag IN (
            'Restricted Jurisdiction', 'Regulatory Investigation', 'Sanctions', 'AML/KYC Review'
        ));

-- D5: one join key instead of asset names that differ between tables. Nullable,
-- so rows loaded before the assets master existed stay valid.
ALTER TABLE portfolio_holdings ADD COLUMN asset_id INTEGER REFERENCES assets (asset_id);
ALTER TABLE asset_risk_logs ADD COLUMN asset_id INTEGER REFERENCES assets (asset_id);
ALTER TABLE investment_decisions ADD COLUMN asset_id INTEGER REFERENCES assets (asset_id);
CREATE INDEX portfolio_holdings_asset_idx ON portfolio_holdings (asset_id);
CREATE INDEX asset_risk_logs_asset_date_idx ON asset_risk_logs (asset_id, assessment_date);
CREATE INDEX investment_decisions_asset_idx ON investment_decisions (asset_id);

-- D4: bring what is already stored to the documents' vocabulary, then enforce it.
UPDATE market_indicators SET trend_direction = CASE trend_direction
    WHEN 'Increasing' THEN 'Rising' WHEN 'Decreasing' THEN 'Falling' ELSE trend_direction END;
UPDATE market_indicators SET region = CASE region
    WHEN 'EU' THEN 'Europe' WHEN 'APAC' THEN 'Asia' ELSE region END;
UPDATE portfolio_holdings SET sector = CASE sector
    WHEN 'Government' THEN 'Government Bonds' WHEN 'Finance' THEN 'Financial Services' ELSE sector END;
UPDATE portfolios SET risk_category = 'Medium' WHERE risk_category = 'Moderate';
UPDATE investment_decisions SET approval_status = 'Under Review' WHERE approval_status = 'Pending';
UPDATE investment_decisions SET decision_type = initcap(lower(decision_type))
    WHERE decision_type IN ('BUY', 'SELL', 'HOLD');
UPDATE asset_risk_logs SET risk_level = CASE
    WHEN risk_score <= 25 THEN 'Low' WHEN risk_score <= 45 THEN 'Moderate'
    WHEN risk_score <= 65 THEN 'Medium' WHEN risk_score <= 80 THEN 'High' ELSE 'Critical' END
    WHERE risk_score IS NOT NULL;
UPDATE asset_risk_logs SET escalation_flag = TRUE WHERE risk_score >= 66;  -- D6 / P5

ALTER TABLE portfolios
    ADD CONSTRAINT portfolios_risk_category CHECK (risk_category IN ('Low', 'Medium', 'High'));
ALTER TABLE asset_risk_logs
    ADD CONSTRAINT asset_risk_logs_level_matches_score CHECK (risk_score IS NULL OR risk_level = CASE
        WHEN risk_score <= 25 THEN 'Low' WHEN risk_score <= 45 THEN 'Moderate'
        WHEN risk_score <= 65 THEN 'Medium' WHEN risk_score <= 80 THEN 'High' ELSE 'Critical' END),
    -- The flag is mandatory from Tier 4; below it, other critical triggers may still set it.
    ADD CONSTRAINT asset_risk_logs_flag_from_tier_4 CHECK (risk_score IS NULL OR risk_score < 66 OR escalation_flag);
ALTER TABLE investment_decisions
    ADD CONSTRAINT investment_decisions_approval_status
        CHECK (approval_status IN ('Approved', 'Under Review', 'Rejected')),
    ADD CONSTRAINT investment_decisions_decision_type
        CHECK (decision_type IN ('Buy', 'Sell', 'Hold', 'Reduce Exposure'));
ALTER TABLE market_indicators
    ADD CONSTRAINT market_indicators_trend CHECK (trend_direction IN ('Rising', 'Stable', 'Falling'));

-- Which dataset is loaded. Evaluation runs record it next to their results, so a
-- golden answer is always compared with the data it was written against.
CREATE TABLE dataset_versions (
    version VARCHAR(40) PRIMARY KEY,
    checksum CHAR(64) NOT NULL,
    row_counts JSONB NOT NULL,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
