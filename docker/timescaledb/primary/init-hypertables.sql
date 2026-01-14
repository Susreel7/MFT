-- =============================================================================
-- TimescaleDB Hypertables Initialization
-- MFT Trading System - Time-Series Market Data
-- =============================================================================

-- Set search path
SET search_path TO market_data, public;

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- =============================================================================
-- SCHEMA SETUP
-- =============================================================================

CREATE SCHEMA IF NOT EXISTS market_data;

-- =============================================================================
-- TABLE: ohlcv_30sec
-- Description: 30-second OHLCV bars for indices and futures
-- Chunk interval: 1 day (high-frequency data)
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.ohlcv_30sec (
    time TIMESTAMPTZ NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    instrument_token BIGINT NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    
    -- OHLCV data
    open DECIMAL(12, 2) NOT NULL,
    high DECIMAL(12, 2) NOT NULL,
    low DECIMAL(12, 2) NOT NULL,
    close DECIMAL(12, 2) NOT NULL,
    volume BIGINT DEFAULT 0,
    
    -- Open Interest
    oi BIGINT DEFAULT 0,
    oi_change BIGINT DEFAULT 0,
    
    -- Derived metrics
    vwap DECIMAL(12, 4),
    trade_count INTEGER DEFAULT 0,
    
    -- Primary key
    PRIMARY KEY (time, instrument_token)
);

