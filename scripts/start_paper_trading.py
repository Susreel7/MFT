#!/usr/bin/env python3
"""
MFT Trading System - Start Paper Trading with Live Data

This script:
1. Validates Kite API credentials
2. Fetches NIFTY 50 option chain
3. Subscribes to options data via Market Data Gateway
4. Starts paper trading flow

Usage:
    python scripts/start_paper_trading.py
    python scripts/start_paper_trading.py --strikes 5  # Subscribe to 5 strikes each side
    python scripts/start_paper_trading.py --expiry weekly  # Use weekly expiry
"""

import os
import sys
import json
import time
import argparse
import requests
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add parent directory
sys.path.insert(0, str(Path(__file__).parent.parent))

import yaml

# =============================================================================
# Configuration
# =============================================================================

SERVICES = {
    'market_data_gateway': 'http://localhost:8001',
    'strategy_engine': 'http://localhost:8015',
    'risk_engine': 'http://localhost:8007',
    'oms': 'http://localhost:8008',
    'broker_adapter': 'http://localhost:8010',
    'monitoring': 'http://localhost:8011',
    'external_data': 'http://localhost:8012',
}

# NIFTY 50 instrument token
NIFTY_TOKEN = 256265
BANKNIFTY_TOKEN = 260105

# =============================================================================
# Logging
# =============================================================================

def log_info(msg):
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] [INFO] {msg}")

def log_error(msg):
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] [ERROR] {msg}")

def log_success(msg):
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] [OK] {msg}")

def log_warning(msg):
    ts = datetime.now().strftime('%H:%M:%S')
    print(f"[{ts}] [WARN] {msg}")

# =============================================================================
# Credentials
# =============================================================================

def load_credentials() -> Dict:
    """Load credentials from YAML file."""
    paths = [
        Path(__file__).parent.parent / 'config' / 'credentials.yaml',
        Path('config/credentials.yaml'),
    ]
    
    for path in paths:
        if path.exists():
            with open(path, 'r') as f:
                return yaml.safe_load(f)
    
    raise FileNotFoundError("credentials.yaml not found")

def validate_kite_credentials() -> Tuple[bool, str, Optional[Dict]]:
    """Validate Kite API credentials."""
    creds = load_credentials()
    zerodha = creds.get('zerodha', {})
    
    api_key = zerodha.get('api_key', '')
    access_token = zerodha.get('access_token', '')
    
    if not api_key or not access_token:
        return False, "API key or access token missing", None
    
    # Test the credentials
    try:
        from kiteconnect import KiteConnect
        
        kite = KiteConnect(api_key=api_key)
        kite.set_access_token(access_token)
        
        # Get profile to verify
        profile = kite.profile()
        
        return True, f"Authenticated as: {profile.get('user_name', 'Unknown')} ({profile.get('user_id', '')})", {
            'kite': kite,
            'api_key': api_key,
            'access_token': access_token,
            'user_id': profile.get('user_id', '')
        }
        
    except Exception as e:
        return False, f"Authentication failed: {e}", None

# =============================================================================
# Option Chain
# =============================================================================

