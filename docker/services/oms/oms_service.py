"""
MFT Trading System - Order Management Service (Python Stub)
Order lifecycle, execution algorithms, spread order management
Port: 8008
"""

import os
import json
import logging
import uuid
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

# Configure logging
logging.basicConfig(
    level=getattr(logging, os.getenv('LOG_LEVEL', 'INFO')),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('oms')

# Configuration
HOST = os.getenv('OMS_HOST', '0.0.0.0')
PORT = int(os.getenv('OMS_PORT', '8008'))
EXECUTION_MODE = os.getenv('EXECUTION_MODE', 'paper')

# Order state
orders = {}
executions = []


class OMSHandler(BaseHTTPRequestHandler):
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
                'service': 'oms',
                'mode': EXECUTION_MODE,
                'active_orders': len([o for o in orders.values() if o['status'] in ['NEW', 'PARTIAL']]),
                'timestamp': datetime.now().isoformat()
            })
        elif path == '/metrics':
            active = len([o for o in orders.values() if o['status'] in ['NEW', 'PARTIAL']])
            filled = len([o for o in orders.values() if o['status'] == 'FILLED'])
            metrics = f"""# HELP oms_orders_active Active orders
# TYPE oms_orders_active gauge
oms_orders_active {active}
# HELP oms_orders_filled_total Filled orders
# TYPE oms_orders_filled_total counter
oms_orders_filled_total {filled}
# HELP oms_executions_total Total executions
# TYPE oms_executions_total counter
oms_executions_total {len(executions)}
"""
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(metrics.encode())
        elif path == '/api/v1/orders':
            self.send_json({'orders': list(orders.values())})
        elif path.startswith('/api/v1/orders/'):
            order_id = path.split('/')[-1]
            if order_id in orders:
                self.send_json(orders[order_id])
            else:
                self.send_json({'error': 'Order not found'}, 404)
        elif path == '/api/v1/executions':
            self.send_json({'executions': executions})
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

        if path == '/api/v1/orders':
            order_id = str(uuid.uuid4())[:8].upper()
            order = {
                'order_id': order_id,
                'client_order_id': data.get('client_order_id', order_id),
                'symbol': data.get('symbol', 'UNKNOWN'),
                'quantity': data.get('quantity', 0),
                'filled_quantity': 0,
                'price': data.get('price', 0),
                'order_type': data.get('order_type', 'LIMIT'),
                'side': data.get('side', 'BUY'),
                'status': 'NEW',
                'created_at': datetime.now().isoformat(),
                'updated_at': datetime.now().isoformat()
            }
            orders[order_id] = order
            logger.info(f"Order created: {order_id} - {order['symbol']} {order['side']} {order['quantity']}")
            
            # Auto-fill in paper mode
            if EXECUTION_MODE == 'paper':
                order['status'] = 'FILLED'
                order['filled_quantity'] = order['quantity']
                order['updated_at'] = datetime.now().isoformat()
                exec_record = {
                    'execution_id': str(uuid.uuid4())[:8].upper(),
                    'order_id': order_id,
                    'quantity': order['quantity'],
                    'price': order['price'],
                    'timestamp': datetime.now().isoformat()
                }
                executions.append(exec_record)
                logger.info(f"Order filled (paper): {order_id}")
            
            self.send_json(order, 201)
        elif path.startswith('/api/v1/orders/') and path.endswith('/cancel'):
            order_id = path.split('/')[-2]
            if order_id in orders:
                orders[order_id]['status'] = 'CANCELLED'
                orders[order_id]['updated_at'] = datetime.now().isoformat()
                logger.info(f"Order cancelled: {order_id}")
                self.send_json(orders[order_id])
            else:
                self.send_json({'error': 'Order not found'}, 404)
        else:
            self.send_json({'error': 'Not found'}, 404)


def main():
    logger.info(f"Starting OMS Service on {HOST}:{PORT}")
    logger.info(f"Execution Mode: {EXECUTION_MODE}")
    
    server = HTTPServer((HOST, PORT), OMSHandler)
    
    try:
        logger.info("OMS Service is ready")
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        server.shutdown()


if __name__ == '__main__':
    main()

