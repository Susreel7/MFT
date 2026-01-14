-- =============================================================================
-- MFT Trading System - Initial Database Schema
-- Migration: 001_initial_schema.sql
-- =============================================================================
-- This migration creates all core tables for the MFT trading system.
-- Tables: trades, orders, positions, daily_pnl, strategy_signals, 
--         risk_events, audit_log
-- =============================================================================

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_stat_statements";
CREATE EXTENSION IF NOT EXISTS "btree_gin";
CREATE EXTENSION IF NOT EXISTS "btree_gist";

-- Create schema
CREATE SCHEMA IF NOT EXISTS mft;

-- Set search path
SET search_path TO mft, public;

-- =============================================================================
-- ENUM TYPES
-- =============================================================================

-- Order side (BUY/SELL)
CREATE TYPE mft.order_side AS ENUM ('BUY', 'SELL');

-- Order type
CREATE TYPE mft.order_type AS ENUM ('MARKET', 'LIMIT');

-- Order status
CREATE TYPE mft.order_status AS ENUM (
    'PENDING',      -- Created, not sent to broker
    'SENT',         -- Sent to broker
    'ACKNOWLEDGED', -- Broker acknowledged
    'PARTIAL',      -- Partially filled
    'FILLED',       -- Completely filled
    'CANCELLED',    -- Cancelled
    'REJECTED',     -- Rejected by broker
    'EXPIRED'       -- Order expired
);

-- Position status
CREATE TYPE mft.position_status AS ENUM (
    'OPEN',         -- Position is open
    'CLOSED',       -- Position is closed
    'PARTIAL'       -- Partially closed
);

-- Instrument type
CREATE TYPE mft.instrument_type AS ENUM (
    'INDEX',        -- Index (NIFTY, BANKNIFTY)
    'FUTURE',       -- Futures
    'CALL',         -- Call option
    'PUT'           -- Put option
);

-- Strategy type
CREATE TYPE mft.strategy_type AS ENUM (
    'DEBIT_SPREAD',
    'CONTROLLED_STRADDLE',
    'IV_CRUSH',
    'CUSTOM'
);

-- Signal type
CREATE TYPE mft.signal_type AS ENUM (
    'ENTRY',        -- Entry signal
    'EXIT',         -- Exit signal
    'ADJUST'        -- Position adjustment
);

-- Risk event severity
CREATE TYPE mft.risk_severity AS ENUM (
    'INFO',
    'WARNING',
    'CRITICAL',
    'EMERGENCY'
);

-- Kill switch type
CREATE TYPE mft.killswitch_type AS ENUM (
    'DAILY_LOSS_LIMIT',
    'CONSECUTIVE_LOSS',
    'API_HEALTH',
    'IV_SPIKE',
    'END_OF_DAY',
    'MANUAL',
    'MARGIN_BREACH',
    'POSITION_LIMIT'
);

-- Audit event type
CREATE TYPE mft.audit_event_type AS ENUM (
    'ORDER_PLACED',
    'ORDER_MODIFIED',
    'ORDER_CANCELLED',
    'ORDER_FILLED',
    'ORDER_REJECTED',
    'POSITION_OPENED',
    'POSITION_CLOSED',
    'KILLSWITCH_ACTIVATED',
    'KILLSWITCH_RESET',
    'CONFIG_CHANGED',
    'SYSTEM_START',
    'SYSTEM_STOP',
    'FAILOVER',
    'ERROR',
    'LOGIN',
    'LOGOUT'
);

