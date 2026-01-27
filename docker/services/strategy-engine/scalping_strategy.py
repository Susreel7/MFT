"""
MFT Scalping Engine v3.4
========================

High-frequency options scalping for NIFTY/BANKNIFTY with:
- Regime-adaptive tick intensity thresholds
- Momentum-based direction override
- Opening session special handling (9:20-9:30)
- Dynamic position sizing based on risk

Architecture:
- Position Monitor = EXIT AUTHORITY
- Strategy Engine = ENTRY + bookkeeping
"""

import asyncio
import time
import logging
import threading
import json
import os
from typing import Dict, List, Optional, Tuple, Set
from dataclasses import dataclass, field
from enum import Enum
from collections import deque
from datetime import datetime, timedelta
import numpy as np

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    from numba import jit, float64, int64
    NUMBA_AVAILABLE = True
except ImportError:
    NUMBA_AVAILABLE = False
    def jit(*args, **kwargs):
        def decorator(func):
            return func
        return decorator
    float64 = float
    int64 = int

logger = logging.getLogger(__name__)


# =============================================================================
# TELEGRAM TRADE NOTIFIER
# =============================================================================

class TelegramTradeNotifier:
    """
    Real-time Telegram notifications for trade events.
    
    Supports:
    - Trade entry notifications (with setup details)
    - Trade exit notifications (with P&L and reason)
    - Daily summary notifications
    - Risk alerts (kill switch, loss limits)
    
    Configuration via environment variables or config file:
    - TELEGRAM_BOT_TOKEN: Bot token from @BotFather
    - TELEGRAM_TRADE_CHAT_ID: Chat ID for trade notifications
    - TELEGRAM_ENABLED: Enable/disable notifications
    """
    
    def __init__(self, 
                 bot_token: str = None, 
                 chat_id: str = None, 
                 enabled: bool = True,
                 throttle_seconds: int = 0,  # 0 = no throttle for trades
                 include_charts: bool = False):
        """
        Initialize the Telegram Trade Notifier.
        
        Args:
            bot_token: Telegram bot token (or use TELEGRAM_BOT_TOKEN env var)
            chat_id: Chat ID to send notifications to (or use TELEGRAM_TRADE_CHAT_ID env var)
            enabled: Enable/disable notifications
            throttle_seconds: Minimum time between same notification type (0 = no throttle)
            include_charts: Include chart images in notifications (future feature)
        """
        self.bot_token = bot_token or os.getenv('TELEGRAM_BOT_TOKEN', '')
        self.chat_id = chat_id or os.getenv('TELEGRAM_TRADE_CHAT_ID', os.getenv('TELEGRAM_CHAT_ID', ''))
        self.enabled = enabled and bool(self.bot_token) and bool(self.chat_id)
        self.throttle_seconds = throttle_seconds
        self.include_charts = include_charts
        
        # Check if requests is available
        if not REQUESTS_AVAILABLE:
            self.enabled = False
            logger.warning("[TELEGRAM] requests library not available - notifications disabled")
        
        self.base_url = f"https://api.telegram.org/bot{self.bot_token}" if self.bot_token else ""
        
        # Throttling state
        self.last_notification_time: Dict[str, float] = {}
        
        # Statistics
        self.notifications_sent = 0
        self.notifications_failed = 0
        
        # Async queue for non-blocking sends
        self._send_queue: List[Dict] = []
        self._send_lock = threading.Lock()
        self._send_thread: Optional[threading.Thread] = None
        self._running = False
        
        if self.enabled:
            logger.info(f"[TELEGRAM] Trade Notifier initialized - Chat ID: {self.chat_id[:6]}***")
            self._start_send_thread()
        else:
            if not self.bot_token:
                logger.info("[TELEGRAM] Disabled - No bot token configured")
            elif not self.chat_id:
                logger.info("[TELEGRAM] Disabled - No chat ID configured")
            else:
                logger.info("[TELEGRAM] Disabled by configuration")
    
    def _start_send_thread(self):
        """Start background thread for sending notifications"""
        self._running = True
        self._send_thread = threading.Thread(target=self._send_worker, daemon=True)
        self._send_thread.start()
    
    def _send_worker(self):
        """Background worker that sends queued notifications"""
        while self._running:
            try:
                message = None
                with self._send_lock:
                    if self._send_queue:
                        message = self._send_queue.pop(0)
                
                if message:
                    self._send_message_sync(message['text'], message.get('parse_mode', 'Markdown'))
                else:
                    time.sleep(0.1)  # Small sleep when queue is empty
                    
            except Exception as e:
                logger.error(f"[TELEGRAM] Send worker error: {e}")
                time.sleep(1)
    
    def _queue_message(self, text: str, parse_mode: str = "Markdown"):
        """Queue a message for async sending"""
        with self._send_lock:
            self._send_queue.append({'text': text, 'parse_mode': parse_mode})
    
    def _send_message_sync(self, text: str, parse_mode: str = "Markdown") -> bool:
        """Send message synchronously (called from worker thread)"""
        if not self.enabled:
            return False
        
        try:
            url = f"{self.base_url}/sendMessage"
            payload = {
                "chat_id": self.chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True
            }
            
            # verify=False to bypass corporate proxy SSL interception
            # This is needed when running behind corporate firewalls that
            # use self-signed certificates for HTTPS interception
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            response = requests.post(url, json=payload, timeout=10, verify=False)
            
            if response.status_code == 200:
                self.notifications_sent += 1
                return True
            else:
                self.notifications_failed += 1
                logger.warning(f"[TELEGRAM] API error {response.status_code}: {response.text[:100]}")
                return False
                
        except Exception as e:
            self.notifications_failed += 1
            logger.error(f"[TELEGRAM] Send failed: {e}")
            return False
    
    def _should_throttle(self, notification_type: str) -> bool:
        """Check if notification should be throttled"""
        if self.throttle_seconds <= 0:
            return False
        
        now = time.time()
        last_time = self.last_notification_time.get(notification_type, 0)
        
        if now - last_time < self.throttle_seconds:
            return True
        
        self.last_notification_time[notification_type] = now
        return False
    
    # =========================================================================
    # TRADE ENTRY NOTIFICATION
    # =========================================================================
    
    def notify_trade_entry(self, 
                           symbol: str,
                           direction: str,  # "CE" or "PE"
                           entry_price: float,
                           quantity: int,
                           stop_loss: float,
                           target: float,
                           pattern: str = "",
                           regime: str = "",
                           quality: str = "",
                           index_price: float = 0.0) -> bool:
        """
        Send notification for new trade entry.
        
        Args:
            symbol: Option symbol (e.g., NIFTY26JAN25200CE)
            direction: CE or PE
            entry_price: Entry price
            quantity: Number of units
            stop_loss: Stop loss price
            target: Target price
            pattern: Entry pattern/signal name
            regime: Market regime
            quality: Trade quality score
            index_price: Underlying index price at entry
        """
        if not self.enabled:
            logger.debug(f"[TELEGRAM DISABLED] Entry: {symbol}")
            return False
        
        # Calculate risk/reward
        sl_points = entry_price - stop_loss
        target_points = target - entry_price
        rr_ratio = target_points / sl_points if sl_points > 0 else 0
        
        # Direction emoji
        dir_emoji = "🟢" if direction == "CE" else "🔴"
        
        # Build message
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        message = f"""
{dir_emoji} *NEW TRADE ENTRY*

*Symbol:* `{symbol}`
*Direction:* {direction}
*Entry Price:* ₹{entry_price:.2f}
*Quantity:* {quantity}

📊 *Trade Setup:*
• Stop Loss: ₹{stop_loss:.2f} (-₹{sl_points:.2f})
• Target: ₹{target:.2f} (+₹{target_points:.2f})
• R:R Ratio: {rr_ratio:.1f}x
"""
        
        # Add optional details
        if pattern:
            message += f"• Pattern: {pattern}\n"
        if regime:
            message += f"• Regime: {regime}\n"
        if quality:
            message += f"• Quality: {quality}\n"
        if index_price > 0:
            message += f"• Index: {index_price:.1f}\n"
        
        message += f"\n⏰ {timestamp}"
        
        self._queue_message(message.strip())
        logger.info(f"[TELEGRAM] Queued entry notification: {symbol}")
        return True
    
    # =========================================================================
    # TRADE EXIT NOTIFICATION
    # =========================================================================
    
    def notify_trade_exit(self,
                          symbol: str,
                          direction: str,
                          entry_price: float,
                          exit_price: float,
                          quantity: int,
                          gross_pnl: float,
                          net_pnl: float,
                          exit_reason: str,
                          hold_time_seconds: float,
                          charges: float = 0.0) -> bool:
        """
        Send notification for trade exit.
        
        Args:
            symbol: Option symbol
            direction: CE or PE
            entry_price: Entry price
            exit_price: Exit price  
            quantity: Number of units
            gross_pnl: Gross P&L
            net_pnl: Net P&L (after charges)
            exit_reason: Reason for exit (TARGET, SL, TIME_STOP, etc.)
            hold_time_seconds: How long position was held
            charges: Transaction charges
        """
        if not self.enabled:
            logger.debug(f"[TELEGRAM DISABLED] Exit: {symbol} - {exit_reason}")
            return False
        
        # Determine win/loss
        is_winner = net_pnl > 0
        result_emoji = "✅" if is_winner else "❌"
        pnl_emoji = "📈" if is_winner else "📉"
        
        # Points gained/lost
        points = exit_price - entry_price
        points_str = f"+₹{points:.2f}" if points >= 0 else f"-₹{abs(points):.2f}"
        
        # Format hold time
        if hold_time_seconds < 60:
            hold_str = f"{hold_time_seconds:.0f}s"
        else:
            mins = int(hold_time_seconds // 60)
            secs = int(hold_time_seconds % 60)
            hold_str = f"{mins}m {secs}s"
        
        # Exit reason emoji mapping
        reason_emoji = {
            "TARGET": "🎯",
            "TARGET_1": "🎯",
            "TARGET_2": "🎯🎯",
            "STOP_LOSS": "🛑",
            "TIME_STOP": "⏰",
            "FAST_SCRATCH": "⚡",
            "EARLY_IMPULSE_FAIL": "⚡",
            "HOLD_VALIDATION_FAIL": "⚠️",
            "MOMENTUM_FAILURE": "📉",
            "MANUAL": "👤"
        }.get(exit_reason, "📤")
        
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        message = f"""
{result_emoji} *TRADE EXIT* {reason_emoji}

*Symbol:* `{symbol}`
*Reason:* {exit_reason}

💰 *Result:*
• Entry: ₹{entry_price:.2f}
• Exit: ₹{exit_price:.2f}
• Points: {points_str}
• Gross P&L: ₹{gross_pnl:,.0f}
• Charges: ₹{charges:.0f}
• *Net P&L: ₹{net_pnl:,.0f}*

⏱ Hold Time: {hold_str}
⏰ {timestamp}
"""
        
        self._queue_message(message.strip())
        logger.info(f"[TELEGRAM] Queued exit notification: {symbol} - ₹{net_pnl:.0f}")
        return True
    
    # =========================================================================
    # DAILY SUMMARY NOTIFICATION
    # =========================================================================
    
    def notify_daily_summary(self,
                             total_trades: int,
                             winning_trades: int,
                             losing_trades: int,
                             gross_pnl: float,
                             net_pnl: float,
                             total_charges: float,
                             best_trade_pnl: float = 0.0,
                             worst_trade_pnl: float = 0.0,
                             avg_hold_time: float = 0.0) -> bool:
        """
        Send daily trading summary notification.
        
        Args:
            total_trades: Total number of trades
            winning_trades: Number of winning trades
            losing_trades: Number of losing trades
            gross_pnl: Total gross P&L
            net_pnl: Total net P&L
            total_charges: Total transaction charges
            best_trade_pnl: Best single trade P&L
            worst_trade_pnl: Worst single trade P&L
            avg_hold_time: Average hold time in seconds
        """
        if not self.enabled:
            return False
        
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
        day_emoji = "📈" if net_pnl >= 0 else "📉"
        result = "PROFIT" if net_pnl >= 0 else "LOSS"
        
        # Format avg hold time
        if avg_hold_time < 60:
            hold_str = f"{avg_hold_time:.0f}s"
        else:
            mins = int(avg_hold_time // 60)
            secs = int(avg_hold_time % 60)
            hold_str = f"{mins}m {secs}s"
        
        date_str = datetime.now().strftime("%d %b %Y")
        
        message = f"""
{day_emoji} *DAILY TRADING SUMMARY*
📅 {date_str}

📊 *Performance:*
• Total Trades: {total_trades}
• Winners: {winning_trades} ✅
• Losers: {losing_trades} ❌
• Win Rate: {win_rate:.1f}%

💰 *P&L Summary:*
• Gross P&L: ₹{gross_pnl:,.0f}
• Charges: ₹{total_charges:,.0f}
• *Net {result}: ₹{abs(net_pnl):,.0f}*

📈 Best Trade: ₹{best_trade_pnl:,.0f}
📉 Worst Trade: ₹{worst_trade_pnl:,.0f}
⏱ Avg Hold: {hold_str}

🤖 MFT Scalping Engine v3.4
"""
        
        self._queue_message(message.strip())
        logger.info(f"[TELEGRAM] Queued daily summary: {total_trades} trades, ₹{net_pnl:.0f}")
        return True
    
    # =========================================================================
    # RISK ALERT NOTIFICATION  
    # =========================================================================
    
    def notify_risk_alert(self,
                          alert_type: str,
                          message_text: str,
                          severity: str = "HIGH") -> bool:
        """
        Send risk alert notification.
        
        Args:
            alert_type: Type of alert (DAILY_LOSS, KILL_SWITCH, POSITION_LIMIT, etc.)
            message_text: Alert message
            severity: Alert severity (LOW, MEDIUM, HIGH, CRITICAL)
        """
        if not self.enabled:
            logger.info(f"[TELEGRAM DISABLED] Risk Alert: {alert_type}")
            return False
        
        if self._should_throttle(f"risk_{alert_type}"):
            return False
        
        severity_emoji = {
            "LOW": "ℹ️",
            "MEDIUM": "⚠️",
            "HIGH": "🚨",
            "CRITICAL": "🔴🔴🔴"
        }.get(severity, "⚠️")
        
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        message = f"""
{severity_emoji} *RISK ALERT*

*Type:* {alert_type}
*Severity:* {severity}

{message_text}

⏰ {timestamp}
"""
        
        self._queue_message(message.strip())
        logger.info(f"[TELEGRAM] Queued risk alert: {alert_type}")
        return True
    
    # =========================================================================
    # SESSION NOTIFICATIONS
    # =========================================================================
    
    def notify_session_start(self, 
                             mode: str = "PAPER",
                             capital: float = 0.0,
                             strategies: List[str] = None) -> bool:
        """Send notification when trading session starts"""
        if not self.enabled:
            return False
        
        strategies = strategies or ["Scalping"]
        timestamp = datetime.now().strftime("%H:%M:%S")
        date_str = datetime.now().strftime("%d %b %Y")
        
        message = f"""
🚀 *TRADING SESSION STARTED*
📅 {date_str}

*Mode:* {mode}
*Capital:* ₹{capital:,.0f}
*Strategies:* {', '.join(strategies)}

⏰ Started at {timestamp}
🤖 MFT Scalping Engine v3.4
"""
        
        self._queue_message(message.strip())
        return True
    
    def notify_session_end(self,
                           mode: str = "PAPER",
                           trades: int = 0,
                           net_pnl: float = 0.0) -> bool:
        """Send notification when trading session ends"""
        if not self.enabled:
            return False
        
        result_emoji = "📈" if net_pnl >= 0 else "📉"
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        message = f"""
🏁 *TRADING SESSION ENDED*

*Mode:* {mode}
*Total Trades:* {trades}
*Net P&L:* {result_emoji} ₹{net_pnl:,.0f}

⏰ Ended at {timestamp}
"""
        
        self._queue_message(message.strip())
        return True
    
    # =========================================================================
    # UTILITY METHODS
    # =========================================================================
    
    def test_connection(self) -> bool:
        """Test Telegram connection by sending a test message"""
        if not self.enabled:
            logger.warning("[TELEGRAM] Cannot test - notifications disabled")
            return False
        
        try:
            url = f"{self.base_url}/getMe"
            response = requests.get(url, timeout=10)
            
            if response.status_code == 200:
                bot_info = response.json().get('result', {})
                logger.info(f"[TELEGRAM] Connection OK - Bot: @{bot_info.get('username', 'unknown')}")
                return True
            else:
                logger.error(f"[TELEGRAM] Connection failed: {response.status_code}")
                return False
                
        except Exception as e:
            logger.error(f"[TELEGRAM] Connection test failed: {e}")
            return False
    
    def get_stats(self) -> Dict:
        """Get notification statistics"""
        return {
            'enabled': self.enabled,
            'notifications_sent': self.notifications_sent,
            'notifications_failed': self.notifications_failed,
            'queue_size': len(self._send_queue),
            'success_rate': (self.notifications_sent / (self.notifications_sent + self.notifications_failed) * 100) 
                           if (self.notifications_sent + self.notifications_failed) > 0 else 0
        }
    
    def shutdown(self):
        """Gracefully shutdown the notifier"""
        self._running = False
        if self._send_thread and self._send_thread.is_alive():
            self._send_thread.join(timeout=5)
        logger.info(f"[TELEGRAM] Shutdown complete. Sent: {self.notifications_sent}, Failed: {self.notifications_failed}")


# Global notifier instance (initialized lazily)
_telegram_notifier: Optional[TelegramTradeNotifier] = None

def get_telegram_notifier() -> TelegramTradeNotifier:
    """Get or create the global Telegram notifier instance"""
    global _telegram_notifier
    if _telegram_notifier is None:
        _telegram_notifier = TelegramTradeNotifier()
    return _telegram_notifier


# Market Regime Classification
class MarketRegime(Enum):
    VOL_EXPANSION = "VOL_EXPANSION"
    TREND_CONTINUATION = "TREND_CONT"
    MEAN_REVERTING = "MEAN_REVERT"
    LOW_VOL_CHOP = "LOW_VOL_CHOP"
    EVENT_RISK = "EVENT_RISK"

TRADEABLE_REGIMES = {MarketRegime.VOL_EXPANSION, MarketRegime.TREND_CONTINUATION}


class TradeQuality(Enum):
    EXCELLENT = "EXCELLENT"
    GOOD = "GOOD"
    AVERAGE = "AVERAGE"
    POOR = "POOR"

MIN_TRADE_QUALITY = TradeQuality.AVERAGE


@dataclass
class ExecutionGuard:
    """Pre-entry execution checks"""
    SPREAD_DEGRADATION_PCT: float = 0.3
    MIN_VOLUME_FOR_MOVE: int = 100
    MIN_ORDER_BOOK_SIZE: int = 50
    MAX_ACCEPTABLE_SLIPPAGE_PCT: float = 0.5
    SLIPPAGE_WARNING_PCT: float = 0.3
    slippage_history: list = field(default_factory=list)
    avg_slippage: float = 0.0
    slippage_trend: str = "STABLE"


@dataclass 
class LossClusterDetector:
    """Detect loss patterns and reduce exposure after clusters"""
    CLUSTER_SIZE: int = 3
    CLUSTER_WINDOW_SECONDS: int = 1800
    losses_by_regime: Dict = field(default_factory=dict)
    losses_by_hour: Dict = field(default_factory=dict)
    losses_by_direction: Dict = field(default_factory=dict)
    losses_by_strike: Dict = field(default_factory=dict)
    recent_losses: list = field(default_factory=list)
    reduce_size: bool = False
    disabled_regimes: set = field(default_factory=set)
    disabled_directions: set = field(default_factory=set)
    
    def record_loss(self, regime: str, direction: str, strike: int, timestamp: float):
        hour = datetime.fromtimestamp(timestamp).hour
        self.losses_by_regime[regime] = self.losses_by_regime.get(regime, 0) + 1
        self.losses_by_hour[hour] = self.losses_by_hour.get(hour, 0) + 1
        self.losses_by_direction[direction] = self.losses_by_direction.get(direction, 0) + 1
        self.losses_by_strike[strike] = self.losses_by_strike.get(strike, 0) + 1
        self.recent_losses.append({
            'regime': regime, 'direction': direction, 
            'strike': strike, 'timestamp': timestamp
        })
        cutoff = timestamp - self.CLUSTER_WINDOW_SECONDS
        self.recent_losses = [l for l in self.recent_losses if l['timestamp'] > cutoff]
        self._check_clusters()
    
    def _check_clusters(self):
        regime_counts = {}
        direction_counts = {}
        for loss in self.recent_losses:
            regime_counts[loss['regime']] = regime_counts.get(loss['regime'], 0) + 1
            direction_counts[loss['direction']] = direction_counts.get(loss['direction'], 0) + 1
        for regime, count in regime_counts.items():
            if count >= self.CLUSTER_SIZE:
                self.disabled_regimes.add(regime)
                self.reduce_size = True
        for direction, count in direction_counts.items():
            if count >= self.CLUSTER_SIZE:
                self.disabled_directions.add(direction)
                self.reduce_size = True
    
    def is_allowed(self, regime: str, direction: str) -> Tuple[bool, str]:
        if regime in self.disabled_regimes:
            return False, f"Regime {regime} disabled (loss cluster)"
        if direction in self.disabled_directions:
            return False, f"Direction {direction} disabled (loss cluster)"
        return True, ""
    
    def get_size_multiplier(self) -> float:
        return 0.5 if self.reduce_size else 1.0
    
    def reset_session(self):
        self.recent_losses = []
        self.reduce_size = False
        self.disabled_regimes = set()
        self.disabled_directions = set()


class StrategyHealthGovernor:
    """Monitor strategy health and auto-adjust behavior"""
    
    def __init__(self):
        # Health metrics
        self.health_score = 100  # 0-100
        self.status = "HEALTHY"  # HEALTHY, WARNING, CRITICAL, DISABLED
        
        # Rolling windows
        self.recent_trades: deque = deque(maxlen=20)  # Last 20 trades
        self.slippage_window: deque = deque(maxlen=50)  # Last 50 slippages
        
        # Thresholds
        self.MIN_WIN_RATE = 0.40  # Below 40% = problem
        self.MAX_AVG_SLIPPAGE = 1.5  # Above 1.5 Rs = problem
        self.MAX_DRAWDOWN_SPEED = 5000  # ₹5000 loss in 10 trades = problem
        
        # Action flags
        self.reduce_risk = False
        self.tighten_filters = False
        self.disable_low_quality = False
        
    def record_trade(self, is_winner: bool, pnl: float, slippage: float):
        """Record trade and update health"""
        self.recent_trades.append({
            'winner': is_winner,
            'pnl': pnl,
            'timestamp': time.time()
        })
        self.slippage_window.append(slippage)
        self._update_health()
    
    def _update_health(self):
        """Calculate health score and set flags"""
        score = 100
        
        # 1. Win rate check
        if len(self.recent_trades) >= 10:
            wins = sum(1 for t in self.recent_trades if t['winner'])
            win_rate = wins / len(self.recent_trades)
            if win_rate < self.MIN_WIN_RATE:
                score -= 30
                self.reduce_risk = True
        
        # 2. Slippage trend check
        if len(self.slippage_window) >= 20:
            recent_slip = sum(list(self.slippage_window)[-10:]) / 10
            older_slip = sum(list(self.slippage_window)[-20:-10]) / 10
            if recent_slip > older_slip * 1.5:  # Slippage rising
                score -= 20
                self.tighten_filters = True
        
        # 3. Drawdown speed check
        if len(self.recent_trades) >= 10:
            recent_pnl = sum(t['pnl'] for t in list(self.recent_trades)[-10:])
            if recent_pnl < -self.MAX_DRAWDOWN_SPEED:
                score -= 30
                self.disable_low_quality = True
        
        # Update status
        self.health_score = max(0, score)
        if self.health_score >= 70:
            self.status = "HEALTHY"
        elif self.health_score >= 50:
            self.status = "WARNING"
        elif self.health_score >= 30:
            self.status = "CRITICAL"
        else:
            self.status = "DISABLED"
    
    def should_trade(self, quality: TradeQuality) -> Tuple[bool, str]:
        if self.status == "DISABLED" and quality == TradeQuality.POOR:
            return False, "Strategy health DISABLED, POOR quality blocked"
        if self.status == "CRITICAL" and quality == TradeQuality.POOR:
            return False, "CRITICAL: POOR quality blocked"
        return True, ""
    
    def get_risk_multiplier(self) -> float:
        """HEALTHY=100%, WARNING=75%, CRITICAL=50%, DISABLED=25%"""
        if self.status == "HEALTHY":
            return 1.0
        elif self.status == "WARNING":
            return 0.75
        elif self.status == "CRITICAL":
            return 0.5
        return 0.25


@dataclass
class RegimePlaybook:
    time_stop_seconds: int
    target_multiplier: float
    sl_multiplier: float
    size_multiplier: float
    max_trades_per_hour: int
    allow_trading: bool

REGIME_PLAYBOOKS = {
    MarketRegime.VOL_EXPANSION: RegimePlaybook(30, 1.0, 1.0, 1.0, 10, True),
    MarketRegime.TREND_CONTINUATION: RegimePlaybook(45, 1.0, 1.0, 0.8, 6, True),
    MarketRegime.MEAN_REVERTING: RegimePlaybook(0, 0, 0, 0, 0, False),
    MarketRegime.LOW_VOL_CHOP: RegimePlaybook(0, 0, 0, 0, 0, False),
    MarketRegime.EVENT_RISK: RegimePlaybook(0, 0, 0, 0, 0, False),
}


class TradeFrequencyThrottle:
    """Cooldown management per index with volatility scaling"""
    
    def __init__(self):
        self.BASE_STRIKE_COOLDOWN = 60
        self.BASE_DIRECTION_COOLDOWN = 30
        self.BASE_FAST_WIN_COOLDOWN = 20
        self.last_trade_by_index_strike: Dict[str, Dict[int, float]] = {'NIFTY': {}, 'BANKNIFTY': {}}
        self.last_trade_by_index_direction: Dict[str, Dict[str, float]] = {'NIFTY': {}, 'BANKNIFTY': {}}
        self.last_fast_win_time_by_index: Dict[str, float] = {'NIFTY': 0, 'BANKNIFTY': 0}
        self.volatility_regime_by_index: Dict[str, int] = {'NIFTY': 1, 'BANKNIFTY': 1}
        self.recent_exits: Dict[str, List[Dict]] = {'NIFTY': [], 'BANKNIFTY': []}
        self.RE_ENTRY_WINDOW_SECONDS = 20
        
    def _get_scaled_cooldown(self, base_cooldown: float, index: str) -> float:
        """Scale cooldown: LOW=1.5x, NORMAL=1x, HIGH=0.6x, EXTREME=0.4x"""
        vol_regime = self.volatility_regime_by_index.get(index, 1)
        # NORMAL vol (1) = 1.0x cooldown
        # HIGH vol (2) = 0.6x cooldown (market fast, shorter waits)
        # EXTREME vol (3) = 0.4x cooldown (rapid moves, capture more)
        scale_factors = {0: 1.5, 1: 1.0, 2: 0.6, 3: 0.4}
        scale = scale_factors.get(vol_regime, 1.0)
        
        return base_cooldown * scale
    
    def update_volatility_regime(self, index: str, regime: int):
        """Update volatility regime for an index"""
        if index in self.volatility_regime_by_index:
            self.volatility_regime_by_index[index] = regime
        
    def can_trade(self, index: str, strike: int, direction: str) -> Tuple[bool, str]:
        """Check if trade is allowed by throttle - PER INDEX"""
        now = time.time()
        
        # Get per-index tracking
        strikes = self.last_trade_by_index_strike.get(index, {})
        directions = self.last_trade_by_index_direction.get(index, {})
        last_fast_win = self.last_fast_win_time_by_index.get(index, 0)
        strike_cooldown = self._get_scaled_cooldown(self.BASE_STRIKE_COOLDOWN, index)
        direction_cooldown = self._get_scaled_cooldown(self.BASE_DIRECTION_COOLDOWN, index)
        fast_win_cooldown = self._get_scaled_cooldown(self.BASE_FAST_WIN_COOLDOWN, index)
        
        if strike in strikes:
            elapsed = now - strikes[strike]
            if elapsed < strike_cooldown:
                return False, f"{index} strike {strike} in cooldown ({int(strike_cooldown - elapsed)}s)"
        if direction in directions:
            elapsed = now - directions[direction]
            if elapsed < direction_cooldown:
                return False, f"{index} {direction} in cooldown ({int(direction_cooldown - elapsed)}s)"
        if now - last_fast_win < fast_win_cooldown:
            return False, f"{index} fast win cooldown active"
        return True, ""
    
    def check_re_entry_opportunity(self, index: str, direction: str, regime: str) -> bool:
        now = time.time()
        recent = self.recent_exits.get(index, [])
        recent = [e for e in recent if now - e['time'] < self.RE_ENTRY_WINDOW_SECONDS]
        self.recent_exits[index] = recent
        for exit_info in recent:
            if (exit_info['direction'] == direction and 
                exit_info['regime'] == regime and
                exit_info['was_winner'] and
                now - exit_info['time'] < self.RE_ENTRY_WINDOW_SECONDS):
                return True
        return False
    
    def record_trade(self, index: str, strike: int, direction: str, was_fast_win: bool = False):
        now = time.time()
        if index not in self.last_trade_by_index_strike:
            self.last_trade_by_index_strike[index] = {}
        if index not in self.last_trade_by_index_direction:
            self.last_trade_by_index_direction[index] = {}
        self.last_trade_by_index_strike[index][strike] = now
        self.last_trade_by_index_direction[index][direction] = now
        if was_fast_win:
            self.last_fast_win_time_by_index[index] = now
    
    def record_exit(self, index: str, direction: str, regime: str, was_winner: bool):
        if index not in self.recent_exits:
            self.recent_exits[index] = []
        self.recent_exits[index].append({
            'time': time.time(), 'direction': direction, 'regime': regime, 'was_winner': was_winner
        })
    
    def reset_session(self):
        for index in ['NIFTY', 'BANKNIFTY']:
            self.last_trade_by_index_strike[index] = {}
            self.last_trade_by_index_direction[index] = {}
            self.last_fast_win_time_by_index[index] = 0
            self.recent_exits[index] = []


@dataclass
class OptionMicrostructure:
    """Track option-specific metrics for premium trap detection"""
    MIN_DELTA: float = 0.40
    GAMMA_SPIKE_THRESHOLD: float = 0.05
    iv_history: deque = field(default_factory=lambda: deque(maxlen=20))
    price_history: deque = field(default_factory=lambda: deque(maxlen=20))
    
    def update(self, price: float, iv: float):
        self.price_history.append(price)
        self.iv_history.append(iv)
    
    def is_premium_trap(self) -> bool:
        """Price up but IV down sharply = premium trap"""
        if len(self.price_history) < 5 or len(self.iv_history) < 5:
            return False
        price_change = (self.price_history[-1] - self.price_history[-5]) / self.price_history[-5]
        iv_change = (self.iv_history[-1] - self.iv_history[-5]) / self.iv_history[-5] if self.iv_history[-5] > 0 else 0
        return price_change > 0.02 and iv_change < -0.1
    
    def should_reduce_size(self) -> Tuple[bool, str]:
        """Check if we should reduce size due to microstructure"""
        if self.is_premium_trap():
            return True, "Premium trap detected (price up, IV down)"
        return False, ""


# =============================================================================
# NUMBA JIT-COMPILED FUNCTIONS (C-SPEED CALCULATIONS)
# =============================================================================

@jit(nopython=True, cache=True, fastmath=True)
def calc_ema_fast(prices: np.ndarray, period: int) -> float:
    """JIT-compiled EMA calculation - 10x faster than pure Python"""
    n = len(prices)
    if n < period:
        return prices[-1] if n > 0 else 0.0
    
    multiplier = 2.0 / (period + 1)
    ema = prices[n - period]
    
    for i in range(n - period + 1, n):
        ema = (prices[i] - ema) * multiplier + ema
    
    return ema


@jit(nopython=True, cache=True, fastmath=True)
def calc_rsi_fast(prices: np.ndarray, period: int = 14) -> float:
    """
    JIT-compiled RSI calculation
    RSI = 100 - (100 / (1 + RS))
    RS = Average Gain / Average Loss
    """
    n = len(prices)
    if n < period + 1:
        return 50.0  # Neutral
    
    gains = 0.0
    losses = 0.0
    
    # Calculate initial average gain/loss
    for i in range(n - period, n):
        change = prices[i] - prices[i - 1]
        if change > 0:
            gains += change
        else:
            losses += abs(change)
    
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    
    rs = gains / losses
    rsi = 100.0 - (100.0 / (1.0 + rs))
    
    return rsi


@jit(nopython=True, cache=True, fastmath=True)
def calc_vwap_fast(prices: np.ndarray, volumes: np.ndarray) -> float:
    """JIT-compiled VWAP calculation"""
    total_pv = 0.0
    total_v = 0.0
    
    for i in range(len(prices)):
        total_pv += prices[i] * volumes[i]
        total_v += volumes[i]
    
    if total_v > 0:
        return total_pv / total_v
    return prices[-1] if len(prices) > 0 else 0.0


@jit(nopython=True, cache=True, fastmath=True)
def calc_vwap_bands_fast(prices: np.ndarray, volumes: np.ndarray, vwap: float) -> Tuple[float, float]:
    """Calculate VWAP standard deviation bands"""
    n = len(prices)
    if n < 10 or vwap <= 0:
        return vwap * 0.99, vwap * 1.01
    
    # Calculate VWAP standard deviation
    total_weight = 0.0
    weighted_sq_diff = 0.0
    
    for i in range(n):
        weight = volumes[i]
        total_weight += weight
        diff = prices[i] - vwap
        weighted_sq_diff += weight * diff * diff
    
    if total_weight > 0:
        variance = weighted_sq_diff / total_weight
        std_dev = np.sqrt(variance)
        return vwap - std_dev, vwap + std_dev
    
    return vwap * 0.99, vwap * 1.01


@jit(nopython=True, cache=True, fastmath=True)
def calc_momentum_fast(prices: np.ndarray, period: int) -> float:
    """JIT-compiled momentum (rate of change)"""
    n = len(prices)
    if n < period + 1:
        return 0.0
    return prices[-1] - prices[-(period + 1)]


@jit(nopython=True, cache=True, fastmath=True)
def calc_atr_fast(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> float:
    """
    JIT-compiled ATR (Average True Range) calculation
    
    True Range = max(high-low, abs(high-prev_close), abs(low-prev_close))
    ATR = EMA of True Range
    """
    n = len(closes)
    if n < period + 1:
        # Fallback: use simple range
        if n > 0:
            return highs[-1] - lows[-1] if len(highs) > 0 else 1.0
        return 1.0
    
    # Calculate True Range for each period
    tr_sum = 0.0
    for i in range(n - period, n):
        high = highs[i]
        low = lows[i]
        prev_close = closes[i - 1]
        
        tr1 = high - low
        tr2 = abs(high - prev_close)
        tr3 = abs(low - prev_close)
        
        tr = max(tr1, max(tr2, tr3))
        tr_sum += tr
    
    return tr_sum / period


@jit(nopython=True, cache=True, fastmath=True)
def calc_volatility_regime(atr: float, avg_atr: float) -> int:
    """
    Detect volatility regime
    Returns: 0=LOW, 1=NORMAL, 2=HIGH, 3=EXTREME
    """
    if avg_atr <= 0:
        return 1  # NORMAL
    
    ratio = atr / avg_atr
    
    if ratio < 0.5:
        return 0  # LOW volatility
    elif ratio < 1.2:
        return 1  # NORMAL volatility  
    elif ratio < 2.0:
        return 2  # HIGH volatility
    else:
        return 3  # EXTREME volatility


@jit(nopython=True, cache=True, fastmath=True)
def calc_dynamic_targets(atr: float, volatility_regime: int) -> Tuple[float, float]:
    """
    Calculate dynamic target and stop loss based on ATR and volatility
    
    Returns: (target_multiplier, stop_loss_multiplier)
    
    LOW volatility: tighter targets (1.0 ATR target, 0.5 ATR SL)
    NORMAL: balanced (1.5 ATR target, 0.75 ATR SL)
    HIGH: wider targets (2.0 ATR target, 1.0 ATR SL)
    EXTREME: very wide (3.0 ATR target, 1.5 ATR SL) - ride the move!
    """
    if volatility_regime == 0:  # LOW
        return 1.0, 0.5
    elif volatility_regime == 1:  # NORMAL
        return 1.5, 0.75
    elif volatility_regime == 2:  # HIGH
        return 2.0, 1.0
    else:  # EXTREME
        return 3.0, 1.5


@jit(nopython=True, cache=True, fastmath=True)
def find_pivot_sr_fast(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray) -> Tuple[float, float, float, float, float]:
    """
    JIT-compiled Pivot Point S/R calculation (Classic Floor Pivot Points)
    Used by professional traders in Indian markets
    
    Returns: (pivot, s1, s2, r1, r2)
    """
    n = len(closes)
    if n < 3:
        current = closes[-1] if n > 0 else 0.0
        return current, current * 0.99, current * 0.98, current * 1.01, current * 1.02
    
    # Use last few candles for dynamic pivot (intraday adjustment)
    high = np.max(highs[-20:]) if n >= 20 else np.max(highs)
    low = np.min(lows[-20:]) if n >= 20 else np.min(lows)
    close = closes[-1]
    
    # Classic Pivot Point formula
    pivot = (high + low + close) / 3.0
    
    # Support and Resistance levels
    r1 = 2 * pivot - low
    s1 = 2 * pivot - high
    r2 = pivot + (high - low)
    s2 = pivot - (high - low)
    
    return pivot, s1, s2, r1, r2


@jit(nopython=True, cache=True, fastmath=True)
def find_support_resistance_fast(prices: np.ndarray) -> Tuple[float, float]:
    """JIT-compiled S/R detection using percentiles and local extrema"""
    n = len(prices)
    if n < 10:
        return prices.min(), prices.max()
    
    # Use last 100 prices for S/R calculation
    window = prices[-100:] if n > 100 else prices
    
    # Method 1: Percentile-based (quick)
    sorted_prices = np.sort(window)
    p_support = sorted_prices[int(len(sorted_prices) * 0.15)]
    p_resistance = sorted_prices[int(len(sorted_prices) * 0.85)]
    
    # Method 2: Find local min/max (swing points)
    local_min = window[0]
    local_max = window[0]
    
    for i in range(2, len(window) - 2):
        # Local minimum
        if window[i] < window[i-1] and window[i] < window[i-2] and \
           window[i] < window[i+1] and window[i] < window[i+2]:
            if window[i] < local_min or local_min == window[0]:
                local_min = window[i]
        
        # Local maximum
        if window[i] > window[i-1] and window[i] > window[i-2] and \
           window[i] > window[i+1] and window[i] > window[i+2]:
            if window[i] > local_max or local_max == window[0]:
                local_max = window[i]
    
    # Blend both methods
    support = (p_support + local_min) / 2 if local_min > 0 else p_support
    resistance = (p_resistance + local_max) / 2 if local_max > 0 else p_resistance
    
    return support, resistance


@jit(nopython=True, cache=True, fastmath=True)
def check_zone_position_fast(price: float, support: float, resistance: float) -> Tuple[int, float]:
    """
    Determine position within S/R zone
    Returns: (zone_type, distance_pct)
    zone_type: -2=below support, -1=near support, 0=middle, 1=near resistance, 2=above resistance
    """
    if support <= 0 or resistance <= 0 or support >= resistance:
        return 0, 0.0
    
    range_size = resistance - support
    
    # Below support
    if price < support:
        return -2, (support - price) / range_size
    
    # Near support (within 10% of range from support)
    if price < support + range_size * 0.1:
        return -1, (price - support) / range_size
    
    # Above resistance
    if price > resistance:
        return 2, (price - resistance) / range_size
    
    # Near resistance (within 10% of range from resistance)
    if price > resistance - range_size * 0.1:
        return 1, (resistance - price) / range_size
    
    # In middle zone
    position = (price - support) / range_size
    return 0, position


# =============================================================================
# REGIME HYSTERESIS (PRO ENHANCEMENT - Stabilize regime transitions)
# =============================================================================
# "Regimes can flip quickly causing over-throttling and conflicting behavior"
# Solution: Regime must persist for X seconds before switching

class RegimeHysteresis:
    """Stabilize regime transitions - prevent noise reactions"""
    
    def __init__(self):
        # Per-index regime tracking
        self.current_regime: Dict[str, MarketRegime] = {
            'NIFTY': MarketRegime.MEAN_REVERTING,
            'BANKNIFTY': MarketRegime.MEAN_REVERTING
        }
        self.pending_regime: Dict[str, MarketRegime] = {
            'NIFTY': None,
            'BANKNIFTY': None
        }
        self.pending_since: Dict[str, float] = {
            'NIFTY': 0,
            'BANKNIFTY': 0
        }
        
        # Hysteresis settings
        self.MIN_PERSISTENCE_SECONDS = 5  # Regime must persist 5s to switch
        self.CONFIRMATION_COUNT = 2       # Need 2 consecutive confirmations
        
        # Confirmation tracking
        self.confirmation_count: Dict[str, int] = {
            'NIFTY': 0,
            'BANKNIFTY': 0
        }
    
    def update_regime(self, index: str, raw_regime: MarketRegime) -> MarketRegime:
        """
        Apply hysteresis to regime change.
        Returns the stable regime (may differ from raw input).
        """
        now = time.time()
        current = self.current_regime.get(index, MarketRegime.MEAN_REVERTING)
        
        # If same as current, reset pending and return
        if raw_regime == current:
            self.pending_regime[index] = None
            self.pending_since[index] = 0
            self.confirmation_count[index] = 0
            return current
        
        # New regime detected
        if self.pending_regime.get(index) != raw_regime:
            # Start new pending regime
            self.pending_regime[index] = raw_regime
            self.pending_since[index] = now
            self.confirmation_count[index] = 1
            return current  # Keep current until confirmed
        
        # Same pending regime - increment confirmation
        self.confirmation_count[index] += 1
        
        # Check if conditions met for switch
        elapsed = now - self.pending_since.get(index, now)
        confirmations = self.confirmation_count.get(index, 0)
        
        if elapsed >= self.MIN_PERSISTENCE_SECONDS and confirmations >= self.CONFIRMATION_COUNT:
            # Switch regime
            old_regime = self.current_regime[index]
            self.current_regime[index] = raw_regime
            self.pending_regime[index] = None
            self.pending_since[index] = 0
            self.confirmation_count[index] = 0
            
            logger.info(f"📊 REGIME SWITCH [{index}]: {old_regime.value} → {raw_regime.value} "
                       f"(after {elapsed:.1f}s, {confirmations} confirmations)")
            return raw_regime
        
        # Not confirmed yet - keep current
        return current
    
    def get_stable_regime(self, index: str) -> MarketRegime:
        """Get the current stable regime for an index"""
        return self.current_regime.get(index, MarketRegime.MEAN_REVERTING)

# Global regime hysteresis instance
_regime_hysteresis = RegimeHysteresis()


# =============================================================================
# MARKET REGIME CLASSIFIER (CHATGPT ENHANCEMENT)
# =============================================================================

def classify_market_regime(
    atr: float,
    atr_history: list,
    vwap_distance_pct: float,
    range_expansion_ratio: float,
    candle_overlap_ratio: float,
    ema_trend_strength: float,
    is_expiry_day: bool = False,
    index: str = None  # Added for hysteresis
) -> MarketRegime:
    """
    Classify market regime to determine if trading is allowed.
    
    Inputs:
    - atr: Current ATR
    - atr_history: List of recent ATR values (for slope)
    - vwap_distance_pct: How far price is from VWAP (%)
    - range_expansion_ratio: Current range vs avg range
    - candle_overlap_ratio: How much candles overlap (high = choppy)
    - ema_trend_strength: EMA9 - EMA21 distance
    - is_expiry_day: True on Thursday expiry
    - index: Index name for hysteresis (optional)
    
    Returns: MarketRegime enum (with hysteresis if index provided)
    """
    # EVENT_RISK: Expiry day is risky
    if is_expiry_day:
        raw_regime = MarketRegime.EVENT_RISK
    # Calculate ATR slope (is volatility increasing?)
    else:
        atr_slope = 0
        if len(atr_history) >= 5:
            recent_atr = sum(atr_history[-3:]) / 3
            older_atr = sum(atr_history[-6:-3]) / 3 if len(atr_history) >= 6 else recent_atr
            if older_atr > 0:
                atr_slope = (recent_atr - older_atr) / older_atr
        
        # LOW_VOL_CHOP: No movement
        if range_expansion_ratio < 0.8 and abs(ema_trend_strength) < 0.001:
            raw_regime = MarketRegime.LOW_VOL_CHOP
        
        # MEAN_REVERTING: Choppy, high overlap
        elif candle_overlap_ratio > 0.6 and abs(vwap_distance_pct) < 0.1:
            raw_regime = MarketRegime.MEAN_REVERTING
        
        # VOL_EXPANSION: Volatility increasing with range expansion
        elif atr_slope > 0.1 and range_expansion_ratio > 1.2:
            raw_regime = MarketRegime.VOL_EXPANSION
        
        # TREND_CONTINUATION: Strong EMA trend
        elif abs(ema_trend_strength) > 0.002 and range_expansion_ratio > 1.0:
            raw_regime = MarketRegime.TREND_CONTINUATION
        
        else:
            # Default to MEAN_REVERTING (safer)
            raw_regime = MarketRegime.MEAN_REVERTING
    
    # Apply hysteresis if index provided
    if index:
        return _regime_hysteresis.update_regime(index, raw_regime)
    
    return raw_regime


def calculate_trade_quality_score(
    volatility_strength: float,      # ATR vs avg (higher = better)
    vwap_slope: float,               # VWAP direction strength
    spread_pct: float,               # Bid-ask spread %
    delta_responsiveness: float,     # How option moves with index
    momentum_strength: float,        # Momentum indicator
    range_expansion: float,          # Current vs avg range (IMPULSE SPEED)
    consecutive_ticks: int,          # Ticks in same direction
    tick_intensity: float = 1.0      # v3.3: Tick intensity as volume proxy
) -> Tuple[int, TradeQuality]:
    """
    v3.3 FINAL QUALITY SCORE (No double-counting momentum)
    
    Momentum must NEVER exceed impulse weight.
    
    FINAL WEIGHTING:
    - Impulse speed (range expansion): 30%
    - Spread quality: 20%
    - Tick intensity (volume proxy): 15%
    - VWAP direction: 15%
    - Momentum confirmation: 10%
    - Consecutive ticks: 10%
    
    Returns: (score, quality_level)
    """
    score = 0
    
    # 1. IMPULSE SPEED (0-30 points) - PRIMARY DRIVER (increased from 25)
    if range_expansion > 1.4:
        score += 30
    elif range_expansion > 1.25:
        score += 24
    elif range_expansion > 1.15:
        score += 15
    else:
        score += 5
    
    # 2. SPREAD TIGHTNESS (0-20 points) - lower is better
    if spread_pct < 0.003:  # < 0.3%
        score += 20
    elif spread_pct < 0.005:  # < 0.5%
        score += 14
    elif spread_pct < 0.008:  # < 0.8%
        score += 7
    else:
        score += 0  # Bad spread
    
    # 3. TICK INTENSITY (0-15 points) - Volume proxy
    # tick_intensity = tick_rate_1s / tick_rate_5s_avg
    if tick_intensity > 1.5:
        score += 15
    elif tick_intensity > 1.2:
        score += 10
    elif tick_intensity > 1.0:
        score += 5
    else:
        score += 2
    
    # 4. VWAP DIRECTION (0-15 points)
    if abs(vwap_slope) > 0.002:
        score += 15
    elif abs(vwap_slope) > 0.001:
        score += 10
    else:
        score += 5
    
    # 5. MOMENTUM CONFIRMATION (0-10 points) - NEVER exceed impulse weight
    if momentum_strength > 1.5:
        score += 10
    elif momentum_strength > 0.8:
        score += 6
    elif momentum_strength > 0.3:
        score += 3
    
    # 6. CONSECUTIVE TICKS (0-10 points) - Confirmation only
    if consecutive_ticks >= 4:
        score += 10
    elif consecutive_ticks >= 3:
        score += 7
    elif consecutive_ticks >= 2:
        score += 4
    
    # Determine quality level
    if score >= 80:
        quality = TradeQuality.EXCELLENT
    elif score >= 60:
        quality = TradeQuality.GOOD
    elif score >= 40:
        quality = TradeQuality.AVERAGE
    else:
        quality = TradeQuality.POOR
    
    return score, quality


def get_position_size_multiplier(quality: TradeQuality) -> float:
    """Get position size multiplier based on trade quality"""
    if quality == TradeQuality.EXCELLENT:
        return 1.0    # Full size
    elif quality == TradeQuality.GOOD:
        return 0.75   # 75% size
    elif quality == TradeQuality.AVERAGE:
        return 0.5    # 50% size
    else:
        return 0.0    # Skip trade


@jit(nopython=True, cache=True, fastmath=True)
def check_entry_conditions_fast(
    opt_price: float,
    opt_momentum: float,
    opt_rsi: float,
    opt_vwap: float,
    opt_vwap_lower: float,
    opt_vwap_upper: float,
    opt_support: float,
    opt_resistance: float,
    idx_momentum: float,
    idx_rsi: float,
    spread: float,
    is_ce: bool,
    volatility_regime: int = 1,  # 0=LOW, 1=NORMAL, 2=HIGH, 3=EXTREME
    early_trigger: bool = False,  # v3.2: Early trigger from TechnicalEngine
    price_change_1s: float = 0.0,  # v3.2: 1s price change for direction
    tick_intensity: float = 1.0   # v3.3.1: Tick intensity for breakout participation
) -> Tuple[int, float]:
    """
    v3.2 IMPULSE-BASED ENTRY CONDITIONS (NO MOMENTUM GATING)
    
    KEY CHANGE: Entry = impulse capture | Momentum = stay or exit
    
    Entry should ONLY require:
    - early_trigger_fired (from TechnicalEngine)
    - spread_ok
    - vwap_direction_ok
    - NO momentum requirement (that's too late!)
    
    Momentum is checked POST-ENTRY (3-5s) as hold validation.
    
    ACTIVE STRATEGIES:
    1. IMPULSE_CAPTURE - Primary: Enter on impulse, validate with momentum later
    5. BREAKOUT - Secondary: Enter INTO resistance zone with force
    
    Returns: (signal_type, confidence)
    """
    # =========================================================================
    # BASIC FILTERS (KEEP)
    # =========================================================================
    
    # Filter 1: Spread must be reasonable
    max_spread = 1.0 if volatility_regime < 2 else 2.0
    if spread > max_spread:
        return 0, 0.0
    
    # Filter 2: Option price in tradeable range
    if opt_price < 20 or opt_price > 500:
        return 0, 0.0
    
    # Zone position for BREAKOUT strategy
    zone_type, zone_dist = check_zone_position_fast(opt_price, opt_support, opt_resistance)
    
    # =========================================================================
    # STRATEGY 1: IMPULSE CAPTURE (v3.2 - NO MOMENTUM GATING)
    # Entry = Early trigger + Direction check (VWAP handled upstream)
    # =========================================================================
    
    # v3.2: Only check direction from 1s price change, NOT smoothed momentum
    # Momentum will be checked POST-ENTRY as hold validation
    
    if early_trigger:
        # Direction check only (no momentum threshold!)
        if is_ce:
            # CE: Price moving up (positive 1s change)
            if price_change_1s > 0.05:  # Minimal direction check
                conf = min(0.75, 0.60 + abs(price_change_1s) * 0.02)
                return 1, conf
        else:
            # PE: Index falling (price_change_1s here is option, need index direction)
            # For PE, we check if option is rising (premium up) while index falls
            if price_change_1s > 0.05:  # Option premium rising
                conf = min(0.75, 0.60 + abs(price_change_1s) * 0.02)
                return 1, conf
    
    # =========================================================================
    # FALLBACK: Legacy momentum check (lower confidence)
    # Only if early_trigger not available (backward compat)
    # =========================================================================
    if not early_trigger:
        # Legacy: Use old momentum logic but with LOWER confidence
        min_opt_mom = 0.15  # Much lower threshold
        min_idx_mom = 1.0   # Much lower threshold
        
        if is_ce:
            if opt_momentum > min_opt_mom and idx_momentum > min_idx_mom:
                conf = min(0.65, 0.50 + abs(opt_momentum) * 0.03)  # Lower confidence
                return 1, conf
        else:
            if opt_momentum > min_opt_mom and idx_momentum < -min_idx_mom:
                conf = min(0.65, 0.50 + abs(opt_momentum) * 0.03)
                return 1, conf
    
    # =========================================================================
    # STRATEGY 2: RSI_REVERSAL - DISABLED (Mean-reversion)
    # =========================================================================
    # DISABLED: Mean-reversion has low expectancy in options scalping
    # Reason: Execution cost sensitive, noisy signals
    # Can be enabled as SEPARATE system later, not inside this one
    
    # =========================================================================
    # STRATEGY 3: ZONE_BOUNCE - DISABLED (Mean-reversion)
    # =========================================================================
    # DISABLED: Mean-reversion - shared risk engine ≠ shared edge
    # Loss clusters become harder to interpret with multiple strategies
    
    # =========================================================================
    # STRATEGY 4: VWAP_REVERSION - DISABLED (Mean-reversion)
    # =========================================================================
    # DISABLED: Mean-reversion trades in options have negative expectancy
    # due to spread + slippage costs on quick reversions
    
    # =========================================================================
    # STRATEGY 5: BREAKOUT (v3.3.1 FIX - SPEED + PARTICIPATION)
    # =========================================================================
    # Breakouts must be FAST and have PARTICIPATION.
    # Speed without participation = "thin breakout" that fails
    # Requires: zone_type=1, zone_dist<0.2, speed_ok, AND tick_intensity
    
    if volatility_regime >= 2:  # HIGH/EXTREME volatility only
        # v3.3: Breakout needs SPEED condition
        # price_change_1s > avg_5s_change * 1.3 required
        speed_ok = abs(price_change_1s) > 0.1  # Base speed check
        
        # v3.3.1: Breakout also needs PARTICIPATION (Issue C fix)
        # This removes "thin breakouts" that have price move but no volume
        participation_ok = tick_intensity >= MIN_TICK_INTENSITY_BREAKOUT  # >= 1.25
        
        if zone_type == 1 and zone_dist < 0.2 and speed_ok and participation_ok:
            if early_trigger:
                if is_ce and price_change_1s > 0:  # Fast move up into resistance
                    conf = min(0.70, 0.58 + abs(price_change_1s) * 0.02)
                    return 5, conf
                elif not is_ce and price_change_1s > 0:  # Put premium rising fast
                    conf = min(0.70, 0.58 + abs(price_change_1s) * 0.02)
                    return 5, conf
    
    return 0, 0.0


# =============================================================================
# CONFIGURATION - MICRO-SCALPING (SMALL CONSISTENT PROFITS)
# =============================================================================

# =============================================================================
# FIX v3.3.3: MARKET SELECTION CONTROL
# =============================================================================
# Analysis shows BANKNIFTY is too noisy for this strategy at opening
# NIFTY = controlled, BANKNIFTY = violent noise
# Disable BANKNIFTY until strategy is consistently profitable on NIFTY
ENABLED_INDICES = ['NIFTY']  # Only NIFTY for now - BN disabled

# BANKNIFTY-specific filters (if enabled in future)
BANKNIFTY_MIN_TICK_INTENSITY = 1.4  # Higher than NIFTY (needs stronger participation)
BANKNIFTY_MAX_SPREAD = 1.2          # Tighter spread requirement

INDICES = {
    'NIFTY': {'token': 256265, 'lot_size': 75, 'strike_interval': 50, 'exchange': 'NSE'},
    'BANKNIFTY': {'token': 260105, 'lot_size': 30, 'strike_interval': 100, 'exchange': 'NSE'},
}

# MICRO-SCALPING: Small profits, high win rate, BIG LOTS
STRIKES_AROUND_ATM = 2
MIN_TICK_HISTORY = 10         # Less history needed for faster signals

# =============================================================================
# DYNAMIC TIME STOP (CHATGPT ENHANCEMENT #5)
# =============================================================================
# Time stop = function of volatility, not fixed value
# Low volatility → shorter max hold (momentum dies fast)
# High volatility → longer allowed hold (moves continue)
MAX_HOLD_SECONDS_LOW_VOL = 30     # Low volatility: exit quickly
MAX_HOLD_SECONDS_NORMAL = 45      # Normal volatility
MAX_HOLD_SECONDS_HIGH_VOL = 60    # High volatility: let it run
MAX_HOLD_SECONDS_EXTREME = 90     # Extreme volatility: big moves

def get_dynamic_time_stop(volatility_regime: int) -> int:
    """Get max hold time based on volatility regime"""
    if volatility_regime == 0:  # LOW
        return MAX_HOLD_SECONDS_LOW_VOL
    elif volatility_regime == 1:  # NORMAL
        return MAX_HOLD_SECONDS_NORMAL
    elif volatility_regime == 2:  # HIGH
        return MAX_HOLD_SECONDS_HIGH_VOL
    else:  # EXTREME
        return MAX_HOLD_SECONDS_EXTREME

# =============================================================================
# RETAIL SCALPING FRAMEWORK v3.3 - FINAL REFINEMENTS
# =============================================================================
# "Entry = impulse capture | Momentum = stay or exit"
# 
# v3.3 FINAL FIXES (from complete audit):
# 1. HOLD VALIDATION at 2s (was 4s - too late for scalps)
# 2. FAST SCRATCH at 8s (was 10s - still too generous)
# 3. BREAKOUT needs SPEED condition (not just position)
# 4. QUALITY SCORE: Impulse 30%, no double-counting momentum
# 5. Health governor = size reduction, not trade blocking
# 6. VOLUME = Tick intensity proxy (no option volume!)

# =============================================================================
# TWO-STAGE ENTRY SYSTEM 
# =============================================================================
# v3.3.3: Reduced from 1.25 to 1.15 - was too strict, blocking all signals
EARLY_TRIGGER_PRICE_MULT = 1.15   # Lowered from 1.25 (was blocking trades)
EARLY_TRIGGER_VOLUME_MULT = 1.2   # ✓ Correct
CONFIRMATION_DELAY_MS = 500        # ✓ Correct
CONFIRMATION_SPREAD_MULT = 1.1     # ✓ Correct

# =============================================================================
# HOLD VALIDATION (v3.3 FIX #1) - 2s, not 4s!
# =============================================================================
# Good scalps show intent in 1-2 seconds
# 4 seconds = already halfway to SL in chop
HOLD_VALIDATION_TIME = 3          # Check at 3s (give spread time to settle)
HOLD_MIN_MOMENTUM = -0.05         # Allow slight negative momentum (was 0.1 - too strict!)

# 2-Stage Early Exit Thresholds (v3.4.1 - WIDENED)
# Stage 1 (2-5s): Only exit if clearly bad entry
# Stage 2 (5-8s): More lenient, give trades room
# These thresholds account for bid-ask spread and normal fluctuations
# For options at ₹100+, spread alone can be ₹0.5-1.0
EARLY_IMPULSE_FAIL_2S = -1.5              # At 2s: exit if -₹1.5 loss (was -0.5 - too tight!)
EARLY_IMPULSE_FAIL_5S = -2.5              # At 5s: exit if -₹2.5 loss (was -0.8 - too tight!)
EARLY_IMPULSE_FAIL_OPEN_2S = -2.5         # Opening session 2s (wider spreads, was -0.8)
EARLY_IMPULSE_FAIL_OPEN_5S = -3.5         # Opening session 5s (was -1.2)
OPENING_BURST_MINUTES = 5

def get_impulse_failure_threshold(hold_time_seconds: float) -> float:
    """
    2-stage impulse failure threshold:
    - At 2s: tighter (-0.5) to catch bad entries
    - At 5s: looser (-0.8) to give good entries room
    - Opening session: wider tolerance for spread noise
    """
    from datetime import datetime, timedelta
    utc_now = datetime.utcnow()
    ist_now = utc_now + timedelta(hours=5, minutes=30)
    market_open = ist_now.replace(hour=9, minute=15, second=0, microsecond=0)
    minutes_since_open = (ist_now - market_open).total_seconds() / 60
    is_opening = 0 <= minutes_since_open < OPENING_BURST_MINUTES
    
    if hold_time_seconds < 5:
        return EARLY_IMPULSE_FAIL_OPEN_2S if is_opening else EARLY_IMPULSE_FAIL_2S
    else:
        return EARLY_IMPULSE_FAIL_OPEN_5S if is_opening else EARLY_IMPULSE_FAIL_5S

# =============================================================================
# STRUCTURAL SL (CORRECT - DO NOT CHANGE)
# =============================================================================
MIN_SL_RS = 2.5               # ✓ Correct
SL_SPREAD_MULT = 2.2          # ✓ Correct

# =============================================================================
# MICRO TARGETS
# =============================================================================
TARGET_1_RS = 1.4             # First target: +₹1.4 (50% exit) - unchanged
TARGET_2_RS = 3.0             # v3.4: Increased from 2.6 to 3.0

# v3.4: Opening session target expansion (9:20-9:30)
OPENING_TARGET_2_BONUS = 0.8  # Add ₹0.8 to TARGET_2 during opening
PARTIAL_EXIT_PCT = 0.5

TARGET_RR_RATIO = 1.5
MIN_TARGET_RS = 1.4
MAX_TARGET_RS = 2.8

# =============================================================================
# FAST SCRATCH EXIT (v3.3 FIX #2) - 8s, not 10s!
# =============================================================================
# Impulse scalps that work show green FAST
FAST_SCRATCH_TIME = 8             # Check at 8 seconds (was 10s - too generous!)
FAST_SCRATCH_MIN_PNL = 0.3        # ✓ Correct
FAST_SCRATCH_VOLUME_DROP = 0.7
FAST_SCRATCH_SPREAD_EXPAND = 1.3

# =============================================================================
# BREAKOUT SPEED REQUIREMENT (v3.3 FIX #3)
# =============================================================================
# Breakouts must be FAST, not polite crawls into resistance
BREAKOUT_SPEED_MULT = 1.3         # price_change_1s > avg_5s × 1.3 required

# =============================================================================
# VWAP AS FILTER
# =============================================================================
VWAP_TOLERANCE_PCT = 0.0025   # v3.4: Increased from 0.15% to 0.25%

# =============================================================================
# TIME STOPS
# =============================================================================
MAX_HOLD_SECONDS = 45         # v3.4: Increased from 35s to allow more time for move
TIME_STOP_FINAL = 55          # v3.4: Adjusted accordingly

# =============================================================================
# VOLUME PROXY SYSTEM (v3.3 - NO OPTION VOLUME!)
# =============================================================================
# Zerodha does NOT give reliable per-tick volume for options
# Use TICK INTENSITY as volume proxy instead
#
# Volume Accel Score = 40% Index impulse + 30% Tick intensity + 30% Order book
VOLUME_PROXY_INDEX_WEIGHT = 0.4
VOLUME_PROXY_TICK_WEIGHT = 0.3
VOLUME_PROXY_BOOK_WEIGHT = 0.3

# Tick intensity = tick_rate_1s / tick_rate_5s_avg
# v3.4: ADAPTIVE to regime AND time of day
MIN_TICK_INTENSITY_DEFAULT = 1.2      # Default threshold (morning)
MIN_TICK_INTENSITY_AFTERNOON = 1.1    # v3.4: Lower threshold after 1 PM
MIN_TICK_INTENSITY_VOL_EXPANSION = 1.15  # Open & close → many ticks anyway
MIN_TICK_INTENSITY_TREND = 1.25       # Mid-momentum needs stronger participation
MIN_TICK_INTENSITY_BREAKOUT = 1.25    # Breakout needs participation (Issue C)

# Alias for backward compatibility
MIN_TICK_INTENSITY = MIN_TICK_INTENSITY_DEFAULT

def get_tick_intensity_threshold(regime: 'MarketRegime') -> float:
    """Get tick intensity threshold based on market regime AND time of day"""
    from datetime import datetime
    now = datetime.now()
    
    # v3.4: Lower threshold in afternoon (after 1 PM)
    if now.hour >= 13:
        base_threshold = MIN_TICK_INTENSITY_AFTERNOON
    else:
        base_threshold = MIN_TICK_INTENSITY_DEFAULT
    
    # Regime-based adjustment
    if regime == MarketRegime.VOL_EXPANSION:
        return min(base_threshold, MIN_TICK_INTENSITY_VOL_EXPANSION)
    elif regime == MarketRegime.TREND_CONTINUATION:
        return max(base_threshold, MIN_TICK_INTENSITY_TREND)
    else:
        return base_threshold

# Pause Rules
CONSECUTIVE_SL_PAUSE_COUNT = 2
SL_PAUSE_WINDOW_MINUTES = 10
SCRATCH_PAUSE_COUNT = 7
PAUSE_WINDOW_MINUTES = 15
PAUSE_DURATION_MINUTES = 12
CONSECUTIVE_SL_PAUSE_MINUTES = 12

# Spread Filter
SPREAD_PERCENTILE = 40
MAX_SPREAD_PCT = 0.004

# EMA Filter
EMA_FAST = 9
EMA_SLOW = 21
EMA_REQUIRED = False
EMA_BIAS_ONLY = True
EMA_FLAT_THRESHOLD = 0.5

# Trading Windows (morning 9:20-10:45, afternoon 14:15-15:00)
TRADING_WINDOWS = [(9, 20, 10, 45), (14, 15, 15, 0)]
OPENING_SESSION_START = (9, 20)
OPENING_SESSION_END = (9, 30)

# Daily Limits
MAX_DAILY_TRADES = 25
MAX_DAILY_LOSS_PCT = 1.5
MAX_DAILY_PROFIT_PCT = 2.5
COOLDOWN_AFTER_LOSSES = 3
COOLDOWN_SECONDS = 120

# ATR Multipliers
DEFAULT_TARGET_ATR_MULT = 1.5
DEFAULT_SL_ATR_MULT = 0.75
MIN_TARGET_POINTS = 1.8
MAX_TARGET_POINTS = 3.5

# Legacy constants
FAST_RANGE_MULT = 1.25
FAST_VOLUME_MULT = 1.2
FAST_LOOKBACK_SECONDS = 5
RANGE_EXPANSION_PERCENTILE = 70
RANGE_LOOKBACK = 10
VOLUME_SPIKE_PERCENTILE = 65
VOLUME_LOOKBACK = 15


def is_trading_window() -> bool:
    """Check if current time is within trading windows (9:20-10:45 or 14:15-15:00)"""
    now = datetime.now()
    current_minutes = now.hour * 60 + now.minute
    for start_h, start_m, end_h, end_m in TRADING_WINDOWS:
        start_minutes = start_h * 60 + start_m
        end_minutes = end_h * 60 + end_m
        if start_minutes <= current_minutes <= end_minutes:
            return True
    return False


def is_opening_session() -> bool:
    """Check if in opening session (9:20-9:30) for expanded targets"""
    now = datetime.now()
    start_minutes = OPENING_SESSION_START[0] * 60 + OPENING_SESSION_START[1]
    end_minutes = OPENING_SESSION_END[0] * 60 + OPENING_SESSION_END[1]
    current_minutes = now.hour * 60 + now.minute
    return start_minutes <= current_minutes <= end_minutes


# Momentum Override (bypass EMA when strong momentum detected)
MOMENTUM_OVERRIDE_THRESHOLD = 8
MOMENTUM_OVERRIDE_TICK_INTENSITY = 1.3
MOMENTUM_OVERRIDE_VWAP_REQUIRED = True


def check_momentum_override(index_move_5s: float, tick_intensity: float, 
                           price_vs_vwap: float, is_ce: bool) -> Tuple[bool, str]:
    """Allow trading when index moves 8+ points in 5s with participation"""
    if abs(index_move_5s) < MOMENTUM_OVERRIDE_THRESHOLD:
        return False, f"Index move {index_move_5s:.1f} < {MOMENTUM_OVERRIDE_THRESHOLD}"
    if tick_intensity < MOMENTUM_OVERRIDE_TICK_INTENSITY:
        return False, f"Tick intensity {tick_intensity:.2f} < {MOMENTUM_OVERRIDE_TICK_INTENSITY}"
    if MOMENTUM_OVERRIDE_VWAP_REQUIRED:
        if is_ce and price_vs_vwap < -0.001:
            return False, "CE but price below VWAP"
        if not is_ce and price_vs_vwap > 0.001:
            return False, "PE but price above VWAP"
    if is_ce and index_move_5s < 0:
        return False, "CE but index moving down"
    if not is_ce and index_move_5s > 0:
        return False, "PE but index moving up"
    return True, f"Momentum override: {index_move_5s:.1f}pt move, tick={tick_intensity:.2f}"


def get_opening_adjusted_target2(base_target2: float) -> float:
    """Get adjusted TARGET_2 during opening session (adds bonus)"""
    if is_opening_session():
        return base_target2 + OPENING_TARGET_2_BONUS
    return base_target2


def get_structural_sl(entry_price: float, spread: float = 0.5, bid_cluster_low: float = 0.0) -> Tuple[float, float]:
    """Calculate structural SL: max(₹2.5, spread×2.2, bid_cluster_low), capped at ₹4"""
    sl_from_fixed = MIN_SL_RS
    sl_from_spread = spread * SL_SPREAD_MULT
    sl_from_cluster = 0.0
    if bid_cluster_low > 0 and bid_cluster_low < entry_price:
        sl_from_cluster = entry_price - bid_cluster_low
    sl_points = max(sl_from_fixed, sl_from_spread, sl_from_cluster)
    sl_points = min(sl_points, 4.0)
    sl_price = entry_price - sl_points
    
    return sl_price, sl_points


# Alias for backward compatibility
def get_fixed_sl(entry_price: float, spread: float = 0.5, is_call: bool = True) -> Tuple[float, float]:
    """Backward compatible wrapper for get_structural_sl"""
    return get_structural_sl(entry_price, spread)


def get_scale_out_targets(entry_price: float) -> Tuple[float, float, float]:
    """
    MICRO TARGETS (v3.2 FIX #3) - Expect re-entries, not runners
    
    Your entry is PRE-CONFIRMATION impulse → targets must match.
    Daily P&L comes from frequency + survival.
    
    - Target 1: +₹1.4 → exit 50% (was ₹1.8 - too far)
    - Target 2: +₹2.6 → exit remaining 50% (was ₹3.2 - too far)
    
    Returns: (target_1, target_2, final_target)
    """
    target_1 = entry_price + TARGET_1_RS  # +₹1.4
    target_2 = entry_price + TARGET_2_RS  # +₹2.6
    
    return target_1, target_2, target_2  # final_target = target_2


def get_fixed_rr_target(entry_price: float, sl_points: float) -> float:
    """
    Backward compatible - returns single target (target_2)
    Use get_scale_out_targets() for proper scale-out logic
    """
    _, _, final_target = get_scale_out_targets(entry_price)
    return final_target

# Simplified SL bounds for fixed approach
MIN_SL_POINTS = 1.0
MAX_SL_POINTS = 3.0  # Reduced for scalping

# TRAILING STOP Settings - Give room to breathe!
TRAILING_ACTIVATION_PCT = 0.6   # Activate trailing after 60% of target
TRAILING_STOP_PCT = 0.5         # Trail at 50% of profit
BREAKEVEN_ACTIVATION_PCT = 0.5  # Move to breakeven after 50% profit (give room!)

# =============================================================================
# RISK MANAGEMENT - HARD ENFORCED (Survival > Efficiency)
# =============================================================================
MAX_DAILY_LOSS = 4500         # 1.5% of 300000 = ₹4500 HARD KILL SWITCH
MAX_DAILY_TRADES_LIMIT = 30   # v3.4: Increased from 25 to 30 (earlier start)
MAX_CONSECUTIVE_LOSSES = 4    # Pause after 4 consecutive losses
MAX_POSITIONS = 1             # Only 1 position at a time (FOCUS!)

# Position Sizing - CONSERVATIVE FOR SCALPING
# "Survival > efficiency" - Options can spike 30%+ in seconds
ACCOUNT_CAPITAL = 300000      # Capital
RISK_PER_TRADE_PCT = 0.25     # Risk only 0.25% per trade (₹750 max loss) - HALVED!
MAX_POSITION_SIZE_PCT = 20.0  # Max 20% of capital (was 60% - DANGEROUS!)

# Charges (Zerodha)
BROKERAGE_PER_TRADE = 40
GST_RATE = 0.18
EXCHANGE_CHARGES = 5
STT_RATE = 0.0005

# SLIPPAGE MODEL (Professional addition)
# Abort trade if expected move < (fees + slippage buffer)
EXPECTED_SLIPPAGE_PCT = 0.002    # 0.2% expected slippage
WORST_CASE_SLIPPAGE_PCT = 0.003  # 0.3% worst case (for EV calculation) - reduced for paper trading
SPREAD_EXPANSION_BUFFER = 0.001  # 0.1% buffer for spread widening on exit

def calculate_min_expected_move(entry_price: float, lot_size: int, num_lots: int) -> float:
    """
    Calculate minimum required price move to be profitable after all costs.
    Abort trade if expected move < this threshold (negative EV).
    """
    quantity = lot_size * num_lots
    position_value = entry_price * quantity
    
    # Fixed costs
    brokerage = BROKERAGE_PER_TRADE * 2  # Buy + Sell
    gst = brokerage * GST_RATE
    exchange = EXCHANGE_CHARGES * 2
    stt = position_value * STT_RATE
    fixed_costs = brokerage + gst + exchange + stt
    
    # Variable costs (slippage + spread expansion)
    slippage_cost = position_value * WORST_CASE_SLIPPAGE_PCT
    spread_cost = position_value * SPREAD_EXPANSION_BUFFER
    variable_costs = slippage_cost + spread_cost
    
    total_costs = fixed_costs + variable_costs
    
    # Minimum move in Rs per share
    min_move_per_share = total_costs / quantity
    
    return min_move_per_share

# RSI Settings
RSI_PERIOD = 5                # Very fast RSI
RSI_OVERSOLD = 20             # More extreme
RSI_OVERBOUGHT = 80

# =============================================================================
# ENTRY TIMING - FAST IMPULSE DETECTION
# =============================================================================
MIN_CONFIDENCE = 0.60         # Lower confidence OK with fast impulse
MIN_TRADE_INTERVAL = 0        # NO COOLDOWN for entries
MIN_MOMENTUM_FOR_ENTRY = 1.5  # Index must move 1.5+ points (reduced from 2)

# MOMENTUM CONFIRMATION - FASTER FOR SCALPING
# "0.25% is a TREND move, not a scalp trigger" (0.25% NIFTY ≈ 55 points)
MIN_CONSECUTIVE_TICKS_SAME_DIR = 2  # Need 2 consecutive ticks (was 3 - too slow)
MIN_PRICE_MOVE_FOR_ENTRY = 0.06     # 0.06% (was 0.25% - WAY too big for scalping)

# Volatility Regime Thresholds
ATR_LOOKBACK = 20             # Periods for ATR calculation
AVG_ATR_LOOKBACK = 100        # Periods for average ATR (regime detection)

# VWAP Settings
VWAP_BAND_MULTIPLIER = 1.0    # Standard deviation multiplier for bands


class OrderStatus(Enum):
    PENDING = "PENDING"
    PLACED = "PLACED"
    OPEN = "OPEN"
    COMPLETE = "COMPLETE"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class OrderType(Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


class TransactionType(Enum):
    BUY = "BUY"
    SELL = "SELL"


class ScalpPattern(Enum):
    """
    Entry patterns for MFT scalping - SIMPLIFIED for professional approach
    
    ACTIVE (aligned with volatility expansion + institutional flow):
    - MOMENTUM_RIDE: Primary strategy
    - BREAKOUT: Secondary strategy
    
    DISABLED (mean-reversion - low expectancy in options scalping):
    - RSI_REVERSAL: DISABLED
    - ZONE_BOUNCE: DISABLED  
    - VWAP_REVERSION: DISABLED
    """
    MOMENTUM_RIDE = "MOMENTUM_RIDE"    # Primary: Follow strong momentum
    BREAKOUT = "BREAKOUT"              # Secondary: Volatility breakouts
    # DISABLED strategies below (kept for reference)
    RSI_REVERSAL = "RSI_REVERSAL"      # DISABLED - mean-reversion
    ZONE_BOUNCE = "ZONE_BOUNCE"        # DISABLED - mean-reversion
    VWAP_REVERSION = "VWAP_REVERSION"  # DISABLED - mean-reversion
    PULLBACK = "PULLBACK"              # DISABLED - trend continuation


# Position Sizing Calculator - RISK-FIRST APPROACH
def calculate_position_size(entry_price: float, stop_loss_price: float, 
                            lot_size: int, capital: float = ACCOUNT_CAPITAL,
                            risk_pct: float = RISK_PER_TRADE_PCT) -> int:
    """
    Calculate position size - RISK-FIRST (Professional approach)
    
    CRITICAL: Risk limit is NON-NEGOTIABLE. Capital limit is secondary.
    Always use MIN of the two to prevent blowups on volatility spikes.
    
    Returns number of lots to trade.
    """
    # Method 1: Risk-based sizing (PRIMARY - non-negotiable)
    risk_amount = capital * (risk_pct / 100)  # Max ₹1,500 risk per trade
    risk_per_share = abs(entry_price - stop_loss_price)
    
    if risk_per_share > 0:
        shares = risk_amount / risk_per_share
        lots_by_risk = int(shares / lot_size)
    else:
        lots_by_risk = 1
    
    # Method 2: Capital allocation sizing (SECONDARY)
    max_capital = capital * (MAX_POSITION_SIZE_PCT / 100)
    position_value_per_lot = entry_price * lot_size
    lots_by_capital = int(max_capital / position_value_per_lot) if position_value_per_lot > 0 else 1
    
    # CRITICAL FIX: Use MIN not MAX! Risk limit is non-negotiable.
    # Using MAX would blow up on volatility spikes.
    lots = min(lots_by_risk, lots_by_capital)
    
    # Bounds: Min 1 lot, Max 20 lots
    return max(1, min(lots, 20))


# =============================================================================
# ORDER MANAGEMENT SYSTEM (OMS)
# =============================================================================

@dataclass
class Order:
    """Individual order in the OMS"""
    order_id: str
    symbol: str
    exchange: str
    transaction_type: TransactionType
    order_type: OrderType
    quantity: int
    price: float = 0.0
    trigger_price: float = 0.0
    status: OrderStatus = OrderStatus.PENDING
    placed_time: float = 0.0
    filled_time: float = 0.0
    filled_price: float = 0.0
    filled_quantity: int = 0
    rejection_reason: str = ""
    broker_order_id: str = ""
    
    def to_dict(self) -> Dict:
        return {
            'order_id': self.order_id,
            'symbol': self.symbol,
            'exchange': self.exchange,
            'transaction_type': self.transaction_type.value,
            'order_type': self.order_type.value,
            'quantity': self.quantity,
            'price': self.price,
            'status': self.status.value,
            'placed_time': self.placed_time,
            'filled_time': self.filled_time,
            'filled_price': self.filled_price,
            'filled_quantity': self.filled_quantity
        }


@dataclass
class Position:
    """Active position in the OMS with trailing stop support"""
    position_id: str
    symbol: str
    index: str
    strike: int
    option_type: str
    entry_order_id: str
    quantity: int
    entry_price: float
    entry_time: float
    index_entry_price: float = 0.0  # Index spot price at entry
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    target_price: float = 0.0
    stop_loss_price: float = 0.0
    initial_stop_loss: float = 0.0  # Original SL (never changes)
    trailing_stop_active: bool = False  # Is trailing stop activated?
    highest_price: float = 0.0  # Highest price since entry (for trailing)
    pattern: str = ""
    status: str = "OPEN"
    exit_order_id: str = ""
    exit_price: float = 0.0
    exit_time: float = 0.0
    realized_pnl: float = 0.0
    charges: float = 0.0
    net_pnl: float = 0.0
    exit_reason: str = ""
    # ATR info for dynamic management
    entry_atr: float = 0.0
    volatility_regime: int = 1
    
    # Diagnostic fields for post-trade analysis
    tick_intensity_at_entry: float = 0.0
    spread_at_entry: float = 0.0
    index_1s_delta_at_entry: float = 0.0
    time_to_first_profit: float = 0.0
    max_profit_time: float = 0.0
    
    # Entry quality fields (v3.4 FIX - these were missing!)
    entry_momentum: float = 0.0
    entry_ema_alignment: bool = False
    entry_consecutive_ticks: int = 0
    entry_index_vs_vwap: str = ""
    entry_option_vs_vwap: str = ""
    regime: str = ""
    trade_quality_score: float = 0.0
    range_percentile: float = 0.0
    volume_percentile: float = 0.0
    spread_percentile: float = 0.0
    index_trend_strength: float = 0.0
    
    def to_dict(self) -> Dict:
        # Calculate lot size based on index
        lot_size = INDICES.get(self.index, {}).get('lot_size', 75)
        num_lots = self.quantity // lot_size if lot_size > 0 else 1
        volatility_names = {0: "LOW", 1: "NORMAL", 2: "HIGH", 3: "EXTREME"}
        
        return {
            'position_id': self.position_id,
            'symbol': self.symbol,
            'index': self.index,
            'strike': self.strike,
            'option_type': self.option_type,
            'quantity': self.quantity,
            'lot_size': lot_size,
            'num_lots': num_lots,
            'entry_price': self.entry_price,
            'entry_time': datetime.fromtimestamp(self.entry_time).isoformat() if self.entry_time else None,
            'index_entry_price': self.index_entry_price,
            'current_price': self.current_price,
            'highest_price': self.highest_price,
            'unrealized_pnl': round(self.unrealized_pnl, 2),
            'target_price': self.target_price,
            'stop_loss_price': self.stop_loss_price,
            'initial_stop_loss': self.initial_stop_loss,
            'trailing_stop_active': self.trailing_stop_active,
            'pattern': self.pattern,
            'status': self.status,
            'exit_price': self.exit_price,
            'realized_pnl': round(self.realized_pnl, 2),
            'charges': round(self.charges, 2),
            'net_pnl': round(self.net_pnl, 2),
            'exit_reason': self.exit_reason,
            'entry_atr': round(self.entry_atr, 2),
            'volatility': volatility_names.get(self.volatility_regime, "NORMAL"),
            # v3.3.1: Diagnostic fields for post-trade analysis
            'tick_intensity_at_entry': round(self.tick_intensity_at_entry, 2),
            'spread_at_entry': round(self.spread_at_entry, 2),
            'index_1s_delta_at_entry': round(self.index_1s_delta_at_entry, 4),
            'time_to_first_profit': round(self.time_to_first_profit, 1),
            'max_profit_time': round(self.max_profit_time, 1)
        }


class OrderManagementSystem:
    """
    Production-grade OMS for tracking orders and positions.
    
    Features:
    - Order lifecycle management
    - Position tracking with real-time P&L
    - Paper trading simulation
    - Trade history and analytics
    """
    
    def __init__(self, paper_trading: bool = True):
        self.paper_trading = paper_trading
        self._lock = threading.RLock()
        
        # Order tracking
        self.orders: Dict[str, Order] = {}
        self.order_counter = 0
        
        # Position tracking
        self.positions: Dict[str, Position] = {}
        self.position_counter = 0
        
        # Trade history
        self.closed_positions: List[Position] = []
        
        # Analytics
        self.total_orders = 0
        self.total_fills = 0
        self.total_trades = 0
        self.total_pnl = 0.0
        self.winning_trades = 0
        self.losing_trades = 0
        
        logger.info(f"OMS initialized: {'PAPER TRADING' if paper_trading else 'LIVE TRADING'}")
    
    def create_order(self, symbol: str, exchange: str, transaction_type: TransactionType,
                     quantity: int, order_type: OrderType = OrderType.MARKET,
                     price: float = 0.0) -> Order:
        """Create a new order"""
        with self._lock:
            self.order_counter += 1
            order_id = f"ORD_{int(time.time()*1000)}_{self.order_counter}"
            
            order = Order(
                order_id=order_id,
                symbol=symbol,
                exchange=exchange,
                transaction_type=transaction_type,
                order_type=order_type,
                quantity=quantity,
                price=price,
                placed_time=time.time()
            )
            
            self.orders[order_id] = order
            self.total_orders += 1
            
            logger.info(f"OMS: Created {order_id} - {transaction_type.value} {quantity} {symbol}")
            
            return order
    
    def place_order(self, order: Order, market_price: float = 0.0) -> bool:
        """
        Place order (paper trading simulates fill, live sends to broker)
        """
        with self._lock:
            if self.paper_trading:
                return self._simulate_fill(order, market_price)
            else:
                # TODO: Integrate with Kite Connect
                order.status = OrderStatus.PLACED
                return True
    
    def _simulate_fill(self, order: Order, market_price: float) -> bool:
        """Simulate order fill for paper trading"""
        # Add realistic slippage (0.05-0.15 Rs)
        slippage = np.random.uniform(0.05, 0.15)
        
        if order.transaction_type == TransactionType.BUY:
            fill_price = market_price + slippage  # Buy at slightly higher price
        else:
            fill_price = market_price - slippage  # Sell at slightly lower price
        
        # Simulate small delay (5-20ms)
        time.sleep(np.random.uniform(0.005, 0.02))
        
        order.status = OrderStatus.COMPLETE
        order.filled_time = time.time()
        order.filled_price = round(fill_price, 2)
        order.filled_quantity = order.quantity
        order.broker_order_id = f"SIM_{order.order_id}"
        
        self.total_fills += 1
        
        logger.info(f"OMS: FILLED {order.order_id} @ {order.filled_price} (slippage: {slippage:.2f})")
        
        return True
    
    def open_position(self, order: Order, index: str, strike: int, option_type: str,
                      pattern: str, target: float, stop_loss: float, 
                      index_entry_price: float = 0.0,
                      entry_atr: float = 0.0, volatility_regime: int = 1,
                      tick_intensity: float = 0.0,
                      spread_at_entry: float = 0.0,
                      index_1s_delta: float = 0.0,
                      # v3.4: Entry quality fields
                      entry_momentum: float = 0.0,
                      entry_ema_alignment: bool = False,
                      entry_consecutive_ticks: int = 0,
                      entry_index_vs_vwap: str = "",
                      entry_option_vs_vwap: str = "",
                      regime: str = "",
                      trade_quality_score: float = 0.0) -> Position:
        """Create position from filled order with ATR-based dynamic targets"""
        with self._lock:
            self.position_counter += 1
            position_id = f"POS_{int(time.time()*1000)}_{self.position_counter}"
            
            position = Position(
                position_id=position_id,
                symbol=order.symbol,
                index=index,
                strike=strike,
                option_type=option_type,
                entry_order_id=order.order_id,
                quantity=order.filled_quantity,
                entry_price=order.filled_price,
                entry_time=order.filled_time,
                index_entry_price=index_entry_price,
                current_price=order.filled_price,
                highest_price=order.filled_price,
                target_price=target,
                stop_loss_price=stop_loss,
                initial_stop_loss=stop_loss,
                trailing_stop_active=False,
                pattern=pattern,
                entry_atr=entry_atr,
                volatility_regime=volatility_regime,
                tick_intensity_at_entry=tick_intensity,
                spread_at_entry=spread_at_entry,
                index_1s_delta_at_entry=index_1s_delta,
                time_to_first_profit=-1.0,
                max_profit_time=0.0,
                # v3.4: Entry quality fields
                entry_momentum=entry_momentum,
                entry_ema_alignment=entry_ema_alignment,
                entry_consecutive_ticks=entry_consecutive_ticks,
                entry_index_vs_vwap=entry_index_vs_vwap,
                entry_option_vs_vwap=entry_option_vs_vwap,
                regime=regime,
                trade_quality_score=trade_quality_score
            )
            
            self.positions[position_id] = position
            self.total_trades += 1
            
            volatility_names = {0: "LOW", 1: "NORMAL", 2: "HIGH", 3: "EXTREME"}
            logger.info(
                f"OMS: POSITION OPEN {position_id} - {order.symbol} @ {order.filled_price} | "
                f"Target: {target:.2f} | SL: {stop_loss:.2f} | "
                f"ATR: {entry_atr:.2f} | Vol: {volatility_names.get(volatility_regime, 'NORMAL')}"
            )
            
            return position
    
    def update_position_price(self, position_id: str, current_price: float) -> None:
        """Update position with current market price and diagnostic tracking"""
        with self._lock:
            if position_id not in self.positions:
                return
            
            position = self.positions[position_id]
            old_price = position.current_price
            position.current_price = current_price
            position.unrealized_pnl = (current_price - position.entry_price) * position.quantity
            
            # v3.3.1: Track time_to_first_profit (+₹0.3)
            profit_points = current_price - position.entry_price
            if position.time_to_first_profit < 0 and profit_points >= 0.3:
                # First time reaching +₹0.3
                position.time_to_first_profit = time.time() - position.entry_time
            
            # Track max_profit_time (when highest price was reached)
            if current_price > position.highest_price:
                position.highest_price = current_price
                position.max_profit_time = time.time() - position.entry_time
    
    def close_position(self, position_id: str, exit_price: float, reason: str) -> Optional[Position]:
        """Close position and calculate final P&L"""
        with self._lock:
            if position_id not in self.positions:
                return None
            
            position = self.positions[position_id]
            
            # Create exit order
            exit_order = self.create_order(
                symbol=position.symbol,
                exchange="NFO",
                transaction_type=TransactionType.SELL,
                quantity=position.quantity,
                order_type=OrderType.MARKET
            )
            
            # Simulate fill
            self._simulate_fill(exit_order, exit_price)
            
            # Update position
            position.exit_order_id = exit_order.order_id
            position.exit_price = exit_order.filled_price
            position.exit_time = exit_order.filled_time
            position.exit_reason = reason
            position.status = "CLOSED"
            
            # Calculate P&L
            gross_pnl = (position.exit_price - position.entry_price) * position.quantity
            
            # Calculate charges
            entry_value = position.entry_price * position.quantity
            exit_value = position.exit_price * position.quantity
            brokerage = BROKERAGE_PER_TRADE
            gst = brokerage * GST_RATE
            stt = exit_value * STT_RATE
            charges = brokerage + gst + stt + EXCHANGE_CHARGES
            
            position.realized_pnl = gross_pnl
            position.charges = round(charges, 2)
            position.net_pnl = round(gross_pnl - charges, 2)
            
            # Update analytics
            self.total_pnl += position.net_pnl
            if position.net_pnl > 0:
                self.winning_trades += 1
            else:
                self.losing_trades += 1
            
            # Move to history
            del self.positions[position_id]
            self.closed_positions.append(position)
            
            logger.info(
                f"OMS: POSITION CLOSED {position_id} - {reason} | "
                f"Gross: ₹{gross_pnl:.0f} | Charges: ₹{charges:.0f} | Net: ₹{position.net_pnl:.0f}"
            )
            
            # Save trade to database for persistence
            try:
                from trade_persistence import save_trade_sync
                save_trade_sync(position.to_dict())
            except Exception as e:
                logger.debug(f"Could not persist trade (DB may not be available): {e}")
            
            return position
    
    def get_open_positions(self) -> List[Dict]:
        """Get all open positions"""
        with self._lock:
            return [p.to_dict() for p in self.positions.values()]
    
    def get_analytics(self) -> Dict:
        """Get trading analytics"""
        with self._lock:
            total = self.winning_trades + self.losing_trades
            win_rate = (self.winning_trades / total * 100) if total > 0 else 0
            
            return {
                'total_orders': self.total_orders,
                'total_fills': self.total_fills,
                'total_trades': total,
                'winning_trades': self.winning_trades,
                'losing_trades': self.losing_trades,
                'win_rate': round(win_rate, 1),
                'total_pnl': round(self.total_pnl, 2),
                'open_positions': len(self.positions),
                'mode': 'PAPER' if self.paper_trading else 'LIVE'
            }


# =============================================================================
# TECHNICAL ENGINE (Numba-accelerated)
# =============================================================================

class TechnicalEngine:
    """
    Fast technical analysis with Numba JIT compilation
    
    Indicators calculated:
    - VWAP + Standard Deviation Bands
    - RSI (Relative Strength Index)
    - EMA (Fast 5, Slow 13)
    - Support/Resistance (percentile + swing points)
    - Momentum (rate of change)
    """
    
    def __init__(self, symbol: str, max_history: int = 500):
        self.symbol = symbol
        self._lock = threading.RLock()
        
        # Use numpy arrays for Numba compatibility
        self._prices = np.zeros(max_history, dtype=np.float64)
        self._highs = np.zeros(max_history, dtype=np.float64)
        self._lows = np.zeros(max_history, dtype=np.float64)
        self._volumes = np.ones(max_history, dtype=np.float64)
        self._count = 0
        self._max = max_history
        
        # Cached indicator values
        self._vwap = 0.0
        self._vwap_lower = 0.0
        self._vwap_upper = 0.0
        self._rsi = 50.0
        self._ema_fast = 0.0
        self._ema_slow = 0.0
        self._support = 0.0
        self._resistance = 0.0
        self._pivot = 0.0
        self._r1 = 0.0
        self._s1 = 0.0
        self._momentum = 0.0
        
        # ATR and Volatility (for dynamic targets)
        self._atr = 1.0
        self._avg_atr = 1.0
        self._volatility_regime = 1  # 0=LOW, 1=NORMAL, 2=HIGH, 3=EXTREME
        self._atr_history = deque(maxlen=AVG_ATR_LOOKBACK)
        
        # MOMENTUM CONFIRMATION - Track consecutive ticks
        self._last_prices = deque(maxlen=10)  # Last 10 prices
        self._consecutive_up = 0
        self._consecutive_down = 0
        self._recent_move_pct = 0.0  # % move in last N ticks
        
        # TWO-STAGE ENTRY DETECTION (v3.1)
        self._fast_prices = deque(maxlen=50)  # Last 50 ticks (~5 seconds)
        self._fast_timestamps = deque(maxlen=50)  # Timestamps for fast lookback
        self._fast_range = 0.0       # Current 1s range
        self._fast_avg_range = 0.0   # Last 5s avg range
        self._fast_impulse = False   # Fast impulse detected (legacy)
        self._fast_volume_spike = False  # Fast volume spike
        
        # Stage 1: Early trigger
        self._early_trigger = False  # Early trigger fired?
        self._trigger_time = 0.0     # When trigger fired
        self._price_change_1s = 0.0  # Directional price change in 1s
        self._avg_change_5s = 0.1    # Average change in 5s window
        self._last_tick_up = False   # Last tick was up
        self._last_tick_down = False # Last tick was down
        
        # Stage 2: Confirmation
        self._confirmed = False      # Confirmation received?
        self._spread_at_trigger = 0.0  # Spread when trigger fired
        
        # TICK INTENSITY (v3.3 - Volume proxy)
        self._tick_count_1s = 0       # Ticks in last 1 second
        self._tick_count_5s = 0       # Ticks in last 5 seconds
        self._tick_intensity = 1.0    # tick_rate_1s / tick_rate_5s_avg
        
        # CHATGPT SCALPING INDICATORS
        self._ema_9 = 0.0            # Fast EMA for trend
        self._ema_21 = 0.0           # Slow EMA for trend confirmation
        self._range_expansion = 0.0  # Current range vs avg ratio (slow)
        self._volume_spike = 0.0     # Current volume vs avg ratio (slow)
        self._prev_candle_high = 0.0 # For breakout trigger
        self._prev_candle_low = 0.0  # For breakout trigger
        self._entry_candle_range = 0.0  # Legacy - not used in fixed SL
        
        # Track high/low for current bar (for pivot calculation)
        self._current_high = 0.0
        self._current_low = float('inf')
        
        # TIME-BASED candle tracking (v3.3.2)
        self._candle_start_time = time.time()
        self._candle_interval = 60  # 1-minute candles
        self._warmup_complete = False
        self._warmup_ticks_required = 50   # v3.4: Reduced from 100 to 50 for faster start
    
    def add_tick(self, price: float, volume: int = 1) -> None:
        """Add tick and recalculate (thread-safe)"""
        with self._lock:
            idx = self._count % self._max
            self._prices[idx] = price
            self._volumes[idx] = max(volume, 1)
            
            # Track high/low
            self._current_high = max(self._current_high, price) if self._current_high > 0 else price
            self._current_low = min(self._current_low, price) if self._current_low < float('inf') else price
            
            self._highs[idx] = self._current_high
            self._lows[idx] = self._current_low
            
            # MOMENTUM CONFIRMATION: Track consecutive price direction
            if self._last_prices:
                last_price = self._last_prices[-1]
                if price > last_price + 0.05:  # Up tick (min 0.05 Rs)
                    self._consecutive_up += 1
                    self._consecutive_down = 0
                elif price < last_price - 0.05:  # Down tick
                    self._consecutive_down += 1
                    self._consecutive_up = 0
                # else: unchanged, keep current counts
                
                # Calculate recent move % (last 5 ticks)
                if len(self._last_prices) >= 5:
                    old_price = self._last_prices[-5]
                    if old_price > 0:
                        self._recent_move_pct = (price - old_price) / old_price * 100
            
            self._last_prices.append(price)
            self._count += 1
            
            # FAST IMPULSE TRACKING (1s-5s window)
            now = time.time()
            self._fast_prices.append(price)
            self._fast_timestamps.append(now)
            self._update_fast_impulse(price, now)
            
            # TIME-BASED candle reset (v3.3.2) - every 60 seconds
            if now - self._candle_start_time >= self._candle_interval:
                self._current_high = price
                self._current_low = price
                self._candle_start_time = now
            
            # Check warmup status
            if not self._warmup_complete and self._count >= self._warmup_ticks_required:
                self._warmup_complete = True
            
            if self._count >= 5:
                self._recalculate()
    
    def _update_fast_impulse(self, price: float, now: float) -> None:
        """
        TWO-STAGE ENTRY DETECTION (v3.1)
        
        STAGE 1: EARLY TRIGGER (get in BEFORE crowd)
        - Price change 1s > 5s avg × 1.25 (LOWER threshold)
        - Volume 1s > 5s avg × 1.2 (LOWER threshold)
        - NO momentum requirement here
        
        STAGE 2: CONFIRMATION (set flag for 0.5s later check)
        - Last tick same direction
        - Spread stable
        """
        one_sec_ago = now - 1.0
        five_sec_ago = now - 5.0
        
        recent_1s = [(p, t) for p, t in zip(self._fast_prices, self._fast_timestamps) if t >= one_sec_ago]
        recent_5s = [(p, t) for p, t in zip(self._fast_prices, self._fast_timestamps) if t >= five_sec_ago]
        
        # TICK INTENSITY (v3.3 - Volume proxy)
        self._tick_count_1s = len(recent_1s)
        self._tick_count_5s = len(recent_5s)
        
        # tick_intensity = tick_rate_1s / tick_rate_5s_avg
        tick_rate_1s = self._tick_count_1s  # ticks per second
        tick_rate_5s_avg = self._tick_count_5s / 5.0 if self._tick_count_5s > 0 else 1.0
        self._tick_intensity = tick_rate_1s / tick_rate_5s_avg if tick_rate_5s_avg > 0 else 1.0
        
        # Calculate 1s price change
        if len(recent_1s) >= 2:
            prices_1s = [p for p, _ in recent_1s]
            self._fast_range = max(prices_1s) - min(prices_1s)
            self._price_change_1s = prices_1s[-1] - prices_1s[0]  # Directional change
        else:
            self._fast_range = 0
            self._price_change_1s = 0
        
        # Calculate 5s average change
        if len(recent_5s) >= 5:
            prices_5s = [p for p, _ in recent_5s]
            # Average absolute change per second in 5s window
            total_range_5s = max(prices_5s) - min(prices_5s)
            self._fast_avg_range = total_range_5s / 5
            self._avg_change_5s = abs(prices_5s[-1] - prices_5s[0]) / 5
        else:
            self._fast_avg_range = self._fast_range if self._fast_range > 0 else 0.1
            self._avg_change_5s = abs(self._price_change_1s) if self._price_change_1s != 0 else 0.1
        
        # STAGE 1: EARLY TRIGGER (v3.1 - lower thresholds, get in early)
        # Price change 1s > 5s avg × 1.25
        price_trigger = abs(self._price_change_1s) > self._avg_change_5s * EARLY_TRIGGER_PRICE_MULT
        
        # Track direction for confirmation
        self._last_tick_up = self._price_change_1s > 0.05  # Positive change
        self._last_tick_down = self._price_change_1s < -0.05  # Negative change
        
        # Early trigger (STAGE 1) - lower threshold to enter BEFORE crowd
        self._early_trigger = price_trigger
        
        # Legacy fast impulse (for backward compatibility)
        self._fast_impulse = self._early_trigger
        
        # Store trigger time for confirmation delay
        if self._early_trigger:
            self._trigger_time = now
    
    def _recalculate(self) -> None:
        """Recalculate all indicators using Numba functions"""
        n = min(self._count, self._max)
        
        # Get properly ordered arrays
        if self._count <= self._max:
            prices = self._prices[:n]
            volumes = self._volumes[:n]
            highs = self._highs[:n]
            lows = self._lows[:n]
        else:
            offset = self._count % self._max
            prices = np.concatenate([self._prices[offset:], self._prices[:offset]])
            volumes = np.concatenate([self._volumes[offset:], self._volumes[:offset]])
            highs = np.concatenate([self._highs[offset:], self._highs[:offset]])
            lows = np.concatenate([self._lows[offset:], self._lows[:offset]])
        
        # Calculate all indicators using JIT functions
        self._vwap = calc_vwap_fast(prices, volumes)
        self._vwap_lower, self._vwap_upper = calc_vwap_bands_fast(prices, volumes, self._vwap)
        self._rsi = calc_rsi_fast(prices, RSI_PERIOD)
        self._ema_fast = calc_ema_fast(prices, 5)
        self._ema_slow = calc_ema_fast(prices, 13)
        self._momentum = calc_momentum_fast(prices, 3)  # Faster momentum (3 period)
        self._support, self._resistance = find_support_resistance_fast(prices)
        self._pivot, self._s1, _, self._r1, _ = find_pivot_sr_fast(highs, lows, prices)
        
        # Calculate ATR and volatility regime (for dynamic targets)
        self._atr = calc_atr_fast(highs, lows, prices, ATR_LOOKBACK)
        self._atr_history.append(self._atr)
        
        # CHATGPT SCALPING INDICATORS
        # EMA 9 and EMA 21 for trend direction
        self._ema_9 = calc_ema_fast(prices, EMA_FAST)
        self._ema_21 = calc_ema_fast(prices, EMA_SLOW)
        
        # Range expansion detection (core edge)
        if n >= RANGE_LOOKBACK + 1:
            # Calculate candle ranges (high - low)
            ranges = highs - lows
            current_range = ranges[-1] if n > 0 else 0
            avg_range = np.mean(ranges[-RANGE_LOOKBACK-1:-1]) if n > RANGE_LOOKBACK else np.mean(ranges)
            self._range_expansion = current_range / avg_range if avg_range > 0 else 1.0
            
            # Store previous candle high/low for breakout trigger
            if n >= 2:
                self._prev_candle_high = highs[-2]
                self._prev_candle_low = lows[-2]
                self._entry_candle_range = ranges[-1]
        
        # Volume spike detection
        if n >= VOLUME_LOOKBACK + 1:
            current_vol = volumes[-1]
            avg_vol = np.mean(volumes[-VOLUME_LOOKBACK-1:-1]) if n > VOLUME_LOOKBACK else np.mean(volumes)
            self._volume_spike = current_vol / avg_vol if avg_vol > 0 else 1.0
        
        if len(self._atr_history) > 10:
            self._avg_atr = sum(self._atr_history) / len(self._atr_history)
            self._volatility_regime = calc_volatility_regime(self._atr, self._avg_atr)
    
    @property
    def last_price(self) -> float:
        with self._lock:
            if self._count == 0:
                return 0.0
            idx = (self._count - 1) % self._max
            return self._prices[idx]
    
    @property
    def tick_count(self) -> int:
        """Total ticks received"""
        with self._lock:
            return self._count
    
    @property
    def warmup_complete(self) -> bool:
        """True when enough data collected for reliable indicators"""
        with self._lock:
            return self._warmup_complete
    
    @property
    def warmup_progress(self) -> float:
        """Warmup progress 0.0 to 1.0"""
        with self._lock:
            return min(1.0, self._count / self._warmup_ticks_required)
    
    @property
    def vwap(self) -> float:
        with self._lock:
            return round(self._vwap, 2)
    
    @property
    def vwap_lower(self) -> float:
        with self._lock:
            return round(self._vwap_lower, 2)
    
    @property
    def vwap_upper(self) -> float:
        with self._lock:
            return round(self._vwap_upper, 2)
    
    @property
    def atr(self) -> float:
        with self._lock:
            return round(self._atr, 2)
    
    @property
    def avg_atr(self) -> float:
        with self._lock:
            return round(self._avg_atr, 2)
    
    @property
    def volatility_regime(self) -> int:
        """0=LOW, 1=NORMAL, 2=HIGH, 3=EXTREME"""
        with self._lock:
            return self._volatility_regime
    
    @property
    def volatility_regime_name(self) -> str:
        """Human readable volatility regime"""
        names = {0: "LOW", 1: "NORMAL", 2: "HIGH", 3: "EXTREME"}
        with self._lock:
            return names.get(self._volatility_regime, "NORMAL")
    
    @property
    def consecutive_up(self) -> int:
        """Number of consecutive up ticks"""
        with self._lock:
            return self._consecutive_up
    
    @property
    def consecutive_down(self) -> int:
        """Number of consecutive down ticks"""
        with self._lock:
            return self._consecutive_down
    
    @property
    def recent_move_pct(self) -> float:
        """Recent price move in % (last 5 ticks)"""
        with self._lock:
            return round(self._recent_move_pct, 3)
    
    @property
    def is_momentum_confirmed_up(self) -> bool:
        """True if momentum is confirmed UP (3+ consecutive up ticks)"""
        with self._lock:
            return self._consecutive_up >= MIN_CONSECUTIVE_TICKS_SAME_DIR and self._recent_move_pct >= MIN_PRICE_MOVE_FOR_ENTRY
    
    @property
    def is_momentum_confirmed_down(self) -> bool:
        """True if momentum is confirmed DOWN (3+ consecutive down ticks)"""
        with self._lock:
            return self._consecutive_down >= MIN_CONSECUTIVE_TICKS_SAME_DIR and self._recent_move_pct <= -MIN_PRICE_MOVE_FOR_ENTRY
    
    @property
    def rsi(self) -> float:
        with self._lock:
            return round(self._rsi, 1)
    
    @property
    def ema_fast(self) -> float:
        with self._lock:
            return round(self._ema_fast, 2)
    
    @property
    def ema_slow(self) -> float:
        with self._lock:
            return round(self._ema_slow, 2)
    
    @property
    def support(self) -> float:
        with self._lock:
            return round(self._support, 2)
    
    @property
    def resistance(self) -> float:
        with self._lock:
            return round(self._resistance, 2)
    
    @property
    def pivot(self) -> float:
        with self._lock:
            return round(self._pivot, 2)
    
    @property
    def r1(self) -> float:
        with self._lock:
            return round(self._r1, 2)
    
    @property
    def s1(self) -> float:
        with self._lock:
            return round(self._s1, 2)
    
    @property
    def momentum(self) -> float:
        with self._lock:
            return round(self._momentum, 2)
    
    # CHATGPT SCALPING PROPERTIES
    @property
    def ema_9(self) -> float:
        """EMA 9 for fast trend"""
        with self._lock:
            return round(self._ema_9, 2)
    
    @property
    def ema_21(self) -> float:
        """EMA 21 for slow trend confirmation"""
        with self._lock:
            return round(self._ema_21, 2)
    
    @property
    def is_ema_bullish(self) -> bool:
        """True if EMA 9 > EMA 21 (bullish trend)"""
        with self._lock:
            return self._ema_9 > self._ema_21
    
    @property
    def is_ema_bearish(self) -> bool:
        """True if EMA 9 < EMA 21 (bearish trend)"""
        with self._lock:
            return self._ema_9 < self._ema_21
    
    @property
    def range_expansion(self) -> float:
        """Current range vs avg ratio (slow - 20 candle percentile)"""
        with self._lock:
            return round(self._range_expansion, 2)
    
    @property
    def has_early_trigger(self) -> bool:
        """STAGE 1: Early trigger (get in BEFORE crowd) - v3.1"""
        with self._lock:
            return self._early_trigger
    
    @property
    def has_fast_impulse(self) -> bool:
        """Legacy: True if early trigger fired (alias for backward compat)"""
        with self._lock:
            return self._early_trigger
    
    @property
    def trigger_direction(self) -> str:
        """Direction of early trigger: 'UP', 'DOWN', or 'NONE'"""
        with self._lock:
            if self._last_tick_up:
                return "UP"
            elif self._last_tick_down:
                return "DOWN"
            return "NONE"
    
    @property
    def price_change_1s(self) -> float:
        """Price change in last 1 second (directional)"""
        with self._lock:
            return self._price_change_1s
    
    @property
    def has_range_expansion(self) -> bool:
        """EARLY TRIGGER: price change 1s > 5s avg × 1.25 (v3.1 - lower threshold)"""
        with self._lock:
            # v3.1: Use early trigger (lower threshold to enter BEFORE crowd)
            return self._early_trigger
    
    @property
    def volume_spike(self) -> float:
        """Current volume vs avg ratio (slow)"""
        with self._lock:
            return round(self._volume_spike, 2)
    
    @property
    def has_volume_spike(self) -> bool:
        """HYBRID: Fast volume OR slow percentile (either triggers)"""
        with self._lock:
            # Fast: current volume > recent avg × 1.8
            fast_trigger = self._volume_spike >= FAST_VOLUME_MULT
            # Slow: volume > 65th percentile (reduced from 70)
            slow_trigger = self._volume_spike >= 1.5
            return fast_trigger or slow_trigger
    
    @property
    def tick_intensity(self) -> float:
        """v3.3: Tick intensity = tick_rate_1s / tick_rate_5s_avg (volume proxy)"""
        with self._lock:
            return round(self._tick_intensity, 2)
    
    @property
    def has_tick_intensity(self) -> bool:
        """v3.3: True if tick intensity > MIN_TICK_INTENSITY (1.2x)"""
        with self._lock:
            return self._tick_intensity >= MIN_TICK_INTENSITY
    
    @property
    def prev_candle_high(self) -> float:
        """Previous candle high (for breakout trigger)"""
        with self._lock:
            return round(self._prev_candle_high, 2)
    
    @property
    def prev_candle_low(self) -> float:
        """Previous candle low (for breakout trigger)"""
        with self._lock:
            return round(self._prev_candle_low, 2)
    
    @property
    def entry_candle_range(self) -> float:
        """Current candle range (for candle-based SL)"""
        with self._lock:
            return round(self._entry_candle_range, 2)
    
    @property
    def trend(self) -> str:
        with self._lock:
            if self._ema_fast > self._ema_slow * 1.0005:
                return "UP"
            elif self._ema_fast < self._ema_slow * 0.9995:
                return "DOWN"
            return "NEUTRAL"
    
    def ready(self) -> bool:
        with self._lock:
            return self._count >= MIN_TICK_HISTORY
    
    def get_all_indicators(self) -> Dict:
        """Get all indicators as dictionary"""
        with self._lock:
            return {
                'price': round(self.last_price, 2),
                'vwap': self.vwap,
                'vwap_lower': self.vwap_lower,
                'vwap_upper': self.vwap_upper,
                'rsi': self.rsi,
                'ema_fast': self.ema_fast,
                'ema_slow': self.ema_slow,
                'support': self.support,
                'resistance': self.resistance,
                'pivot': self.pivot,
                'r1': self.r1,
                's1': self.s1,
                'momentum': self.momentum,
                'trend': self.trend
            }


# =============================================================================
# INDEX MONITOR
# =============================================================================

class IndexMonitor:
    """Monitors a single index and its options"""
    
    def __init__(self, index_name: str, config: Dict):
        self.index_name = index_name
        self.lot_size = config['lot_size']
        self.strike_interval = config['strike_interval']
        
        self._lock = threading.RLock()
        
        self.index_ta = TechnicalEngine(index_name)
        self.option_tas: Dict[str, TechnicalEngine] = {}
        self._spreads: Dict[str, float] = {}
        
        self._atm_strike = 0
        self._spot_price = 0.0
    
    def update_index(self, price: float, volume: int = 1) -> None:
        with self._lock:
            self._spot_price = price
            self.index_ta.add_tick(price, volume)
            
            new_atm = round(price / self.strike_interval) * self.strike_interval
            if new_atm != self._atm_strike:
                self._atm_strike = new_atm
    
    def update_option(self, strike: int, option_type: str, price: float,
                      bid: float, ask: float, volume: int = 1) -> None:
        with self._lock:
            symbol = f"{self.index_name}{strike}{option_type}"
            
            if symbol not in self.option_tas:
                self.option_tas[symbol] = TechnicalEngine(symbol)
            
            self.option_tas[symbol].add_tick(price, volume)
            self._spreads[symbol] = ask - bid
    
    def clear_stale_options(self, valid_strikes: List[int]) -> int:
        """
        Remove options that are no longer near ATM (v3.4 FIX)
        
        This prevents trading OTM options when ATM shifts.
        Called by strategy_engine when ATM shifts significantly.
        
        Args:
            valid_strikes: List of strikes to KEEP (new ATM±1)
            
        Returns:
            Number of options removed
        """
        with self._lock:
            stale_symbols = []
            for symbol in list(self.option_tas.keys()):
                # Extract strike from symbol (e.g., "NIFTY25100CE" -> 25100)
                strike_str = symbol.replace(self.index_name, "").replace("CE", "").replace("PE", "")
                digits = ''.join(filter(str.isdigit, strike_str))
                if digits:
                    strike = int(digits[-5:]) if len(digits) >= 5 else int(digits)
                    if strike not in valid_strikes:
                        stale_symbols.append(symbol)
            
            # Remove stale options
            for symbol in stale_symbols:
                del self.option_tas[symbol]
                if symbol in self._spreads:
                    del self._spreads[symbol]
                logger.info(f"🗑️ Removed stale option: {symbol} (ATM shifted)")
            
            return len(stale_symbols)
    
    def get_signals(self) -> List[Tuple[str, ScalpPattern, float, Dict]]:
        """
        CHATGPT SCALPING FRAMEWORK:
        "You do NOT predict direction. You REACT to price + volatility expansion"
        
        Entry conditions (ALL must be true):
        1. Time window check (9:20-10:45 or 2:15-3:00)
        2. Range expansion (current candle > 1.3x avg)
        3. VWAP alignment (price vs VWAP)
        4. EMA alignment (9 EMA vs 21 EMA)
        5. Breakout trigger (break of previous candle high/low)
        """
        signals = []
        
        with self._lock:
            if not self.index_ta.ready():
                return signals
            
            # ========================================
            # STEP 0: WARMUP CHECK (v3.4)
            # ========================================
            # Need 50+ ticks for reliable indicators (reduced from 100)
            if not self.index_ta.warmup_complete:
                return signals  # Still warming up - indicators unreliable
            
            # ========================================
            # STEP 0.5: INDEX ENABLED CHECK (v3.3.3)
            # ========================================
            # BANKNIFTY disabled for now - too noisy at opening
            if self.index_name not in ENABLED_INDICES:
                return signals  # Index disabled
            
            # ========================================
            # STEP 1: TIME WINDOW CHECK
            # ========================================
            if not is_trading_window():
                return signals  # Not in trading window
            
            # Get INDEX indicators
            idx_momentum = self.index_ta.momentum
            idx_rsi = self.index_ta.rsi
            idx_vwap = self.index_ta.vwap
            idx_price = self.spot_price
            idx_ema_bullish = self.index_ta.is_ema_bullish
            idx_ema_bearish = self.index_ta.is_ema_bearish
            idx_range_expansion = self.index_ta.has_range_expansion
            idx_atr = self.index_ta.atr  # v3.3: For quality score calculation
            
            # ========================================
            # STEP 2: INDEX CONDITIONS (MANDATORY)
            # ========================================
            # Need range expansion in INDEX for volatility trigger
            if not idx_range_expansion:
                return signals  # No volatility - don't trade
            
            for symbol, opt_ta in self.option_tas.items():
                if not opt_ta.ready():
                    continue
                
                # ========================================
                # STEP 2.5: ATM DISTANCE CHECK (v3.4 FIX - CRITICAL)
                # ========================================
                # NEVER trade options more than 1 strike from ATM
                # This prevents OTM trades when ATM shifts but resubscription is pending
                strike_str = symbol.replace(self.index_name, "").replace("CE", "").replace("PE", "")
                digits = ''.join(filter(str.isdigit, strike_str))
                if digits:
                    option_strike = int(digits[-5:]) if len(digits) >= 5 else int(digits)
                    atm_distance = abs(option_strike - self._atm_strike)
                    max_distance = self.strike_interval * 1.5  # Allow ATM±1 (with small buffer)
                    
                    if atm_distance > max_distance:
                        # This option is OTM - skip it
                        logger.debug(f"⚠️ SKIP OTM: {symbol} (strike={option_strike}, ATM={self._atm_strike}, distance={atm_distance})")
                        continue
                
                spread = self._spreads.get(symbol, 999)
                is_ce = "CE" in symbol
                
                # Get all option indicators
                opt_price = opt_ta.last_price
                opt_vwap = opt_ta.vwap
                opt_ema_9 = opt_ta.ema_9
                opt_ema_21 = opt_ta.ema_21
                opt_prev_high = opt_ta.prev_candle_high
                opt_prev_low = opt_ta.prev_candle_low
                opt_range_expansion = opt_ta.has_range_expansion
                opt_volume_spike = opt_ta.has_volume_spike
                opt_candle_range = opt_ta.entry_candle_range
                opt_momentum = opt_ta.momentum
                consecutive_up = opt_ta.consecutive_up
                consecutive_down = opt_ta.consecutive_down
                recent_move = opt_ta.recent_move_pct
                
                # ========================================
                # STEP 3: OPTION LIQUIDITY CHECK
                # ========================================
                # Bid-ask spread must be < 0.5%
                max_spread = opt_price * 0.005
                if spread > max(max_spread, 1.0):
                    continue
                
                # ========================================
                # STEP 3.2: BANKNIFTY-SPECIFIC FILTERS (v3.3.3)
                # ========================================
                if self.index_name == 'BANKNIFTY':
                    # BankNifty needs tighter spread
                    if spread > BANKNIFTY_MAX_SPREAD:
                        continue
                
                # ========================================
                # STEP 3.3: VWAP PREMIUM FILTER (v3.3.3)
                # ========================================
                # Don't chase extremely stretched premiums
                # 1.2% threshold allows normal momentum moves but blocks extremes
                # (0.8% was too strict - blocked ALL signals)
                option_vs_vwap_pct = ((opt_price - opt_vwap) / opt_vwap * 100) if opt_vwap > 0 else 0
                if abs(option_vs_vwap_pct) > 1.2:
                    continue  # Premium too stretched from VWAP
                
                # ========================================
                # STEP 3.5: TICK INTENSITY CHECK (v3.3.1 - REGIME ADAPTIVE)
                # ========================================
                # tick_intensity = tick_rate_1s / tick_rate_5s_avg
                # v3.3.1: Adaptive threshold based on market regime (Issue A)
                tick_intensity = opt_ta.tick_intensity
                
                # Get regime for adaptive threshold
                stable_regime = _regime_hysteresis.get_stable_regime(self.index_name)
                min_tick_intensity = get_tick_intensity_threshold(stable_regime)
                
                # BANKNIFTY needs higher tick intensity (if enabled)
                if self.index_name == 'BANKNIFTY':
                    min_tick_intensity = max(min_tick_intensity, BANKNIFTY_MIN_TICK_INTENSITY)
                
                if tick_intensity < min_tick_intensity:
                    continue  # No acceleration in activity
                
                # ========================================
                # STEP 4: VWAP AS FILTER, NOT GATE (v3.1)
                # ========================================
                # VWAP is a mean, scalps live on DEVIATION
                # Support NEAR VWAP, not strict breakout ABOVE
                #
                # CE: Index > Index VWAP (direction) AND Option >= VWAP - 0.15%
                # PE: Index < Index VWAP (direction) AND Option >= VWAP - 0.15%
                
                # Option VWAP check - allow tolerance (v3.1 FIX)
                # "You want support near VWAP, not breakout ABOVE it"
                vwap_tolerance = opt_vwap * VWAP_TOLERANCE_PCT  # 0.15% tolerance
                if opt_price < (opt_vwap - vwap_tolerance):
                    continue  # Option must be near or above VWAP (not strictly above)
                
                # Index VWAP check - STRICT direction filter
                # CE: Index must be at or above VWAP
                # PE: Index must be at or below VWAP
                if is_ce:
                    if idx_price < idx_vwap:
                        continue  # CE needs index above VWAP
                else:
                    if idx_price > idx_vwap:
                        continue  # PE needs index below VWAP
                
                # ========================================
                # STEP 5: EMA TREND CONFIRMATION (v3.4 UPDATED)
                # ========================================
                # v3.4: EMA is now BIAS, not GATE
                # Allow momentum override when EMAs are flat/transitioning
                
                ema_diff = abs(self.index_ta.ema_9 - self.index_ta.ema_21)
                ema_is_flat = ema_diff < EMA_FLAT_THRESHOLD
                
                # Calculate index 5-second move for momentum override
                idx_move_5s = idx_momentum * 5 if idx_momentum else 0  # Approximate 5s move
                idx_vs_vwap_pct = (idx_price - idx_vwap) / idx_vwap if idx_vwap > 0 else 0
                
                # Check for momentum override (v3.4)
                momentum_override_allowed, override_reason = check_momentum_override(
                    idx_move_5s, tick_intensity, idx_vs_vwap_pct, is_ce
                )
                
                # EMA check with fallback
                ema_aligned = False
                if is_ce:
                    ema_aligned = idx_ema_bullish
                else:
                    ema_aligned = idx_ema_bearish
                
                # v3.4: Allow trade if EMA aligned OR (EMA flat + momentum override)
                if not ema_aligned:
                    if EMA_BIAS_ONLY and ema_is_flat and momentum_override_allowed:
                        logger.debug(f"📈 Momentum override for {symbol}: {override_reason}")
                    else:
                        continue  # Neither EMA nor momentum override
                
                # Option EMA check (less strict in v3.4)
                if is_ce and not ema_is_flat:
                    if opt_ema_9 <= opt_ema_21 and not momentum_override_allowed:
                        continue  # Option EMA must also be bullish (unless momentum override)
                
                # ========================================
                # STEP 6: BREAKOUT TRIGGER
                # ========================================
                # Calls: Break of previous candle HIGH
                # Puts: Option price breaking UP (put premium increasing)
                if opt_prev_high <= 0 or opt_prev_low <= 0:
                    continue
                
                if is_ce:
                    # Call: Option must break above previous high
                    if opt_price <= opt_prev_high:
                        continue
                else:
                    # Put: Option premium must be rising (consecutive up)
                    if consecutive_up < 2:
                        continue
                
                # ========================================
                # STEP 7: ADDITIONAL CONFIRMATION
                # ========================================
                # Range expansion in option = volatility
                # Volume spike = institutional activity (optional but good)
                
                confidence = 0.75  # Base confidence
                
                if opt_range_expansion:
                    confidence += 0.10
                if opt_volume_spike:
                    confidence += 0.10
                if consecutive_up >= 3:
                    confidence += 0.05
                
                if confidence >= MIN_CONFIDENCE:
                    # ChatGPT approach: All valid entries are BREAKOUT pattern
                    pattern = ScalpPattern.BREAKOUT
                    
                    # Include all ChatGPT scalping indicators
                    # v3.3: Add tick_intensity for volume proxy
                    tick_intensity = opt_ta.tick_intensity if opt_ta else 1.0
                    
                    # Calculate trade quality score (v3.3)
                    quality_score, quality_level = calculate_trade_quality_score(
                        volatility_strength=idx_atr,
                        vwap_slope=abs(idx_momentum) if idx_momentum else 0.01,
                        spread_pct=spread / opt_price if opt_price > 0 else 0.01,
                        delta_responsiveness=1.0,  # Not tracked yet
                        momentum_strength=abs(opt_momentum) if opt_momentum else 0.1,
                        range_expansion=opt_ta.range_expansion if opt_ta else 1.0,
                        consecutive_ticks=consecutive_up,
                        tick_intensity=tick_intensity
                    )
                    
                    indicators = {
                        # Option data
                        'opt_price': opt_price,
                        'opt_vwap': opt_vwap,
                        'opt_ema_9': opt_ema_9,
                        'opt_ema_21': opt_ema_21,
                        'opt_momentum': opt_momentum,
                        'opt_prev_high': opt_prev_high,
                        'opt_prev_low': opt_prev_low,
                        'opt_candle_range': opt_candle_range,
                        'opt_range_expansion': opt_range_expansion,
                        'opt_volume_spike': opt_volume_spike,
                        # Index data
                        'idx_momentum': idx_momentum,
                        'idx_rsi': idx_rsi,
                        'idx_vwap': idx_vwap,
                        'idx_price': idx_price,
                        'idx_ema_bullish': idx_ema_bullish,
                        'idx_ema_bearish': idx_ema_bearish,
                        'idx_range_expansion': idx_range_expansion,
                        'idx_price_change_1s': self.index_ta.price_change_1s if hasattr(self.index_ta, 'price_change_1s') else 0.0,  # v3.3.1
                        # Trade info
                        'spread': spread,
                        'consecutive_up': consecutive_up,
                        'consecutive_down': consecutive_down,
                        'recent_move_pct': recent_move,
                        'is_ce': is_ce,
                        # v3.3: Quality and tick intensity
                        'quality': quality_level,
                        'quality_score': quality_score,
                        'tick_intensity': tick_intensity
                    }
                    
                    signals.append((symbol, pattern, confidence, indicators))
        
        return signals
    
    @property
    def spot_price(self) -> float:
        with self._lock:
            return self._spot_price
    
    @property
    def atm_strike(self) -> int:
        with self._lock:
            return self._atm_strike
    
    def get_spread(self, symbol: str) -> float:
        with self._lock:
            return self._spreads.get(symbol, 999)
    
    def get_summary(self) -> Dict:
        volatility_names = {0: "LOW", 1: "NORMAL", 2: "HIGH", 3: "EXTREME"}
        with self._lock:
            return {
                'spot': self._spot_price,
                'atm': self._atm_strike,
                'vwap': self.index_ta.vwap,
                'vwap_lower': self.index_ta.vwap_lower,
                'vwap_upper': self.index_ta.vwap_upper,
                'rsi': self.index_ta.rsi,
                'trend': self.index_ta.trend,
                'support': self.index_ta.support,
                'resistance': self.index_ta.resistance,
                'pivot': self.index_ta.pivot,
                'r1': self.index_ta.r1,
                's1': self.index_ta.s1,
                'momentum': self.index_ta.momentum,
                'atr': self.index_ta.atr,
                'volatility': volatility_names.get(self.index_ta.volatility_regime, "NORMAL"),
                'options': len(self.option_tas)
            }


# =============================================================================
# MAIN SCALPING ENGINE
# =============================================================================

class ScalpingEngine:
    """
    High-Performance Multi-Index Options Scalping Engine
    
    STRATEGIES:
    1. RSI_REVERSAL - Buy on oversold RSI with momentum confirmation
    2. ZONE_BOUNCE - Enter on bounce from S/R zones  
    3. VWAP_REVERSION - Mean reversion to VWAP
    4. BREAKOUT - Capture breakout moves above resistance
    5. PULLBACK - Pullback entries in trend direction
    
    FEATURES:
    - Numba JIT for <5ms signal generation
    - Risk-based position sizing
    - Complete OMS with P&L tracking
    - Paper trading with realistic fills
    - Multi-index (NIFTY, BANKNIFTY)
    """
    
    def __init__(self, redis_client=None, paper_trading: bool = True, 
                 account_capital: float = ACCOUNT_CAPITAL):
        self.redis_client = redis_client
        self._lock = threading.RLock()
        
        # Account settings
        self.account_capital = account_capital
        
        # OMS
        self.oms = OrderManagementSystem(paper_trading=paper_trading)
        
        # =================================================================
        # CHATGPT PRO ENHANCEMENTS - Self-preserving system
        # =================================================================
        
        # 1. Execution Quality Governor
        self.execution_guard = ExecutionGuard()
        
        # 2. Loss Cluster Detection
        self.loss_detector = LossClusterDetector()
        
        # 3. Strategy Health Governor
        self.health_governor = StrategyHealthGovernor()
        
        # 4. Trade Frequency Throttle
        self.throttle = TradeFrequencyThrottle()
        
        # 5. Options Microstructure (per symbol)
        self.option_microstructure: Dict[str, OptionMicrostructure] = {}
        
        # =================================================================
        # POST-TRADE DIAGNOSTICS (PER-INDEX - PRO ENHANCEMENT)
        # =================================================================
        # PROFESSIONAL: NIFTY and BANKNIFTY should NOT share diagnostics
        # This prevents cross-contamination (BANKNIFTY chop ≠ NIFTY opportunity)
        
        self.diagnostics = {
            'global': {
                'strategy_health_score': 100,
                'last_diagnostic_update': None,
            },
            'NIFTY': {
                'trades_by_regime': {},
                'trades_by_quality': {},
                'slippage_by_time': {},
                'loss_clusters': [],
                'current_loss_streak': 0,
                'regime_distribution': {},
                'health_score': 100,
                'win_rate': 0.0,
                'total_trades': 0,
                'total_pnl': 0.0,
            },
            'BANKNIFTY': {
                'trades_by_regime': {},
                'trades_by_quality': {},
                'slippage_by_time': {},
                'loss_clusters': [],
                'current_loss_streak': 0,
                'regime_distribution': {},
                'health_score': 100,
                'win_rate': 0.0,
                'total_trades': 0,
                'total_pnl': 0.0,
            }
        }
        
        # Index monitors
        self.monitors: Dict[str, IndexMonitor] = {}
        for name, config in INDICES.items():
            self.monitors[name] = IndexMonitor(name, config)
        
        # Risk management
        self.daily_loss = 0.0
        self.consecutive_losses = 0
        self.last_trade_times: Dict[str, float] = {}
        self.min_trade_interval = MIN_TRADE_INTERVAL  # Seconds between trades per index
        
        # v3.4 PAUSE TRACKING (impulse comes in waves)
        self.consecutive_sl_hits = 0       # Count consecutive SL exits
        self.sl_timestamps: deque = deque(maxlen=10)  # v3.4: Track SL times for time-based pause
        self.scratches_in_window = 0       # Count scratches in 15 min window
        self.scratch_timestamps: deque = deque(maxlen=20)  # Track scratch times
        self.pause_until = 0.0             # Pause until this timestamp
        self.last_pause_reason = ""        # Why we paused
        
        # State
        self.running = False
        self.paused = False
        
        # Performance tracking
        self.cycle_times: deque = deque(maxlen=100)
        
        # =================================================================
        # TELEGRAM TRADE NOTIFICATIONS
        # =================================================================
        self.telegram = get_telegram_notifier()
        
        # Send session start notification
        mode = 'PAPER' if paper_trading else 'LIVE'
        self.telegram.notify_session_start(
            mode=mode,
            capital=account_capital,
            strategies=['Scalping v3.4']
        )
        
        logger.info("=" * 60)
        logger.info("HIGH-PERFORMANCE OPTIONS SCALPING ENGINE")
        logger.info("=" * 60)
        logger.info(f"Numba JIT: {'ENABLED' if NUMBA_AVAILABLE else 'DISABLED (using Python fallback)'}")
        logger.info(f"Mode: {'PAPER TRADING' if paper_trading else 'LIVE TRADING'}")
        logger.info(f"Account Capital: ₹{account_capital:,.0f}")
        logger.info(f"Risk per Trade: {RISK_PER_TRADE_PCT}%")
        logger.info(f"DYNAMIC TARGETS: ATR x {DEFAULT_TARGET_ATR_MULT} (min {MIN_TARGET_POINTS}, max {MAX_TARGET_POINTS})")
        logger.info(f"DYNAMIC SL: ATR x {DEFAULT_SL_ATR_MULT} (min {MIN_SL_POINTS}, max {MAX_SL_POINTS})")
        logger.info(f"Max Positions: {MAX_POSITIONS} | Max Daily Loss: ₹{MAX_DAILY_LOSS}")
        logger.info(f"Indices: {list(INDICES.keys())}")
        logger.info(f"Telegram Notifications: {'ENABLED' if self.telegram.enabled else 'DISABLED'}")
        logger.info("=" * 60)
    
    def update_index(self, index_name: str, price: float, volume: int = 1) -> None:
        if index_name in self.monitors:
            self.monitors[index_name].update_index(price, volume)
    
    def update_option(self, index_name: str, strike: int, option_type: str,
                      price: float, bid: float, ask: float, volume: int = 1) -> None:
        if index_name in self.monitors:
            self.monitors[index_name].update_option(strike, option_type, price, bid, ask, volume)
    
    def clear_stale_options(self, index_name: str, valid_strikes: List[int]) -> int:
        """
        Clear stale options when ATM shifts (v3.4 FIX)
        
        This prevents the engine from trading OTM options when market moves.
        Called by strategy_engine when ATM shifts significantly.
        
        Args:
            index_name: NIFTY or BANKNIFTY
            valid_strikes: List of strikes to KEEP (new ATM±1)
            
        Returns:
            Number of options removed
        """
        if index_name in self.monitors:
            return self.monitors[index_name].clear_stale_options(valid_strikes)
        return 0
    
    def _check_limits(self) -> bool:
        """
        CHATGPT APPROACH: Strict daily limits + v3.3 pause rules
        
        1. Max trades per day
        2. Max daily loss (2%)
        3. Max daily profit (2.5%) - lock profits
        4. Cooldown after consecutive losses
        5. v3.3: Pause after 2 SL hits OR 5 scratches in 15 min
        """
        # Check max positions
        if len(self.oms.positions) >= MAX_POSITIONS:
            return False
        
        # v3.3: Check if we're in pause mode (impulse comes in waves)
        if self.pause_until > time.time():
            remaining = int(self.pause_until - time.time())
            if remaining % 60 == 0 or remaining <= 5:  # Log every minute or last 5s
                logger.info(f"⏸️ PAUSED: {remaining}s remaining ({self.last_pause_reason})")
            return False
        
        # Check max daily trades
        if self.oms.total_trades >= MAX_DAILY_TRADES:
            if not self.paused:
                logger.warning(f"⚠️ DAILY LIMIT: Max trades ({MAX_DAILY_TRADES}) reached - stopping for today")
            self.paused = True
            return False
        
        # Check daily loss limit (2%)
        max_daily_loss = self.account_capital * MAX_DAILY_LOSS_PCT / 100
        if self.oms.total_pnl <= -max_daily_loss:
            if not self.paused:
                logger.warning(f"⚠️ DAILY LOSS LIMIT: ₹{abs(self.oms.total_pnl):.0f} loss >= {MAX_DAILY_LOSS_PCT}% - stopping")
            self.paused = True
            return False
        
        # Check daily profit lock (2.5%)
        max_daily_profit = self.account_capital * MAX_DAILY_PROFIT_PCT / 100
        if self.oms.total_pnl >= max_daily_profit:
            if not self.paused:
                logger.info(f"🎯 PROFIT LOCKED: ₹{self.oms.total_pnl:.0f} profit >= {MAX_DAILY_PROFIT_PCT}% - stopping")
            self.paused = True
            return False
        
        # Check consecutive losses cooldown
        if self.consecutive_losses >= COOLDOWN_AFTER_LOSSES:
            cooldown_end = getattr(self, '_cooldown_end', 0)
            if time.time() < cooldown_end:
                return False  # Still in cooldown
            elif cooldown_end > 0:
                # Cooldown just ended
                logger.info(f"✅ Cooldown ended - resuming trading")
                self._cooldown_end = 0
                self.consecutive_losses = 0  # Reset
        
        self.paused = False
        return True
    
    def _start_cooldown(self):
        """Start cooldown after consecutive losses"""
        self._cooldown_end = time.time() + COOLDOWN_SECONDS
        logger.warning(f"⏸️ COOLDOWN: {COOLDOWN_AFTER_LOSSES} consecutive losses - pausing {COOLDOWN_SECONDS}s")
    
    def _can_trade_index(self, index_name: str) -> bool:
        last = self.last_trade_times.get(index_name, 0)
        return time.time() - last >= self.min_trade_interval
    
    async def scan_for_entries(self) -> List[Position]:
        """HFT-STYLE: Scan for entry signals with LOWER thresholds"""
        if self.paused or not self._check_limits():
            return []
        
        new_positions = []
        
        for index_name, monitor in self.monitors.items():
            # v3.4 SAFEGUARD: Double-check index is enabled (backup for get_signals check)
            if index_name not in ENABLED_INDICES:
                continue
            
            if not self._can_trade_index(index_name):
                continue
            
            # Check existing positions for this index
            existing_positions = [
                p for p in self.oms.positions.values() 
                if p.index == index_name
            ]
            
            # Allow MAX_POSITIONS concurrent positions (per index)
            if len(existing_positions) >= MAX_POSITIONS:
                continue
            
            signals = monitor.get_signals()
            
            if not signals:
                continue
            
            # Get the best signal (highest confidence)
            best_signal = max(signals, key=lambda x: x[2])
            symbol, pattern, confidence, indicators = best_signal
            
            # Skip if already in position for this exact symbol
            if any(p.symbol == symbol for p in self.oms.positions.values()):
                continue
            
            # Direction check - INDEX must STRONGLY support the trade
            option_type = "CE" if "CE" in symbol else "PE"
            idx_momentum = indicators.get('idx_momentum', 0)
            idx_rsi = indicators.get('idx_rsi', 50)
            
            # Direction check - INDEX must support the trade
            # CE: Index rising, PE: Index falling
            if option_type == "CE":
                if idx_momentum < 1.0:  # Need upward momentum (relaxed from 2.0)
                    continue
                if idx_rsi > 75:  # Don't buy CE when extremely overbought
                    continue
            else:  # PE
                if idx_momentum > -1.0:  # Need downward momentum (relaxed from -2.0)
                    continue
                if idx_rsi < 25:  # Don't buy PE when extremely oversold
                    continue
            
            # BUG FIX: _execute_entry was INSIDE PE block - now outside
            position = self._execute_entry(
                index_name, monitor, symbol, pattern, confidence, indicators
            )
            if position:
                new_positions.append(position)
        
        return new_positions
    
    def _validate_pre_trade(self, index_name: str, symbol: str, 
                            regime: MarketRegime, quality: TradeQuality,
                            spread: float, price: float) -> Tuple[bool, str]:
        """
        PRO ENHANCEMENT: Multi-layer pre-trade validation
        
        Checks:
        1. Strategy health allows trading
        2. No loss clusters blocking this trade
        3. Trade frequency throttle OK
        4. Execution quality OK (spread not degraded)
        5. Regime playbook allows trading
        """
        # Parse direction and strike from symbol
        direction = "CE" if "CE" in symbol else "PE"
        # Extract digits only (handles symbols like NIFTY26JAN25200CE)
        strike_str = symbol.replace(index_name, "").replace("CE", "").replace("PE", "")
        digits = ''.join(filter(str.isdigit, strike_str))
        strike = int(digits[-5:]) if digits else 0  # Last 5 digits for strike price
        
        # 1. Strategy Health Governor
        allowed, reason = self.health_governor.should_trade(quality)
        if not allowed:
            return False, f"Health Governor: {reason}"
        
        # 2. Loss Cluster Detection
        allowed, reason = self.loss_detector.is_allowed(regime.value, direction)
        if not allowed:
            return False, f"Loss Cluster: {reason}"
        
        # 3. Trade Frequency Throttle (PER-INDEX)
        allowed, reason = self.throttle.can_trade(index_name, strike, direction)
        if not allowed:
            return False, f"Throttle: {reason}"
        
        # 3b. Check for re-entry opportunity (PRO ENHANCEMENT)
        is_reentry = self.throttle.check_re_entry_opportunity(
            index_name, direction, regime.value
        )
        if is_reentry:
            logger.debug(f"Re-entry opportunity detected for {index_name} {direction}")
        
        # 4. Execution Quality Guard (spread check)
        spread_pct = (spread / price * 100) if price > 0 else 0
        if spread_pct > self.execution_guard.MAX_ACCEPTABLE_SLIPPAGE_PCT:
            return False, f"Spread too wide: {spread_pct:.2f}%"
        
        # 5. Regime Playbook
        playbook = REGIME_PLAYBOOKS.get(regime)
        if playbook and not playbook.allow_trading:
            return False, f"Regime {regime.value} not allowed by playbook"
        
        return True, "All checks passed"
    
    def _get_regime_adjusted_params(self, regime: MarketRegime, 
                                    base_target: float, base_sl: float,
                                    base_size: int) -> Tuple[float, float, int, int]:
        """Get regime-adjusted target, SL, size, and time stop"""
        playbook = REGIME_PLAYBOOKS.get(regime)
        if not playbook:
            return base_target, base_sl, base_size, 45  # Default
        
        # Adjust parameters
        target = base_target * playbook.target_multiplier
        sl = base_sl * playbook.sl_multiplier
        size = int(base_size * playbook.size_multiplier)
        time_stop = playbook.time_stop_seconds
        
        # Also apply health governor multiplier
        health_mult = self.health_governor.get_risk_multiplier()
        size = int(size * health_mult)
        
        # Also apply loss cluster multiplier
        cluster_mult = self.loss_detector.get_size_multiplier()
        size = int(size * cluster_mult)
        
        return target, sl, size, time_stop
    
    def _execute_entry(self, index_name: str, monitor: IndexMonitor,
                       symbol: str, pattern: ScalpPattern, 
                       confidence: float, indicators: Dict) -> Optional[Position]:
        """
        CHATGPT SCALPING: Execute entry with CANDLE-BASED SL and FIXED R:R
        
        SL = 0.7 × entry candle range (or min/max bounds)
        Target = SL × 1.2 (fixed R:R ratio)
        """
        opt_ta = monitor.option_tas.get(symbol)
        if not opt_ta:
            return None
        
        price = opt_ta.last_price
        spread = monitor.get_spread(symbol)
        
        # =================================================================
        # PRO ENHANCEMENT: Pre-trade validation
        # =================================================================
        regime = indicators.get('regime', MarketRegime.TREND_CONTINUATION)
        quality = indicators.get('quality', TradeQuality.AVERAGE)
        
        allowed, reason = self._validate_pre_trade(
            index_name, symbol, regime, quality, spread, price
        )
        if not allowed:
            logger.debug(f"Trade blocked: {symbol} - {reason}")
            return None
        
        # Parse symbol
        option_type = "CE" if "CE" in symbol else "PE"
        is_ce = option_type == "CE"
        # Extract digits only (handles symbols like NIFTY26JAN25200CE)
        strike_str = symbol.replace(index_name, "").replace("CE", "").replace("PE", "")
        digits = ''.join(filter(str.isdigit, strike_str))
        strike = int(digits[-5:]) if digits else 0  # Last 5 digits for strike price
        
        consecutive_up = indicators.get('consecutive_up', 0)
        
        # =================================================================
        # STRUCTURAL SL + SCALE-OUT TARGETS (v3.4)
        # =================================================================
        # SL = max(₹2.5, spread × 2.2) - removes noise stopouts
        # Target 1: +₹1.4 → exit 50%
        # Target 2: +₹3.0 (or +₹3.8 during opening) → exit remaining
        
        stop_loss_price, sl_points = get_structural_sl(price, spread)
        
        # v3.4: Get opening-adjusted TARGET_2
        adjusted_target_2 = get_opening_adjusted_target2(TARGET_2_RS)
        
        # Scale-out targets
        target_1 = price + TARGET_1_RS  # +₹1.4 (50% exit)
        target_2 = price + adjusted_target_2  # +₹3.0 or +₹3.8 during opening (final exit)
        target_price = target_2  # Primary target for position tracking
        target_points = adjusted_target_2
        
        # Log entry with scale-out targets
        opening_flag = " [OPENING]" if is_opening_session() else ""
        logger.info(
            f"📊 SCALP ENTRY v3.4{opening_flag}: {symbol} @ ₹{price:.1f} | "
            f"SL: ₹{sl_points:.2f} (structural) | "
            f"T1: +₹{TARGET_1_RS} (50%) | T2: +₹{adjusted_target_2:.1f} (50%) | "
            f"Dir: {consecutive_up}↑"
        )
        
        # =================================================================
        # POSITION SIZING: Qty = (Capital × Risk%) / SL
        # =================================================================
        num_lots = calculate_position_size(
            entry_price=price,
            stop_loss_price=stop_loss_price,
            lot_size=monitor.lot_size,
            capital=self.account_capital,
            risk_pct=RISK_PER_TRADE_PCT
        )
        
        quantity = num_lots * monitor.lot_size
        
        # =================================================================
        # EV CHECK: Abort if expected move < (fees + slippage buffer)
        # =================================================================
        min_move = calculate_min_expected_move(price, monitor.lot_size, num_lots)
        if target_points < min_move * 1.2:  # Need 1.2x min_move for positive EV
            logger.info(
                f"⚠️ Trade aborted (EV): target {target_points:.2f} < min required {min_move * 1.2:.2f} Rs"
            )
            return None
        
        # Create and place order
        order = self.oms.create_order(
            symbol=symbol,
            exchange="NFO",
            transaction_type=TransactionType.BUY,
            quantity=quantity,
            order_type=OrderType.MARKET
        )
        
        # Simulate fill with ask price (includes spread)
        ask_price = price + spread / 2
        if self.oms.place_order(order, ask_price):
            # Recalculate targets from filled price
            actual_target = order.filled_price + target_points
            actual_sl = order.filled_price - sl_points
            
            # Get diagnostic fields from indicators
            tick_intensity = indicators.get('tick_intensity', 0.0)
            index_1s_delta = indicators.get('idx_price_change_1s', 0.0)
            if index_1s_delta == 0.0:
                index_1s_delta = monitor.index_ta.price_change_1s if hasattr(monitor.index_ta, 'price_change_1s') else 0.0
            
            # v3.4: Extract entry quality fields
            idx_momentum = indicators.get('idx_momentum', 0.0)
            idx_vwap = indicators.get('idx_vwap', 0.0)
            opt_vwap = indicators.get('opt_vwap', 0.0)
            idx_ema_bullish = indicators.get('idx_ema_bullish', False)
            idx_ema_bearish = indicators.get('idx_ema_bearish', False)
            ema_aligned = idx_ema_bullish if option_type == "CE" else idx_ema_bearish
            quality_score = indicators.get('quality_score', 0.0)
            
            # Format VWAP relationship
            idx_vs_vwap = "ABOVE" if monitor.spot_price > idx_vwap else "BELOW"
            opt_vs_vwap = "ABOVE" if price > opt_vwap else "BELOW"
            
            # Get regime
            stable_regime = _regime_hysteresis.get_stable_regime(index_name)
            
            position = self.oms.open_position(
                order=order,
                index=index_name,
                strike=strike,
                option_type=option_type,
                pattern=pattern.value,
                target=actual_target,
                stop_loss=actual_sl,
                index_entry_price=monitor.spot_price,
                entry_atr=opt_ta.atr,
                volatility_regime=opt_ta.volatility_regime,
                tick_intensity=tick_intensity,
                spread_at_entry=spread,
                index_1s_delta=index_1s_delta,
                # v3.4: Entry quality fields
                entry_momentum=idx_momentum,
                entry_ema_alignment=ema_aligned,
                entry_consecutive_ticks=consecutive_up,
                entry_index_vs_vwap=idx_vs_vwap,
                entry_option_vs_vwap=opt_vs_vwap,
                regime=stable_regime.value if stable_regime else "",
                trade_quality_score=quality_score
            )
            
            self.last_trade_times[index_name] = time.time()
            
            # Detailed logging with momentum info
            logger.info(
                f"🎯 ENTRY [{pattern.value}] {symbol} @ {order.filled_price:.2f} | "
                f"Qty: {quantity} ({num_lots}L) | "
                f"T: +{target_points:.1f} → {actual_target:.2f} | "
                f"SL: -{sl_points:.1f} → {actual_sl:.2f} | "
                f"Mom: {consecutive_up}↑"
            )
            
            # =================================================================
            # TELEGRAM NOTIFICATION: Trade Entry
            # =================================================================
            self.telegram.notify_trade_entry(
                symbol=symbol,
                direction=option_type,
                entry_price=order.filled_price,
                quantity=quantity,
                stop_loss=actual_sl,
                target=actual_target,
                pattern=pattern.value,
                regime=stable_regime.value if stable_regime else "",
                quality=str(indicators.get('quality', '')),
                index_price=monitor.spot_price
            )
            
            return position
        
        return None
    
    def check_exits_immediate(self, index_name: str = None) -> List[Tuple[str, str, float]]:
        """
        INTERRUPT-DRIVEN EXIT CHECK (PRO ENHANCEMENT)
        
        Called immediately when price updates for critical exits:
        - SL hit
        - Target hit
        - Index reversal
        
        This pre-empts the 500ms cycle to prevent slippage on fast moves.
        """
        exits = []
        
        with self._lock:
            for pos_id, position in list(self.oms.positions.items()):
                # Filter by index if specified
                if index_name and position.index != index_name:
                    continue
                    
                monitor = self.monitors.get(position.index)
                if not monitor:
                    continue
                
                opt_ta = monitor.option_tas.get(position.symbol)
                if not opt_ta:
                    continue
                
                current_price = opt_ta.last_price
                spread = monitor.get_spread(position.symbol)
                bid_price = current_price - spread / 2
                
                # CRITICAL EXIT 1: Stop Loss (immediate!)
                if bid_price <= position.stop_loss_price:
                    reason = "TRAILING_STOP" if position.trailing_stop_active else "STOP_LOSS"
                    exits.append((pos_id, reason, bid_price))
                    continue
                
                # CRITICAL EXIT 2: Target Hit (immediate!)
                if bid_price >= position.target_price:
                    exits.append((pos_id, "TARGET_HIT", bid_price))
                    continue
                
                # CRITICAL EXIT 3: Index reversal (only after minimum hold time!)
                # If index has moved SIGNIFICANTLY against our position
                hold_time = time.time() - position.entry_time
                idx_change_pct = (monitor.spot_price - position.index_entry_price) / position.index_entry_price * 100
                is_ce = "CE" in position.symbol
                
                # Index reversal check - tighter threshold for scalping
                # 0.5% NIFTY ≈ 110 points - option already dead by then!
                # Use 0.15% for scalping (≈ 35 NIFTY points)
                if hold_time >= 10:  # Reduced from 15s
                    if is_ce and idx_change_pct < -0.15:  # Index dropped 0.15%+ for CE
                        exits.append((pos_id, "INDEX_REVERSAL", bid_price))
                    elif not is_ce and idx_change_pct > 0.15:  # Index rose 0.15%+ for PE
                        exits.append((pos_id, "INDEX_REVERSAL", bid_price))
        
        return exits
    
    def check_exits(self) -> List[Tuple[str, str, float]]:
        """
        EXIT MANAGEMENT v3.1 - SCALE-OUT + FAST SCRATCH
        
        KEY CHANGES:
        1. SCALE-OUT: 50% at ₹1.8, 50% at ₹3.2 (converts scratches to wins)
        2. FAST SCRATCH: Exit at 10-15s if not progressing (small scratch > SL hit)
        3. TIME STOP: 35s max (was 45s - too long)
        
        EXIT PRIORITY (in order):
        1. HARD_SL - Non-negotiable stop loss
        2. TARGET_2 - Final target (remaining 50%)
        3. TARGET_1 - First partial exit (50%)
        4. FAST_SCRATCH - Early exit if stalling (10-15s)
        5. TIME_STOP - Max hold exceeded (35s)
        6. MOMENTUM_FAILURE - Momentum death
        """
        exits = []
        partial_exits = []  # Track partial exits separately
        
        with self._lock:
            for pos_id, position in list(self.oms.positions.items()):
                monitor = self.monitors.get(position.index)
                if not monitor:
                    continue
                
                opt_ta = monitor.option_tas.get(position.symbol)
                if not opt_ta:
                    exits.append((pos_id, "NO_DATA", position.entry_price))
                    continue
                
                current_price = opt_ta.last_price
                spread = monitor.get_spread(position.symbol)
                bid_price = current_price - spread / 2
                
                # Update position tracking
                self.oms.update_position_price(pos_id, bid_price)
                if bid_price > position.highest_price:
                    position.highest_price = bid_price
                
                # Core metrics
                profit_points = bid_price - position.entry_price
                hold_time = time.time() - position.entry_time
                consecutive_down = opt_ta.consecutive_down
                opt_momentum = opt_ta.momentum
                entry_spread = getattr(position, 'entry_spread', spread)
                
                # Scale-out targets
                target_1 = position.entry_price + TARGET_1_RS  # +₹1.8
                target_2 = position.entry_price + TARGET_2_RS  # +₹3.2
                
                # =================================================================
                # EXIT 1: HARD STOP LOSS (Non-negotiable)
                # =================================================================
                if bid_price <= position.stop_loss_price:
                    exits.append((pos_id, "HARD_SL", bid_price))
                    logger.info(f"🛑 HARD_SL: {position.symbol} -₹{abs(profit_points):.2f}")
                    continue
                
                # =================================================================
                # EXIT 2: TARGET_2 HIT (Final target - remaining 50%)
                # =================================================================
                if bid_price >= target_2:
                    exits.append((pos_id, "TARGET_2", bid_price))
                    logger.info(f"🎯 TARGET_2: {position.symbol} +₹{profit_points:.2f} (FULL EXIT)")
                    continue
                
                # =================================================================
                # EXIT 3: TARGET_1 HIT (First partial - 50%)
                # =================================================================
                # Only trigger if not already partially exited
                if bid_price >= target_1 and not getattr(position, 'partial_exit_done', False):
                    partial_exits.append((pos_id, "TARGET_1", bid_price, PARTIAL_EXIT_PCT))
                    position.partial_exit_done = True
                    # Move SL to breakeven after partial exit
                    position.stop_loss_price = position.entry_price + 0.3  # Slight profit protection
                    logger.info(f"💰 TARGET_1: {position.symbol} +₹{profit_points:.2f} (50% EXIT, SL→BE)")
                    continue
                
                # =================================================================
                # EXIT 4: 2-STAGE EARLY IMPULSE FAILURE (v3.4)
                # =================================================================
                # Stage 1 (2-5s): Tighter threshold, no recovery check
                # Stage 2 (5s+): Looser threshold WITH recovery check
                
                # Calculate max favorable excursion (MFE) - how much profit did we see?
                max_profit = position.highest_price - position.entry_price
                
                if HOLD_VALIDATION_TIME <= hold_time < 5:
                    # Stage 1: 2-5s - strict check, no mercy
                    impulse_fail_threshold = get_impulse_failure_threshold(hold_time)
                    if profit_points < impulse_fail_threshold:
                        exits.append((pos_id, "EARLY_IMPULSE_FAIL", bid_price))
                        logger.info(f"⚡ EARLY_IMPULSE_FAIL: {position.symbol} at {hold_time:.0f}s - "
                                   f"P&L: ₹{profit_points:.2f} < ₹{impulse_fail_threshold:.2f}")
                        continue
                    
                    # Also check momentum not sustaining (v3.4.1 - less aggressive)
                    # Only exit if BOTH: momentum dead AND actually losing money
                    is_ce = "CE" in position.symbol
                    momentum_ok = opt_momentum > HOLD_MIN_MOMENTUM
                    
                    # v3.4.1: Require actual loss (< -0.5) AND momentum failure
                    # Don't kill trades just because momentum dipped temporarily
                    if not momentum_ok and profit_points < -0.5:
                        exits.append((pos_id, "HOLD_VALIDATION_FAIL", bid_price))
                        logger.info(f"⚠️ HOLD_VALIDATION: {position.symbol} at {hold_time:.0f}s - "
                                   f"momentum={opt_momentum:.2f}, P&L=₹{profit_points:.2f}")
                        continue
                
                elif 5 <= hold_time < 8:
                    # Stage 2: 5-8s - with RECOVERY CHECK
                    # Only kill if BOTH: still losing AND never showed strength
                    impulse_fail_threshold = get_impulse_failure_threshold(hold_time)
                    
                    # Recovery check: if trade showed strength (MFE > 0.4), don't kill it
                    if profit_points < impulse_fail_threshold and max_profit < 0.4:
                        exits.append((pos_id, "EARLY_IMPULSE_FAIL", bid_price))
                        logger.info(f"⚡ EARLY_IMPULSE_FAIL: {position.symbol} at {hold_time:.0f}s - "
                                   f"P&L: ₹{profit_points:.2f}, MFE: ₹{max_profit:.2f} (never showed strength)")
                        continue
                
                # =================================================================
                # EXIT 5: FAST SCRATCH (v3.3) - Check at 8s (was 10s)
                # =================================================================
                # Impulse scalps that work show green FAST
                if FAST_SCRATCH_TIME <= hold_time < 15:
                    not_progressing = profit_points < FAST_SCRATCH_MIN_PNL  # < ₹0.3
                    volume_dropping = opt_ta.volume_spike < FAST_SCRATCH_VOLUME_DROP
                    spread_expanding = spread > entry_spread * FAST_SCRATCH_SPREAD_EXPAND
                    
                    # Fast scratch if not progressing AND (volume drop OR spread expand)
                    if not_progressing and (volume_dropping or spread_expanding):
                        exits.append((pos_id, "FAST_SCRATCH", bid_price))
                        logger.info(f"⚡ FAST_SCRATCH: {position.symbol} after {hold_time:.0f}s, "
                                   f"P&L: ₹{profit_points:.2f} (edge failed)")
                        continue
                
                # =================================================================
                # EXIT 6: TIME STOP (35s max for scalping)
                # =================================================================
                if hold_time >= MAX_HOLD_SECONDS:
                    exits.append((pos_id, "TIME_STOP", bid_price))
                    logger.info(f"⏰ TIME_STOP: {position.symbol} after {hold_time:.0f}s, P&L: ₹{profit_points:.2f}")
                    continue
                
                # =================================================================
                # EXIT 7: MOMENTUM FAILURE (Combined signal)
                # =================================================================
                if hold_time >= 15:  # Check after 15s
                    momentum_dying = consecutive_down >= 4 and opt_momentum < -0.2
                    not_progressing = profit_points < 0.2
                    
                    if momentum_dying and not_progressing:
                        exits.append((pos_id, "MOMENTUM_FAILURE", bid_price))
                        logger.info(f"📉 MOMENTUM_FAILURE: {position.symbol} after {hold_time:.0f}s")
                        continue
                
                # =================================================================
                # TRAILING STOP (after Target 1 hit)
                # =================================================================
                if getattr(position, 'partial_exit_done', False) and profit_points > TARGET_1_RS:
                    max_profit = position.highest_price - position.entry_price
                    trail_sl = position.entry_price + (max_profit * 0.6)  # Trail at 60%
                    if trail_sl > position.stop_loss_price:
                        position.stop_loss_price = trail_sl
        
        # Handle partial exits (for scale-out logic)
        # Note: In production, this would reduce quantity, not close position
        # For now, we log it but don't execute partial (full exit on TARGET_2)
        
        return exits
    
    def execute_exits(self, exits: List[Tuple[str, str, float]]) -> List[Position]:
        """Execute exit trades with full diagnostic data collection"""
        closed = []
        
        for pos_id, reason, price in exits:
            # Get position data BEFORE closing for snapshot collection
            position_data = self.oms.positions.get(pos_id)
            if not position_data:
                continue
                
            # Collect exit snapshot data
            exit_snapshot = self._collect_exit_snapshot(position_data, price, reason)
            
            # Now close the position
            position = self.oms.close_position(pos_id, price, reason)
            if position:
                closed.append(position)
                
                # =============================================================
                # PRO ENHANCEMENT: Feed all self-preserving systems
                # =============================================================
                is_winner = position.net_pnl > 0
                pnl = position.net_pnl
                slippage = abs(position.exit_price - price) if position.exit_price else 0
                
                # Parse trade details
                direction = "CE" if "CE" in position.symbol else "PE"
                index_name = position.index
                # Extract digits only (handles symbols like NIFTY26JAN25200CE)
                strike_str = position.symbol.replace("NIFTY", "").replace("BANKNIFTY", "").replace("CE", "").replace("PE", "")
                digits = ''.join(filter(str.isdigit, strike_str))
                strike = int(digits[-5:]) if digits else 0  # Last 5 digits for strike
                regime = getattr(position, 'regime', 'UNKNOWN')
                
                # 1. Strategy Health Governor
                self.health_governor.record_trade(is_winner, pnl, slippage)
                
                # 2. Loss Cluster Detection
                if not is_winner:
                    self.loss_detector.record_loss(
                        regime, direction, strike, time.time()
                    )
                
                # 3. Trade Frequency Throttle (PER-INDEX)
                was_fast_win = is_winner and (time.time() - position.entry_time) < 15
                self.throttle.record_trade(index_name, strike, direction, was_fast_win)
                
                # 4. Record exit for re-entry tracking (PRO ENHANCEMENT)
                stable_regime = _regime_hysteresis.get_stable_regime(index_name)
                self.throttle.record_exit(index_name, direction, stable_regime.value, is_winner)
                
                # Update risk management (existing)
                if not is_winner:
                    self.daily_loss += abs(pnl)
                    self.consecutive_losses += 1
                    now = time.time()
                    
                    # v3.4: Track SL hits with timestamps for time-based pause
                    if reason in ['HARD_SL', 'STOP_LOSS']:
                        self.consecutive_sl_hits += 1
                        self.sl_timestamps.append(now)  # v3.4: Track SL time
                    else:
                        self.consecutive_sl_hits = 0  # Reset on non-SL loss
                    
                    if reason in ['FAST_SCRATCH', 'EARLY_IMPULSE_FAIL', 'HOLD_VALIDATION_FAIL']:
                        self.scratch_timestamps.append(now)
                        # Count scratches in last 15 minutes
                        window_start = now - (PAUSE_WINDOW_MINUTES * 60)
                        self.scratches_in_window = sum(1 for t in self.scratch_timestamps if t >= window_start)
                    
                    # v3.4: TIME-BASED SL PAUSE (2 SLs within 10 minutes)
                    sl_window_start = now - (SL_PAUSE_WINDOW_MINUTES * 60)
                    recent_sl_count = sum(1 for t in self.sl_timestamps if t >= sl_window_start)
                    
                    if recent_sl_count >= CONSECUTIVE_SL_PAUSE_COUNT:
                        self.pause_until = time.time() + (PAUSE_DURATION_MINUTES * 60)
                        self.last_pause_reason = f"{recent_sl_count} SL hits in {SL_PAUSE_WINDOW_MINUTES} min"
                        logger.warning(f"⏸️ PAUSING {PAUSE_DURATION_MINUTES} min: {self.last_pause_reason}")
                        self.consecutive_sl_hits = 0
                        self.sl_timestamps.clear()  # Clear SL timestamps after pause triggered
                    elif self.scratches_in_window >= SCRATCH_PAUSE_COUNT:
                        self.pause_until = time.time() + (PAUSE_DURATION_MINUTES * 60)
                        self.last_pause_reason = f"{self.scratches_in_window} scratches in {PAUSE_WINDOW_MINUTES} min"
                        logger.warning(f"⏸️ PAUSING {PAUSE_DURATION_MINUTES} min: {self.last_pause_reason}")
                        self.scratches_in_window = 0
                        self.scratch_timestamps.clear()
                else:
                    self.consecutive_losses = 0
                    self.consecutive_sl_hits = 0
                    if self.paused:
                        self.paused = False
                        logger.info("Resuming after winning trade")
                
                # 5. Update per-index diagnostics (PRO ENHANCEMENT)
                if index_name in self.diagnostics:
                    idx_diag = self.diagnostics[index_name]
                    idx_diag['total_trades'] += 1
                    idx_diag['total_pnl'] += pnl
                    if is_winner:
                        idx_diag['current_loss_streak'] = 0
                    else:
                        idx_diag['current_loss_streak'] += 1
                    # Update win rate
                    wins = idx_diag.get('wins', 0) + (1 if is_winner else 0)
                    idx_diag['wins'] = wins
                    idx_diag['win_rate'] = wins / idx_diag['total_trades'] if idx_diag['total_trades'] > 0 else 0
                
                # Update global diagnostics
                self.diagnostics['global']['strategy_health_score'] = self.health_governor.health_score
                
                # =============================================================
                # TELEGRAM NOTIFICATION: Trade Exit
                # =============================================================
                hold_time = position.exit_time - position.entry_time if position.exit_time else 0
                self.telegram.notify_trade_exit(
                    symbol=position.symbol,
                    direction=direction,
                    entry_price=position.entry_price,
                    exit_price=position.exit_price,
                    quantity=position.quantity,
                    gross_pnl=position.realized_pnl,
                    net_pnl=position.net_pnl,
                    exit_reason=reason,
                    hold_time_seconds=hold_time,
                    charges=position.charges
                )
                
                # =============================================================
                # 6. SAVE COMPLETE TRADE DATA FOR DIAGNOSTICS
                # =============================================================
                self._save_trade_with_diagnostics(position, exit_snapshot, slippage)
        
        return closed
    
    def _collect_exit_snapshot(self, position: Position, exit_price: float, reason: str) -> Dict:
        """Collect exit diagnostic snapshot"""
        monitor = self.monitors.get(position.index)
        if not monitor:
            return {}
        
        opt_ta = monitor.option_tas.get(position.symbol)
        if not opt_ta:
            return {}
        
        hold_time = time.time() - position.entry_time
        entry_price = position.entry_price
        sl_distance = entry_price - position.stop_loss_price
        target_distance = position.target_price - entry_price
        
        # Price analysis
        price_vs_entry = (exit_price - entry_price) / entry_price * 100
        price_vs_sl = abs(exit_price - entry_price) / sl_distance * 100 if sl_distance > 0 else 0
        price_vs_target = (exit_price - entry_price) / target_distance * 100 if target_distance > 0 else 0
        
        # Momentum trend
        mom = opt_ta.momentum
        if mom > 0.2:
            mom_trend = 'rising'
        elif mom < -0.2:
            mom_trend = 'falling'
        else:
            mom_trend = 'flat'
        
        # Index analysis
        idx_change = (monitor.spot_price - position.index_entry_price) / position.index_entry_price * 100
        idx_vwap = monitor.index_ta.vwap if monitor.index_ta else 0
        idx_vs_vwap = (monitor.spot_price - idx_vwap) / idx_vwap * 100 if idx_vwap > 0 else 0
        opt_vs_vwap = (exit_price - opt_ta.vwap) / opt_ta.vwap * 100 if opt_ta.vwap > 0 else 0
        
        return {
            'time_since_entry_sec': int(hold_time),
            'price_vs_entry_pct': round(price_vs_entry, 4),
            'price_vs_sl_pct': round(price_vs_sl, 4),
            'price_vs_target_pct': round(price_vs_target, 4),
            'momentum_value': round(mom, 4),
            'momentum_trend': mom_trend,
            'consecutive_down_ticks': opt_ta.consecutive_down,
            'consecutive_up_ticks': opt_ta.consecutive_up,
            'rsi_value': round(opt_ta.rsi, 2),
            'option_vwap': round(opt_ta.vwap, 2),
            'option_vs_vwap_pct': round(opt_vs_vwap, 4),
            'index_price': round(monitor.spot_price, 2),
            'index_vwap': round(idx_vwap, 2),
            'index_vs_vwap_pct': round(idx_vs_vwap, 4),
            'index_change_from_entry_pct': round(idx_change, 4),
            'regime': str(monitor.current_regime.value) if hasattr(monitor, 'current_regime') else 'UNKNOWN'
        }
    
    def _save_trade_with_diagnostics(self, position: Position, exit_snapshot: Dict, slippage: float):
        """Save trade with full diagnostic snapshots"""
        try:
            import asyncio
            from trade_persistence import save_complete_trade
            
            # Build trade data
            trade_data = position.to_dict()
            trade_data['trade_id'] = position.position_id
            trade_data['strategy'] = position.pattern
            trade_data['sl_price'] = position.stop_loss_price
            trade_data['target_price'] = position.target_price
            trade_data['gross_pnl'] = position.realized_pnl
            trade_data['bfe'] = position.highest_price - position.entry_price  # Best favorable excursion
            trade_data['bae'] = position.entry_price - position.stop_loss_price  # Max adverse (SL distance)
            trade_data['volatility_regime'] = position.volatility_regime
            trade_data['hold_time_seconds'] = int(time.time() - position.entry_time)
            
            # Build entry snapshot from stored position data
            entry_snapshot = {
                'regime': getattr(position, 'regime', ''),
                'trade_quality_score': getattr(position, 'trade_quality_score', 0),
                'range_percentile': getattr(position, 'range_percentile', 0),
                'volume_percentile': getattr(position, 'volume_percentile', 0),
                'spread_percentile': getattr(position, 'spread_percentile', 0),
                'momentum_value': getattr(position, 'entry_momentum', 0),
                'index_trend_strength': getattr(position, 'index_trend_strength', 0),
                'consecutive_ticks_same_dir': getattr(position, 'entry_consecutive_ticks', 0),
                'index_vs_vwap': getattr(position, 'entry_index_vs_vwap', ''),
                'option_vs_vwap': getattr(position, 'entry_option_vs_vwap', ''),
                'ema_alignment': getattr(position, 'entry_ema_alignment', False),
                'candle_range': position.entry_atr,
                'sl_from_candle': position.entry_price - position.stop_loss_price,
                'rr_ratio': 1.2
            }
            
            # Build order data
            entry_order = {
                'order_id': position.entry_order_id,
                'trade_id': position.position_id,
                'order_type': 'ENTRY',
                'symbol': position.symbol,
                'quantity': position.quantity,
                'intended_price': position.entry_price,
                'filled_price': position.entry_price,
                'slippage_points': 0,
                'slippage_pct': 0,
                'fill_time_ms': 50,  # Simulated
                'partial_fill': False
            }
            
            exit_order = {
                'order_id': position.exit_order_id,
                'trade_id': position.position_id,
                'order_type': 'EXIT',
                'symbol': position.symbol,
                'quantity': position.quantity,
                'intended_price': position.exit_price,
                'filled_price': position.exit_price,
                'slippage_points': slippage,
                'slippage_pct': slippage / position.exit_price * 100 if position.exit_price > 0 else 0,
                'fill_time_ms': 50,  # Simulated
                'partial_fill': False
            }
            
            # Save asynchronously
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.create_task(save_complete_trade(
                    trade_data, entry_snapshot, exit_snapshot, entry_order, exit_order
                ))
            else:
                loop.run_until_complete(save_complete_trade(
                    trade_data, entry_snapshot, exit_snapshot, entry_order, exit_order
                ))
                
        except Exception as e:
            logger.debug(f"Could not save diagnostic trade data: {e}")
    
    async def run_cycle(self) -> None:
        """Single processing cycle with performance tracking"""
        start = time.perf_counter()
        
        # Check exits first
        exits = self.check_exits()
        if exits:
            self.execute_exits(exits)
        
        # Scan for entries
        await self.scan_for_entries()
        
        # Track performance
        elapsed_ms = (time.perf_counter() - start) * 1000
        self.cycle_times.append(elapsed_ms)
    
    def get_stats(self) -> Dict:
        """Get comprehensive statistics"""
        analytics = self.oms.get_analytics()
        
        avg_cycle_time = np.mean(list(self.cycle_times)) if self.cycle_times else 0
        
        return {
            **analytics,
            'consecutive_losses': self.consecutive_losses,
            'daily_loss': round(self.daily_loss, 2),
            'paused': self.paused,
            'avg_cycle_time_ms': round(avg_cycle_time, 2),
            'numba_enabled': NUMBA_AVAILABLE,
            'by_index': {
                name: {
                    'spot': monitor.spot_price,
                    'atm': monitor.atm_strike,
                    'trend': monitor.index_ta.trend
                }
                for name, monitor in self.monitors.items()
            },
            # PRO ENHANCEMENT: Self-preserving system status
            'pro_status': {
                'health_score': self.health_governor.health_score,
                'health_status': self.health_governor.status,
                'reduce_risk': self.health_governor.reduce_risk,
                'loss_cluster_active': self.loss_detector.reduce_size,
                'disabled_regimes': list(self.loss_detector.disabled_regimes),
                'disabled_directions': list(self.loss_detector.disabled_directions),
            }
        }
    
    def get_technical_summary(self) -> Dict:
        return {name: monitor.get_summary() for name, monitor in self.monitors.items()}
    
    def get_open_positions(self) -> List[Dict]:
        return self.oms.get_open_positions()
    
    def get_trade_history(self, limit: int = 50) -> List[Dict]:
        """Get recent trade history"""
        history = self.oms.closed_positions[-limit:]
        return [p.to_dict() for p in reversed(history)]
    
    # =================================================================
    # TELEGRAM DAILY SUMMARY
    # =================================================================
    
    def send_daily_summary(self) -> bool:
        """
        Send daily trading summary via Telegram.
        Call this at end of day (e.g., after 3:30 PM market close).
        
        Returns:
            True if notification sent successfully
        """
        analytics = self.oms.get_analytics()
        closed = self.oms.closed_positions
        
        if not closed:
            logger.info("No trades to summarize")
            return False
        
        # Calculate summary stats
        total_trades = analytics['total_trades']
        winning_trades = analytics['winning_trades']
        losing_trades = analytics['losing_trades']
        
        # Calculate P&L
        gross_pnl = sum(p.realized_pnl for p in closed)
        net_pnl = sum(p.net_pnl for p in closed)
        total_charges = sum(p.charges for p in closed)
        
        # Best and worst trades
        best_trade_pnl = max((p.net_pnl for p in closed), default=0)
        worst_trade_pnl = min((p.net_pnl for p in closed), default=0)
        
        # Average hold time
        hold_times = [
            (p.exit_time - p.entry_time) 
            for p in closed 
            if p.exit_time and p.entry_time
        ]
        avg_hold_time = sum(hold_times) / len(hold_times) if hold_times else 0
        
        # Send the summary
        return self.telegram.notify_daily_summary(
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            gross_pnl=gross_pnl,
            net_pnl=net_pnl,
            total_charges=total_charges,
            best_trade_pnl=best_trade_pnl,
            worst_trade_pnl=worst_trade_pnl,
            avg_hold_time=avg_hold_time
        )
    
    def send_session_end_notification(self) -> bool:
        """Send session end notification with summary"""
        analytics = self.oms.get_analytics()
        mode = 'PAPER' if self.oms.paper_trading else 'LIVE'
        
        return self.telegram.notify_session_end(
            mode=mode,
            trades=analytics['total_trades'],
            net_pnl=analytics['total_pnl']
        )
    
    def send_risk_alert(self, alert_type: str, message: str, severity: str = "HIGH") -> bool:
        """Send a risk alert notification"""
        return self.telegram.notify_risk_alert(
            alert_type=alert_type,
            message_text=message,
            severity=severity
        )
    
    def get_telegram_stats(self) -> Dict:
        """Get Telegram notification statistics"""
        return self.telegram.get_stats()
    
    # =================================================================
    # POST-TRADE DIAGNOSTICS (CHATGPT ENHANCEMENT)
    # =================================================================
    
    def update_diagnostics(self, trade: Position, is_winner: bool, slippage: float = 0):
        """Update diagnostics after each trade for self-analysis"""
        with self._lock:
            # Track by regime
            regime = trade.volatility_regime if hasattr(trade, 'volatility_regime') else 1
            regime_key = f"regime_{regime}"
            if regime_key not in self.diagnostics['trades_by_regime']:
                self.diagnostics['trades_by_regime'][regime_key] = {'wins': 0, 'losses': 0}
            if is_winner:
                self.diagnostics['trades_by_regime'][regime_key]['wins'] += 1
            else:
                self.diagnostics['trades_by_regime'][regime_key]['losses'] += 1
            
            # Track slippage by hour
            hour = datetime.now().hour
            hour_key = f"hour_{hour}"
            if hour_key not in self.diagnostics['slippage_by_time']:
                self.diagnostics['slippage_by_time'][hour_key] = []
            self.diagnostics['slippage_by_time'][hour_key].append(slippage)
            
            # Track loss clusters
            if is_winner:
                if self.diagnostics['current_loss_streak'] > 1:
                    self.diagnostics['loss_clusters'].append(self.diagnostics['current_loss_streak'])
                self.diagnostics['current_loss_streak'] = 0
            else:
                self.diagnostics['current_loss_streak'] += 1
            
            # Update strategy health score
            self._update_strategy_health()
            self.diagnostics['last_diagnostic_update'] = datetime.now().isoformat()
    
    def _update_strategy_health(self):
        """Calculate strategy health score (0-100)"""
        score = 100
        
        # Penalize for low win rate in any regime
        for regime, stats in self.diagnostics['trades_by_regime'].items():
            total = stats['wins'] + stats['losses']
            if total >= 5:  # Need at least 5 trades
                win_rate = stats['wins'] / total
                if win_rate < 0.4:  # Below 40% is bad
                    score -= 15
                elif win_rate < 0.45:
                    score -= 10
        
        # Penalize for consecutive losses
        if self.diagnostics['current_loss_streak'] >= 3:
            score -= 20
        elif self.diagnostics['current_loss_streak'] >= 2:
            score -= 10
        
        # Penalize for high slippage
        all_slippage = []
        for hour_data in self.diagnostics['slippage_by_time'].values():
            all_slippage.extend(hour_data)
        if all_slippage and len(all_slippage) > 5:
            avg_slippage = sum(all_slippage) / len(all_slippage)
            if avg_slippage > 2.0:  # > 2 Rs avg slippage is bad
                score -= 15
        
        self.diagnostics['strategy_health_score'] = max(0, min(100, score))
    
    def get_diagnostics(self) -> Dict:
        """Get current diagnostics for monitoring"""
        with self._lock:
            # Calculate win rates by regime
            regime_win_rates = {}
            for regime, stats in self.diagnostics['trades_by_regime'].items():
                total = stats['wins'] + stats['losses']
                if total > 0:
                    regime_win_rates[regime] = {
                        'win_rate': round(stats['wins'] / total * 100, 1),
                        'total_trades': total
                    }
            
            return {
                'health_score': self.diagnostics['strategy_health_score'],
                'current_loss_streak': self.diagnostics['current_loss_streak'],
                'regime_win_rates': regime_win_rates,
                'loss_clusters': self.diagnostics['loss_clusters'][-10:],  # Last 10
                'last_update': self.diagnostics['last_diagnostic_update']
            }
    
    def is_strategy_healthy(self) -> bool:
        """Check if strategy should continue trading"""
        return self.diagnostics['strategy_health_score'] >= 50


# =============================================================================
# BACKWARD COMPATIBILITY
# =============================================================================

MultiIndexScalpingEngine = ScalpingEngine
NIFTY_LOT_SIZE = INDICES['NIFTY']['lot_size']
BANKNIFTY_LOT_SIZE = INDICES['BANKNIFTY']['lot_size']


def calculate_breakeven(lot_size: int = 75) -> float:
    """Calculate minimum move needed to break even after charges"""
    return round(70 / lot_size, 2)


# =============================================================================
# TEST
# =============================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("MFT HIGH-PERFORMANCE OPTIONS SCALPING ENGINE")
    print("=" * 70)
    print(f"\nNumba JIT: {'ENABLED (C-speed)' if NUMBA_AVAILABLE else 'DISABLED (Python fallback)'}")
    print(f"\nCONFIGURATION:")
    print(f"  Indices: {list(INDICES.keys())}")
    print(f"  DYNAMIC TARGETS: ATR x {DEFAULT_TARGET_ATR_MULT} (min {MIN_TARGET_POINTS}, max {MAX_TARGET_POINTS})")
    print(f"  Max Positions: {MAX_POSITIONS}")
    print(f"  Max Daily Loss: ₹{MAX_DAILY_LOSS}")
    print(f"  Account Capital: ₹{ACCOUNT_CAPITAL:,}")
    print(f"  Risk per Trade: {RISK_PER_TRADE_PCT}%")
    
    print(f"\nSTRATEGIES:")
    for pattern in ScalpPattern:
        print(f"  • {pattern.value}")
    
    print(f"\nINDICATORS:")
    print(f"  • RSI (period: {RSI_PERIOD}, oversold: {RSI_OVERSOLD}, overbought: {RSI_OVERBOUGHT})")
    print(f"  • VWAP with standard deviation bands")
    print(f"  • Support/Resistance (percentile + swing points)")
    print(f"  • Pivot Points (Classic Floor)")
    print(f"  • EMA (5, 13)")
    print(f"  • Momentum (5-period ROC)")
    
    # Test position sizing
    print(f"\nPOSITION SIZING TEST:")
    test_entry = 150.0
    test_stop = 147.5  # 2.5 Rs stop
    test_lots = calculate_position_size(test_entry, test_stop, 75)
    print(f"  Entry: {test_entry} | Stop: {test_stop} | Lots: {test_lots}")
    
    # Test Numba performance
    if NUMBA_AVAILABLE:
        import timeit
        
        prices = np.random.uniform(100, 200, 100).astype(np.float64)
        volumes = np.random.uniform(1, 1000, 100).astype(np.float64)
        highs = prices * 1.01
        lows = prices * 0.99
        
        # Warm up JIT
        calc_ema_fast(prices, 5)
        calc_vwap_fast(prices, volumes)
        calc_rsi_fast(prices, 14)
        find_pivot_sr_fast(highs, lows, prices)
        
        # Benchmark
        print(f"\nBENCHMARK (10K iterations):")
        
        ema_time = timeit.timeit(lambda: calc_ema_fast(prices, 5), number=10000) / 10000 * 1000
        print(f"  EMA:        {ema_time:.4f} ms")
        
        vwap_time = timeit.timeit(lambda: calc_vwap_fast(prices, volumes), number=10000) / 10000 * 1000
        print(f"  VWAP:       {vwap_time:.4f} ms")
        
        rsi_time = timeit.timeit(lambda: calc_rsi_fast(prices, 14), number=10000) / 10000 * 1000
        print(f"  RSI:        {rsi_time:.4f} ms")
        
        sr_time = timeit.timeit(lambda: find_support_resistance_fast(prices), number=10000) / 10000 * 1000
        print(f"  S/R:        {sr_time:.4f} ms")
        
        pivot_time = timeit.timeit(lambda: find_pivot_sr_fast(highs, lows, prices), number=10000) / 10000 * 1000
        print(f"  Pivot:      {pivot_time:.4f} ms")
        
        total_time = ema_time + vwap_time + rsi_time + sr_time + pivot_time
        print(f"  -----------------")
        print(f"  TOTAL:      {total_time:.4f} ms per tick")
        
        if total_time < 1.0:
            print(f"\n✓ Sub-millisecond performance achieved!")
    
    print("\n" + "=" * 70)
