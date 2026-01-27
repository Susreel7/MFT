"""
Trade Persistence Module - ENHANCED for Diagnostic Collection
==============================================================
Stores comprehensive trade data for prop-desk style daily reviews.

Data Layers:
1. Trade-level (what happened)
2. Exit-diagnostic snapshot (how exits were decided)
3. Entry quality snapshot (entry conditions)
4. Execution data (order fills, slippage)
5. Session-level summary (daily stats)
"""

import os
import json
import logging
from datetime import datetime, date
from typing import Dict, List, Optional, Any
import asyncio

logger = logging.getLogger(__name__)

# Database connection settings
DB_HOST = os.getenv('TIMESCALE_HOST', 'timescale-primary')
DB_PORT = os.getenv('TIMESCALE_PORT', '5432')
DB_NAME = os.getenv('TIMESCALE_DB', 'mft_timeseries')
DB_USER = os.getenv('TIMESCALE_USER', 'mft_admin')
DB_PASS = os.getenv('TIMESCALE_PASSWORD', 'timescale_secure_password')

_pool = None

async def get_pool():
    """Get or create database connection pool"""
    global _pool
    if _pool is None:
        try:
            import asyncpg
            _pool = await asyncpg.create_pool(
                host=DB_HOST,
                port=int(DB_PORT),
                database=DB_NAME,
                user=DB_USER,
                password=DB_PASS,
                min_size=2,
                max_size=10,
                command_timeout=30
            )
            logger.info(f"Connected to TimescaleDB at {DB_HOST}:{DB_PORT}")
            await _init_tables()
        except Exception as e:
            logger.warning(f"Could not connect to database: {e}")
            return None
    return _pool


