-- =============================================================================
-- MFT Trading System - Historical Data Tables (TimescaleDB)
-- =============================================================================
-- This schema creates hypertables for historical market data storage.
-- Designed for TimescaleDB 2.11+ with pg15
--
-- Tables:
--   - spot_ohlcv: Index OHLCV data (NIFTY, BANKNIFTY, VIX)
--   - options_eod: End-of-day options chain data
--   - spot_ohlcv_1min: 1-minute aggregated bars
--   - spot_ohlcv_5min: 5-minute aggregated bars
--   - spot_ohlcv_15min: 15-minute aggregated bars
--   - vix_history: India VIX historical data
-- =============================================================================

-- Enable TimescaleDB extension
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;

-- =============================================================================
-- TABLE: spot_ohlcv (Raw OHLCV from Kite API - typically 5-minute bars)
-- =============================================================================
-- Stores historical OHLCV data from Kite historical_data() API
-- Primary instruments: NIFTY (256265), BANKNIFTY (260105), INDIA VIX (264969)

CREATE TABLE IF NOT EXISTS spot_ohlcv (
    timestamp TIMESTAMPTZ NOT NULL,
    instrument_token INT NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    open DECIMAL(12, 2) NOT NULL,
    high DECIMAL(12, 2) NOT NULL,
    low DECIMAL(12, 2) NOT NULL,
    close DECIMAL(12, 2) NOT NULL,
    volume BIGINT DEFAULT 0,
    oi BIGINT DEFAULT 0,  -- Open interest (for futures/options underlying)
    
    -- Metadata
    interval VARCHAR(10) DEFAULT '5minute',  -- minute, 5minute, 15minute, day
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (timestamp, instrument_token)
);

-- Convert to hypertable with 1-day chunks
SELECT create_hypertable(
    'spot_ohlcv', 
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_spot_ohlcv_symbol 
    ON spot_ohlcv (symbol, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_spot_ohlcv_token_time 
    ON spot_ohlcv (instrument_token, timestamp DESC);

-- Compression policy (compress chunks older than 7 days)
ALTER TABLE spot_ohlcv SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_token,symbol',
    timescaledb.compress_orderby = 'timestamp DESC'
);
SELECT add_compression_policy('spot_ohlcv', INTERVAL '7 days', if_not_exists => TRUE);

-- Retention policy (keep 2 years of data)
SELECT add_retention_policy('spot_ohlcv', INTERVAL '730 days', if_not_exists => TRUE);

COMMENT ON TABLE spot_ohlcv IS 'Historical OHLCV data from Kite API for index spot prices';

-- =============================================================================
-- TABLE: options_eod (End-of-Day Options Chain Data)
-- =============================================================================
-- Stores EOD option chain data from NSE website
-- Includes strike, expiry, OI, volume, IV for each CE/PE

CREATE TABLE IF NOT EXISTS options_eod (
    date DATE NOT NULL,
    symbol VARCHAR(20) NOT NULL,           -- NIFTY, BANKNIFTY
    expiry DATE NOT NULL,
    strike DECIMAL(10, 2) NOT NULL,
    option_type CHAR(2) NOT NULL,          -- CE or PE
    
    -- Price data
    open DECIMAL(12, 2),
    high DECIMAL(12, 2),
    low DECIMAL(12, 2),
    close DECIMAL(12, 2),                  -- LTP / Settle price
    settle_price DECIMAL(12, 2),           -- Official settlement price
    
    -- Volume and OI
    volume BIGINT DEFAULT 0,
    oi BIGINT DEFAULT 0,                   -- Open Interest (contracts)
    change_in_oi BIGINT DEFAULT 0,         -- Change in OI from previous day
    
    -- Implied Volatility
    iv DECIMAL(8, 4),                      -- Implied Volatility (e.g., 0.1850 = 18.50%)
    
    -- Greeks (calculated)
    delta DECIMAL(8, 6),
    gamma DECIMAL(12, 10),
    theta DECIMAL(10, 4),
    vega DECIMAL(10, 4),
    
    -- Bid-Ask spread (EOD)
    bid_price DECIMAL(12, 2),
    ask_price DECIMAL(12, 2),
    bid_qty BIGINT DEFAULT 0,
    ask_qty BIGINT DEFAULT 0,
    
    -- Underlying reference
    underlying_close DECIMAL(12, 2),       -- Spot close on this date
    
    -- Metadata
    lot_size INT DEFAULT 50,               -- NIFTY=50, BANKNIFTY=15 (changes periodically)
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (date, symbol, expiry, strike, option_type)
);

-- Convert to hypertable (partitioned by date)
SELECT create_hypertable(
    'options_eod',
    'date',
    chunk_time_interval => INTERVAL '1 month',
    if_not_exists => TRUE
);

-- Indexes for common option chain queries
CREATE INDEX IF NOT EXISTS idx_options_eod_symbol_date 
    ON options_eod (symbol, date DESC);
CREATE INDEX IF NOT EXISTS idx_options_eod_expiry 
    ON options_eod (expiry, symbol, date DESC);
CREATE INDEX IF NOT EXISTS idx_options_eod_strike_lookup
    ON options_eod (symbol, date, expiry, strike);
CREATE INDEX IF NOT EXISTS idx_options_eod_oi
    ON options_eod (symbol, date, oi DESC);

-- Compression policy
ALTER TABLE options_eod SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol,expiry',
    timescaledb.compress_orderby = 'date DESC,strike'
);
SELECT add_compression_policy('options_eod', INTERVAL '30 days', if_not_exists => TRUE);

