-- =============================================================================
-- MFT Trading System - Spread Orders Schema
-- Migration: 002_spread_orders.sql
-- =============================================================================
-- This migration adds support for spread orders (multi-leg option strategies)
-- and enhances the orders table with additional tracking fields.
-- =============================================================================

SET search_path TO mft, public;

-- =============================================================================
-- ENUM TYPES
-- =============================================================================

-- Spread order status
CREATE TYPE mft.spread_order_status AS ENUM (
    'PENDING',           -- Created, not started
    'PLACING_HEDGE',     -- Placing hedge legs
    'HEDGE_PLACED',      -- Hedge orders submitted
    'HEDGE_FILLED',      -- Hedge legs filled
    'PLACING_PRIMARY',   -- Placing primary legs
    'PRIMARY_PLACED',    -- Primary orders submitted
    'FILLED',            -- All legs filled
    'PARTIAL',           -- Partially filled
    'FAILED',            -- Failed to execute
    'UNWINDING',         -- Unwinding filled legs
    'UNWOUND',           -- Unwind complete
    'CANCELLED'          -- Cancelled
);

-- Leg type
CREATE TYPE mft.leg_type AS ENUM (
    'SINGLE',    -- Not part of a spread
    'PRIMARY',   -- Main leg (higher risk)
    'HEDGE'      -- Protective leg
);

-- Internal order status (more granular)
CREATE TYPE mft.internal_order_status AS ENUM (
    'CREATED',
    'VALIDATING',
    'VALIDATED',
    'QUEUED',
    'SUBMITTING',
    'SUBMITTED',
    'ACKNOWLEDGED',
    'PARTIAL_FILL',
    'FILLED',
    'CANCELLED',
    'REJECTED',
    'EXPIRED',
    'FAILED',
    'MODIFY_PENDING',
    'CANCEL_PENDING'
);

-- =============================================================================
-- TABLE: spread_orders
-- Description: Multi-leg spread orders (iron condors, strangles, etc.)
-- =============================================================================
CREATE TABLE mft.spread_orders (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Spread identification
    spread_id VARCHAR(50) UNIQUE NOT NULL,
    client_id VARCHAR(50),
    
    -- Strategy context
    strategy_name VARCHAR(100) NOT NULL,
    underlying VARCHAR(20) NOT NULL,  -- e.g., 'NIFTY', 'BANKNIFTY'
    
    -- Status
    status mft.spread_order_status NOT NULL DEFAULT 'PENDING',
    status_message TEXT,
    
    -- Leg tracking
    total_legs INTEGER NOT NULL DEFAULT 0,
    filled_legs INTEGER DEFAULT 0,
    
    -- P&L calculations
    net_premium DECIMAL(14, 2) DEFAULT 0,  -- Net premium paid/received
    max_profit DECIMAL(14, 2),
    max_loss DECIMAL(14, 2),
    breakeven_upper DECIMAL(12, 2),
    breakeven_lower DECIMAL(12, 2),
    
    -- Execution settings
    timeout_seconds INTEGER DEFAULT 30,
    max_slippage_pct DECIMAL(6, 4) DEFAULT 0.10,
    
    -- Timestamps (stored as nanoseconds for precision)
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Metadata
    notes TEXT,
    tags JSONB DEFAULT '[]'::jsonb,
    execution_details JSONB DEFAULT '{}'::jsonb
);

-- Indexes for spread_orders
CREATE INDEX idx_spread_orders_spread_id ON mft.spread_orders(spread_id);
CREATE INDEX idx_spread_orders_client_id ON mft.spread_orders(client_id);
CREATE INDEX idx_spread_orders_strategy ON mft.spread_orders(strategy_name);
CREATE INDEX idx_spread_orders_underlying ON mft.spread_orders(underlying);
CREATE INDEX idx_spread_orders_status ON mft.spread_orders(status);
CREATE INDEX idx_spread_orders_created_at ON mft.spread_orders(created_at DESC);
CREATE INDEX idx_spread_orders_active ON mft.spread_orders(status) 
    WHERE status NOT IN ('FILLED', 'FAILED', 'UNWOUND', 'CANCELLED');

-- Comments
COMMENT ON TABLE mft.spread_orders IS 'Multi-leg spread orders for options strategies';
COMMENT ON COLUMN mft.spread_orders.net_premium IS 'Net premium: positive = received (credit spread), negative = paid (debit spread)';

