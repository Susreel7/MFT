# MFT Scalping Engine - Complete Documentation (v3.3)

## Table of Contents
1. [System Overview](#1-system-overview)
2. [Architecture](#2-architecture)
3. [Entry Conditions](#3-entry-conditions)
4. [Exit Logic](#4-exit-logic)
5. [Risk Management](#5-risk-management)
6. [Configuration Parameters](#6-configuration-parameters)
7. [Trading Flow](#7-trading-flow)
8. [API Endpoints](#8-api-endpoints)
9. [Diagnostic Data](#9-diagnostic-data)

---

## 1. System Overview

**Name:** MFT Event-Driven Scalping Engine  
**Version:** v3.3 (Tomorrow Ready)  
**Type:** Medium-Frequency Trading (NOT HFT)  
**Latency Tolerance:** 20-100ms  
**Instruments:** NIFTY and BANKNIFTY ATM Options (Weekly Expiry)  
**Strategy Focus:** MOMENTUM_RIDE and BREAKOUT only

### v3.3 Key Changes
1. **Hold Validation at 2s** (was 4s) - Good scalps show intent in 1-2 seconds
2. **Fast Scratch at 8s** (was 10s) - Impulse scalps show green FAST
3. **Breakout needs SPEED** - price_change_1s > avg_5s × 1.3 required
4. **Tick Intensity as Volume Proxy** - No option volume (Zerodha limitation)
5. **Pause Rules** - 2 SL hits OR 5 scratches in 15 min → PAUSE 15 min
6. **Quality Score Rebalanced** - Impulse 30%, Momentum 10% (no double-counting)

### What This System Does
- Monitors NIFTY and BANKNIFTY index prices in real-time
- Subscribes to ATM CE+PE per index (4 options total, reduced scope)
- Detects momentum breakouts using technical indicators + tick intensity
- Executes trades with dynamic targets based on volatility
- Manages risk with adaptive stop losses and time stops
- Uses TICK INTENSITY as volume proxy (since Zerodha doesn't provide per-tick option volume)

### What This System Does NOT Do
- Does NOT predict market direction
- Does NOT trade mean-reversion strategies (removed)
- Does NOT hold overnight positions
- Does NOT use martingale sizing
- Does NOT rely on option volume (uses tick intensity instead)

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     DOCKER CONTAINERS                        │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐  │
│  │   Redis      │◄───│  Market Data │◄───│   Zerodha    │  │
│  │   Master     │    │   Gateway    │    │   Kite WS    │  │
│  └──────┬───────┘    └──────────────┘    └──────────────┘  │
│         │                                                    │
│         │ Tick Stream                                        │
│         ▼                                                    │
│  ┌──────────────────────────────────────────────────────┐   │
│  │              STRATEGY ENGINE                          │   │
│  │  ┌─────────────────────────────────────────────────┐ │   │
│  │  │           SCALPING ENGINE                        │ │   │
│  │  │  ┌─────────────┐  ┌─────────────┐               │ │   │
│  │  │  │   NIFTY     │  │  BANKNIFTY  │  Index        │ │   │
│  │  │  │   Monitor   │  │   Monitor   │  Monitors     │ │   │
│  │  │  └─────────────┘  └─────────────┘               │ │   │
│  │  │                                                  │ │   │
│  │  │  ┌─────────────────────────────────────────┐   │ │   │
│  │  │  │         ENTRY CONDITIONS                 │   │ │   │
│  │  │  │  - Time Window Check                     │   │ │   │
│  │  │  │  - Range Expansion (Percentile)          │   │ │   │
│  │  │  │  - Volume Spike (Percentile)             │   │ │   │
│  │  │  │  - Market Regime Filter                  │   │ │   │
│  │  │  │  - VWAP/EMA Alignment                    │   │ │   │
│  │  │  │  - Momentum Confirmation                 │   │ │   │
│  │  │  │  - Trade Quality Score                   │   │ │   │
│  │  │  └─────────────────────────────────────────┘   │ │   │
│  │  │                                                  │ │   │
│  │  │  ┌─────────────────────────────────────────┐   │ │   │
│  │  │  │              OMS                         │   │ │   │
│  │  │  │  - Order Management                      │   │ │   │
│  │  │  │  - Position Tracking                     │   │ │   │
│  │  │  │  - P&L Calculation                       │   │ │   │
│  │  │  └─────────────────────────────────────────┘   │ │   │
│  │  └──────────────────────────────────────────────────┘ │   │
│  └──────────────────────────────────────────────────────────┘   │
│         │                                                    │
│         ▼                                                    │
│  ┌──────────────┐                                           │
│  │  TimescaleDB │  Trade History & Diagnostics              │
│  └──────────────┘                                           │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 3. Entry Conditions

### 3.1 Time Window Filter (MANDATORY)

```
TRADING WINDOWS:
  Morning:   09:20 - 10:45 IST  (High volatility, institutional flow)
  Afternoon: 14:15 - 15:00 IST  (Closing momentum)

NO TRADING:
  11:00 - 14:15 IST  (Theta decay zone, low volatility)
  Pre-market / Post-market
```

### 3.2 Market Regime Filter

The system classifies market into 5 regimes:

| Regime | Description | Tradeable? |
|--------|-------------|------------|
| `VOL_EXPANSION` | High range + volume spike | ✅ YES |
| `TREND_CONTINUATION` | Clear directional trend | ✅ YES |
| `MEAN_REVERTING` | Ranging, no direction | ❌ NO |
| `LOW_VOL_CHOP` | Low volume, small range | ❌ NO |
| `EVENT_RISK` | Unusual activity | ❌ NO |

**Only `VOL_EXPANSION` and `TREND_CONTINUATION` allow trades.**

### 3.3 Range Expansion Check

```python
# Percentile-based (adaptive to market conditions)
RANGE_EXPANSION_PERCENTILE = 80

current_range = high - low of current candle
historical_ranges = last 20 candles

PASS if: current_range > 80th percentile of historical_ranges
```

### 3.4 Volume Spike Check

```python
VOLUME_SPIKE_PERCENTILE = 75

current_volume = current candle volume
historical_volumes = last 20 candles

PASS if: current_volume > 75th percentile of historical_volumes
```

### 3.5 VWAP Alignment (Direction Filter)

```
For CE (Call) Entry:
  ✓ Index Price > Index VWAP
  ✓ Option Price > Option VWAP

For PE (Put) Entry:
  ✓ Index Price < Index VWAP
  ✓ Option Price > Option VWAP  (demand for puts)
```

### 3.6 EMA Trend Confirmation

```
For CE Entry: 9 EMA > 21 EMA (uptrend)
For PE Entry: 9 EMA < 21 EMA (downtrend)
```

### 3.7 Momentum Confirmation

```python
MIN_CONSECUTIVE_TICKS_SAME_DIR = 3  # Need 3 consecutive up/down ticks
MIN_PRICE_MOVE_FOR_ENTRY = 0.25%    # Price must have moved 0.25%+
MIN_MOMENTUM_FOR_ENTRY = 2.0        # Index momentum threshold
```

### 3.8 Trade Quality Score

All conditions are scored and weighted:

```python
SCORE = (
    time_window_score * 0.15 +      # 15%
    range_expansion_score * 0.20 +   # 20%
    volume_spike_score * 0.20 +      # 20%
    vwap_alignment_score * 0.15 +    # 15%
    ema_alignment_score * 0.10 +     # 10%
    momentum_score * 0.20            # 20%
)

MIN_CONFIDENCE = 0.65  # Need 65%+ to trade
```

### 3.9 Strategies Enabled

| Strategy | Description | When Used |
|----------|-------------|-----------|
| `MOMENTUM_RIDE` | Ride existing momentum burst | VOL_EXPANSION regime |
| `BREAKOUT` | Catch breakout of range | TREND_CONTINUATION regime |

**REMOVED Strategies (mean-reversion):**
- ~~RSI_REVERSAL~~
- ~~ZONE_BOUNCE~~
- ~~VWAP_REVERSION~~
- ~~PULLBACK~~

---

## 4. Exit Logic

### 4.1 Exit Priority (Interrupt-Driven)

```
IMMEDIATE EXITS (checked every tick):
  1. Stop Loss Hit        → EXIT NOW
  2. Target Hit           → EXIT NOW
  3. Index Reversal 0.5%+ → EXIT (after 15s hold)

CYCLE-BASED EXITS (checked every 500ms):
  4. Quick Profit (85%+ to target, momentum dying)
  5. Profit Protect (₹2+ profit, 6 down ticks)
  6. Trailing Stop (when 70%+ to target)
  7. Momentum Reversal (after 30s, 50%+ to SL)
  8. Failed Impulse (after 30s, no progress)
  9. Time Stop (max hold time reached)
```

### 4.2 Exit Rules Detail

#### Stop Loss (Non-negotiable)
```python
SL = Entry Price - (0.7 × Candle Range)

# Example:
Entry = ₹150
Candle Range = ₹4.0
SL = 150 - (0.7 × 4.0) = ₹147.2
```

#### Target (Fixed R:R)
```python
R:R = 1.2:1  (always)

Target = Entry + (SL_Distance × 1.2)

# Example:
Entry = ₹150, SL = ₹147.2 (2.8 Rs risk)
Target = 150 + (2.8 × 1.2) = ₹153.36
```

#### Index Reversal Exit
```python
# Only after 15 seconds hold time
# If index moves 0.5%+ against position direction

For CE: Exit if Index dropped 0.5%+ from entry
For PE: Exit if Index rose 0.5%+ from entry
```

#### Momentum Reversal Exit (NEW RULES)
```python
# Only triggers if ALL conditions met:
MIN_HOLD_TIME = 30 seconds
CONSECUTIVE_DOWN = 6+ ticks
MOMENTUM = -0.5 or worse
LOSS_PCT_TO_SL = 50%+ (already halfway to SL)

# If trade hasn't made progress AND momentum is dead → EXIT
```

#### Failed Impulse Exit (Safety Net)
```python
# After 30 seconds:
# If trade hasn't made 0.25R progress (toward target)
# AND momentum is flat (|ROC| < 0.15)
# → EXIT (prevents dead trades drifting to SL)
```

#### Time Stop (Dynamic)
```python
REGIME_TIME_STOPS = {
    'VOL_EXPANSION': 90 seconds,
    'TREND_CONTINUATION': 120 seconds,
    'DEFAULT': 60 seconds
}
```

### 4.3 Trailing Stop

```python
# Only activates when 70%+ to target
TRAILING_STOP_PCT = 0.40  # Trail at 40% of max profit

# Example:
Entry = ₹150, highest reached = ₹153
Max profit = ₹3
Trail amount = 3 × 0.40 = ₹1.2
New SL = 150 + 1.2 = ₹151.2
```

---

## 5. Risk Management

### 5.1 Position Sizing

```python
ACCOUNT_CAPITAL = ₹300,000
RISK_PER_TRADE_PCT = 0.5%  (₹1,500 max risk per trade)
MAX_POSITION_SIZE_PCT = 60% of capital

# Calculate lots:
lots_by_risk = Risk_Amount / (SL_Points × Lot_Size)
lots_by_capital = Max_Capital / (Entry_Price × Lot_Size)

# CRITICAL: Use MINIMUM (not maximum!)
final_lots = MIN(lots_by_risk, lots_by_capital)
```

### 5.2 Lot Sizes

```python
NIFTY: 75 per lot
BANKNIFTY: 30 per lot
```

### 5.3 Position Limits

```python
MAX_POSITIONS = 1          # Only 1 position at a time (per index)
MAX_DAILY_LOSS = ₹999,999  # Disabled for testing
MAX_CONSECUTIVE_LOSSES = 5  # Pause after 5 losses
```

### 5.4 Trade Frequency Throttle

```python
# Per-index cooldowns (separate for NIFTY and BANKNIFTY)
STRIKE_COOLDOWN = 60 seconds    # Same strike
DIRECTION_COOLDOWN = 30 seconds # Same direction (CE/PE)
FAST_WIN_COOLDOWN = 45 seconds  # After quick win (<15s)
```

### 5.5 Strategy Health Governor

Monitors system health:
```python
- Win rate (rolling 20 trades)
- Slippage trend
- Drawdown

If health degrades → reduce position size by 50%
If health critical → pause trading
```

### 5.6 Loss Cluster Detection

Detects patterns of losses by:
- Regime
- Direction (CE/PE)
- Strike price
- Hour of day

If cluster detected → reduce exposure to that pattern by 50%

---

## 6. Configuration Parameters

### 6.1 Core Settings

```python
# Account
ACCOUNT_CAPITAL = 300000        # ₹3 lakhs
RISK_PER_TRADE_PCT = 0.5        # 0.5% per trade
MAX_POSITION_SIZE_PCT = 60      # Max 60% capital per position

# Indices
INDICES = {
    'NIFTY': {'lot_size': 75, 'strike_interval': 50},
    'BANKNIFTY': {'lot_size': 30, 'strike_interval': 100}
}
```

### 6.2 Entry Settings

```python
# Percentile thresholds (adaptive)
RANGE_EXPANSION_PERCENTILE = 80
VOLUME_SPIKE_PERCENTILE = 75
SPREAD_PERCENTILE = 40

# Momentum
MIN_CONSECUTIVE_TICKS_SAME_DIR = 3
MIN_PRICE_MOVE_FOR_ENTRY = 0.25  # percent
MIN_MOMENTUM_FOR_ENTRY = 2.0

# Quality
MIN_CONFIDENCE = 0.65
```

### 6.3 Exit Settings

```python
# Target/SL
RR_RATIO = 1.2               # 1.2:1 reward to risk
CANDLE_SL_MULT = 0.7         # SL = 0.7 × candle range

# Trailing
TRAILING_STOP_PCT = 0.40     # Trail at 40% of profit

# Time-based
MIN_HOLD_FOR_INDEX_REVERSAL = 15    # seconds
MIN_HOLD_FOR_MOMENTUM_EXIT = 30     # seconds
FAILED_IMPULSE_TIME = 30            # seconds
```

### 6.4 Slippage Model

```python
EXPECTED_SLIPPAGE_PCT = 0.002     # 0.2%
WORST_CASE_SLIPPAGE_PCT = 0.003   # 0.3%
SPREAD_EXPANSION_BUFFER = 0.001   # 0.1%

# EV Check: Abort if target < min_move × 1.2
```

### 6.5 Charges

```python
BROKERAGE_PER_TRADE = 40     # ₹40 per leg
GST_RATE = 0.18              # 18%
STT_RATE = 0.0005            # 0.05%
EXCHANGE_CHARGES = 5         # ₹5
```

---

## 7. Trading Flow

### 7.1 Complete Trade Lifecycle

```
1. TICK RECEIVED
   │
   ├── Update IndexMonitor (NIFTY/BANKNIFTY)
   ├── Update OptionTechnicalAnalysis for each strike
   ├── Calculate indicators (VWAP, RSI, EMA, Momentum)
   │
2. ENTRY SCAN (every 500ms)
   │
   ├── Check Time Window
   │   └── NOT in window? → SKIP
   │
   ├── Check Market Regime
   │   └── NOT tradeable regime? → SKIP
   │
   ├── Check Range Expansion
   │   └── Below 80th percentile? → SKIP
   │
   ├── Check Volume Spike
   │   └── Below 75th percentile? → SKIP
   │
   ├── Check VWAP Alignment
   │   └── Misaligned? → SKIP
   │
   ├── Check EMA Alignment
   │   └── Against trend? → SKIP
   │
   ├── Check Momentum Confirmation
   │   └── Weak momentum? → SKIP
   │
   ├── Calculate Trade Quality Score
   │   └── Below 65%? → SKIP
   │
   ├── Check EV (Expected Value)
   │   └── Target < min_move × 1.2? → SKIP
   │
   ├── Check Throttle (cooldowns)
   │   └── In cooldown? → SKIP
   │
   └── ✅ EXECUTE ENTRY
       ├── Calculate position size
       ├── Place order via OMS
       └── Store entry snapshot
   │
3. EXIT MONITORING
   │
   ├── IMMEDIATE CHECK (every tick)
   │   ├── Stop Loss Hit? → EXIT
   │   ├── Target Hit? → EXIT
   │   └── Index Reversal (after 15s)? → EXIT
   │
   └── CYCLE CHECK (every 500ms)
       ├── Quick Profit (85%+ to target)? → EXIT
       ├── Profit Protect (₹2+ profit)? → EXIT
       ├── Trailing Stop active? → UPDATE SL
       ├── Momentum Reversal (after 30s)? → EXIT
       ├── Failed Impulse (after 30s)? → EXIT
       └── Time Stop? → EXIT
   │
4. TRADE CLOSED
   │
   ├── Calculate P&L
   ├── Collect exit snapshot
   ├── Save to database
   ├── Update diagnostics
   ├── Update throttle cooldowns
   └── Feed health governor
```

### 7.2 Cycle Timing

```
┌─────────────────────────────────────────┐
│            PROCESSING CYCLE             │
├─────────────────────────────────────────┤
│                                         │
│  0ms    - Tick received from Redis      │
│  1-5ms  - Indicators updated            │
│  5-10ms - Exit conditions checked       │
│  10-20ms - Entry conditions checked     │
│  20-30ms - Order executed (if entry)    │
│  <50ms  - Total cycle time              │
│                                         │
│  Cycle frequency: Every 500ms           │
│  Immediate exits: Every tick            │
│                                         │
└─────────────────────────────────────────┘
```

---

## 8. API Endpoints

### 8.1 Trading Console

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/console` | GET | Web trading console UI |
| `/ws/console` | WS | Real-time WebSocket data |
| `/health` | GET | Health check |

### 8.2 History & Diagnostics

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/history/trades?limit=50` | GET | Recent trades |
| `/history/stats?days=30` | GET | Daily stats history |
| `/history/today` | GET | Today's comprehensive stats |
| `/history/export?date=YYYY-MM-DD` | GET | Full session export (JSON) |

### 8.3 Strategy Info

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/strategies` | GET | List all strategies |
| `/strategy/{name}/stats` | GET | Strategy statistics |
| `/scalping/stats` | GET | Scalping engine stats |

---

## 9. Diagnostic Data

### 9.1 What Gets Recorded

**Per Trade:**
- Entry/exit times, prices, P&L
- SL and target prices
- Exit reason
- Best Favorable Excursion (BFE)
- Best Adverse Excursion (BAE)

**Entry Snapshot:**
- Regime at entry
- Trade quality score
- Range/volume/spread percentiles
- Momentum and trend strength

**Exit Snapshot:**
- Hold time
- Price vs entry/SL/target percentages
- Momentum value and trend
- RSI, VWAP values
- Index change from entry

**Daily Summary:**
- Total trades, wins, losses
- Win rate
- P&L breakdown
- Regime breakdown
- Exit reason breakdown
- Max consecutive losses

### 9.2 Exporting Data

After market close:
```bash
curl http://localhost:8015/history/export > session_data.json
```

Or for specific date:
```bash
curl "http://localhost:8015/history/export?date=2026-01-23" > jan23_data.json
```

---

## 10. Quick Reference Card

### Entry Checklist
- [ ] Time: 09:20-10:45 or 14:15-15:00
- [ ] Regime: VOL_EXPANSION or TREND_CONTINUATION
- [ ] Range: > 80th percentile
- [ ] Volume: > 75th percentile
- [ ] VWAP: Aligned for direction
- [ ] EMA: 9 > 21 for CE, 9 < 21 for PE
- [ ] Momentum: 3+ consecutive ticks
- [ ] Score: > 65%
- [ ] EV: Target > min_move × 1.2
- [ ] Cooldown: Not in cooldown

### Exit Priorities
1. 🔴 Stop Loss (immediate)
2. 🟢 Target Hit (immediate)
3. 🟡 Index Reversal 0.5% (after 15s)
4. 💰 Quick Profit 85% (momentum dying)
5. 🛡️ Profit Protect ₹2+
6. 📈 Trailing Stop (70%+ to target)
7. ⚠️ Momentum Reversal (after 30s, 50%+ to SL)
8. 💀 Failed Impulse (after 30s, no progress)
9. ⏰ Time Stop (60-120s)

### Risk Limits
- Risk per trade: 0.5% (₹1,500)
- Max position: 60% capital
- Max positions: 1 per index
- Position sizing: MIN(risk-based, capital-based)

---

*Last Updated: January 22, 2026*
*Version: MFT 2.0 - Research Mode*
