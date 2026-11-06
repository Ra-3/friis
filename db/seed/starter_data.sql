-- Starter data from the capstone dataset package, loaded by `python -m friis.db seed`
-- into an empty database. Scaled data comes from data/generator once D1-D9 are fixed.

INSERT INTO portfolios
(portfolio_id, portfolio_name, portfolio_manager, risk_category,
 total_value, benchmark_index)
VALUES
(1, 'Global Growth Fund', 'Arjun Mehta', 'High',
 250000000, 'MSCI World'),
(2, 'Balanced Income Fund', 'Priya Nair', 'Medium',
 180000000, 'S&P 500'),
(3, 'Emerging Markets Opportunity', 'Rahul Kapoor', 'High',
 120000000, 'MSCI Emerging Markets'),
(4, 'Conservative Bond Strategy', 'Neha Iyer', 'Low',
 90000000, 'Bloomberg Global Aggregate');

INSERT INTO portfolio_holdings
(holding_id, portfolio_id, asset_name, asset_type,
 sector, allocation_percentage, market_value, last_updated)
VALUES
(1, 1, 'Apple Inc', 'Equity', 'Technology', 8.5, 21250000, '2025-02-01'),
(2, 1, 'Microsoft Corp', 'Equity', 'Technology', 7.2, 18000000, '2025-02-01'),
(3, 2, 'US Treasury Bonds', 'Bond', 'Government', 15.0, 27000000, '2025-01-15'),
(4, 3, 'Reliance Industries', 'Equity', 'Energy', 6.3, 7560000, '2025-01-20');

INSERT INTO asset_risk_logs
(risk_id, asset_name, risk_type, risk_score,
 risk_level, risk_description, assessment_date, escalation_flag)
VALUES
(1, 'Apple Inc', 'Market Risk', 45, 'Moderate',
 'Exposure to global tech sector volatility', '2025-01-10', FALSE),
(2, 'Emerging Market ETF', 'Market Risk', 78, 'High',
 'High volatility due to geopolitical uncertainty', '2025-01-15', TRUE),
(3, 'Corporate Bond Fund', 'Credit Risk', 62, 'Medium',
 'Moderate credit exposure to BBB rated issuers', '2025-01-12', FALSE);

INSERT INTO market_indicators
(indicator_id, indicator_name, region, indicator_value,
 measurement_date, trend_direction)
VALUES
(1, 'Inflation Rate', 'US', 3.2, '2025-01-01', 'Rising'),
(2, 'Interest Rate', 'EU', 2.75, '2025-01-05', 'Stable'),
(3, 'GDP Growth', 'APAC', 4.8, '2025-01-10', 'Increasing');

INSERT INTO investment_decisions
(decision_id, portfolio_id, asset_name, decision_type,
 decision_reason, risk_assessment_reference,
 decision_date, approval_status)
VALUES
(1, 1, 'Apple Inc', 'Buy',
 'Strong earnings growth and market leadership',
 1, '2025-01-20', 'Approved'),
(2, 3, 'Emerging Market ETF', 'Reduce Exposure',
 'High market volatility risk detected',
 2, '2025-01-22', 'Under Review'),
(3, 2, 'Corporate Bond Fund', 'Hold',
 'Stable credit outlook with moderate yield',
 3, '2025-01-18', 'Approved');

-- Explicit IDs above leave the SERIAL sequences at 1; move them past the data.
SELECT setval('portfolios_portfolio_id_seq', (SELECT MAX(portfolio_id) FROM portfolios));
SELECT setval('portfolio_holdings_holding_id_seq', (SELECT MAX(holding_id) FROM portfolio_holdings));
SELECT setval('asset_risk_logs_risk_id_seq', (SELECT MAX(risk_id) FROM asset_risk_logs));
SELECT setval('market_indicators_indicator_id_seq', (SELECT MAX(indicator_id) FROM market_indicators));
SELECT setval('investment_decisions_decision_id_seq', (SELECT MAX(decision_id) FROM investment_decisions));

-- The rows above set their IDs explicitly, so move each sequence past them; otherwise
-- the next insert collides with a starter row (data issue D3).
SELECT setval(pg_get_serial_sequence('portfolios', 'portfolio_id'), (SELECT max(portfolio_id) FROM portfolios));
SELECT setval(pg_get_serial_sequence('portfolio_holdings', 'holding_id'), (SELECT max(holding_id) FROM portfolio_holdings));
SELECT setval(pg_get_serial_sequence('asset_risk_logs', 'risk_id'), (SELECT max(risk_id) FROM asset_risk_logs));
SELECT setval(pg_get_serial_sequence('market_indicators', 'indicator_id'), (SELECT max(indicator_id) FROM market_indicators));
SELECT setval(pg_get_serial_sequence('investment_decisions', 'decision_id'), (SELECT max(decision_id) FROM investment_decisions));