-- =============================================================================
-- TABLE: trades
-- Description: All executed trades (filled orders)
-- =============================================================================
CREATE TABLE mft.trades (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Trade identification
    trade_id VARCHAR(50) UNIQUE NOT NULL,
    order_id UUID NOT NULL,
    broker_trade_id VARCHAR(50),
    
    -- Instrument details
    symbol VARCHAR(20) NOT NULL,
    instrument_token BIGINT NOT NULL,
    instrument_type mft.instrument_type NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    
    -- Option details (nullable for non-options)
    expiry DATE,
    strike DECIMAL(12, 2),
    
    -- Trade details
    side mft.order_side NOT NULL,
    quantity INTEGER NOT NULL,
    price DECIMAL(12, 2) NOT NULL,
    trade_value DECIMAL(16, 2) NOT NULL,
    
    -- Strategy context
    strategy_type mft.strategy_type,
    strategy_id UUID,
    leg_number INTEGER DEFAULT 1,
    
    -- Execution details
    executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    settlement_date DATE,
    
    -- Fees and charges
    brokerage DECIMAL(10, 4) DEFAULT 0,
    stt DECIMAL(10, 4) DEFAULT 0,
    transaction_charges DECIMAL(10, 4) DEFAULT 0,
    gst DECIMAL(10, 4) DEFAULT 0,
    sebi_charges DECIMAL(10, 4) DEFAULT 0,
    stamp_duty DECIMAL(10, 4) DEFAULT 0,
    total_charges DECIMAL(12, 4) GENERATED ALWAYS AS (
        brokerage + stt + transaction_charges + gst + sebi_charges + stamp_duty
    ) STORED,
    
    -- P&L (for closing trades)
    realized_pnl DECIMAL(14, 2),
    realized_pnl_pct DECIMAL(8, 4),
    
    -- Slippage tracking
    expected_price DECIMAL(12, 2),
    slippage DECIMAL(12, 4),
    slippage_pct DECIMAL(8, 4),
    
    -- Greeks at execution (for options)
    delta DECIMAL(8, 6),
    gamma DECIMAL(8, 6),
    theta DECIMAL(8, 6),
    vega DECIMAL(8, 6),
    iv DECIMAL(8, 4),
    
    -- Market context
    underlying_price DECIMAL(12, 2),
    vix DECIMAL(8, 4),
    
    -- Metadata
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes TEXT,
    tags JSONB DEFAULT '[]'::jsonb
);

-- Indexes for trades
CREATE INDEX idx_trades_trade_id ON mft.trades(trade_id);
CREATE INDEX idx_trades_order_id ON mft.trades(order_id);
CREATE INDEX idx_trades_symbol ON mft.trades(symbol);
CREATE INDEX idx_trades_instrument_token ON mft.trades(instrument_token);
CREATE INDEX idx_trades_executed_at ON mft.trades(executed_at DESC);
CREATE INDEX idx_trades_strategy ON mft.trades(strategy_type, strategy_id);
CREATE INDEX idx_trades_side ON mft.trades(side);
-- Note: For date-based queries, use range scans on executed_at
-- CREATE INDEX idx_trades_date ON mft.trades((executed_at AT TIME ZONE 'UTC')::date);  -- Requires IMMUTABLE wrapper

-- Comments
COMMENT ON TABLE mft.trades IS 'All executed trades with full details';
COMMENT ON COLUMN mft.trades.trade_id IS 'Unique trade identifier';
COMMENT ON COLUMN mft.trades.slippage IS 'Price difference from expected (negative = better)';

-- =============================================================================
-- TABLE: orders
-- Description: Order lifecycle tracking
-- =============================================================================
CREATE TABLE mft.orders (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Order identification
    order_id VARCHAR(50) UNIQUE NOT NULL,
    broker_order_id VARCHAR(50),
    parent_order_id UUID REFERENCES mft.orders(id),
    
    -- Instrument details
    symbol VARCHAR(20) NOT NULL,
    instrument_token BIGINT NOT NULL,
    instrument_type mft.instrument_type NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    
    -- Option details
    expiry DATE,
    strike DECIMAL(12, 2),
    
    -- Order parameters
    side mft.order_side NOT NULL,
    order_type mft.order_type NOT NULL DEFAULT 'LIMIT',
    quantity INTEGER NOT NULL,
    price DECIMAL(12, 2),
    trigger_price DECIMAL(12, 2),
    disclosed_quantity INTEGER,
    
    -- Order status
    status mft.order_status NOT NULL DEFAULT 'PENDING',
    filled_quantity INTEGER DEFAULT 0,
    pending_quantity INTEGER GENERATED ALWAYS AS (quantity - filled_quantity) STORED,
    average_price DECIMAL(12, 2),
    
    -- Strategy context
    strategy_type mft.strategy_type,
    strategy_id UUID,
    leg_number INTEGER DEFAULT 1,
    is_hedge BOOLEAN DEFAULT FALSE,
    
    -- Validation
    validation_passed BOOLEAN,
    validation_errors JSONB DEFAULT '[]'::jsonb,
    
    -- Rejection info
    rejection_reason TEXT,
    rejection_code VARCHAR(50),
    
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at TIMESTAMPTZ,
    acknowledged_at TIMESTAMPTZ,
    filled_at TIMESTAMPTZ,
    cancelled_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Audit trail
    status_history JSONB DEFAULT '[]'::jsonb,
    
    -- Metadata
    notes TEXT,
    tags JSONB DEFAULT '[]'::jsonb
);