def get_nifty_option_tokens(kite, num_strikes: int = 5, expiry_type: str = 'weekly') -> Dict:
    """
    Get NIFTY 50 option chain instrument tokens.
    
    Returns dict with CE and PE tokens for nearby strikes.
    """
    log_info(f"Fetching NIFTY option chain ({num_strikes} strikes, {expiry_type} expiry)...")
    
    try:
        # Get current NIFTY LTP
        quote = kite.ltp([f"NSE:{NIFTY_TOKEN}"])
        nifty_ltp = quote.get(f'NSE:{NIFTY_TOKEN}', {}).get('last_price', 0)
        
        if nifty_ltp == 0:
            # Try alternative
            quote = kite.ltp(["NSE:NIFTY 50"])
            nifty_ltp = quote.get('NSE:NIFTY 50', {}).get('last_price', 0)
        
        if nifty_ltp == 0:
            log_warning("Could not get NIFTY LTP, using 24000 as default")
            nifty_ltp = 24000
        
        log_info(f"NIFTY 50 LTP: {nifty_ltp}")
        
        # Calculate ATM strike (round to nearest 50)
        atm_strike = round(nifty_ltp / 50) * 50
        log_info(f"ATM Strike: {atm_strike}")
        
        # Get all NFO instruments
        instruments = kite.instruments("NFO")
        
        # Filter NIFTY options
        nifty_options = [
            i for i in instruments 
            if i['name'] == 'NIFTY' and i['instrument_type'] in ['CE', 'PE']
        ]
        
        if not nifty_options:
            log_error("No NIFTY options found!")
            return {}
        
        # Get nearest expiry
        today = datetime.now().date()
        expiries = sorted(set(i['expiry'] for i in nifty_options if i['expiry'] >= today))
        
        if not expiries:
            log_error("No valid expiries found!")
            return {}
        
        # Select expiry based on type
        if expiry_type == 'weekly':
            target_expiry = expiries[0]  # Nearest
        elif expiry_type == 'monthly':
            # Find last Thursday of month
            for exp in expiries:
                if exp.day > 20:  # Likely monthly expiry
                    target_expiry = exp
                    break
            else:
                target_expiry = expiries[0]
        else:
            target_expiry = expiries[0]
        
        log_info(f"Selected Expiry: {target_expiry}")
        
        # Get strikes around ATM
        strikes_to_subscribe = []
        for i in range(-num_strikes, num_strikes + 1):
            strike = atm_strike + (i * 50)
            strikes_to_subscribe.append(strike)
        
        log_info(f"Strikes to subscribe: {strikes_to_subscribe}")
        
        # Find instrument tokens
        option_tokens = {
            'CE': {},
            'PE': {},
            'all_tokens': []
        }
        
        for opt in nifty_options:
            if opt['expiry'] == target_expiry and opt['strike'] in strikes_to_subscribe:
                token = opt['instrument_token']
                strike = opt['strike']
                opt_type = opt['instrument_type']
                
                option_tokens[opt_type][strike] = {
                    'token': token,
                    'tradingsymbol': opt['tradingsymbol'],
                    'lot_size': opt['lot_size']
                }
                option_tokens['all_tokens'].append(token)
        
        log_success(f"Found {len(option_tokens['all_tokens'])} option instruments")
        
        # Add spot token
        option_tokens['spot'] = {
            'NIFTY': NIFTY_TOKEN,
            'BANKNIFTY': BANKNIFTY_TOKEN
        }
        option_tokens['all_tokens'].extend([NIFTY_TOKEN, BANKNIFTY_TOKEN])
        
        return option_tokens
        
    except Exception as e:
        log_error(f"Error fetching option chain: {e}")
        return {}

# =============================================================================
# Service Health Checks
# =============================================================================

def check_services() -> Dict[str, bool]:
    """Check if all required services are healthy."""
    log_info("Checking service health...")
    
    results = {}
    for name, url in SERVICES.items():
        try:
            resp = requests.get(f"{url}/health", timeout=5)
            healthy = resp.status_code == 200 and resp.json().get('status') == 'healthy'
            results[name] = healthy
            
            if healthy:
                mode = resp.json().get('mode', 'unknown')
                log_success(f"  {name}: healthy (mode={mode})")
            else:
                log_error(f"  {name}: unhealthy")
                
        except Exception as e:
            results[name] = False
            log_error(f"  {name}: not reachable ({e})")
    
    return results

def get_gateway_status() -> Dict:
    """Get Market Data Gateway status."""
    try:
        resp = requests.get(f"{SERVICES['market_data_gateway']}/stats", timeout=5)
        return resp.json() if resp.status_code == 200 else {}
    except:
        return {}

# =============================================================================
# Subscribe to Options
# =============================================================================

def subscribe_to_instruments(tokens: List[int]) -> bool:
    """Subscribe Market Data Gateway to instruments."""
    log_info(f"Subscribing to {len(tokens)} instruments...")
    
    try:
        resp = requests.post(
            f"{SERVICES['market_data_gateway']}/subscribe",
            json={'instruments': tokens},
            timeout=10
        )
        
        if resp.status_code == 200:
            result = resp.json()
            log_success(f"Subscribed! Total subscriptions: {result.get('total', 0)}")
            return True
        else:
            log_error(f"Subscribe failed: {resp.text}")
            return False
            
    except Exception as e:
        log_error(f"Subscribe error: {e}")
        return False

