-- 0001 · Core schema for finance_risk_db.
-- Applied by `python -m friis.db migrate` (src/friis/db/migrate.py), never edited
-- once applied: a change is a new numbered file. Plain PostgreSQL 15+; the vector
-- extension and document_chunks arrive with RAG in step 9, which needs pgvector.

-- ---------------------------------------------------------------------------
-- Core tables, exactly as defined in the capstone dataset package.
-- The pack allows extending these, not replacing them.
-- ---------------------------------------------------------------------------

CREATE TABLE portfolios (
    portfolio_id SERIAL PRIMARY KEY,
    portfolio_name VARCHAR(150) NOT NULL,
    portfolio_manager VARCHAR(150),
    risk_category VARCHAR(50),
    total_value NUMERIC,
    benchmark_index VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE portfolio_holdings (
    holding_id SERIAL PRIMARY KEY,
    portfolio_id INTEGER REFERENCES portfolios(portfolio_id) ON DELETE CASCADE,
    asset_name VARCHAR(150),
    asset_type VARCHAR(100),
    sector VARCHAR(100),
    allocation_percentage FLOAT,
    market_value NUMERIC,
    last_updated DATE
);

CREATE TABLE asset_risk_logs (
    risk_id SERIAL PRIMARY KEY,
    asset_name VARCHAR(150),
    risk_type VARCHAR(100),
    risk_score INTEGER CHECK (risk_score BETWEEN 0 AND 100),
    risk_level VARCHAR(50),
    risk_description TEXT,
    assessment_date DATE,
    escalation_flag BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE market_indicators (
    indicator_id SERIAL PRIMARY KEY,
    indicator_name VARCHAR(150),
    region VARCHAR(100),
    indicator_value FLOAT,
    measurement_date DATE,
    trend_direction VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE investment_decisions (
    decision_id SERIAL PRIMARY KEY,
    portfolio_id INTEGER REFERENCES portfolios(portfolio_id) ON DELETE CASCADE,
    asset_name VARCHAR(150),
    decision_type VARCHAR(50),
    decision_reason TEXT,
    risk_assessment_reference INTEGER REFERENCES asset_risk_logs(risk_id),
    decision_date DATE,
    approval_status VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------------
-- Extensions (approach doc section 7, data model).
-- ---------------------------------------------------------------------------

-- One join key for assets instead of asset names (fixes D5). Populated in Sprint 4.
CREATE TABLE assets (
    asset_id SERIAL PRIMARY KEY,
    asset_name VARCHAR(150) UNIQUE NOT NULL,
    asset_type VARCHAR(100),
    sector VARCHAR(100),
    region VARCHAR(100)
);

-- Monthly returns for benchmark and drawdown checks (fixes D9). Populated in Sprint 4.
CREATE TABLE portfolio_returns_monthly (
    portfolio_id INTEGER REFERENCES portfolios(portfolio_id) ON DELETE CASCADE,
    month DATE NOT NULL,
    portfolio_return NUMERIC NOT NULL,
    benchmark_return NUMERIC NOT NULL,
    PRIMARY KEY (portfolio_id, month)
);

-- Indexes on the foreign keys and filters the sql_query templates use.
CREATE INDEX portfolio_holdings_portfolio_idx ON portfolio_holdings (portfolio_id);
CREATE INDEX investment_decisions_portfolio_idx ON investment_decisions (portfolio_id);
CREATE INDEX investment_decisions_status_idx ON investment_decisions (approval_status);
CREATE INDEX asset_risk_logs_score_idx ON asset_risk_logs (risk_score);

-- ---------------------------------------------------------------------------
-- FRIIS tables (ours to define; the API's names and states, times with zones).
-- ---------------------------------------------------------------------------

-- Human sign-off queue (A7). One row per escalation ticket; decided at most once.
CREATE TABLE escalations (
    ticket_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    triggers TEXT[] NOT NULL CHECK (cardinality(triggers) > 0),
    assigned_to VARCHAR(150) NOT NULL,
    context JSONB NOT NULL,
    decided_by VARCHAR(50),
    decision_note TEXT,
    decided_at TIMESTAMPTZ,
    -- A decision is all or nothing, and exists exactly when the ticket is decided.
    CONSTRAINT escalations_decision_complete CHECK (
        (status = 'pending') = (decided_by IS NULL AND decision_note IS NULL AND decided_at IS NULL)
        AND (decided_by IS NULL) = (decision_note IS NULL)
        AND (decided_by IS NULL) = (decided_at IS NULL)
    )
);
CREATE INDEX escalations_created_idx ON escalations (created_at DESC, ticket_id DESC);
CREATE INDEX escalations_status_created_idx ON escalations (status, created_at DESC);

-- Append-only trail of tickets and decisions; answers join it in step 12.
-- `detail` holds what happened (triggers, outcome), never the question or the note.
CREATE TABLE audit_log (
    audit_id BIGSERIAL PRIMARY KEY,
    at TIMESTAMPTZ NOT NULL DEFAULT now(),
    event VARCHAR(50) NOT NULL,
    request_id VARCHAR(64),
    actor_role VARCHAR(50),
    ticket_id UUID,
    detail JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX audit_log_ticket_idx ON audit_log (ticket_id);

CREATE FUNCTION audit_log_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();