-- Indexes for orders
CREATE INDEX idx_orders_order_id ON mft.orders(order_id);
CREATE INDEX idx_orders_broker_order_id ON mft.orders(broker_order_id);
CREATE INDEX idx_orders_symbol ON mft.orders(symbol);
CREATE INDEX idx_orders_instrument_token ON mft.orders(instrument_token);
CREATE INDEX idx_orders_status ON mft.orders(status);
CREATE INDEX idx_orders_created_at ON mft.orders(created_at DESC);
CREATE INDEX idx_orders_strategy ON mft.orders(strategy_type, strategy_id);
CREATE INDEX idx_orders_active ON mft.orders(status) 
    WHERE status IN ('PENDING', 'SENT', 'ACKNOWLEDGED', 'PARTIAL');
-- Note: For date-based queries, use range scans on created_at

-- Comments
COMMENT ON TABLE mft.orders IS 'Complete order lifecycle tracking';
COMMENT ON COLUMN mft.orders.status_history IS 'JSON array of status transitions with timestamps';

-- =============================================================================
-- TABLE: positions
-- Description: Trading positions (open and historical)
-- =============================================================================
CREATE TABLE mft.positions (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Position identification
    position_id VARCHAR(50) UNIQUE NOT NULL,
    
    -- Instrument details
    symbol VARCHAR(20) NOT NULL,
    instrument_token BIGINT NOT NULL,
    instrument_type mft.instrument_type NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    
    -- Option details
    expiry DATE,
    strike DECIMAL(12, 2),
    
    -- Position details
    side mft.order_side NOT NULL,
    quantity INTEGER NOT NULL,
    average_price DECIMAL(12, 2) NOT NULL,
    
    -- Position status
    status mft.position_status NOT NULL DEFAULT 'OPEN',
    
    -- Current market values (updated in real-time for open positions)
    current_price DECIMAL(12, 2),
    market_value DECIMAL(16, 2),
    
    -- P&L calculations
    unrealized_pnl DECIMAL(14, 2),
    unrealized_pnl_pct DECIMAL(8, 4),
    realized_pnl DECIMAL(14, 2) DEFAULT 0,
    total_pnl DECIMAL(14, 2),
    
    -- Greeks (for options)
    delta DECIMAL(8, 6),
    gamma DECIMAL(8, 6),
    theta DECIMAL(8, 6),
    vega DECIMAL(8, 6),
    iv DECIMAL(8, 4),
    
    -- Position Greeks (quantity * greek)
    position_delta DECIMAL(12, 4),
    position_gamma DECIMAL(12, 4),
    position_theta DECIMAL(12, 4),
    position_vega DECIMAL(12, 4),
    
    -- Strategy context
    strategy_type mft.strategy_type,
    strategy_id UUID,
    leg_number INTEGER DEFAULT 1,
    is_hedge BOOLEAN DEFAULT FALSE,
    
    -- Risk management
    stop_loss DECIMAL(12, 2),
    target DECIMAL(12, 2),
    max_loss DECIMAL(14, 2),
    
    -- Timestamps
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at TIMESTAMPTZ,
    last_updated TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Related orders
    entry_order_id UUID REFERENCES mft.orders(id),
    exit_order_id UUID REFERENCES mft.orders(id),
    
    -- Metadata
    notes TEXT,
    tags JSONB DEFAULT '[]'::jsonb
);