# =============================================================================
# Paper Trading Status
# =============================================================================

def get_paper_trading_status() -> Dict:
    """Get overall paper trading status."""
    status = {
        'timestamp': datetime.now().isoformat(),
        'services': {},
        'data_flow': {},
        'positions': [],
        'pnl': {}
    }
    
    # Check each service
    for name, url in SERVICES.items():
        try:
            resp = requests.get(f"{url}/health", timeout=3)
            if resp.status_code == 200:
                status['services'][name] = resp.json()
        except:
            status['services'][name] = {'status': 'unreachable'}
    
    # Get gateway stats
    try:
        resp = requests.get(f"{SERVICES['market_data_gateway']}/stats", timeout=3)
        if resp.status_code == 200:
            status['data_flow']['gateway'] = resp.json()
    except:
        pass
    
    # Get risk status
    try:
        resp = requests.get(f"{SERVICES['risk_engine']}/status", timeout=3)
        if resp.status_code == 200:
            status['data_flow']['risk'] = resp.json()
    except:
        pass
    
    # Get OMS orders
    try:
        resp = requests.get(f"{SERVICES['oms']}/orders", timeout=3)
        if resp.status_code == 200:
            status['positions'] = resp.json().get('orders', [])
    except:
        pass
    
    return status

def print_paper_trading_dashboard(status: Dict):
    """Print paper trading dashboard."""
    print("\n" + "=" * 70)
    print("  MFT PAPER TRADING DASHBOARD")
    print("=" * 70)
    print(f"  Time: {status['timestamp']}")
    print("-" * 70)
    
    # Services
    print("\n  SERVICES:")
    for name, info in status.get('services', {}).items():
        st = info.get('status', 'unknown')
        mode = info.get('mode', '')
        icon = "[OK]" if st == 'healthy' else "[!!]"
        print(f"    {icon} {name}: {st} {f'({mode})' if mode else ''}")
    
    # Data Flow
    gateway = status.get('data_flow', {}).get('gateway', {})
    if gateway:
        ds = gateway.get('data_source', {})
        print(f"\n  DATA FLOW:")
        print(f"    Mode: {ds.get('mode', 'unknown')}")
        print(f"    Connected: {ds.get('connected', False)}")
        print(f"    Ticks: {ds.get('tick_count', 0)}")
        print(f"    TPS: {ds.get('ticks_per_second', 0)}")
        print(f"    Subscriptions: {ds.get('subscription_count', 0)}")
    
    # Orders/Positions
    positions = status.get('positions', [])
    if positions:
        print(f"\n  ORDERS: {len(positions)}")
        for pos in positions[:5]:  # Show first 5
            print(f"    - {pos.get('order_id', 'N/A')}: {pos.get('status', 'unknown')}")
    
    print("\n" + "=" * 70)

