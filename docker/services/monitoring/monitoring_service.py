#!/usr/bin/env python3
"""
MFT Trading System - Monitoring Service
========================================
Aggregate alerts from all services and send via Telegram
Port: 8011
"""

import os
import sys
import json
import time
import logging
import asyncio
import hashlib
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field, asdict
from enum import Enum
from collections import defaultdict

# Add parent directory for common imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'common'))

try:
    from config_loader import ConfigLoader
except ImportError:
    ConfigLoader = None

import aiohttp
from aiohttp import web
from prometheus_client import Counter, Gauge, Histogram, generate_latest, CONTENT_TYPE_LATEST

# =============================================================================
# Configuration
# =============================================================================

class AlertSeverity(str, Enum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class AlertType(str, Enum):
    TRADE_ENTRY = "TRADE_ENTRY"
    TRADE_EXIT = "TRADE_EXIT"
    POSITION_CLOSED = "POSITION_CLOSED"
    KILL_SWITCH = "KILL_SWITCH"
    RISK_BREACH = "RISK_BREACH"
    DAILY_LOSS_WARNING = "DAILY_LOSS_WARNING"
    MARGIN_WARNING = "MARGIN_WARNING"
    API_ERROR = "API_ERROR"
    API_DISCONNECT = "API_DISCONNECT"
    SERVICE_ERROR = "SERVICE_ERROR"
    SERVICE_DOWN = "SERVICE_DOWN"
    HIGH_LATENCY = "HIGH_LATENCY"
    SYSTEM_STARTUP = "SYSTEM_STARTUP"
    SYSTEM_SHUTDOWN = "SYSTEM_SHUTDOWN"
    CUSTOM = "CUSTOM"


@dataclass
class Alert:
    """Alert data structure."""
    id: str
    type: AlertType
    severity: AlertSeverity
    title: str
    message: str
    source: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict:
        return {
            'id': self.id,
            'type': self.type.value,
            'severity': self.severity.value,
            'title': self.title,
            'message': self.message,
            'source': self.source,
            'timestamp': self.timestamp.isoformat(),
            'metadata': self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'Alert':
        return cls(
            id=data.get('id', ''),
            type=AlertType(data.get('type', 'CUSTOM')),
            severity=AlertSeverity(data.get('severity', 'INFO')),
            title=data.get('title', ''),
            message=data.get('message', ''),
            source=data.get('source', 'unknown'),
            timestamp=datetime.fromisoformat(data.get('timestamp', datetime.utcnow().isoformat())),
            metadata=data.get('metadata', {})
        )


# =============================================================================
# Prometheus Metrics
# =============================================================================

ALERTS_RECEIVED = Counter(
    'mft_monitoring_alerts_received_total',
    'Total alerts received',
    ['type', 'severity', 'source']
)

ALERTS_SENT = Counter(
    'mft_monitoring_alerts_sent_total',
    'Total alerts sent via notification channels',
    ['channel']
)

ALERTS_THROTTLED = Counter(
    'mft_monitoring_alerts_throttled_total',
    'Total alerts throttled'
)

ALERTS_FAILED = Counter(
    'mft_monitoring_alerts_failed_total',
    'Total alert delivery failures',
    ['channel']
)

ALERT_QUEUE_DEPTH = Gauge(
    'mft_alert_queue_depth',
    'Current alert queue depth'
)

SERVICE_UPTIME = Gauge(
    'mft_monitoring_uptime_seconds',
    'Monitoring service uptime'
)

# =============================================================================
# Telegram Alerter
# =============================================================================

class TelegramAlerter:
    """Send alerts via Telegram Bot API."""
    
    SEVERITY_EMOJI = {
        AlertSeverity.INFO: 'ℹ️',
        AlertSeverity.LOW: '📢',
        AlertSeverity.MEDIUM: '⚠️',
        AlertSeverity.HIGH: '🔶',
        AlertSeverity.WARNING: '⚠️',
        AlertSeverity.CRITICAL: '🔴'
    }
    
    TYPE_EMOJI = {
        AlertType.TRADE_ENTRY: '📈',
        AlertType.TRADE_EXIT: '📊',
        AlertType.POSITION_CLOSED: '✅',
        AlertType.KILL_SWITCH: '🛑',
        AlertType.RISK_BREACH: '🚨',
        AlertType.DAILY_LOSS_WARNING: '💰',
        AlertType.MARGIN_WARNING: '💳',
        AlertType.API_ERROR: '❌',
        AlertType.API_DISCONNECT: '🔌',
        AlertType.SERVICE_ERROR: '⚙️',
        AlertType.SERVICE_DOWN: '💀',
        AlertType.HIGH_LATENCY: '🐢',
        AlertType.SYSTEM_STARTUP: '🚀',
        AlertType.SYSTEM_SHUTDOWN: '🔻',
        AlertType.CUSTOM: '📢'
    }
    
    def __init__(self, bot_token: str, chat_ids: Dict[str, str],
                 max_messages_per_minute: int = 20,
                 throttle_seconds: int = 60):
        self.bot_token = bot_token
        self.chat_ids = chat_ids
        self.max_messages_per_minute = max_messages_per_minute
        self.throttle_seconds = throttle_seconds
        
        self._message_count = 0
        self._minute_start = time.time()
        self._last_alerts: Dict[str, float] = {}
        
        self.logger = logging.getLogger(__name__)
    
    async def send_alert(self, alert: Alert) -> bool:
        """Send alert to Telegram."""
        if not self.bot_token:
            self.logger.warning("Telegram bot token not configured")
            return False
        
        # Check throttling
        if self._should_throttle(alert):
            ALERTS_THROTTLED.inc()
            self.logger.debug(f"Alert throttled: {alert.type.value}")
            return True
        
        # Rate limiting
        if not self._check_rate_limit():
            ALERTS_THROTTLED.inc()
            self.logger.warning("Rate limit exceeded")
            return False
        
        # Get appropriate chat ID
        chat_id = self._get_chat_id(alert.severity)
        if not chat_id:
            self.logger.warning(f"No chat ID configured for severity: {alert.severity}")
            return False
        
        # Format message
        message = self._format_message(alert)
        
        # Send
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            payload = {
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'Markdown',
                'disable_web_page_preview': True
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=10) as response:
                    if response.status == 200:
                        ALERTS_SENT.labels(channel='telegram').inc()
                        self._update_throttle(alert)
                        self._message_count += 1
                        return True
                    else:
                        text = await response.text()
                        self.logger.error(f"Telegram API error: {response.status} - {text}")
                        ALERTS_FAILED.labels(channel='telegram').inc()
                        return False
                        
        except Exception as e:
            self.logger.error(f"Failed to send Telegram message: {e}")
            ALERTS_FAILED.labels(channel='telegram').inc()
            return False
    
    def _should_throttle(self, alert: Alert) -> bool:
        """Check if alert should be throttled."""
        # Critical alerts are never throttled
        if alert.severity == AlertSeverity.CRITICAL:
            return False
        
        # Check if same type was sent recently
        key = f"{alert.type.value}:{alert.source}"
        last_sent = self._last_alerts.get(key, 0)
        
        return (time.time() - last_sent) < self.throttle_seconds
    
    def _update_throttle(self, alert: Alert) -> None:
        """Update throttle tracking."""
        key = f"{alert.type.value}:{alert.source}"
        self._last_alerts[key] = time.time()
    
    def _check_rate_limit(self) -> bool:
        """Check rate limit."""
        now = time.time()
        
        # Reset minute counter
        if now - self._minute_start >= 60:
            self._message_count = 0
            self._minute_start = now
        
        return self._message_count < self.max_messages_per_minute
    
    def _get_chat_id(self, severity: AlertSeverity) -> Optional[str]:
        """Get chat ID for severity level."""
        severity_key = severity.value.lower()
        
        # Try exact match
        if severity_key in self.chat_ids:
            return self.chat_ids[severity_key]
        
        # Fallback mapping
        if severity in (AlertSeverity.CRITICAL,):
            return self.chat_ids.get('critical') or self.chat_ids.get('high')
        elif severity in (AlertSeverity.HIGH, AlertSeverity.WARNING):
            return self.chat_ids.get('high') or self.chat_ids.get('medium')
        elif severity == AlertSeverity.MEDIUM:
            return self.chat_ids.get('medium') or self.chat_ids.get('low')
        else:
            return self.chat_ids.get('low') or self.chat_ids.get('medium')
    
    def _format_message(self, alert: Alert) -> str:
        """Format alert for Telegram."""
        sev_emoji = self.SEVERITY_EMOJI.get(alert.severity, '📢')
        type_emoji = self.TYPE_EMOJI.get(alert.type, '📢')
        
        lines = [
            f"{sev_emoji} *{alert.severity.value}*",
            f"{type_emoji} `{alert.type.value}`",
            "",
            f"*{self._escape_markdown(alert.title)}*"
        ]
        
        if alert.message:
            lines.append(self._escape_markdown(alert.message))
        
        if alert.metadata:
            lines.append("")
            for key, value in alert.metadata.items():
                lines.append(f"• {key}: `{value}`")
        
        lines.append("")
        lines.append(f"_{alert.source} • {alert.timestamp.strftime('%H:%M:%S')}_")
        
        return "\n".join(lines)
    
    @staticmethod
    def _escape_markdown(text: str) -> str:
        """Escape Markdown special characters."""
        chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
        for char in chars:
            text = text.replace(char, f'\\{char}')
        return text
    
    async def send_daily_summary(self, stats: Dict) -> bool:
        """Send daily summary."""
        message = self._format_daily_summary(stats)
        chat_id = self.chat_ids.get('medium') or self.chat_ids.get('low')
        
        if not chat_id:
            return False
        
        try:
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            payload = {
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'Markdown',
                'disable_web_page_preview': True
            }
            
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=10) as response:
                    return response.status == 200
                    
        except Exception as e:
            self.logger.error(f"Failed to send daily summary: {e}")
            return False
    
    def _format_daily_summary(self, stats: Dict) -> str:
        """Format daily summary message."""
        pnl = stats.get('realized_pnl', 0)
        trades = stats.get('total_trades', 0)
        wins = stats.get('wins', 0)
        losses = stats.get('losses', 0)
        
        pnl_emoji = "🟢" if pnl >= 0 else "🔴"
        win_rate = (wins / trades * 100) if trades > 0 else 0
        
        return f"""📋 *Daily Trading Summary*

═══════════════════

💰 *P&L*: {pnl_emoji} ₹{pnl:,.2f}

📊 *Trades*: {trades}
✅ Wins: {wins}
❌ Losses: {losses}
📈 Win Rate: {win_rate:.1f}%

📉 Max Drawdown: ₹{stats.get('max_drawdown', 0):,.2f}

═══════════════════"""


# =============================================================================
# Monitoring Service
# =============================================================================

class MonitoringService:
    """Main monitoring service."""
    
    def __init__(self, config: Dict):
        self.config = config
        self.logger = logging.getLogger(__name__)
        
        # Service config
        self.host = config.get('host', '0.0.0.0')
        self.port = config.get('port', 8011)
        
        # Telegram config
        tg_config = config.get('telegram', {})
        self.telegram = TelegramAlerter(
            bot_token=tg_config.get('bot_token', ''),
            chat_ids=tg_config.get('chat_ids', {}),
            max_messages_per_minute=tg_config.get('max_messages_per_minute', 20),
            throttle_seconds=tg_config.get('throttle_seconds', 60)
        )
        
        # Alert queue
        self.alert_queue: asyncio.Queue = asyncio.Queue()
        self.recent_alerts: List[Alert] = []
        self.max_recent_alerts = 100
        
        # Stats
        self.start_time = datetime.utcnow()
        self.alerts_by_type: Dict[str, int] = defaultdict(int)
        self.alerts_by_severity: Dict[str, int] = defaultdict(int)
        
        # HTTP app
        self.app = web.Application()
        self._setup_routes()
    
    def _setup_routes(self):
        """Setup HTTP routes."""
        self.app.router.add_get('/health', self.health_handler)
        self.app.router.add_get('/metrics', self.metrics_handler)
        self.app.router.add_post('/alerts', self.alert_handler)
        self.app.router.add_get('/alerts', self.get_alerts_handler)
        self.app.router.add_get('/stats', self.stats_handler)
        self.app.router.add_post('/test', self.test_alert_handler)
    
    async def start(self):
        """Start the service."""
        self.logger.info(f"Starting Monitoring Service on {self.host}:{self.port}")
        
        # Start alert processor
        asyncio.create_task(self._process_alerts())
        
        # Start uptime updater
        asyncio.create_task(self._update_uptime())
        
        # Send startup alert
        await self._send_startup_alert()
        
        # Start web server
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        
        self.logger.info(f"Monitoring Service running on http://{self.host}:{self.port}")
    
    async def _process_alerts(self):
        """Background task to process alerts."""
        while True:
            try:
                alert = await self.alert_queue.get()
                ALERT_QUEUE_DEPTH.set(self.alert_queue.qsize())
                
                # Update stats
                self.alerts_by_type[alert.type.value] += 1
                self.alerts_by_severity[alert.severity.value] += 1
                
                # Store in recent alerts
                self.recent_alerts.append(alert)
                if len(self.recent_alerts) > self.max_recent_alerts:
                    self.recent_alerts.pop(0)
                
                # Send to Telegram
                await self.telegram.send_alert(alert)
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.error(f"Error processing alert: {e}")
    
    async def _update_uptime(self):
        """Update uptime metric."""
        while True:
            elapsed = (datetime.utcnow() - self.start_time).total_seconds()
            SERVICE_UPTIME.set(elapsed)
            await asyncio.sleep(10)
    
    async def _send_startup_alert(self):
        """Send startup notification."""
        alert = Alert(
            id=hashlib.md5(f"startup-{time.time()}".encode()).hexdigest()[:16],
            type=AlertType.SYSTEM_STARTUP,
            severity=AlertSeverity.INFO,
            title="Monitoring Service Started",
            message="MFT Monitoring Service is now online",
            source="monitoring"
        )
        await self.alert_queue.put(alert)
    
    # =========================================================================
    # HTTP Handlers
    # =========================================================================
    
    async def health_handler(self, request: web.Request) -> web.Response:
        """Health check endpoint."""
        return web.json_response({
            'status': 'healthy',
            'service': 'mft-monitoring',
            'uptime_seconds': (datetime.utcnow() - self.start_time).total_seconds(),
            'queue_depth': self.alert_queue.qsize()
        })
    
    async def metrics_handler(self, request: web.Request) -> web.Response:
        """Prometheus metrics endpoint."""
        return web.Response(
            body=generate_latest(),
            content_type=CONTENT_TYPE_LATEST
        )
    
    async def alert_handler(self, request: web.Request) -> web.Response:
        """Receive alerts from other services."""
        try:
            data = await request.json()
            alert = Alert.from_dict(data)
            
            # Update metrics
            ALERTS_RECEIVED.labels(
                type=alert.type.value,
                severity=alert.severity.value,
                source=alert.source
            ).inc()
            
            # Queue for processing
            await self.alert_queue.put(alert)
            ALERT_QUEUE_DEPTH.set(self.alert_queue.qsize())
            
            return web.json_response({
                'status': 'accepted',
                'alert_id': alert.id
            })
            
        except Exception as e:
            self.logger.error(f"Error receiving alert: {e}")
            return web.json_response({
                'status': 'error',
                'message': str(e)
            }, status=400)
    
    async def get_alerts_handler(self, request: web.Request) -> web.Response:
        """Get recent alerts."""
        limit = int(request.query.get('limit', 50))
        severity = request.query.get('severity')
        alert_type = request.query.get('type')
        
        alerts = self.recent_alerts[-limit:]
        
        if severity:
            alerts = [a for a in alerts if a.severity.value == severity.upper()]
        if alert_type:
            alerts = [a for a in alerts if a.type.value == alert_type.upper()]
        
        return web.json_response({
            'alerts': [a.to_dict() for a in alerts],
            'total': len(alerts)
        })
    
    async def stats_handler(self, request: web.Request) -> web.Response:
        """Get alert statistics."""
        return web.json_response({
            'uptime_seconds': (datetime.utcnow() - self.start_time).total_seconds(),
            'queue_depth': self.alert_queue.qsize(),
            'total_alerts': sum(self.alerts_by_type.values()),
            'by_type': dict(self.alerts_by_type),
            'by_severity': dict(self.alerts_by_severity),
            'recent_count': len(self.recent_alerts)
        })
    
    async def test_alert_handler(self, request: web.Request) -> web.Response:
        """Send a test alert."""
        try:
            data = await request.json()
            severity = AlertSeverity(data.get('severity', 'INFO'))
            
            alert = Alert(
                id=hashlib.md5(f"test-{time.time()}".encode()).hexdigest()[:16],
                type=AlertType.CUSTOM,
                severity=severity,
                title="Test Alert",
                message=data.get('message', 'This is a test alert from the monitoring service'),
                source="monitoring",
                metadata={'test': True}
            )
            
            await self.alert_queue.put(alert)
            
            return web.json_response({
                'status': 'sent',
                'alert_id': alert.id
            })
            
        except Exception as e:
            return web.json_response({
                'status': 'error',
                'message': str(e)
            }, status=400)


# =============================================================================
# Main
# =============================================================================

def load_config() -> Dict:
    """Load configuration."""
    config = {
        'host': '0.0.0.0',
        'port': 8011,
        'telegram': {
            'bot_token': '',
            'chat_ids': {},
            'max_messages_per_minute': 20,
            'throttle_seconds': 60
        }
    }
    
    # Try to load from config files
    if ConfigLoader:
        try:
            loader = ConfigLoader()
            
            # Load credentials
            creds = loader.get('telegram', {})
            if creds:
                config['telegram']['bot_token'] = creds.get('bot_token', '')
                config['telegram']['chat_ids'] = creds.get('chat_ids', {})
            
            # Load service config
            svc_config = loader.get('monitoring_service', {})
            if svc_config:
                config['host'] = svc_config.get('host', config['host'])
                config['port'] = svc_config.get('port', config['port'])
            
            # Load alerting config
            alerting = loader.get('alerting', {})
            if alerting and 'telegram' in alerting:
                tg = alerting['telegram']
                config['telegram']['throttle_seconds'] = tg.get('throttle_seconds', 60)
                
        except Exception as e:
            logging.warning(f"Error loading config files: {e}")
    
    # Environment variable overrides
    config['telegram']['bot_token'] = os.getenv(
        'TELEGRAM_BOT_TOKEN', 
        config['telegram']['bot_token']
    )
    
    # Chat IDs from env
    if os.getenv('TELEGRAM_CHAT_ID'):
        config['telegram']['chat_ids']['medium'] = os.getenv('TELEGRAM_CHAT_ID')
    if os.getenv('TELEGRAM_CRITICAL_CHAT_ID'):
        config['telegram']['chat_ids']['critical'] = os.getenv('TELEGRAM_CRITICAL_CHAT_ID')
    if os.getenv('TELEGRAM_HIGH_CHAT_ID'):
        config['telegram']['chat_ids']['high'] = os.getenv('TELEGRAM_HIGH_CHAT_ID')
    if os.getenv('TELEGRAM_LOW_CHAT_ID'):
        config['telegram']['chat_ids']['low'] = os.getenv('TELEGRAM_LOW_CHAT_ID')
    
    config['port'] = int(os.getenv('SERVICE_PORT', config['port']))
    
    return config


async def main():
    """Main entry point."""
    # Setup logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    logger = logging.getLogger(__name__)
    
    # Load config
    config = load_config()
    
    # Log config (without sensitive data)
    logger.info(f"Starting with config: host={config['host']}, port={config['port']}")
    logger.info(f"Telegram configured: {bool(config['telegram']['bot_token'])}")
    
    # Create and start service
    service = MonitoringService(config)
    await service.start()
    
    # Keep running
    try:
        while True:
            await asyncio.sleep(3600)
    except asyncio.CancelledError:
        logger.info("Shutting down...")


if __name__ == '__main__':
    asyncio.run(main())