-- Retention policy (keep 18 months)
SELECT add_retention_policy('options_eod', INTERVAL '548 days', if_not_exists => TRUE);

COMMENT ON TABLE options_eod IS 'End-of-day options chain data from NSE';

-- =============================================================================
-- TABLE: vix_history (India VIX Historical Data)
-- =============================================================================
-- Separate table for VIX since it has different characteristics

CREATE TABLE IF NOT EXISTS vix_history (
    timestamp TIMESTAMPTZ NOT NULL,
    vix_value DECIMAL(8, 4) NOT NULL,      -- VIX value (e.g., 14.25)
    
    -- Daily OHLC (if available)
    open DECIMAL(8, 4),
    high DECIMAL(8, 4),
    low DECIMAL(8, 4),
    close DECIMAL(8, 4),
    
    -- Change metrics
    change DECIMAL(8, 4),                  -- Point change
    change_pct DECIMAL(8, 4),              -- Percentage change
    
    -- VIX derivatives (for regime detection)
    vix_ema_5 DECIMAL(8, 4),               -- 5-period EMA
    vix_ema_20 DECIMAL(8, 4),              -- 20-period EMA
    vix_percentile_30d DECIMAL(6, 4),      -- VIX percentile over 30 days
    
    -- Data source
    source VARCHAR(20) DEFAULT 'KITE',     -- KITE, NSE, MANUAL
    interval VARCHAR(10) DEFAULT '5minute',
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (timestamp)
);