async def _init_tables():
    """Initialize comprehensive database tables"""
    pool = await get_pool()
    if not pool:
        return
    
    async with pool.acquire() as conn:
        # =================================================================
        # 1. TRADES TABLE - Core trade-level data
        # =================================================================
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS trades (
                id SERIAL PRIMARY KEY,
                trade_id VARCHAR(50) UNIQUE NOT NULL,
                session_date DATE NOT NULL DEFAULT CURRENT_DATE,
                timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                
                -- Instrument details
                symbol VARCHAR(50) NOT NULL,
                index_name VARCHAR(20) NOT NULL,
                direction VARCHAR(2) NOT NULL,
                strike INTEGER NOT NULL,
                strategy VARCHAR(50),
                
                -- Timing
                entry_time TIMESTAMPTZ NOT NULL,
                exit_time TIMESTAMPTZ,
                hold_time_seconds INTEGER,
                
                -- Prices
                entry_price DECIMAL(10,2) NOT NULL,
                exit_price DECIMAL(10,2),
                sl_price DECIMAL(10,2),
                target_price DECIMAL(10,2),
                
                -- P&L
                gross_pnl DECIMAL(10,2),
                charges DECIMAL(10,2),
                net_pnl DECIMAL(10,2),
                quantity INTEGER NOT NULL,
                
                -- Exit analysis
                exit_reason VARCHAR(50),
                
                -- Excursion tracking (optional but valuable)
                best_favorable_excursion DECIMAL(10,2),  -- BFE: max profit during trade
                best_adverse_excursion DECIMAL(10,2),    -- BAE: max drawdown during trade
                
                -- Metadata
                regime VARCHAR(30),
                volatility_regime VARCHAR(20)
            );
            
            CREATE INDEX IF NOT EXISTS idx_trades_session ON trades(session_date);
            CREATE INDEX IF NOT EXISTS idx_trades_timestamp ON trades(timestamp DESC);
            CREATE INDEX IF NOT EXISTS idx_trades_trade_id ON trades(trade_id);
        ''')
        
        # =================================================================
        # 2. EXIT SNAPSHOTS - Critical for diagnosing exit logic
        # =================================================================
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS exit_snapshots (
                id SERIAL PRIMARY KEY,
                trade_id VARCHAR(50) REFERENCES trades(trade_id),
                timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                
                -- Time context
                time_since_entry_sec INTEGER,
                
                -- Price context
                price_vs_entry_pct DECIMAL(8,4),
                price_vs_sl_pct DECIMAL(8,4),      -- % of SL distance used
                price_vs_target_pct DECIMAL(8,4),  -- % toward target (R progress)
                
                -- Momentum signals
                momentum_value DECIMAL(8,4),
                momentum_trend VARCHAR(10),         -- rising / flat / falling
                consecutive_down_ticks INTEGER,
                consecutive_up_ticks INTEGER,
                
                -- Indicator values
                rsi_value DECIMAL(6,2),
                option_vwap DECIMAL(10,2),
                option_vs_vwap_pct DECIMAL(8,4),
                
                -- Index context
                index_price DECIMAL(12,2),
                index_vwap DECIMAL(12,2),
                index_vs_vwap_pct DECIMAL(8,4),
                index_change_from_entry_pct DECIMAL(8,4),
                
                -- Regime
                regime VARCHAR(30)
            );
            
            CREATE INDEX IF NOT EXISTS idx_exit_snap_trade ON exit_snapshots(trade_id);
        ''')
        
        # =================================================================
        # 3. ENTRY SNAPSHOTS - Entry quality analysis
        # =================================================================
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS entry_snapshots (
                id SERIAL PRIMARY KEY,
                trade_id VARCHAR(50) REFERENCES trades(trade_id),
                timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                
                -- Quality metrics
                regime VARCHAR(30),
                trade_quality_score DECIMAL(5,2),
                
                -- Percentile-based thresholds
                range_percentile DECIMAL(5,2),
                volume_percentile DECIMAL(5,2),
                spread_percentile DECIMAL(5,2),
                
                -- Momentum at entry
                momentum_value DECIMAL(8,4),
                index_trend_strength DECIMAL(8,4),
                consecutive_ticks_same_dir INTEGER,
                
                -- Index alignment
                index_vs_vwap VARCHAR(10),   -- above / below
                option_vs_vwap VARCHAR(10),  -- above / below
                ema_alignment BOOLEAN,        -- 9EMA > 21EMA for CE, < for PE
                
                -- Candle context
                candle_range DECIMAL(10,2),
                sl_from_candle DECIMAL(10,2),
                rr_ratio DECIMAL(5,2)
            );
            
            CREATE INDEX IF NOT EXISTS idx_entry_snap_trade ON entry_snapshots(trade_id);
        ''')
        
        # =================================================================
        # 4. ORDERS TABLE - Execution quality tracking
        # =================================================================
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS orders (
                id SERIAL PRIMARY KEY,
                order_id VARCHAR(50) UNIQUE NOT NULL,
                trade_id VARCHAR(50),
                timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                
                order_type VARCHAR(10) NOT NULL,  -- ENTRY / EXIT
                symbol VARCHAR(50) NOT NULL,
                quantity INTEGER NOT NULL,
                
                -- Pricing
                intended_price DECIMAL(10,2),
                filled_price DECIMAL(10,2),
                slippage_points DECIMAL(10,4),
                slippage_pct DECIMAL(8,4),
                
                -- Execution
                fill_time_ms INTEGER,
                partial_fill BOOLEAN DEFAULT FALSE,
                
                -- Status
                status VARCHAR(20) DEFAULT 'FILLED'
            );
            
            CREATE INDEX IF NOT EXISTS idx_orders_trade ON orders(trade_id);
        ''')
        
        # =================================================================
        # 5. DAILY STATS - Session-level summary
        # =================================================================
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS daily_stats (
                id SERIAL PRIMARY KEY,
                session_date DATE NOT NULL UNIQUE,
                
                -- Trade counts
                total_trades INTEGER DEFAULT 0,
                wins INTEGER DEFAULT 0,
                losses INTEGER DEFAULT 0,
                win_rate DECIMAL(5,2) DEFAULT 0,
                
                -- P&L
                gross_pnl DECIMAL(12,2) DEFAULT 0,
                total_charges DECIMAL(12,2) DEFAULT 0,
                net_pnl DECIMAL(12,2) DEFAULT 0,
                
                -- Trade statistics
                avg_win DECIMAL(10,2) DEFAULT 0,
                avg_loss DECIMAL(10,2) DEFAULT 0,
                max_win DECIMAL(10,2) DEFAULT 0,
                max_loss DECIMAL(10,2) DEFAULT 0,
                
                -- Time statistics
                avg_hold_time_seconds INTEGER DEFAULT 0,
                max_hold_time_seconds INTEGER DEFAULT 0,
                min_hold_time_seconds INTEGER DEFAULT 999999,
                
                -- Risk metrics
                max_consecutive_losses INTEGER DEFAULT 0,
                current_consecutive_losses INTEGER DEFAULT 0,
                max_drawdown DECIMAL(12,2) DEFAULT 0,
                
                -- Regime breakdown (JSON)
                regime_breakdown JSONB DEFAULT '{}',
                
                -- Exit reason breakdown (JSON)
                exit_reason_breakdown JSONB DEFAULT '{}',
                
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
        ''')
        
        logger.info("Database tables initialized (enhanced for diagnostics)")


# =============================================================================
# TRADE SAVING - Complete with all snapshots
# =============================================================================

async def save_complete_trade(
    trade: Dict,
    entry_snapshot: Dict = None,
    exit_snapshot: Dict = None,
    entry_order: Dict = None,
    exit_order: Dict = None
) -> bool:
    """
    Save a complete trade with all diagnostic data.
    
    This is the main function to call when a trade closes.
    """
    pool = await get_pool()
    if not pool:
        logger.warning("No database connection - trade not saved")
        return False
    
    try:
        async with pool.acquire() as conn:
            async with conn.transaction():
                # 1. Save main trade
                await _save_trade_record(conn, trade)
                
                # 2. Save entry snapshot
                if entry_snapshot:
                    await _save_entry_snapshot(conn, trade.get('trade_id'), entry_snapshot)
                
                # 3. Save exit snapshot
                if exit_snapshot:
                    await _save_exit_snapshot(conn, trade.get('trade_id'), exit_snapshot)
                
                # 4. Save orders
                if entry_order:
                    await _save_order(conn, entry_order)
                if exit_order:
                    await _save_order(conn, exit_order)
                
                # 5. Update daily stats
                await _update_daily_stats_enhanced(conn, trade)
                
        logger.info(f"📊 Trade saved: {trade.get('symbol')} | P&L: ₹{trade.get('net_pnl', 0):.0f}")
        return True
        
    except Exception as e:
        logger.error(f"Error saving complete trade: {e}")
        return False


async def _save_trade_record(conn, trade: Dict):
    """Save main trade record"""
    symbol = trade.get('symbol', '')
    index_name = 'NIFTY' if 'NIFTY' in symbol and 'BANK' not in symbol else 'BANKNIFTY'
    direction = 'CE' if 'CE' in symbol else 'PE'
    
    # Extract strike from symbol
    strike_str = symbol.replace(index_name, '').replace('CE', '').replace('PE', '')
    digits = ''.join(filter(str.isdigit, strike_str))
    strike = int(digits[-5:]) if digits else 0
    
    # Parse times - handle string, int, float, and datetime
    entry_time = trade.get('entry_time')
    exit_time = trade.get('exit_time')
    
    # Convert entry_time
    if isinstance(entry_time, str):
        try:
            entry_time = datetime.fromisoformat(entry_time.replace('Z', '+00:00'))
        except:
            entry_time = datetime.now()
    elif isinstance(entry_time, (int, float)):
        entry_time = datetime.fromtimestamp(entry_time)
    elif not isinstance(entry_time, datetime):
        entry_time = datetime.now()
    
    # Convert exit_time
    if isinstance(exit_time, str):
        try:
            exit_time = datetime.fromisoformat(exit_time.replace('Z', '+00:00'))
        except:
            exit_time = datetime.now()
    elif isinstance(exit_time, (int, float)):
        exit_time = datetime.fromtimestamp(exit_time)
    elif not isinstance(exit_time, datetime):
        exit_time = datetime.now()
    
    hold_time = int((exit_time - entry_time).total_seconds()) if entry_time and exit_time else 0
    
    await conn.execute('''
        INSERT INTO trades (
            trade_id, symbol, index_name, direction, strike, strategy,
            entry_time, exit_time, hold_time_seconds,
            entry_price, exit_price, sl_price, target_price,
            gross_pnl, charges, net_pnl, quantity,
            exit_reason, best_favorable_excursion, best_adverse_excursion,
            regime, volatility_regime
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19, $20, $21, $22)
        ON CONFLICT (trade_id) DO UPDATE SET
            exit_time = EXCLUDED.exit_time,
            exit_price = EXCLUDED.exit_price,
            gross_pnl = EXCLUDED.gross_pnl,
            charges = EXCLUDED.charges,
            net_pnl = EXCLUDED.net_pnl,
            exit_reason = EXCLUDED.exit_reason,
            hold_time_seconds = EXCLUDED.hold_time_seconds,
            best_favorable_excursion = EXCLUDED.best_favorable_excursion,
            best_adverse_excursion = EXCLUDED.best_adverse_excursion
    ''',
        trade.get('trade_id') or trade.get('position_id') or f"T_{int(time.time()*1000)}_{symbol}",
        symbol,
        index_name,
        direction,
        strike,
        trade.get('strategy', trade.get('pattern', '')),
        entry_time,
        exit_time,
        hold_time,
        float(trade.get('entry_price', 0)),
        float(trade.get('exit_price', 0)),
        float(trade.get('sl_price', trade.get('stop_loss', 0))),
        float(trade.get('target_price', trade.get('target', 0))),
        float(trade.get('gross_pnl', 0)),
        float(trade.get('charges', 0)),
        float(trade.get('net_pnl', 0)),
        int(trade.get('quantity', 0)),
        trade.get('exit_reason', ''),
        float(trade.get('bfe', 0)),  # Best favorable excursion
        float(trade.get('bae', 0)),  # Best adverse excursion
        str(trade.get('regime', '')),
        str(trade.get('volatility_regime', ''))  # Convert to string (may come as int)
    )


async def _save_entry_snapshot(conn, trade_id: str, snapshot: Dict):
    """Save entry quality snapshot"""
    if not trade_id:
        return
        
    await conn.execute('''
        INSERT INTO entry_snapshots (
            trade_id, regime, trade_quality_score,
            range_percentile, volume_percentile, spread_percentile,
            momentum_value, index_trend_strength, consecutive_ticks_same_dir,
            index_vs_vwap, option_vs_vwap, ema_alignment,
            candle_range, sl_from_candle, rr_ratio
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
    ''',
        trade_id,
        snapshot.get('regime', ''),
        float(snapshot.get('trade_quality_score', 0)),
        float(snapshot.get('range_percentile', 0)),
        float(snapshot.get('volume_percentile', 0)),
        float(snapshot.get('spread_percentile', 0)),
        float(snapshot.get('momentum_value', 0)),
        float(snapshot.get('index_trend_strength', 0)),
        int(snapshot.get('consecutive_ticks_same_dir', 0)),
        snapshot.get('index_vs_vwap', ''),
        snapshot.get('option_vs_vwap', ''),
        bool(snapshot.get('ema_alignment', False)),  # Convert numpy bool_ to Python bool
        float(snapshot.get('candle_range', 0)),
        float(snapshot.get('sl_from_candle', 0)),
        float(snapshot.get('rr_ratio', 1.2))
    )


async def _save_exit_snapshot(conn, trade_id: str, snapshot: Dict):
    """Save exit diagnostic snapshot"""
    if not trade_id:
        return
        
    await conn.execute('''
        INSERT INTO exit_snapshots (
            trade_id, time_since_entry_sec,
            price_vs_entry_pct, price_vs_sl_pct, price_vs_target_pct,
            momentum_value, momentum_trend, consecutive_down_ticks, consecutive_up_ticks,
            rsi_value, option_vwap, option_vs_vwap_pct,
            index_price, index_vwap, index_vs_vwap_pct, index_change_from_entry_pct,
            regime
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17)
    ''',
        trade_id,
        int(snapshot.get('time_since_entry_sec', 0)),
        float(snapshot.get('price_vs_entry_pct', 0)),
        float(snapshot.get('price_vs_sl_pct', 0)),
        float(snapshot.get('price_vs_target_pct', 0)),
        float(snapshot.get('momentum_value', 0)),
        snapshot.get('momentum_trend', 'flat'),
        int(snapshot.get('consecutive_down_ticks', 0)),
        int(snapshot.get('consecutive_up_ticks', 0)),
        float(snapshot.get('rsi_value', 50)),
        float(snapshot.get('option_vwap', 0)),
        float(snapshot.get('option_vs_vwap_pct', 0)),
        float(snapshot.get('index_price', 0)),
        float(snapshot.get('index_vwap', 0)),
        float(snapshot.get('index_vs_vwap_pct', 0)),
        float(snapshot.get('index_change_from_entry_pct', 0)),
        snapshot.get('regime', '')
    )


async def _save_order(conn, order: Dict):
    """Save order execution data"""
    await conn.execute('''
        INSERT INTO orders (
            order_id, trade_id, order_type, symbol, quantity,
            intended_price, filled_price, slippage_points, slippage_pct,
            fill_time_ms, partial_fill
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
        ON CONFLICT (order_id) DO NOTHING
    ''',
        order.get('order_id'),
        order.get('trade_id'),
        order.get('order_type', 'ENTRY'),
        order.get('symbol', ''),
        int(order.get('quantity', 0)),
        float(order.get('intended_price', 0)),
        float(order.get('filled_price', 0)),
        float(order.get('slippage_points', 0)),
        float(order.get('slippage_pct', 0)),
        int(order.get('fill_time_ms', 0)),
        order.get('partial_fill', False)
    )


async def _update_daily_stats_enhanced(conn, trade: Dict):
    """Update daily stats with comprehensive metrics"""
    pnl = float(trade.get('net_pnl', 0))
    gross = float(trade.get('gross_pnl', 0))
    charges = float(trade.get('charges', 0))
    is_winner = pnl > 0
    hold_time = int(trade.get('hold_time_seconds', 0)) or 0
    regime = trade.get('regime', 'UNKNOWN')
    exit_reason = trade.get('exit_reason', 'UNKNOWN')
    
    # First, get current stats
    row = await conn.fetchrow('''
        SELECT * FROM daily_stats WHERE session_date = CURRENT_DATE
    ''')
    
    if row:
        # Update existing
        current_consec = row['current_consecutive_losses']
        max_consec = row['max_consecutive_losses']
        
        if is_winner:
            new_consec = 0
        else:
            new_consec = current_consec + 1
            max_consec = max(max_consec, new_consec)
        
        # Calculate new averages
        total_trades = row['total_trades'] + 1
        new_wins = row['wins'] + (1 if is_winner else 0)
        new_losses = row['losses'] + (0 if is_winner else 1)
        
        # Regime breakdown
        regime_breakdown = json.loads(row['regime_breakdown']) if row['regime_breakdown'] else {}
        if regime not in regime_breakdown:
            regime_breakdown[regime] = {'trades': 0, 'wins': 0, 'pnl': 0}
        regime_breakdown[regime]['trades'] += 1
        regime_breakdown[regime]['wins'] += 1 if is_winner else 0
        regime_breakdown[regime]['pnl'] += pnl
        
        # Exit reason breakdown
        exit_breakdown = json.loads(row['exit_reason_breakdown']) if row['exit_reason_breakdown'] else {}
        if exit_reason not in exit_breakdown:
            exit_breakdown[exit_reason] = {'count': 0, 'pnl': 0}
        exit_breakdown[exit_reason]['count'] += 1
        exit_breakdown[exit_reason]['pnl'] += pnl
        
        await conn.execute('''
            UPDATE daily_stats SET
                total_trades = total_trades + 1,
                wins = wins + $1,
                losses = losses + $2,
                win_rate = CASE WHEN total_trades + 1 > 0 
                    THEN (wins + $1)::DECIMAL / (total_trades + 1) * 100 ELSE 0 END,
                gross_pnl = gross_pnl + $3,
                total_charges = total_charges + $4,
                net_pnl = net_pnl + $5,
                avg_win = CASE WHEN $1 = 1 AND wins + 1 > 0 
                    THEN (avg_win * wins + $5) / (wins + 1) ELSE avg_win END,
                avg_loss = CASE WHEN $2 = 1 AND losses + 1 > 0 
                    THEN (avg_loss * losses + $5) / (losses + 1) ELSE avg_loss END,
                max_win = GREATEST(max_win, $6),
                max_loss = LEAST(max_loss, $7),
                avg_hold_time_seconds = (avg_hold_time_seconds * total_trades + $8) / (total_trades + 1),
                max_hold_time_seconds = GREATEST(max_hold_time_seconds, $8),
                min_hold_time_seconds = LEAST(min_hold_time_seconds, $8),
                current_consecutive_losses = $9,
                max_consecutive_losses = $10,
                regime_breakdown = $11,
                exit_reason_breakdown = $12,
                updated_at = NOW()
            WHERE session_date = CURRENT_DATE
        ''',
            1 if is_winner else 0,
            0 if is_winner else 1,
            gross,
            charges,
            pnl,
            pnl if is_winner else 0,
            pnl if not is_winner else 0,
            hold_time,
            new_consec,
            max_consec,
            json.dumps(regime_breakdown),
            json.dumps(exit_breakdown)
        )
    else:
        # Insert new
        regime_breakdown = {regime: {'trades': 1, 'wins': 1 if is_winner else 0, 'pnl': pnl}}
        exit_breakdown = {exit_reason: {'count': 1, 'pnl': pnl}}
        
        await conn.execute('''
            INSERT INTO daily_stats (
                session_date, total_trades, wins, losses, win_rate,
                gross_pnl, total_charges, net_pnl,
                avg_win, avg_loss, max_win, max_loss,
                avg_hold_time_seconds, max_hold_time_seconds, min_hold_time_seconds,
                current_consecutive_losses, max_consecutive_losses,
                regime_breakdown, exit_reason_breakdown
            ) VALUES (
                CURRENT_DATE, 1, $1, $2, $3,
                $4, $5, $6,
                $7, $8, $9, $10,
                $11, $11, $11,
                $12, $12,
                $13, $14
            )
        ''',
            1 if is_winner else 0,
            0 if is_winner else 1,
            100.0 if is_winner else 0.0,
            gross,
            charges,
            pnl,
            pnl if is_winner else 0,
            pnl if not is_winner else 0,
            pnl if is_winner else 0,
            pnl if not is_winner else 0,
            hold_time,
            0 if is_winner else 1,
            json.dumps(regime_breakdown),
            json.dumps(exit_breakdown)
        )


# =============================================================================
# QUERY FUNCTIONS
# =============================================================================

async def get_today_stats() -> Dict:
    """Get comprehensive today's statistics"""
    pool = await get_pool()
    if not pool:
        return {}
    
    try:
        async with pool.acquire() as conn:
            row = await conn.fetchrow('''
                SELECT * FROM daily_stats WHERE session_date = CURRENT_DATE
            ''')
            if row:
                result = dict(row)
                # Parse JSON fields
                if result.get('regime_breakdown'):
                    result['regime_breakdown'] = json.loads(result['regime_breakdown'])
                if result.get('exit_reason_breakdown'):
                    result['exit_reason_breakdown'] = json.loads(result['exit_reason_breakdown'])
                return result
            return {}
    except Exception as e:
        logger.error(f"Error getting today stats: {e}")
        return {}


async def get_recent_trades(limit: int = 50) -> List[Dict]:
    """Get recent trades with full details"""
    pool = await get_pool()
    if not pool:
        return []
    
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch('''
                SELECT t.*, 
                       es.time_since_entry_sec, es.price_vs_sl_pct, es.momentum_value as exit_momentum,
                       es.consecutive_down_ticks as exit_down_ticks, es.rsi_value as exit_rsi,
                       ens.trade_quality_score, ens.range_percentile, ens.volume_percentile
                FROM trades t
                LEFT JOIN exit_snapshots es ON t.trade_id = es.trade_id
                LEFT JOIN entry_snapshots ens ON t.trade_id = ens.trade_id
                WHERE t.session_date = CURRENT_DATE
                ORDER BY t.timestamp DESC
                LIMIT $1
            ''', limit)
            return [dict(row) for row in rows]
    except Exception as e:
        logger.error(f"Error getting recent trades: {e}")
        return []


async def get_historical_stats(days: int = 30) -> List[Dict]:
    """Get historical daily stats"""
    pool = await get_pool()
    if not pool:
        return []
    
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch('''
                SELECT * FROM daily_stats 
                WHERE session_date >= CURRENT_DATE - INTERVAL '1 day' * $1
                ORDER BY session_date DESC
            ''', days)
            results = []
            for row in rows:
                r = dict(row)
                if r.get('regime_breakdown'):
                    r['regime_breakdown'] = json.loads(r['regime_breakdown'])
                if r.get('exit_reason_breakdown'):
                    r['exit_reason_breakdown'] = json.loads(r['exit_reason_breakdown'])
                results.append(r)
            return results
    except Exception as e:
        logger.error(f"Error getting historical stats: {e}")
        return []


async def export_session_data(session_date: date = None) -> Dict:
    """
    Export complete session data for analysis.
    
    Returns a dict with:
    - trades: List of all trades with snapshots
    - orders: List of all orders
    - stats: Daily summary
    """
    pool = await get_pool()
    if not pool:
        return {}
    
    target_date = session_date or date.today()
    
    try:
        async with pool.acquire() as conn:
            # Get all trades
            trades = await conn.fetch('''
                SELECT t.*, 
                       es.*, ens.*
                FROM trades t
                LEFT JOIN exit_snapshots es ON t.trade_id = es.trade_id
                LEFT JOIN entry_snapshots ens ON t.trade_id = ens.trade_id
                WHERE t.session_date = $1
                ORDER BY t.entry_time
            ''', target_date)
            
            # Get all orders
            orders = await conn.fetch('''
                SELECT o.* FROM orders o
                JOIN trades t ON o.trade_id = t.trade_id
                WHERE t.session_date = $1
                ORDER BY o.timestamp
            ''', target_date)
            
            # Get stats
            stats = await conn.fetchrow('''
                SELECT * FROM daily_stats WHERE session_date = $1
            ''', target_date)
            
            return {
                'session_date': str(target_date),
                'trades': [dict(r) for r in trades],
                'orders': [dict(r) for r in orders],
                'stats': dict(stats) if stats else {}
            }
    except Exception as e:
        logger.error(f"Error exporting session data: {e}")
        return {}


# =============================================================================
# LEGACY COMPATIBILITY
# =============================================================================

async def save_trade(trade: Dict) -> bool:
    """Legacy function - wraps save_complete_trade"""
    return await save_complete_trade(trade)


def save_trade_sync(trade: Dict) -> bool:
    """Synchronous wrapper for save_trade"""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.create_task(save_complete_trade(trade))
            return True
        else:
            return loop.run_until_complete(save_complete_trade(trade))
    except RuntimeError:
        return asyncio.run(save_complete_trade(trade))