-- Indexes for positions
CREATE INDEX idx_positions_position_id ON mft.positions(position_id);
CREATE INDEX idx_positions_symbol ON mft.positions(symbol);
CREATE INDEX idx_positions_instrument_token ON mft.positions(instrument_token);
CREATE INDEX idx_positions_status ON mft.positions(status);
CREATE INDEX idx_positions_opened_at ON mft.positions(opened_at DESC);
CREATE INDEX idx_positions_strategy ON mft.positions(strategy_type, strategy_id);
CREATE INDEX idx_positions_open ON mft.positions(status) WHERE status = 'OPEN';
-- Note: For date-based queries, use range scans on opened_at

-- Comments
COMMENT ON TABLE mft.positions IS 'Open and historical trading positions';
COMMENT ON COLUMN mft.positions.position_delta IS 'Net delta contribution of this position';

-- =============================================================================
-- TABLE: daily_pnl
-- Description: Daily P&L summary and metrics
-- =============================================================================
CREATE TABLE mft.daily_pnl (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Date
    trading_date DATE NOT NULL UNIQUE,
    
    -- Capital tracking
    starting_capital DECIMAL(16, 2) NOT NULL,
    ending_capital DECIMAL(16, 2),
    
    -- Trade statistics
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    breakeven_trades INTEGER DEFAULT 0,
    
    -- P&L breakdown
    gross_pnl DECIMAL(14, 2) DEFAULT 0,
    total_charges DECIMAL(12, 4) DEFAULT 0,
    net_pnl DECIMAL(14, 2) DEFAULT 0,
    net_pnl_pct DECIMAL(8, 4),
    
    -- Cumulative metrics
    cumulative_pnl DECIMAL(16, 2),
    cumulative_pnl_pct DECIMAL(8, 4),
    
    -- Risk metrics
    max_drawdown DECIMAL(14, 2) DEFAULT 0,
    max_drawdown_pct DECIMAL(8, 4) DEFAULT 0,
    peak_capital DECIMAL(16, 2),
    
    -- Win/Loss analysis
    win_rate DECIMAL(6, 4),
    avg_win DECIMAL(14, 2),
    avg_loss DECIMAL(14, 2),
    profit_factor DECIMAL(8, 4),
    expectancy DECIMAL(14, 2),
    
    -- Largest trades
    largest_win DECIMAL(14, 2),
    largest_loss DECIMAL(14, 2),
    
    -- Strategy breakdown (JSONB for flexibility)
    strategy_pnl JSONB DEFAULT '{}'::jsonb,
    
    -- Risk utilization
    max_positions INTEGER DEFAULT 0,
    max_margin_used DECIMAL(16, 2) DEFAULT 0,
    max_risk_exposure DECIMAL(16, 2) DEFAULT 0,
    
    -- Kill switch events
    killswitch_triggered BOOLEAN DEFAULT FALSE,
    killswitch_type mft.killswitch_type,
    killswitch_time TIMESTAMPTZ,
    
    -- Market context
    nifty_open DECIMAL(12, 2),
    nifty_close DECIMAL(12, 2),
    nifty_change_pct DECIMAL(8, 4),
    vix_open DECIMAL(8, 4),
    vix_close DECIMAL(8, 4),
    
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Notes
    notes TEXT
);

-- Indexes for daily_pnl
CREATE INDEX idx_daily_pnl_date ON mft.daily_pnl(trading_date DESC);
-- Note: For month-based queries, use range scans on trading_date
CREATE INDEX idx_daily_pnl_killswitch ON mft.daily_pnl(killswitch_triggered) 
    WHERE killswitch_triggered = TRUE;

-- Comments
COMMENT ON TABLE mft.daily_pnl IS 'Daily trading performance summary';
COMMENT ON COLUMN mft.daily_pnl.profit_factor IS 'Gross wins / Gross losses';
COMMENT ON COLUMN mft.daily_pnl.expectancy IS 'Average P&L per trade';