-- Convert to hypertable with 1-day chunks
SELECT create_hypertable(
    'market_data.ohlcv_30sec',
    'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

-- Create indexes
CREATE INDEX IF NOT EXISTS idx_ohlcv_30sec_symbol 
    ON market_data.ohlcv_30sec (symbol, time DESC);
CREATE INDEX IF NOT EXISTS idx_ohlcv_30sec_token 
    ON market_data.ohlcv_30sec (instrument_token, time DESC);

COMMENT ON TABLE market_data.ohlcv_30sec IS '30-second OHLCV bars for market data';

-- =============================================================================
-- TABLE: ohlcv_1min
-- Description: 1-minute OHLCV bars
-- Chunk interval: 1 day
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.ohlcv_1min (
    time TIMESTAMPTZ NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    instrument_token BIGINT NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    
    -- OHLCV data
    open DECIMAL(12, 2) NOT NULL,
    high DECIMAL(12, 2) NOT NULL,
    low DECIMAL(12, 2) NOT NULL,
    close DECIMAL(12, 2) NOT NULL,
    volume BIGINT DEFAULT 0,
    
    -- Open Interest
    oi BIGINT DEFAULT 0,
    
    -- Derived metrics
    vwap DECIMAL(12, 4),
    typical_price DECIMAL(12, 4) GENERATED ALWAYS AS ((high + low + close) / 3) STORED,
    
    PRIMARY KEY (time, instrument_token)
);

SELECT create_hypertable(
    'market_data.ohlcv_1min',
    'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_ohlcv_1min_symbol 
    ON market_data.ohlcv_1min (symbol, time DESC);

COMMENT ON TABLE market_data.ohlcv_1min IS '1-minute OHLCV bars';

-- =============================================================================
-- TABLE: options_chain
-- Description: Full options chain snapshots
-- Chunk interval: 1 hour (very high frequency during market hours)
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.options_chain (
    time TIMESTAMPTZ NOT NULL,
    underlying VARCHAR(20) NOT NULL,
    symbol VARCHAR(30) NOT NULL,
    instrument_token BIGINT NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    
    -- Option details
    strike DECIMAL(12, 2) NOT NULL,
    option_type CHAR(2) NOT NULL,  -- CE or PE
    expiry DATE NOT NULL,
    lot_size INTEGER NOT NULL DEFAULT 50,
    
    -- Price data
    last_price DECIMAL(12, 2),
    bid DECIMAL(12, 2),
    ask DECIMAL(12, 2),
    bid_qty INTEGER,
    ask_qty INTEGER,
    
    -- Volume and OI
    volume BIGINT DEFAULT 0,
    oi BIGINT DEFAULT 0,
    oi_change BIGINT DEFAULT 0,
    
    -- Implied Volatility
    iv DECIMAL(8, 4),
    
    -- Greeks (calculated)
    delta DECIMAL(8, 6),
    gamma DECIMAL(10, 8),
    theta DECIMAL(10, 4),
    vega DECIMAL(10, 4),
    rho DECIMAL(8, 6),
    
    -- Underlying context
    underlying_price DECIMAL(12, 2),
    
    PRIMARY KEY (time, instrument_token)
);

SELECT create_hypertable(
    'market_data.options_chain',
    'time',
    chunk_time_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_options_chain_underlying 
    ON market_data.options_chain (underlying, time DESC);
CREATE INDEX IF NOT EXISTS idx_options_chain_strike 
    ON market_data.options_chain (underlying, strike, option_type, expiry, time DESC);
CREATE INDEX IF NOT EXISTS idx_options_chain_expiry 
    ON market_data.options_chain (expiry, underlying, time DESC);
CREATE INDEX IF NOT EXISTS idx_options_chain_atm 
    ON market_data.options_chain (underlying, time DESC, strike);

COMMENT ON TABLE market_data.options_chain IS 'Full options chain snapshots with Greeks';

-- =============================================================================
-- TABLE: iv_history
-- Description: Implied Volatility history by strike
-- Chunk interval: 1 day
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.iv_history (
    time TIMESTAMPTZ NOT NULL,
    underlying VARCHAR(20) NOT NULL,
    expiry DATE NOT NULL,
    
    -- Strike-wise IV
    strike DECIMAL(12, 2) NOT NULL,
    option_type CHAR(2) NOT NULL,
    iv DECIMAL(8, 4) NOT NULL,
    
    -- ATM IV
    atm_strike DECIMAL(12, 2),
    atm_iv DECIMAL(8, 4),
    
    -- IV metrics
    iv_rank DECIMAL(6, 4),      -- Current IV vs historical range
    iv_percentile DECIMAL(6, 4), -- Percentile of current IV
    
    -- Skew metrics
    iv_skew DECIMAL(8, 4),       -- IV difference between OTM puts and calls
    
    -- Underlying context
    underlying_price DECIMAL(12, 2),
    
    PRIMARY KEY (time, underlying, expiry, strike, option_type)
);

SELECT create_hypertable(
    'market_data.iv_history',
    'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_iv_history_underlying 
    ON market_data.iv_history (underlying, expiry, time DESC);

COMMENT ON TABLE market_data.iv_history IS 'Historical IV data for volatility analysis';

-- =============================================================================
-- TABLE: greeks_history
-- Description: Portfolio and position Greeks over time
-- Chunk interval: 1 day
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.greeks_history (
    time TIMESTAMPTZ NOT NULL,
    
    -- Position/Portfolio identifier
    entity_type VARCHAR(20) NOT NULL,  -- 'POSITION' or 'PORTFOLIO'
    entity_id VARCHAR(50),             -- Position ID or 'TOTAL'
    symbol VARCHAR(30),
    
    -- Greeks
    delta DECIMAL(12, 4),
    gamma DECIMAL(12, 6),
    theta DECIMAL(12, 4),
    vega DECIMAL(12, 4),
    rho DECIMAL(12, 4),
    
    -- Position context
    quantity INTEGER,
    notional_value DECIMAL(16, 2),
    
    -- Underlying context
    underlying_price DECIMAL(12, 2),
    vix DECIMAL(8, 4),
    
    PRIMARY KEY (time, entity_type, entity_id)
);

SELECT create_hypertable(
    'market_data.greeks_history',
    'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_greeks_history_entity 
    ON market_data.greeks_history (entity_type, entity_id, time DESC);

COMMENT ON TABLE market_data.greeks_history IS 'Historical Greeks for positions and portfolio';

-- =============================================================================
-- TABLE: features
-- Description: ML feature vectors for prediction models
-- Chunk interval: 1 day
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.features (
    time TIMESTAMPTZ NOT NULL,
    
    -- Feature identification
    feature_set VARCHAR(50) NOT NULL DEFAULT 'default',
    model_version VARCHAR(20),
    
    -- Feature vector (JSONB for flexibility)
    feature_vector JSONB NOT NULL,
    
    -- Key features (denormalized for fast queries)
    nifty_price DECIMAL(12, 2),
    banknifty_price DECIMAL(12, 2),
    vix DECIMAL(8, 4),
    pcr DECIMAL(8, 4),
    iv_rank DECIMAL(6, 4),
    regime VARCHAR(20),
    
    -- Prediction outputs (for feedback loop)
    prediction_regime VARCHAR(20),
    prediction_confidence DECIMAL(6, 4),
    prediction_direction INTEGER,  -- -1, 0, 1
    
    PRIMARY KEY (time, feature_set)
);

SELECT create_hypertable(
    'market_data.features',
    'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_features_regime 
    ON market_data.features (regime, time DESC);
CREATE INDEX IF NOT EXISTS idx_features_gin 
    ON market_data.features USING GIN (feature_vector);

COMMENT ON TABLE market_data.features IS 'ML feature vectors for model training and inference';

-- =============================================================================
-- TABLE: ticks (raw tick data)
-- Description: Raw tick data for analysis
-- Chunk interval: 1 day
-- =============================================================================

CREATE TABLE IF NOT EXISTS market_data.ticks (
    time TIMESTAMPTZ NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    instrument_token BIGINT NOT NULL,
    
    -- Tick data
    last_price DECIMAL(12, 2) NOT NULL,
    volume BIGINT,
    buy_quantity BIGINT,
    sell_quantity BIGINT,
    
    -- OHLC (for the tick interval)
    open DECIMAL(12, 2),
    high DECIMAL(12, 2),
    low DECIMAL(12, 2),
    close DECIMAL(12, 2),
    
    -- Change metrics
    change DECIMAL(8, 4),
    
    -- OI
    oi BIGINT,
    oi_day_high BIGINT,
    oi_day_low BIGINT,
    
    PRIMARY KEY (time, instrument_token)
);

SELECT create_hypertable(
    'market_data.ticks',
    'time',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_ticks_symbol 
    ON market_data.ticks (symbol, time DESC);

COMMENT ON TABLE market_data.ticks IS 'Raw tick data from market feed';

-- =============================================================================
-- CONTINUOUS AGGREGATES
-- =============================================================================

-- 1-minute aggregates from 30-second bars
CREATE MATERIALIZED VIEW IF NOT EXISTS market_data.ohlcv_1min_agg
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('1 minute', time) AS bucket,
    symbol,
    instrument_token,
    first(open, time) AS open,
    max(high) AS high,
    min(low) AS low,
    last(close, time) AS close,
    sum(volume) AS volume,
    last(oi, time) AS oi,
    sum(volume * vwap) / NULLIF(sum(volume), 0) AS vwap
FROM market_data.ohlcv_30sec
GROUP BY bucket, symbol, instrument_token
WITH NO DATA;

-- 5-minute aggregates
CREATE MATERIALIZED VIEW IF NOT EXISTS market_data.ohlcv_5min_agg
WITH (timescaledb.continuous) AS
SELECT
    time_bucket('5 minutes', time) AS bucket,
    symbol,
    instrument_token,
    first(open, time) AS open,
    max(high) AS high,
    min(low) AS low,
    last(close, time) AS close,
    sum(volume) AS volume,
    last(oi, time) AS oi
FROM market_data.ohlcv_1min
GROUP BY bucket, symbol, instrument_token
WITH NO DATA;

-- =============================================================================
-- RETENTION POLICIES (6 months)
-- =============================================================================

-- Ticks: 30 days (high volume)
SELECT add_retention_policy('market_data.ticks', INTERVAL '30 days', if_not_exists => TRUE);

-- 30-second bars: 90 days
SELECT add_retention_policy('market_data.ohlcv_30sec', INTERVAL '90 days', if_not_exists => TRUE);

-- 1-minute bars: 6 months
SELECT add_retention_policy('market_data.ohlcv_1min', INTERVAL '6 months', if_not_exists => TRUE);

-- Options chain: 90 days
SELECT add_retention_policy('market_data.options_chain', INTERVAL '90 days', if_not_exists => TRUE);

-- IV history: 1 year
SELECT add_retention_policy('market_data.iv_history', INTERVAL '1 year', if_not_exists => TRUE);

-- Greeks history: 6 months
SELECT add_retention_policy('market_data.greeks_history', INTERVAL '6 months', if_not_exists => TRUE);

-- Features: 1 year (for model training)
SELECT add_retention_policy('market_data.features', INTERVAL '1 year', if_not_exists => TRUE);

-- =============================================================================
-- COMPRESSION POLICIES
-- =============================================================================

-- Enable compression on tables
ALTER TABLE market_data.ticks SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_token',
    timescaledb.compress_orderby = 'time DESC'
);

ALTER TABLE market_data.ohlcv_30sec SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_token',
    timescaledb.compress_orderby = 'time DESC'
);

ALTER TABLE market_data.ohlcv_1min SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_token',
    timescaledb.compress_orderby = 'time DESC'
);

ALTER TABLE market_data.options_chain SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'underlying,expiry',
    timescaledb.compress_orderby = 'time DESC'
);

ALTER TABLE market_data.iv_history SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'underlying,expiry',
    timescaledb.compress_orderby = 'time DESC'
);

ALTER TABLE market_data.features SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'feature_set',
    timescaledb.compress_orderby = 'time DESC'
);

-- Add compression policies (compress after 7 days)
SELECT add_compression_policy('market_data.ticks', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_compression_policy('market_data.ohlcv_30sec', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_compression_policy('market_data.ohlcv_1min', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_compression_policy('market_data.options_chain', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_compression_policy('market_data.iv_history', INTERVAL '14 days', if_not_exists => TRUE);
SELECT add_compression_policy('market_data.features', INTERVAL '14 days', if_not_exists => TRUE);

-- =============================================================================
-- HELPER FUNCTIONS
-- =============================================================================

-- Function to get latest OHLCV for a symbol
CREATE OR REPLACE FUNCTION market_data.get_latest_ohlcv(
    p_symbol VARCHAR,
    p_timeframe VARCHAR DEFAULT '1min'
)
RETURNS TABLE (
    time TIMESTAMPTZ,
    symbol VARCHAR,
    open DECIMAL,
    high DECIMAL,
    low DECIMAL,
    close DECIMAL,
    volume BIGINT
) AS $$
BEGIN
    IF p_timeframe = '30sec' THEN
        RETURN QUERY
        SELECT o.time, o.symbol, o.open, o.high, o.low, o.close, o.volume
        FROM market_data.ohlcv_30sec o
        WHERE o.symbol = p_symbol
        ORDER BY o.time DESC
        LIMIT 1;
    ELSE
        RETURN QUERY
        SELECT o.time, o.symbol, o.open, o.high, o.low, o.close, o.volume
        FROM market_data.ohlcv_1min o
        WHERE o.symbol = p_symbol
        ORDER BY o.time DESC
        LIMIT 1;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- Function to get options chain for underlying
CREATE OR REPLACE FUNCTION market_data.get_options_chain(
    p_underlying VARCHAR,
    p_expiry DATE DEFAULT NULL
)
RETURNS TABLE (
    time TIMESTAMPTZ,
    symbol VARCHAR,
    strike DECIMAL,
    option_type CHAR,
    expiry DATE,
    last_price DECIMAL,
    iv DECIMAL,
    delta DECIMAL,
    oi BIGINT
) AS $$
BEGIN
    RETURN QUERY
    SELECT DISTINCT ON (oc.strike, oc.option_type)
        oc.time,
        oc.symbol,
        oc.strike,
        oc.option_type,
        oc.expiry,
        oc.last_price,
        oc.iv,
        oc.delta,
        oc.oi
    FROM market_data.options_chain oc
    WHERE oc.underlying = p_underlying
      AND (p_expiry IS NULL OR oc.expiry = p_expiry)
    ORDER BY oc.strike, oc.option_type, oc.time DESC;
END;
$$ LANGUAGE plpgsql;

-- =============================================================================
-- GRANT PERMISSIONS
-- =============================================================================

GRANT USAGE ON SCHEMA market_data TO mft_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA market_data TO mft_user;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA market_data TO mft_user;

-- =============================================================================
-- SUMMARY
-- =============================================================================

DO $$
BEGIN
    RAISE NOTICE '===========================================';
    RAISE NOTICE 'TimescaleDB Hypertables Created:';
    RAISE NOTICE '  - ohlcv_30sec (1-day chunks, 90-day retention)';
    RAISE NOTICE '  - ohlcv_1min (1-day chunks, 6-month retention)';
    RAISE NOTICE '  - options_chain (1-hour chunks, 90-day retention)';
    RAISE NOTICE '  - iv_history (1-day chunks, 1-year retention)';
    RAISE NOTICE '  - greeks_history (1-day chunks, 6-month retention)';
    RAISE NOTICE '  - features (1-day chunks, 1-year retention)';
    RAISE NOTICE '  - ticks (1-day chunks, 30-day retention)';
    RAISE NOTICE '';
    RAISE NOTICE 'Compression enabled on all tables (after 7-14 days)';
    RAISE NOTICE '===========================================';
END
$$;