# =============================================================================
# Main
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description='Start MFT Paper Trading with Live Market Data'
    )
    parser.add_argument(
        '--strikes', '-s',
        type=int,
        default=5,
        help='Number of strikes to subscribe on each side of ATM (default: 5)'
    )
    parser.add_argument(
        '--expiry', '-e',
        choices=['weekly', 'monthly'],
        default='weekly',
        help='Expiry type to use (default: weekly)'
    )
    parser.add_argument(
        '--monitor', '-m',
        action='store_true',
        help='Start monitoring loop after setup'
    )
    parser.add_argument(
        '--skip-options',
        action='store_true',
        help='Skip option subscription (use existing subscriptions)'
    )
    
    args = parser.parse_args()
    
    print("\n" + "=" * 70)
    print("  MFT PAPER TRADING SETUP")
    print("=" * 70)
    print(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Strikes: {args.strikes} on each side of ATM")
    print(f"  Expiry: {args.expiry}")
    print("=" * 70 + "\n")
    
    # Step 1: Check services
    print("\n[STEP 1] Checking services...")
    services_ok = check_services()
    
    critical_services = ['market_data_gateway', 'risk_engine', 'oms']
    for svc in critical_services:
        if not services_ok.get(svc, False):
            log_error(f"Critical service {svc} is not healthy!")
            log_info("Please ensure Docker services are running: docker-compose up -d")
            sys.exit(1)
    
    # Step 2: Validate Kite credentials
    print("\n[STEP 2] Validating Kite API credentials...")
    creds_ok, msg, kite_data = validate_kite_credentials()
    
    if not creds_ok:
        log_error(msg)
        log_info("\nTo refresh your access token:")
        log_info("  1. Run: .\\scripts\\test-zerodha-api.ps1")
        log_info("  2. Follow the login flow")
        log_info("  3. Update access_token in config/credentials.yaml")
        sys.exit(1)
    
    log_success(msg)
    
    # Step 3: Get option tokens and subscribe
    if not args.skip_options:
        print("\n[STEP 3] Fetching NIFTY option chain...")
        option_tokens = get_nifty_option_tokens(
            kite_data['kite'],
            num_strikes=args.strikes,
            expiry_type=args.expiry
        )
        
        if not option_tokens or not option_tokens.get('all_tokens'):
            log_error("Failed to get option tokens!")
            sys.exit(1)
        
        # Print option summary
        print(f"\n  Option Chain Summary:")
        print(f"    CE Strikes: {len(option_tokens.get('CE', {}))}")
        print(f"    PE Strikes: {len(option_tokens.get('PE', {}))}")
        print(f"    Total Instruments: {len(option_tokens['all_tokens'])}")
        
        # Subscribe
        print("\n[STEP 4] Subscribing to instruments...")
        if not subscribe_to_instruments(option_tokens['all_tokens']):
            log_warning("Subscription may have failed, continuing anyway...")
    else:
        log_info("Skipping option subscription (--skip-options)")
    
    # Step 4: Check gateway status
    print("\n[STEP 5] Checking Market Data Gateway status...")
    time.sleep(2)  # Wait for subscriptions to take effect
    
    gateway_status = get_gateway_status()
    ds = gateway_status.get('data_source', {})
    
    print(f"  Mode: {ds.get('mode', 'unknown')}")
    print(f"  Connected: {ds.get('connected', False)}")
    print(f"  Subscriptions: {ds.get('subscription_count', 0)}")
    print(f"  Ticks Received: {ds.get('tick_count', 0)}")
    
    if ds.get('mode') == 'simulation':
        log_warning("\n  Gateway is in SIMULATION mode!")
        log_warning("  This could mean:")
        log_warning("    1. Market is closed")
        log_warning("    2. Kite credentials are invalid")
        log_warning("    3. WebSocket connection failed")
        log_info("\n  To force realtime mode, set OPERATING_MODE=realtime")
    elif ds.get('mode') == 'realtime_websocket' and ds.get('connected'):
        log_success("\n  Gateway is connected to LIVE market data!")
    
    # Final status
    print("\n" + "=" * 70)
    print("  PAPER TRADING READY!")
    print("=" * 70)
    print(f"""
  The system is now configured for paper trading.
  
  What's happening:
  1. Market Data Gateway receiving ticks (mode: {ds.get('mode', 'unknown')})
  2. Data published to Redis streams
  3. Feature Engine calculating indicators
  4. Strategy Engine generating signals
  5. Risk Engine validating trades
  6. OMS executing paper orders
  
  Monitor endpoints:
  - Gateway Stats: http://localhost:8001/stats
  - Strategy Signals: http://localhost:8015/signals/current
  - Risk Status: http://localhost:8007/status
  - OMS Orders: http://localhost:8008/orders
  - Monitoring: http://localhost:8011/health
  
  Grafana Dashboard: http://localhost:3001 (admin/admin)
    """)
    print("=" * 70)
    
    # Monitoring loop
    if args.monitor:
        print("\nStarting monitoring loop (Ctrl+C to exit)...")
        try:
            while True:
                time.sleep(10)
                status = get_paper_trading_status()
                print_paper_trading_dashboard(status)
        except KeyboardInterrupt:
            print("\nMonitoring stopped.")

if __name__ == '__main__':
    main()