-- =============================================================================
-- TABLE: strategy_signals
-- Description: Trading signals generated by strategies
-- =============================================================================
CREATE TABLE mft.strategy_signals (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Signal identification
    signal_id VARCHAR(50) UNIQUE NOT NULL,
    
    -- Strategy details
    strategy_type mft.strategy_type NOT NULL,
    strategy_name VARCHAR(100) NOT NULL,
    
    -- Signal type
    signal_type mft.signal_type NOT NULL,
    
    -- Instrument details
    symbol VARCHAR(20) NOT NULL,
    underlying_symbol VARCHAR(20) NOT NULL,
    instrument_type mft.instrument_type NOT NULL,
    expiry DATE,
    strike DECIMAL(12, 2),
    
    -- Signal parameters
    side mft.order_side NOT NULL,
    suggested_quantity INTEGER,
    suggested_price DECIMAL(12, 2),
    
    -- Confidence and scoring
    confidence_score DECIMAL(6, 4),
    model_predictions JSONB DEFAULT '{}'::jsonb,
    
    -- Market conditions at signal
    underlying_price DECIMAL(12, 2),
    iv DECIMAL(8, 4),
    vix DECIMAL(8, 4),
    regime VARCHAR(20),
    
    -- Signal conditions (why signal was generated)
    conditions JSONB DEFAULT '{}'::jsonb,
    
    -- Feature values at signal
    features JSONB DEFAULT '{}'::jsonb,
    
    -- Validation
    validation_result VARCHAR(20), -- 'APPROVED', 'REJECTED', 'PENDING'
    validation_reason TEXT,
    
    -- Execution tracking
    executed BOOLEAN DEFAULT FALSE,
    order_id UUID REFERENCES mft.orders(id),
    execution_price DECIMAL(12, 2),
    slippage DECIMAL(12, 4),
    
    -- Outcome (for ML feedback)
    outcome_pnl DECIMAL(14, 2),
    outcome_duration_minutes INTEGER,
    
    -- Timestamps
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    validated_at TIMESTAMPTZ,
    executed_at TIMESTAMPTZ,
    
    -- Metadata
    notes TEXT,
    tags JSONB DEFAULT '[]'::jsonb
);

-- Indexes for strategy_signals
CREATE INDEX idx_signals_signal_id ON mft.strategy_signals(signal_id);
CREATE INDEX idx_signals_strategy ON mft.strategy_signals(strategy_type);
CREATE INDEX idx_signals_generated_at ON mft.strategy_signals(generated_at DESC);
CREATE INDEX idx_signals_symbol ON mft.strategy_signals(symbol);
CREATE INDEX idx_signals_signal_type ON mft.strategy_signals(signal_type);
CREATE INDEX idx_signals_validation ON mft.strategy_signals(validation_result);
CREATE INDEX idx_signals_executed ON mft.strategy_signals(executed);
-- Note: For date-based queries, use range scans on generated_at

-- Comments
COMMENT ON TABLE mft.strategy_signals IS 'Trading signals generated by strategy engine';
COMMENT ON COLUMN mft.strategy_signals.confidence_score IS 'ML model confidence (0-1)';

-- =============================================================================
-- TABLE: risk_events
-- Description: Risk events and kill switch activations
-- =============================================================================
CREATE TABLE mft.risk_events (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Event identification
    event_id VARCHAR(50) UNIQUE NOT NULL,
    
    -- Event type
    killswitch_type mft.killswitch_type NOT NULL,
    severity mft.risk_severity NOT NULL,
    
    -- Event details
    title VARCHAR(200) NOT NULL,
    description TEXT,
    
    -- Trigger conditions
    trigger_value DECIMAL(16, 4),
    threshold_value DECIMAL(16, 4),
    trigger_condition VARCHAR(200),
    
    -- Market context at event
    underlying_price DECIMAL(12, 2),
    vix DECIMAL(8, 4),
    portfolio_value DECIMAL(16, 2),
    unrealized_pnl DECIMAL(14, 2),
    daily_pnl DECIMAL(14, 2),
    
    -- Positions at event
    open_positions INTEGER,
    position_details JSONB DEFAULT '[]'::jsonb,
    
    -- Actions taken
    action_taken VARCHAR(200),
    positions_closed INTEGER DEFAULT 0,
    orders_cancelled INTEGER DEFAULT 0,
    
    -- Resolution
    resolved BOOLEAN DEFAULT FALSE,
    resolved_at TIMESTAMPTZ,
    resolved_by VARCHAR(100),
    resolution_notes TEXT,
    
    -- Alert tracking
    alert_sent BOOLEAN DEFAULT FALSE,
    alert_channels JSONB DEFAULT '[]'::jsonb, -- ['telegram', 'email', 'sms']
    
    -- Timestamps
    triggered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Metadata
    raw_data JSONB DEFAULT '{}'::jsonb
);