SELECT create_hypertable(
    'vix_history',
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_vix_time 
    ON vix_history (timestamp DESC);

ALTER TABLE vix_history SET (
    timescaledb.compress,
    timescaledb.compress_orderby = 'timestamp DESC'
);
SELECT add_compression_policy('vix_history', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_retention_policy('vix_history', INTERVAL '730 days', if_not_exists => TRUE);

COMMENT ON TABLE vix_history IS 'India VIX historical data with regime indicators';

-- =============================================================================
-- TABLE: options_intraday (Intraday Options Data - Optional)
-- =============================================================================
-- For storing intraday options data (if collecting via Kite WebSocket)
-- More granular than EOD but requires significant storage

CREATE TABLE IF NOT EXISTS options_intraday (
    timestamp TIMESTAMPTZ NOT NULL,
    instrument_token INT NOT NULL,
    symbol VARCHAR(30) NOT NULL,           -- Full symbol like NIFTY25JAN25700CE
    underlying VARCHAR(20) NOT NULL,       -- NIFTY, BANKNIFTY
    expiry DATE NOT NULL,
    strike DECIMAL(10, 2) NOT NULL,
    option_type CHAR(2) NOT NULL,          -- CE or PE
    
    -- Tick data
    last_price DECIMAL(12, 2) NOT NULL,
    volume BIGINT DEFAULT 0,
    oi BIGINT DEFAULT 0,
    
    -- Bid-Ask
    bid_price DECIMAL(12, 2),
    ask_price DECIMAL(12, 2),
    bid_qty INT DEFAULT 0,
    ask_qty INT DEFAULT 0,
    
    -- Greeks (calculated real-time)
    iv DECIMAL(8, 4),
    delta DECIMAL(8, 6),
    gamma DECIMAL(12, 10),
    theta DECIMAL(10, 4),
    vega DECIMAL(10, 4),
    
    -- Underlying price at timestamp
    underlying_price DECIMAL(12, 2),
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (timestamp, instrument_token)
);

SELECT create_hypertable(
    'options_intraday',
    'timestamp',
    chunk_time_interval => INTERVAL '1 hour',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_options_intraday_symbol 
    ON options_intraday (symbol, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_options_intraday_underlying
    ON options_intraday (underlying, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_options_intraday_expiry_strike
    ON options_intraday (underlying, expiry, strike, option_type, timestamp DESC);

ALTER TABLE options_intraday SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_token,underlying',
    timescaledb.compress_orderby = 'timestamp DESC'
);
SELECT add_compression_policy('options_intraday', INTERVAL '1 day', if_not_exists => TRUE);

-- Aggressive retention for intraday (30 days only - lots of data)
SELECT add_retention_policy('options_intraday', INTERVAL '30 days', if_not_exists => TRUE);

COMMENT ON TABLE options_intraday IS 'Intraday options tick data (high storage usage)';

-- =============================================================================
-- TABLE: pcr_history (Put-Call Ratio History)
-- =============================================================================
-- Aggregated PCR metrics for quick lookups

CREATE TABLE IF NOT EXISTS pcr_history (
    timestamp TIMESTAMPTZ NOT NULL,
    symbol VARCHAR(20) NOT NULL,           -- NIFTY, BANKNIFTY
    expiry DATE,                           -- NULL for combined PCR
    
    -- PCR metrics
    pcr_oi DECIMAL(6, 4),                  -- OI-based PCR
    pcr_volume DECIMAL(6, 4),              -- Volume-based PCR
    pcr_change DECIMAL(6, 4),              -- Change in PCR
    
    -- Absolute values
    total_call_oi BIGINT DEFAULT 0,
    total_put_oi BIGINT DEFAULT 0,
    total_call_volume BIGINT DEFAULT 0,
    total_put_volume BIGINT DEFAULT 0,
    
    -- Max Pain
    max_pain_strike DECIMAL(10, 2),
    
    -- OI concentration
    highest_call_oi_strike DECIMAL(10, 2),
    highest_put_oi_strike DECIMAL(10, 2),
    highest_call_oi BIGINT DEFAULT 0,
    highest_put_oi BIGINT DEFAULT 0,
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (timestamp, symbol, expiry)
);

SELECT create_hypertable(
    'pcr_history',
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_pcr_symbol_time 
    ON pcr_history (symbol, timestamp DESC);

ALTER TABLE pcr_history SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol',
    timescaledb.compress_orderby = 'timestamp DESC'
);
SELECT add_compression_policy('pcr_history', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_retention_policy('pcr_history', INTERVAL '365 days', if_not_exists => TRUE);

COMMENT ON TABLE pcr_history IS 'Put-Call Ratio historical metrics';

-- =============================================================================
-- TABLE: atr_history (Average True Range History)
-- =============================================================================
-- Pre-calculated ATR for various periods

CREATE TABLE IF NOT EXISTS atr_history (
    timestamp TIMESTAMPTZ NOT NULL,
    instrument_token INT NOT NULL,
    symbol VARCHAR(20) NOT NULL,
    
    -- ATR values (in points)
    atr_14 DECIMAL(10, 2),                 -- 14-period ATR
    atr_21 DECIMAL(10, 2),                 -- 21-period ATR
    atr_5 DECIMAL(10, 2),                  -- 5-period ATR (short-term)
    
    -- ATR percentage (normalized)
    atr_pct_14 DECIMAL(6, 4),              -- ATR as % of price
    atr_pct_21 DECIMAL(6, 4),
    
    -- True Range components
    true_range DECIMAL(10, 2),
    high DECIMAL(12, 2),
    low DECIMAL(12, 2),
    close DECIMAL(12, 2),
    prev_close DECIMAL(12, 2),
    
    created_at TIMESTAMPTZ DEFAULT NOW(),
    
    PRIMARY KEY (timestamp, instrument_token)
);

SELECT create_hypertable(
    'atr_history',
    'timestamp',
    chunk_time_interval => INTERVAL '1 day',
    if_not_exists => TRUE
);

CREATE INDEX IF NOT EXISTS idx_atr_symbol 
    ON atr_history (symbol, timestamp DESC);

ALTER TABLE atr_history SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'instrument_token,symbol',
    timescaledb.compress_orderby = 'timestamp DESC'
);
SELECT add_compression_policy('atr_history', INTERVAL '7 days', if_not_exists => TRUE);
SELECT add_retention_policy('atr_history', INTERVAL '365 days', if_not_exists => TRUE);

COMMENT ON TABLE atr_history IS 'Pre-calculated ATR values for volatility analysis';

-- =============================================================================
-- TABLE: data_collection_log (Track data collection runs)
-- =============================================================================

CREATE TABLE IF NOT EXISTS data_collection_log (
    id SERIAL PRIMARY KEY,
    collection_type VARCHAR(50) NOT NULL,  -- 'spot_ohlcv', 'options_eod', 'vix'
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    symbol VARCHAR(20),
    
    -- Status
    status VARCHAR(20) NOT NULL,           -- 'running', 'completed', 'failed'
    records_collected INT DEFAULT 0,
    records_inserted INT DEFAULT 0,
    records_skipped INT DEFAULT 0,
    
    -- Timing
    started_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    duration_seconds DECIMAL(10, 2),
    
    -- Error tracking
    error_message TEXT,
    error_details JSONB,
    
    -- Metadata
    source VARCHAR(50),                    -- 'kite_api', 'nse_website'
    notes TEXT
);

CREATE INDEX IF NOT EXISTS idx_collection_log_type 
    ON data_collection_log (collection_type, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_collection_log_status 
    ON data_collection_log (status);

COMMENT ON TABLE data_collection_log IS 'Tracks all data collection runs for auditing';

-- =============================================================================
-- VIEWS: Common analytical queries
-- =============================================================================

-- View: Latest OHLCV per instrument
CREATE OR REPLACE VIEW v_latest_ohlcv AS
SELECT DISTINCT ON (instrument_token)
    timestamp,
    instrument_token,
    symbol,
    open,
    high,
    low,
    close,
    volume
FROM spot_ohlcv
ORDER BY instrument_token, timestamp DESC;

-- View: Daily ATM options data
CREATE OR REPLACE VIEW v_atm_options AS
SELECT 
    date,
    symbol,
    expiry,
    strike,
    option_type,
    close as premium,
    iv,
    delta,
    oi,
    volume,
    underlying_close,
    ABS(underlying_close - strike) as distance_from_spot
FROM options_eod
WHERE ABS(underlying_close - strike) < 200  -- Within 200 points of spot
ORDER BY date DESC, symbol, ABS(underlying_close - strike);

-- View: PCR Summary
CREATE OR REPLACE VIEW v_pcr_summary AS
SELECT 
    timestamp::date as date,
    symbol,
    AVG(pcr_oi) as avg_pcr_oi,
    AVG(pcr_volume) as avg_pcr_volume,
    MAX(pcr_oi) as max_pcr_oi,
    MIN(pcr_oi) as min_pcr_oi,
    MODE() WITHIN GROUP (ORDER BY max_pain_strike) as most_common_max_pain
FROM pcr_history
GROUP BY timestamp::date, symbol
ORDER BY date DESC;

-- =============================================================================
-- STORED PROCEDURES: Data collection helpers
-- =============================================================================

-- Procedure: Insert OHLCV with upsert logic
CREATE OR REPLACE FUNCTION upsert_spot_ohlcv(
    p_timestamp TIMESTAMPTZ,
    p_instrument_token INT,
    p_symbol VARCHAR(20),
    p_open DECIMAL(12,2),
    p_high DECIMAL(12,2),
    p_low DECIMAL(12,2),
    p_close DECIMAL(12,2),
    p_volume BIGINT,
    p_interval VARCHAR(10) DEFAULT '5minute'
)
RETURNS VOID AS $$
BEGIN
    INSERT INTO spot_ohlcv (timestamp, instrument_token, symbol, open, high, low, close, volume, interval)
    VALUES (p_timestamp, p_instrument_token, p_symbol, p_open, p_high, p_low, p_close, p_volume, p_interval)
    ON CONFLICT (timestamp, instrument_token) 
    DO UPDATE SET
        open = EXCLUDED.open,
        high = EXCLUDED.high,
        low = EXCLUDED.low,
        close = EXCLUDED.close,
        volume = EXCLUDED.volume;
END;
$$ LANGUAGE plpgsql;

-- Procedure: Insert options EOD with upsert
CREATE OR REPLACE FUNCTION upsert_options_eod(
    p_date DATE,
    p_symbol VARCHAR(20),
    p_expiry DATE,
    p_strike DECIMAL(10,2),
    p_option_type CHAR(2),
    p_close DECIMAL(12,2),
    p_volume BIGINT,
    p_oi BIGINT,
    p_iv DECIMAL(8,4),
    p_underlying_close DECIMAL(12,2)
)
RETURNS VOID AS $$
BEGIN
    INSERT INTO options_eod (date, symbol, expiry, strike, option_type, close, volume, oi, iv, underlying_close)
    VALUES (p_date, p_symbol, p_expiry, p_strike, p_option_type, p_close, p_volume, p_oi, p_iv, p_underlying_close)
    ON CONFLICT (date, symbol, expiry, strike, option_type)
    DO UPDATE SET
        close = EXCLUDED.close,
        volume = EXCLUDED.volume,
        oi = EXCLUDED.oi,
        iv = EXCLUDED.iv,
        underlying_close = EXCLUDED.underlying_close;
END;
$$ LANGUAGE plpgsql;

-- =============================================================================
-- GRANTS: Permissions for mft_admin user
-- =============================================================================

-- Grant permissions to mft_admin (if exists)
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'mft_admin') THEN
        GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO mft_admin;
        GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO mft_admin;
        GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO mft_admin;
    END IF;
END $$;

-- =============================================================================
-- COMPLETION LOG
-- =============================================================================

-- Log successful schema creation
INSERT INTO data_collection_log (
    collection_type, 
    start_date, 
    end_date, 
    status, 
    notes, 
    source
)
VALUES (
    'schema_creation',
    CURRENT_DATE,
    CURRENT_DATE,
    'completed',
    'Historical tables schema v1.0 created successfully',
    'historical_tables.sql'
);

-- =============================================================================
-- END OF SCHEMA
-- =============================================================================