-- =============================================================================
-- TABLE: spread_legs
-- Description: Individual legs of spread orders
-- =============================================================================
CREATE TABLE mft.spread_legs (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    
    -- Spread relationship
    spread_id VARCHAR(50) NOT NULL REFERENCES mft.spread_orders(spread_id),
    leg_id VARCHAR(50) UNIQUE NOT NULL,
    
    -- Leg type and sequence
    leg_type mft.leg_type NOT NULL DEFAULT 'PRIMARY',
    sequence INTEGER NOT NULL DEFAULT 0,
    
    -- Instrument details
    instrument_token BIGINT,
    tradingsymbol VARCHAR(30) NOT NULL,
    exchange VARCHAR(10) NOT NULL DEFAULT 'NFO',
    option_type mft.instrument_type,
    strike DECIMAL(12, 2),
    expiry DATE,
    
    -- Order details
    side mft.order_side NOT NULL,
    quantity INTEGER NOT NULL,  -- In lots
    target_price DECIMAL(12, 2),
    
    -- Execution tracking
    order_id VARCHAR(50),  -- Reference to managed order client_order_id
    is_filled BOOLEAN DEFAULT FALSE,
    fill_price DECIMAL(12, 2),
    fill_timestamp TIMESTAMPTZ,
    
    -- Metadata
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for spread_legs
CREATE INDEX idx_spread_legs_spread_id ON mft.spread_legs(spread_id);
CREATE INDEX idx_spread_legs_leg_id ON mft.spread_legs(leg_id);
CREATE INDEX idx_spread_legs_leg_type ON mft.spread_legs(leg_type);
CREATE INDEX idx_spread_legs_order_id ON mft.spread_legs(order_id);
CREATE INDEX idx_spread_legs_sequence ON mft.spread_legs(spread_id, sequence);

-- Comments
COMMENT ON TABLE mft.spread_legs IS 'Individual legs of multi-leg spread orders';
COMMENT ON COLUMN mft.spread_legs.sequence IS '0 = first legs (hedge), 1 = second legs (primary)';

-- =============================================================================
-- ALTER TABLE: Add new columns to existing orders table
-- =============================================================================

-- Add client_order_id as our internal tracking ID
ALTER TABLE mft.orders 
ADD COLUMN IF NOT EXISTS client_order_id VARCHAR(50) UNIQUE;

-- Add spread order reference
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS parent_spread_id VARCHAR(50) REFERENCES mft.spread_orders(spread_id);

-- Add leg type
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS leg_type mft.leg_type DEFAULT 'SINGLE';

-- Add leg sequence
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS leg_sequence INTEGER DEFAULT 0;

-- Add internal status tracking
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS internal_status mft.internal_order_status DEFAULT 'CREATED';

-- Add timeout tracking
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS timeout_at TIMESTAMPTZ;

-- Add retry tracking
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS retry_count INTEGER DEFAULT 0;
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS original_price DECIMAL(12, 2);

-- Add slippage tracking
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS expected_slippage DECIMAL(12, 4) DEFAULT 0;
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS actual_slippage DECIMAL(12, 4) DEFAULT 0;

-- Add latency tracking
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS submit_latency_us BIGINT;
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS ack_latency_us BIGINT;
ALTER TABLE mft.orders
ADD COLUMN IF NOT EXISTS fill_latency_us BIGINT;

-- Indexes for new columns
CREATE INDEX IF NOT EXISTS idx_orders_client_order_id ON mft.orders(client_order_id);
CREATE INDEX IF NOT EXISTS idx_orders_parent_spread ON mft.orders(parent_spread_id);
CREATE INDEX IF NOT EXISTS idx_orders_leg_type ON mft.orders(leg_type);
CREATE INDEX IF NOT EXISTS idx_orders_internal_status ON mft.orders(internal_status);

-- =============================================================================
-- TRIGGERS
-- =============================================================================

-- Trigger to update updated_at on spread_orders
CREATE TRIGGER spread_orders_updated_at
    BEFORE UPDATE ON mft.spread_orders
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

-- Trigger to update updated_at on spread_legs
CREATE TRIGGER spread_legs_updated_at
    BEFORE UPDATE ON mft.spread_legs
    FOR EACH ROW EXECUTE FUNCTION mft.update_updated_at();

-- =============================================================================
-- FUNCTIONS
-- =============================================================================

-- Function to calculate spread order P&L
CREATE OR REPLACE FUNCTION mft.calculate_spread_pnl(p_spread_id VARCHAR(50))
RETURNS TABLE(
    net_premium DECIMAL(14, 2),
    total_value DECIMAL(14, 2),
    filled_legs INTEGER,
    total_legs INTEGER
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        SUM(CASE 
            WHEN sl.side = 'SELL' THEN COALESCE(sl.fill_price, sl.target_price) * sl.quantity
            ELSE -COALESCE(sl.fill_price, sl.target_price) * sl.quantity
        END)::DECIMAL(14, 2) as net_premium,
        SUM(COALESCE(sl.fill_price, sl.target_price) * sl.quantity)::DECIMAL(14, 2) as total_value,
        COUNT(*) FILTER (WHERE sl.is_filled)::INTEGER as filled_legs,
        COUNT(*)::INTEGER as total_legs
    FROM mft.spread_legs sl
    WHERE sl.spread_id = p_spread_id;
END;
$$ LANGUAGE plpgsql;

-- Function to get next legs to execute
CREATE OR REPLACE FUNCTION mft.get_next_spread_legs(p_spread_id VARCHAR(50))
RETURNS TABLE(
    leg_id VARCHAR(50),
    leg_type mft.leg_type,
    sequence INTEGER,
    tradingsymbol VARCHAR(30),
    side mft.order_side,
    quantity INTEGER,
    target_price DECIMAL(12, 2)
) AS $$
DECLARE
    min_sequence INTEGER;
BEGIN
    -- Find minimum sequence among unfilled legs
    SELECT MIN(sl.sequence) INTO min_sequence
    FROM mft.spread_legs sl
    WHERE sl.spread_id = p_spread_id AND NOT sl.is_filled;
    
    IF min_sequence IS NULL THEN
        RETURN;
    END IF;
    
    -- Return all unfilled legs with minimum sequence
    RETURN QUERY
    SELECT 
        sl.leg_id,
        sl.leg_type,
        sl.sequence,
        sl.tradingsymbol,
        sl.side,
        sl.quantity,
        sl.target_price
    FROM mft.spread_legs sl
    WHERE sl.spread_id = p_spread_id 
      AND sl.sequence = min_sequence
      AND NOT sl.is_filled;
END;
$$ LANGUAGE plpgsql;

-- =============================================================================
-- VIEWS
-- =============================================================================

-- View: Active spread orders
CREATE OR REPLACE VIEW mft.v_active_spreads AS
SELECT 
    so.*,
    (SELECT COUNT(*) FROM mft.spread_legs sl WHERE sl.spread_id = so.spread_id AND sl.is_filled) as legs_filled,
    (SELECT COUNT(*) FROM mft.spread_legs sl WHERE sl.spread_id = so.spread_id) as total_legs
FROM mft.spread_orders so
WHERE so.status NOT IN ('FILLED', 'FAILED', 'UNWOUND', 'CANCELLED')
ORDER BY so.created_at DESC;

-- View: Spread order with legs
CREATE OR REPLACE VIEW mft.v_spread_details AS
SELECT 
    so.spread_id,
    so.strategy_name,
    so.underlying,
    so.status as spread_status,
    so.net_premium,
    so.created_at,
    sl.leg_id,
    sl.leg_type,
    sl.sequence,
    sl.tradingsymbol,
    sl.side,
    sl.quantity,
    sl.target_price,
    sl.is_filled,
    sl.fill_price
FROM mft.spread_orders so
JOIN mft.spread_legs sl ON sl.spread_id = so.spread_id
ORDER BY so.created_at DESC, sl.sequence, sl.leg_type;

-- View: Order manager enhanced orders
CREATE OR REPLACE VIEW mft.v_managed_orders AS
SELECT 
    o.*,
    so.strategy_name as spread_strategy,
    so.status as spread_status
FROM mft.orders o
LEFT JOIN mft.spread_orders so ON o.parent_spread_id = so.spread_id
ORDER BY o.created_at DESC;

-- =============================================================================
-- RECORD MIGRATION
-- =============================================================================

INSERT INTO mft.schema_migrations (version, description, checksum) 
VALUES ('002', 'Spread orders schema for multi-leg option strategies', 
        md5('002_spread_orders'))
ON CONFLICT (version) DO NOTHING;

-- =============================================================================
-- END OF MIGRATION
-- =============================================================================

COMMENT ON SCHEMA mft IS 'MFT Trading System - Enhanced with spread order support';