-- Indexes for risk_events
CREATE INDEX idx_risk_events_event_id ON mft.risk_events(event_id);
CREATE INDEX idx_risk_events_killswitch_type ON mft.risk_events(killswitch_type);
CREATE INDEX idx_risk_events_severity ON mft.risk_events(severity);
CREATE INDEX idx_risk_events_triggered_at ON mft.risk_events(triggered_at DESC);
CREATE INDEX idx_risk_events_resolved ON mft.risk_events(resolved);
-- Note: For date-based queries, use range scans on triggered_at
CREATE INDEX idx_risk_events_unresolved ON mft.risk_events(resolved) WHERE resolved = FALSE;

-- Comments
COMMENT ON TABLE mft.risk_events IS 'Risk events and kill switch triggers';
COMMENT ON COLUMN mft.risk_events.trigger_value IS 'Actual value that triggered the event';
COMMENT ON COLUMN mft.risk_events.threshold_value IS 'Threshold that was breached';

-- =============================================================================
-- TABLE: audit_log
-- Description: System audit trail for compliance and debugging
-- =============================================================================
CREATE TABLE mft.audit_log (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Event identification
    event_id VARCHAR(50) UNIQUE DEFAULT uuid_generate_v4()::text,
    
    -- Event type
    event_type mft.audit_event_type NOT NULL,
    
    -- Actor information
    actor_type VARCHAR(50) NOT NULL DEFAULT 'SYSTEM', -- 'SYSTEM', 'USER', 'API'
    actor_id VARCHAR(100),
    actor_ip VARCHAR(50),
    
    -- Service information
    service_name VARCHAR(100),
    service_version VARCHAR(20),
    
    -- Event details
    action VARCHAR(200) NOT NULL,
    resource_type VARCHAR(100),
    resource_id VARCHAR(100),
    
    -- Data changes
    old_value JSONB,
    new_value JSONB,
    
    -- Request context
    request_id VARCHAR(100),
    correlation_id VARCHAR(100),
    
    -- Result
    success BOOLEAN DEFAULT TRUE,
    error_message TEXT,
    error_code VARCHAR(50),
    
    -- Additional context
    event_data JSONB DEFAULT '{}'::jsonb,
    
    -- Timestamp
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Partitioning key (for future partitioning)
    -- Note: Using explicit column instead of generated to avoid timezone issues
    event_date DATE NOT NULL DEFAULT CURRENT_DATE
);

-- Indexes for audit_log
CREATE INDEX idx_audit_log_event_id ON mft.audit_log(event_id);
CREATE INDEX idx_audit_log_event_type ON mft.audit_log(event_type);
CREATE INDEX idx_audit_log_created_at ON mft.audit_log(created_at DESC);
CREATE INDEX idx_audit_log_actor ON mft.audit_log(actor_type, actor_id);
CREATE INDEX idx_audit_log_resource ON mft.audit_log(resource_type, resource_id);
CREATE INDEX idx_audit_log_correlation ON mft.audit_log(correlation_id);
CREATE INDEX idx_audit_log_date ON mft.audit_log(event_date);
CREATE INDEX idx_audit_log_errors ON mft.audit_log(success) WHERE success = FALSE;

-- Comments
COMMENT ON TABLE mft.audit_log IS 'Complete audit trail for compliance and debugging';
COMMENT ON COLUMN mft.audit_log.correlation_id IS 'ID to correlate events across services';

