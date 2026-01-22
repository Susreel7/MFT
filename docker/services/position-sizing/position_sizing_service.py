"""
MFT Trading System - Position Sizing Service (Python Stub)
Dynamic position sizing based on risk parameters
Port: 8009
"""

import os
import json
import logging
import math
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

# Configure logging
logging.basicConfig(
    level=getattr(logging, os.getenv('LOG_LEVEL', 'INFO')),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('position-sizing')

# Configuration
HOST = os.getenv('POSITION_HOST', '0.0.0.0')
PORT = int(os.getenv('POSITION_PORT', '8009'))

# Default risk parameters
DEFAULT_RISK_PER_TRADE = float(os.getenv('RISK_PER_TRADE', '0.01'))  # 1%
DEFAULT_MAX_POSITION = int(os.getenv('MAX_POSITION', '50'))
DEFAULT_ACCOUNT_SIZE = float(os.getenv('ACCOUNT_SIZE', '1000000'))


class PositionSizingHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        logger.info("%s - %s", self.address_string(), format % args)

    def send_json(self, data, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == '/health':
            self.send_json({
                'status': 'healthy',
                'service': 'position-sizing',
                'default_risk': DEFAULT_RISK_PER_TRADE,
                'max_position': DEFAULT_MAX_POSITION,
                'timestamp': datetime.now().isoformat()
            })
        elif path == '/metrics':
            metrics = """# HELP position_sizing_requests_total Total sizing requests
# TYPE position_sizing_requests_total counter
position_sizing_requests_total 0
# HELP position_sizing_default_risk Default risk per trade
# TYPE position_sizing_default_risk gauge
position_sizing_default_risk {:.4f}
""".format(DEFAULT_RISK_PER_TRADE)
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(metrics.encode())
        elif path == '/api/v1/config':
            self.send_json({
                'risk_per_trade': DEFAULT_RISK_PER_TRADE,
                'max_position': DEFAULT_MAX_POSITION,
                'account_size': DEFAULT_ACCOUNT_SIZE
            })
        else:
            self.send_json({'error': 'Not found'}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode() if content_length > 0 else '{}'
        
        try:
            data = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self.send_json({'error': 'Invalid JSON'}, 400)
            return

        if path == '/api/v1/calculate':
            # Extract parameters
            entry_price = float(data.get('entry_price', 0))
            stop_loss = float(data.get('stop_loss', 0))
            account_size = float(data.get('account_size', DEFAULT_ACCOUNT_SIZE))
            risk_percent = float(data.get('risk_percent', DEFAULT_RISK_PER_TRADE))
            max_position = int(data.get('max_position', DEFAULT_MAX_POSITION))
            
            if entry_price <= 0 or stop_loss <= 0:
                self.send_json({'error': 'Invalid entry_price or stop_loss'}, 400)
                return
            
            # Calculate risk per share
            risk_per_share = abs(entry_price - stop_loss)
            
            if risk_per_share <= 0:
                self.send_json({'error': 'Stop loss must be different from entry'}, 400)
                return
            
            # Calculate position size
            risk_amount = account_size * risk_percent
            raw_size = math.floor(risk_amount / risk_per_share)
            position_size = min(raw_size, max_position)
            
            result = {
                'position_size': position_size,
                'raw_size': raw_size,
                'capped': raw_size > max_position,
                'risk_per_share': round(risk_per_share, 2),
                'total_risk': round(position_size * risk_per_share, 2),
                'risk_percent_actual': round((position_size * risk_per_share) / account_size, 4),
                'notional_value': round(position_size * entry_price, 2)
            }
            
            logger.info(f"Position calculated: {position_size} shares, risk={result['total_risk']}")
            self.send_json(result)
        elif path == '/api/v1/kelly':
            # Kelly Criterion calculation
            win_rate = float(data.get('win_rate', 0.5))
            avg_win = float(data.get('avg_win', 1.0))
            avg_loss = float(data.get('avg_loss', 1.0))
            
            if avg_loss <= 0:
                self.send_json({'error': 'avg_loss must be positive'}, 400)
                return
            
            # Kelly formula: f* = (bp - q) / b
            # where b = avg_win/avg_loss, p = win_rate, q = 1 - p
            b = avg_win / avg_loss
            p = win_rate
            q = 1 - p
            kelly = (b * p - q) / b
            
            # Half-Kelly for safety
            half_kelly = kelly / 2
            
            self.send_json({
                'kelly_fraction': round(max(0, kelly), 4),
                'half_kelly': round(max(0, half_kelly), 4),
                'recommended': 'half_kelly',
                'win_rate': win_rate,
                'risk_reward': round(b, 2)
            })
        else:
            self.send_json({'error': 'Not found'}, 404)


def main():
    logger.info(f"Starting Position Sizing Service on {HOST}:{PORT}")
    logger.info(f"Default Risk: {DEFAULT_RISK_PER_TRADE*100:.1f}%, Max Position: {DEFAULT_MAX_POSITION}")
    
    server = HTTPServer((HOST, PORT), PositionSizingHandler)
    
    try:
        logger.info("Position Sizing Service is ready")
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        server.shutdown()


if __name__ == '__main__':
    main()

