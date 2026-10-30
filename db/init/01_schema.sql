-- finance_risk_db schema.
-- Runs automatically on the first start of the db container (docker-entrypoint-initdb.d).
-- Needs PostgreSQL 16 with pgvector. Load before 02_starter_data.sql.

CREATE EXTENSION IF NOT EXISTS vector;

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

-- Human sign-off queue (layer 6). One row per escalation ticket.
CREATE TABLE escalations (
    ticket_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id VARCHAR(100),
    triggers TEXT[] NOT NULL,
    assigned_to VARCHAR(150) NOT NULL,
    context_packet JSONB NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'approved', 'rejected')),
    reviewer VARCHAR(150),
    decision_note TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    decided_at TIMESTAMP
);

-- Append-only trace of every answer and decision.
CREATE TABLE audit_log (
    audit_id BIGSERIAL PRIMARY KEY,
    thread_id VARCHAR(100),
    user_role VARCHAR(50),
    query TEXT NOT NULL,
    route VARCHAR(20),
    sources JSONB,
    tool_calls JSONB,
    outcome VARCHAR(50),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE FUNCTION audit_log_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_append_only();

-- RAG chunks from the seven FRIIS documents, with document, section and page
-- for citations. The embedding dimension (and its HNSW index) is set once the
-- embedding model is chosen in Sprint 2.
CREATE TABLE document_chunks (
    chunk_id BIGSERIAL PRIMARY KEY,
    doc_id VARCHAR(20) NOT NULL,
    section VARCHAR(20),
    page INTEGER,
    content TEXT NOT NULL,
    content_tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    embedding VECTOR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX document_chunks_tsv_idx ON document_chunks USING GIN (content_tsv);