-- =============================================================================
-- TABLE: schema_migrations
-- Description: Track applied database migrations
-- =============================================================================
CREATE TABLE IF NOT EXISTS mft.schema_migrations (
    id SERIAL PRIMARY KEY,
    version VARCHAR(50) NOT NULL UNIQUE,
    description TEXT,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    checksum VARCHAR(64)
);

-- Record this migration
INSERT INTO mft.schema_migrations (version, description, checksum) 
VALUES ('001', 'Initial schema with trades, orders, positions, daily_pnl, strategy_signals, risk_events, audit_log', 
        md5('001_initial_schema'));

-- =============================================================================
-- FUNCTIONS AND TRIGGERS
-- =============================================================================

-- Function to update updated_at timestamp
CREATE OR REPLACE FUNCTION mft.update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Apply trigger to all tables with updated_at column
CREATE TRIGGER trades_updated_at
    BEFORE UPDATE ON mft.trades
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

CREATE TRIGGER orders_updated_at
    BEFORE UPDATE ON mft.orders
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

CREATE TRIGGER positions_updated_at
    BEFORE UPDATE ON mft.positions
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

CREATE TRIGGER daily_pnl_updated_at
    BEFORE UPDATE ON mft.daily_pnl
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

CREATE TRIGGER risk_events_updated_at
    BEFORE UPDATE ON mft.risk_events
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

-- Function to log order status changes
CREATE OR REPLACE FUNCTION mft.log_order_status_change()
RETURNS TRIGGER AS $$
BEGIN
    IF OLD.status IS DISTINCT FROM NEW.status THEN
        NEW.status_history = NEW.status_history || jsonb_build_object(
            'from', OLD.status,
            'to', NEW.status,
            'timestamp', NOW()
        );
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER orders_status_change
    BEFORE UPDATE ON mft.orders
    FOR EACH ROW EXECUTE FUNCTION mft.log_order_status_change();

-- =============================================================================
-- VIEWS
-- =============================================================================

-- View: Open positions summary
CREATE OR REPLACE VIEW mft.v_open_positions AS
SELECT 
    p.*,
    CASE 
        WHEN p.instrument_type IN ('CALL', 'PUT') THEN 
            p.quantity * 
            CASE WHEN p.side = 'BUY' THEN 1 ELSE -1 END * 
            COALESCE(p.delta, 0)
        ELSE 0
    END AS net_delta_contribution
FROM mft.positions p
WHERE p.status = 'OPEN';

-- View: Daily trading summary
CREATE OR REPLACE VIEW mft.v_daily_summary AS
SELECT 
    DATE(t.executed_at) as trading_date,
    COUNT(*) as total_trades,
    SUM(CASE WHEN t.realized_pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
    SUM(CASE WHEN t.realized_pnl < 0 THEN 1 ELSE 0 END) as losing_trades,
    SUM(t.realized_pnl) as total_pnl,
    SUM(t.total_charges) as total_charges,
    AVG(t.slippage_pct) as avg_slippage_pct
FROM mft.trades t
GROUP BY DATE(t.executed_at)
ORDER BY trading_date DESC;

-- View: Active orders
CREATE OR REPLACE VIEW mft.v_active_orders AS
SELECT *
FROM mft.orders
WHERE status IN ('PENDING', 'SENT', 'ACKNOWLEDGED', 'PARTIAL')
ORDER BY created_at DESC;

-- View: Recent risk events
CREATE OR REPLACE VIEW mft.v_recent_risk_events AS
SELECT *
FROM mft.risk_events
WHERE triggered_at > NOW() - INTERVAL '24 hours'
ORDER BY triggered_at DESC;

-- =============================================================================
-- GRANT PERMISSIONS
-- =============================================================================

-- Grant usage on schema
GRANT USAGE ON SCHEMA mft TO mft_user;

-- Grant permissions on all tables
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA mft TO mft_user;

-- Grant permissions on sequences
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA mft TO mft_user;

-- Grant execute on functions
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA mft TO mft_user;

-- =============================================================================
-- END OF MIGRATION
-- =============================================================================

COMMENT ON SCHEMA mft IS 'MFT Trading System - Core schema for trading operations';

