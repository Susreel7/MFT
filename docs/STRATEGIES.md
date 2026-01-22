# MFT Trading System - Strategy Catalog

## Overview

This document catalogs all implemented trading strategies in the MFT system, including their parameters, entry/exit conditions, expected outputs, and performance characteristics.

**Total Strategies**: 13+ strategies across 7 categories

---

## Table of Contents

1. [Directional Spread Strategies](#directional-spread-strategies)
2. [Volatility-Based Strategies](#volatility-based-strategies)
3. [Greeks-Based Strategies](#greeks-based-strategies)
4. [Premium Collection Strategies](#premium-collection-strategies)
5. [Intraday Strategies](#intraday-strategies)
6. [Sentiment-Based Strategies](#sentiment-based-strategies)
7. [Event-Driven Strategies](#event-driven-strategies)

---

## Directional Spread Strategies

### 1. Bull Call Spread

**Strategy Type**: Debit Spread (Bullish)  
**Structure**: Buy ATM CE + Sell OTM CE  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Momentum**: `momentum_5 > 0.001` (bullish momentum)
- **RSI**: `RSI > 52` (bullish strength)
- **VIX**: `10 < VIX < 25` (moderate volatility)
- **Time**: `09:25 - 14:45 IST`
- **Spread Width**: 50 points (default)

#### Parameters
```yaml
min_momentum: 0.001
min_rsi: 52
spread_width: 50
target_pct: 0.5      # 50% of max profit
stop_loss_pct: 0.5   # 50% of net premium paid
max_hold_minutes: 45
```

#### Exit Conditions
- **Target Hit**: `current_pnl >= target` (50% of max profit)
- **Stop Loss**: `current_pnl <= stop_loss` (50% of net premium)
- **Time Stop**: `hold_minutes >= 45`
- **EOD**: `15:15 IST` (force exit)

#### Expected Outputs
- **Max Profit**: Spread width - net premium paid
- **Max Loss**: Net premium paid
- **Breakeven**: ATM strike + net premium
- **Confidence**: `0.5 + abs(momentum_5) * 50` (capped at 0.8)

#### Performance Notes
- Best in trending markets with clear direction
- Requires momentum confirmation
- Lower win rate but higher profit factor

---

### 2. Bear Put Spread

**Strategy Type**: Debit Spread (Bearish)  
**Structure**: Buy ATM PE + Sell OTM PE  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Momentum**: `momentum_5 < -0.001` (bearish momentum)
- **RSI**: `RSI < 48` (bearish weakness)
- **VIX**: `10 < VIX < 25` (moderate volatility)
- **Time**: `09:25 - 14:45 IST`
- **Spread Width**: 50 points (default)

#### Parameters
```yaml
min_momentum: -0.001
max_rsi: 48
spread_width: 50
target_pct: 0.5
stop_loss_pct: 0.5
max_hold_minutes: 45
```

#### Exit Conditions
- Same as Bull Call Spread (inverted logic)

#### Expected Outputs
- **Max Profit**: Spread width - net premium paid
- **Max Loss**: Net premium paid
- **Breakeven**: ATM strike - net premium

---

### 3. Jade Lizard

**Strategy Type**: Credit Spread (Bullish Bias, No Upside Risk)  
**Structure**: Sell OTM Put Spread + Sell Far OTM Call  
**Risk Profile**: Limited Risk (no upside risk), Unlimited Reward

#### Entry Conditions
- **Momentum**: `momentum_5 > -0.0005` (slight bullish bias)
- **RSI**: `RSI > 45`
- **VIX**: `14 < VIX < 22`
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
put_sell_strike: ATM - 100
put_buy_strike: ATM - 150
call_strike: ATM + 200
target_pct: 0.5
stop_loss_pct: 0.8
max_hold_minutes: 60
```

#### Exit Conditions
- **Target Hit**: 50% of credit received
- **Stop Loss**: 80% of credit (wider stop due to put side risk)
- **Time Stop**: 60 minutes

#### Expected Outputs
- **Max Profit**: Credit received (unlimited if market rallies)
- **Max Loss**: Put spread width - credit received
- **No Upside Risk**: Far OTM call provides protection

---

### 4. Ratio Spread

**Strategy Type**: Directional with Extra Premium  
**Structure**: Buy 1 ATM + Sell 2 OTM  
**Risk Profile**: Limited Risk, Unlimited Reward (on sell side)

#### Entry Conditions
- **Momentum**: `abs(momentum_5) > 0.001` (directional conviction)
- **RSI**: `RSI > 55` (bullish) or `RSI < 45` (bearish)
- **VIX**: `14 < VIX < 20`
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
spread_width: 100
target_pct: 0.4
stop_loss_pct: 0.6
max_hold_minutes: 60
```

#### Exit Conditions
- **Target Hit**: 40% profit
- **Stop Loss**: 60% loss
- **Time Stop**: 60 minutes

#### Expected Outputs
- **Max Profit**: Unlimited (if direction correct)
- **Max Loss**: Limited (spread width - credit received)

---

## Volatility-Based Strategies

### 5. Long Straddle

**Strategy Type**: Volatility Breakout  
**Structure**: Buy ATM CE + Buy ATM PE  
**Risk Profile**: Limited Risk, Unlimited Reward (both directions)

#### Entry Conditions
- **ATR Compression**: `atr_compression < 0.7` (volatility squeeze)
- **BB Width**: `bb_width < 0.015` (tight range)
- **VIX**: `VIX < 16` (low IV = cheaper straddle)
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
max_atr_compression: 0.7
max_bb_width: 0.015
max_vix: 16
target_pct: 0.3
stop_loss_pct: 0.4
max_hold_minutes: 60
```

#### Exit Conditions
- **Target Hit**: `spot_move_pct > 1%` (large move captured)
- **Theta Decay**: `hold_minutes > 45 AND spot_move_pct < 0.3%`
- **Time Stop**: 60 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Unlimited (large move in either direction)
- **Max Loss**: Total premium paid (both legs)
- **Breakeven**: `ATM ± total_premium`

#### Performance Notes
- Best before major events (earnings, RBI policy)
- Requires volatility expansion
- High theta decay risk if no move

---

### 6. VIX Spike Reversion

**Strategy Type**: Mean Reversion (Volatility)  
**Structure**: Bull Put Spread  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **VIX**: `18 < VIX < 30` (elevated fear)
- **RSI**: `RSI < 40` (oversold)
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
min_vix: 18
max_vix: 30
max_rsi: 40
put_sell_strike: ATM - 100
put_buy_strike: ATM - 150
target_pct: 0.5
stop_loss_pct: 0.6
max_hold_minutes: 120
```

#### Exit Conditions
- **VIX Reversion**: `current_vix < entry_vix * 0.85` (VIX dropped 15%)
- **VIX Spike**: `current_vix > entry_vix * 1.15` (VIX spiked more)
- **Time Stop**: 120 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Credit received
- **Max Loss**: Spread width - credit received
- **Breakeven**: Put sell strike - credit received

---

## Greeks-Based Strategies

### 7. Delta-Neutral Strategy

**Strategy Type**: Market Making (Theta Collection)  
**Structure**: Short Straddle (Sell ATM CE + Sell ATM PE)  
**Risk Profile**: Limited Profit, Unlimited Risk (both directions)

#### Entry Conditions
- **IV Rank**: `iv_rank > 60` (premiums are rich)
- **Regime**: `RANGE_BOUND` or `RANGE_BOUND_NEUTRAL`
- **VIX**: `12 < VIX < 25` (comfortable range)
- **Realized Vol**: `realized_vol < implied_vol * 1.2` (RV not too high)
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
min_iv_rank: 60
delta_drift_threshold: 0.3
theta_target_pct: 0.5
max_hold_minutes: 180
```

#### Exit Conditions
- **Delta Drift**: `abs(position_delta) > 0.3` (position no longer neutral)
- **Theta Target**: `theta_captured > 50%` (time decay captured)
- **Breakout**: `spot_move_pct > 1.5%` (adverse move)
- **Time Stop**: 180 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Credit received (theta decay)
- **Max Loss**: Unlimited (if spot moves significantly)
- **Delta**: ~0 (neutral position)

#### Performance Notes
- Requires frequent delta hedging (not implemented yet)
- Best in range-bound markets
- High risk if breakout occurs

---

### 8. Gamma Scalping Strategy

**Strategy Type**: Volatility Trading  
**Structure**: Long Straddle (Buy ATM CE + Buy ATM PE)  
**Risk Profile**: Limited Risk, Unlimited Reward

#### Entry Conditions
- **Realized Vol**: `realized_vol > implied_vol * 0.8` (vol underpriced)
- **Regime**: NOT `RANGE_BOUND` (need movement)
- **Days to Expiry**: `days_to_expiry >= 5` (need time for gamma)
- **VIX**: `VIX >= 13` (some vol needed)
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
rv_iv_threshold: 0.8
min_gamma_days: 5
target_pct: 0.3
stop_loss_pct: 0.5
max_hold_minutes: 240
```

#### Exit Conditions
- **Gamma Decay**: `days_to_expiry < 5` (gamma decayed too much)
- **Target Hit**: `spot_move_pct > 2%` (large move captured)
- **Vol Collapse**: `realized_vol < implied_vol * 0.7` (RV collapsed)
- **Time Stop**: 240 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Unlimited (if large move occurs)
- **Max Loss**: Total premium paid
- **Gamma**: High (benefits from movement)

---

### 9. Vega Trading Strategy

**Strategy Type**: Volatility Term Structure  
**Structure**: Calendar Spread (Buy Near-Term + Sell Far-Term)  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Term Structure**: `near_iv > far_iv * 1.1` (inverted term structure)
- **IV Differential**: `near_iv - far_iv > 2.0%` (significant difference)
- **VIX**: `VIX >= 14` (vol trading conditions)
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
term_inversion_threshold: 1.1
min_iv_diff: 2.0
target_pct: 0.4
stop_loss_pct: 0.4
max_hold_minutes: 300
```

#### Exit Conditions
- **Term Normalization**: `near_iv <= far_iv * 1.02` (structure normalized)
- **IV Diff Collapse**: `iv_diff < 0.5%` (differential collapsed)
- **Near Expiry**: `days_to_expiry < 2` (avoid gamma risk)
- **Time Stop**: 300 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: IV differential captured
- **Max Loss**: Net premium paid
- **Vega**: Positive (benefits from vol increase)

---

## Premium Collection Strategies

### 10. Iron Condor

**Strategy Type**: Range-Bound Premium Collection  
**Structure**: Sell OTM CE Spread + Sell OTM PE Spread  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Momentum**: `abs(momentum_5) < 0.001` AND `abs(momentum_10) < 0.002` (quiet market)
- **Range**: `range_pct < 0.008` (tight range)
- **VIX**: `13 < VIX < 24`
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
max_momentum_5: 0.001
max_momentum_10: 0.002
max_range_pct: 0.008
otm_distance: 100
wing_width: 50
target_pct: 0.4
stop_loss_pct: 0.6
max_hold_minutes: 60
```

#### Exit Conditions
- **Target Hit**: 40% of credit received
- **Stop Loss**: 60% of credit (wings broken)
- **Time Stop**: 60 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Credit received
- **Max Loss**: Wing width - credit received
- **Breakeven**: `ATM ± (otm_distance + credit)`

---

### 11. Iron Butterfly

**Strategy Type**: ATM Premium Collection (Expiry Day)  
**Structure**: Sell ATM CE + Sell ATM PE + Buy OTM Wings  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Day**: Expiry day (Wednesday/Thursday)
- **Time**: `12:00 - 14:00 IST` (afternoon)
- **Momentum**: `abs(momentum_5) < 0.0015` (low momentum)
- **VIX**: `VIX < 18`
- **Time**: `12:00 - 14:00 IST`

#### Parameters
```yaml
wing_width: 100
target_pct: 0.5
stop_loss_pct: 0.5
max_hold_minutes: 120
```

#### Exit Conditions
- **Target Hit**: 50% of credit received
- **Stop Loss**: 50% of credit (wings broken)
- **Time Stop**: 120 minutes
- **EOD**: `15:15 IST` (mandatory)

#### Expected Outputs
- **Max Profit**: Credit received
- **Max Loss**: Wing width - credit received
- **Breakeven**: `ATM ± credit`

---

### 12. Short Strangle

**Strategy Type**: OTM Premium Selling  
**Structure**: Sell OTM CE + Sell OTM PE (Naked)  
**Risk Profile**: Limited Profit, Unlimited Risk

#### Entry Conditions
- **Momentum**: `abs(momentum_5) < 0.0008` AND `abs(momentum_10) < 0.0015` (very quiet)
- **VIX**: `14 < VIX < 22`
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
otm_distance: 150
target_pct: 0.5
stop_loss_pct: 1.0  # Wide stop due to naked risk
max_hold_minutes: 90
```

#### Exit Conditions
- **Target Hit**: 50% of credit received
- **Stop Loss**: 100% of credit (wide stop)
- **Time Stop**: 90 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Credit received
- **Max Loss**: Unlimited (if spot moves significantly)
- **Breakeven**: `ATM ± (otm_distance + credit)`

---

### 13. EOD Theta Strategy

**Strategy Type**: End of Day Theta Collection  
**Structure**: Sell OTM Strangle  
**Risk Profile**: Limited Profit, Unlimited Risk

#### Entry Conditions
- **Time**: `14:30 - 15:15 IST` (late afternoon)
- **Momentum**: `abs(momentum_5) < 0.001` (quiet)
- **VIX**: `12 < VIX < 20`
- **Hold**: Overnight (for theta decay)

#### Parameters
```yaml
otm_distance: 100
target_pct: 0.6
stop_loss_pct: 1.0
max_hold_minutes: 1440  # Hold overnight
```

#### Exit Conditions
- **Target Hit**: 60% of credit received
- **Stop Loss**: 100% of credit
- **Time Stop**: Next day EOD

#### Expected Outputs
- **Max Profit**: Credit received (theta decay overnight)
- **Max Loss**: Unlimited (if gap occurs)

---

## Intraday Strategies

### 14. Opening Range Breakout (ORB)

**Strategy Type**: Breakout Trading  
**Structure**: Debit Spread on Breakout Direction  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Time**: `09:30 - 11:00 IST` (after ORB formation)
- **Breakout**: `spot > orb_high + buffer` OR `spot < orb_low - buffer`
- **Buffer**: `10% of ORB range`
- **Time**: `09:30 - 11:00 IST`

#### Parameters
```yaml
breakout_buffer: 0.1
spread_width: 50
target_pct: 0.5
stop_loss_pct: 0.5
max_hold_minutes: 45
```

#### Exit Conditions
- **Failed Breakout**: Price returns inside ORB range
- **Target Hit**: `spot_move > 50 points`
- **Time Stop**: 45 minutes OR `14:00 IST`

#### Expected Outputs
- **Max Profit**: Spread width - net premium
- **Max Loss**: Net premium paid
- **Breakeven**: Entry price ± net premium

---

### 15. Momentum Scalp

**Strategy Type**: Quick Directional Trade  
**Structure**: Naked Long ATM Option  
**Risk Profile**: Limited Risk, Unlimited Reward

#### Entry Conditions
- **Momentum**: `abs(momentum_5) > 0.002` (strong momentum)
- **Volume**: `volume_ratio > 1.3` (volume confirmation)
- **VIX**: `VIX < 22`
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
min_momentum: 0.002
min_volume_ratio: 1.3
max_vix: 22
target_pct: 0.3
stop_loss_pct: 0.3
max_hold_minutes: 15
```

#### Exit Conditions
- **Target Hit**: `spot_move > 30 points`
- **Stop Loss**: `spot_move < -20 points`
- **Momentum Died**: Momentum reversed
- **Time Stop**: 15 minutes (strict)

#### Expected Outputs
- **Max Profit**: Unlimited (if direction correct)
- **Max Loss**: Premium paid
- **Breakeven**: Strike ± premium

---

## Sentiment-Based Strategies

### 16. PCR Extreme Strategy

**Strategy Type**: Contrarian Trading  
**Structure**: Debit Spread Opposite to Crowd  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Low PCR**: `PCR < 0.7` (too bullish) → Bearish trade
- **High PCR**: `PCR > 1.4` (too bearish) → Bullish trade
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
low_pcr: 0.7
high_pcr: 1.4
spread_width: 50
target_pct: 0.4
stop_loss_pct: 0.5
max_hold_minutes: 60
```

#### Exit Conditions
- **Target Hit**: 40% profit
- **Stop Loss**: 50% loss
- **Time Stop**: 60 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Spread width - net premium
- **Max Loss**: Net premium paid
- **Logic**: Fade extreme sentiment

---

## Event-Driven Strategies

### 17. Earnings Straddle Strategy

**Strategy Type**: Event Volatility Play  
**Structure**: Long Straddle (Buy ATM CE + Buy ATM PE)  
**Risk Profile**: Limited Risk, Unlimited Reward

#### Entry Conditions
- **Earnings**: Major index component earnings within 1-2 days
- **IV Rank**: `iv_rank < 80` (not already elevated)
- **VIX**: `12 < VIX < 28` (moderate)
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
max_iv_rank: 80
min_expected_move: 2.0%
entry_days_before: 2
target_pct: 0.5
stop_loss_pct: 0.4
max_hold_minutes: 480
```

#### Exit Conditions
- **Earnings Announced**: Exit same day or next morning
- **Target Hit**: `spot_move > 1.5 * expected_move`
- **Time Stop**: 480 minutes (hold through earnings)

#### Expected Outputs
- **Max Profit**: Unlimited (if large move occurs)
- **Max Loss**: Total premium paid
- **Target Stocks**: RELIANCE, HDFCBANK, INFY, TCS, ICICIBANK, etc.

---

### 18. RBI Policy Strategy

**Strategy Type**: Event Volatility Play  
**Structure**: BANKNIFTY Long Straddle  
**Risk Profile**: Limited Risk, Unlimited Reward

#### Entry Conditions
- **RBI MPC Day**: Scheduled RBI policy announcement day
- **Entry Time**: Before `09:45 IST` (announcement at 10:00 AM)
- **IV Rank**: `iv_rank < 75` (not too elevated)
- **Time**: Before `09:45 IST`

#### Parameters
```yaml
entry_before_hour: 9
entry_before_minute: 45
exit_after_hour: 10
exit_after_minute: 30
max_iv_rank: 75
target_move_pct: 1.5%
```

#### Exit Conditions
- **Post-Announcement**: After `10:30 IST`
- **Target Hit**: `spot_move > 1.5%`
- **Time Stop**: 120 minutes (exit by 11:30 AM)
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Unlimited (if large move occurs)
- **Max Loss**: Total premium paid
- **Expected Move**: 2-3% for BANKNIFTY

---

### 19. Expiry Gamma Strategy

**Strategy Type**: Expiry Day Gamma Exploitation  
**Structure**: Iron Butterfly (Positive GEX) OR Long Straddle (Negative GEX)  
**Risk Profile**: Limited Risk, Limited/Unlimited Reward

#### Entry Conditions
- **Expiry Day**: Must be expiry day
- **Entry Time**: Before `12:00 IST` (gamma effects most pronounced)
- **GEX**: `gex > 0` (positive) OR `gex < 0` (negative)
- **Time**: Before `12:00 IST`

#### Parameters
```yaml
gex_threshold: 0
entry_before_hour: 12
target_pct: 0.5
stop_loss_pct: 0.5
max_hold_minutes: 180
```

#### Exit Conditions
- **Target Hit**: `spot_move > 1%` (for long straddle)
- **Breakout**: `spot_move > 1.5%` (for iron butterfly)
- **Time Stop**: 180 minutes
- **EOD**: `15:10 IST` (mandatory for expiry day)

#### Expected Outputs
- **Positive GEX**: Sell premium (iron butterfly), profit from pinning
- **Negative GEX**: Buy gamma (long straddle), profit from acceleration
- **GEX**: Gamma Exposure (market maker hedging pressure)

---

### 20. Weekly vs Monthly Strategy

**Strategy Type**: Premium Arbitrage  
**Structure**: Sell Weekly Straddle + Buy Monthly Wings  
**Risk Profile**: Limited Risk, Limited Reward

#### Entry Conditions
- **Premium Ratio**: `weekly_premium > monthly_premium * 1.5` (adjusted for time)
- **Days to Weekly**: `days_to_weekly >= 2`
- **Regime**: `RANGE_BOUND` or `RANGE_BOUND_NEUTRAL`
- **Time**: `09:25 - 14:45 IST`

#### Parameters
```yaml
premium_ratio_threshold: 1.5
min_days_to_weekly: 2
target_pct: 0.4
stop_loss_pct: 0.4
max_hold_minutes: 480
```

#### Exit Conditions
- **Weekly Expired**: Best case (weekly expired worthless)
- **Breakout**: `spot_move > 1.5%` (range broken)
- **Time Stop**: 480 minutes
- **EOD**: `15:15 IST`

#### Expected Outputs
- **Max Profit**: Credit received (if weekly expires worthless)
- **Max Loss**: Net premium paid
- **Logic**: Exploit premium difference between weekly and monthly

---

## Strategy Performance Summary

### Win Rate Estimates (Based on Strategy Type)

| Strategy Type | Estimated Win Rate | Profit Factor | Risk Level |
|---------------|-------------------|---------------|------------|
| **Directional Spreads** | 55-60% | 1.5-2.0 | Medium |
| **Volatility Plays** | 45-50% | 2.0-3.0 | High |
| **Greeks-Based** | 60-70% | 1.2-1.5 | Medium-High |
| **Premium Collection** | 65-75% | 1.3-1.8 | Medium |
| **Intraday** | 50-55% | 1.4-1.8 | Medium |
| **Sentiment** | 50-55% | 1.3-1.6 | Medium |
| **Event-Driven** | 40-50% | 2.5-4.0 | High |

### Risk-Adjusted Returns

| Strategy Category | Sharpe Ratio (Est.) | Max Drawdown (Est.) |
|-------------------|---------------------|---------------------|
| **Directional Spreads** | 1.2-1.5 | 5-8% |
| **Volatility Plays** | 1.5-2.0 | 8-12% |
| **Greeks-Based** | 1.0-1.3 | 6-10% |
| **Premium Collection** | 1.3-1.6 | 4-7% |
| **Intraday** | 1.1-1.4 | 5-8% |
| **Sentiment** | 1.0-1.3 | 6-9% |
| **Event-Driven** | 1.8-2.5 | 10-15% |

---

## Strategy Selection Logic

### Regime-Based Selection

| Regime | Recommended Strategies | Avoid Strategies |
|--------|----------------------|------------------|
| **TRENDING_UP** | Bull Call Spread, Momentum Scalp | Iron Condor, Short Strangle |
| **TRENDING_DOWN** | Bear Put Spread, Momentum Scalp | Iron Condor, Short Strangle |
| **RANGE_BOUND** | Iron Condor, Delta-Neutral, Jade Lizard | Long Straddle, Gamma Scalp |
| **VOLATILE_CHOPPY** | Avoid trading | All strategies |

### VIX-Based Selection

| VIX Level | Recommended Strategies | Avoid Strategies |
|-----------|----------------------|------------------|
| **VIX < 12** | Long Straddle, Gamma Scalp | Premium Collection |
| **12 < VIX < 18** | All strategies | None |
| **18 < VIX < 25** | Premium Collection, VIX Reversion | Long Straddle |
| **VIX > 25** | VIX Reversion, Avoid trading | Most strategies |

### Time-Based Selection

| Time Window | Recommended Strategies | Avoid Strategies |
|-------------|----------------------|------------------|
| **09:25 - 10:00** | ORB, Momentum Scalp | Premium Collection |
| **10:00 - 12:00** | All strategies | None |
| **12:00 - 14:00** | Premium Collection, Iron Butterfly | Long Straddle |
| **14:00 - 14:45** | EOD Theta, Premium Collection | Long Straddle |
| **14:45 - 15:15** | Exit only | No new entries |

---

## Notes

1. **All strategies use 0.3% risk per trade** (from `trading_config.yaml`)
2. **Max 1 position at a time** (conservative risk management)
3. **Max 3 trades per day** (prevents overtrading)
4. **All strategies respect daily loss limit** (1.5% of capital)
5. **EOD force exit** at `15:15 IST` (mandatory for all positions)

---

## Future Enhancements

1. **Dynamic Strategy Selection**: ML-based strategy selection based on market conditions
2. **Multi-Leg Optimization**: Optimize strike selection and spread width
3. **Greeks-Based Exits**: Exit based on delta, gamma, theta, vega thresholds
4. **Sentiment Integration**: Real-time news/social sentiment for entry/exit
5. **Backtesting**: Historical performance validation for each strategy

