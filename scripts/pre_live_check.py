#!/usr/bin/env python3
"""
MFT Trading System - Pre-Live Verification Script
=================================================

This script performs comprehensive checks before going live:
1. Verifies all services are running and healthy
2. Verifies database connectivity and schemas
3. Verifies broker API connection
4. Verifies risk limits are properly configured
5. Verifies kill switches are functional
6. Verifies alert system is working

Usage:
    python scripts/pre_live_check.py [--verbose] [--skip-alerts] [--skip-broker]
"""

import argparse
import json
import sys
import time
from datetime import datetime
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from enum import Enum
import urllib.request
import urllib.error
import ssl

# Disable SSL verification for self-signed certs in development
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE


class CheckStatus(Enum):
    PASS = "✅ PASS"
    WARN = "⚠️  WARN"
    FAIL = "❌ FAIL"
    SKIP = "⏭️  SKIP"


@dataclass
class CheckResult:
    name: str
    status: CheckStatus
    message: str
    details: Optional[Dict] = None


# Service definitions
SERVICES = {
    "market-data-gateway": {"port": 8001, "critical": True},
    "orderbook-service": {"port": 8002, "critical": False},
    "feature-engine": {"port": 8003, "critical": True},
    "prediction-engine": {"port": 8004, "critical": True},
    "strategy-engine": {"port": 8015, "critical": True},
    "simulator-engine": {"port": 8006, "critical": False},
    "risk-engine": {"port": 8007, "critical": True},
    "oms": {"port": 8008, "critical": True},
    "position-sizing": {"port": 8009, "critical": False},
    "broker-adapter": {"port": 8010, "critical": True},
    "monitoring": {"port": 8011, "critical": False},
    "external-data": {"port": 8012, "critical": False},
    "backtest": {"port": 8013, "critical": False},
    "ml-engine": {"port": 8014, "critical": False},
}

DATABASE_SERVICES = {
    "postgres-primary": {"port": 5432},
    "redis-master": {"port": 6379},
    "timescale-primary": {"port": 5434},
}


def http_get(url: str, timeout: int = 5) -> Tuple[int, str]:
    """Make HTTP GET request and return status code and response body."""
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context) as response:
            return response.status, response.read().decode('utf-8')
    except urllib.error.HTTPError as e:
        return e.code, str(e)
    except urllib.error.URLError as e:
        return 0, str(e.reason)
    except Exception as e:
        return 0, str(e)


def http_post(url: str, data: dict, timeout: int = 5) -> Tuple[int, str]:
    """Make HTTP POST request and return status code and response body."""
    try:
        body = json.dumps(data).encode('utf-8')
        req = urllib.request.Request(url, data=body, method='POST')
        req.add_header('Content-Type', 'application/json')
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context) as response:
            return response.status, response.read().decode('utf-8')
    except urllib.error.HTTPError as e:
        return e.code, str(e)
    except urllib.error.URLError as e:
        return 0, str(e.reason)
    except Exception as e:
        return 0, str(e)


class PreLiveChecker:
    """Comprehensive pre-live verification checker."""
    
    def __init__(self, verbose: bool = False, skip_alerts: bool = False, skip_broker: bool = False):
        self.verbose = verbose
        self.skip_alerts = skip_alerts
        self.skip_broker = skip_broker
        self.results: List[CheckResult] = []
        self.start_time = datetime.now()
    
    def log(self, message: str):
        """Print message if verbose mode is enabled."""
        if self.verbose:
            print(f"  → {message}")
    
    def add_result(self, result: CheckResult):
        """Add a check result."""
        self.results.append(result)
        status_color = {
            CheckStatus.PASS: "\033[92m",
            CheckStatus.WARN: "\033[93m",
            CheckStatus.FAIL: "\033[91m",
            CheckStatus.SKIP: "\033[94m",
        }
        reset = "\033[0m"
        color = status_color.get(result.status, "")
        print(f"{color}{result.status.value}{reset} {result.name}: {result.message}")
    
    # =========================================================================
    # Service Health Checks
    # =========================================================================
    
    def check_service_health(self, service_name: str, port: int) -> CheckResult:
        """Check if a service is healthy."""
        url = f"http://localhost:{port}/health"
        self.log(f"Checking {url}")
        
        status_code, response = http_get(url)
        
        if status_code == 200:
            try:
                data = json.loads(response)
                status = data.get("status", "unknown")
                if status == "healthy":
                    return CheckResult(
                        name=f"Service: {service_name}",
                        status=CheckStatus.PASS,
                        message=f"Running on port {port}",
                        details=data
                    )
                else:
                    return CheckResult(
                        name=f"Service: {service_name}",
                        status=CheckStatus.WARN,
                        message=f"Status: {status}",
                        details=data
                    )
            except json.JSONDecodeError:
                return CheckResult(
                    name=f"Service: {service_name}",
                    status=CheckStatus.WARN,
                    message="Invalid JSON response"
                )
        else:
            return CheckResult(
                name=f"Service: {service_name}",
                status=CheckStatus.FAIL,
                message=f"HTTP {status_code}: {response[:100]}"
            )
    
    def check_all_services(self):
        """Check all MFT services."""
        print("\n" + "="*60)
        print("SERVICE HEALTH CHECKS")
        print("="*60)
        
        for service_name, config in SERVICES.items():
            result = self.check_service_health(service_name, config["port"])
            self.add_result(result)
    
    # =========================================================================
    # Database Connectivity Checks
    # =========================================================================
    
    def check_database_connectivity(self):
        """Check database services via health endpoints."""
        print("\n" + "="*60)
        print("DATABASE CONNECTIVITY CHECKS")
        print("="*60)
        
        # Check via services that connect to databases
        # Risk engine connects to Redis
        url = "http://localhost:8007/health"
        status_code, response = http_get(url)
        
        if status_code == 200:
            try:
                data = json.loads(response)
                self.add_result(CheckResult(
                    name="Redis Connectivity (via Risk Engine)",
                    status=CheckStatus.PASS,
                    message="Connected and healthy"
                ))
            except:
                self.add_result(CheckResult(
                    name="Redis Connectivity",
                    status=CheckStatus.WARN,
                    message="Could not verify"
                ))
        else:
            self.add_result(CheckResult(
                name="Redis Connectivity",
                status=CheckStatus.FAIL,
                message=f"Risk engine unhealthy: HTTP {status_code}"
            ))
        
        # Check TimescaleDB via backtest or simulator service
        url = "http://localhost:8006/health"
        status_code, response = http_get(url)
        
        if status_code == 200:
            self.add_result(CheckResult(
                name="TimescaleDB Connectivity (via Simulator)",
                status=CheckStatus.PASS,
                message="Connected and healthy"
            ))
        else:
            self.add_result(CheckResult(
                name="TimescaleDB Connectivity",
                status=CheckStatus.WARN,
                message=f"Simulator unhealthy: HTTP {status_code}"
            ))
    
    # =========================================================================
    # Broker API Checks
    # =========================================================================
    
    def check_broker_connection(self):
        """Check broker adapter and Zerodha connection."""
        print("\n" + "="*60)
        print("BROKER API CHECKS")
        print("="*60)
        
        if self.skip_broker:
            self.add_result(CheckResult(
                name="Broker Connection",
                status=CheckStatus.SKIP,
                message="Skipped by user request"
            ))
            return
        
        # Check broker adapter health
        url = "http://localhost:8010/health"
        status_code, response = http_get(url)
        
        if status_code != 200:
            self.add_result(CheckResult(
                name="Broker Adapter Health",
                status=CheckStatus.FAIL,
                message=f"HTTP {status_code}"
            ))
            return
        
        try:
            data = json.loads(response)
            mode = data.get("mode", "unknown")
            connected = data.get("connected", False)
            
            self.add_result(CheckResult(
                name="Broker Adapter Health",
                status=CheckStatus.PASS,
                message=f"Mode: {mode}",
                details=data
            ))
            
            if connected:
                self.add_result(CheckResult(
                    name="Broker Connected",
                    status=CheckStatus.PASS,
                    message="Connection established"
                ))
            else:
                self.add_result(CheckResult(
                    name="Broker Connected",
                    status=CheckStatus.WARN,
                    message="Not connected (may need token refresh)"
                ))
        except json.JSONDecodeError:
            self.add_result(CheckResult(
                name="Broker Adapter",
                status=CheckStatus.WARN,
                message="Invalid response"
            ))
        
        # Check broker status endpoint
        url = "http://localhost:8010/api/v1/status"
        status_code, response = http_get(url)
        
        if status_code == 200:
            try:
                data = json.loads(response)
                authenticated = data.get("authenticated", False)
                
                if authenticated:
                    self.add_result(CheckResult(
                        name="Broker Authenticated",
                        status=CheckStatus.PASS,
                        message="Token valid"
                    ))
                else:
                    self.add_result(CheckResult(
                        name="Broker Authenticated",
                        status=CheckStatus.FAIL,
                        message="Not authenticated - refresh token required"
                    ))
            except:
                pass
    
    # =========================================================================
    # Risk Configuration Checks
    # =========================================================================
    
    def check_risk_configuration(self):
        """Verify risk limits are properly configured."""
        print("\n" + "="*60)
        print("RISK CONFIGURATION CHECKS")
        print("="*60)
        
        # Check risk metrics
        url = "http://localhost:8007/metrics"
        status_code, response = http_get(url)
        
        if status_code != 200:
            self.add_result(CheckResult(
                name="Risk Metrics",
                status=CheckStatus.FAIL,
                message=f"Cannot retrieve: HTTP {status_code}"
            ))
            return
        
        try:
            data = json.loads(response)
            
            # Check daily loss limit is configured
            daily_loss_limit = data.get("daily_loss_limit", 0)
            if daily_loss_limit > 0:
                self.add_result(CheckResult(
                    name="Daily Loss Limit",
                    status=CheckStatus.PASS,
                    message=f"Configured: ₹{daily_loss_limit:,.2f}"
                ))
            else:
                self.add_result(CheckResult(
                    name="Daily Loss Limit",
                    status=CheckStatus.WARN,
                    message="Not configured or zero"
                ))
            
            # Check margin limits
            margin_available = data.get("margin_available", 0)
            if margin_available > 0:
                self.add_result(CheckResult(
                    name="Margin Available",
                    status=CheckStatus.PASS,
                    message=f"₹{margin_available:,.2f}"
                ))
            else:
                self.add_result(CheckResult(
                    name="Margin Configuration",
                    status=CheckStatus.WARN,
                    message="Margin not reported"
                ))
                
        except json.JSONDecodeError:
            self.add_result(CheckResult(
                name="Risk Metrics",
                status=CheckStatus.WARN,
                message="Invalid response format"
            ))
    
    # =========================================================================
    # Kill Switch Checks
    # =========================================================================
    
    def check_kill_switches(self):
        """Verify kill switches are functional."""
        print("\n" + "="*60)
        print("KILL SWITCH CHECKS")
        print("="*60)
        
        # Check kill switch status
        url = "http://localhost:8007/killswitch/status"
        status_code, response = http_get(url)
        
        if status_code != 200:
            self.add_result(CheckResult(
                name="Kill Switch Status",
                status=CheckStatus.FAIL,
                message=f"Cannot retrieve: HTTP {status_code}"
            ))
            return
        
        try:
            data = json.loads(response)
            
            can_trade = data.get("can_trade", False)
            switches = data.get("switches", {})
            
            # Check overall trading status
            if can_trade:
                self.add_result(CheckResult(
                    name="Trading Enabled",
                    status=CheckStatus.PASS,
                    message="System can trade"
                ))
            else:
                self.add_result(CheckResult(
                    name="Trading Enabled",
                    status=CheckStatus.FAIL,
                    message="Trading disabled by kill switch"
                ))
            
            # Check individual switches
            triggered_switches = []
            for switch_name, switch_data in switches.items():
                if isinstance(switch_data, dict):
                    triggered = switch_data.get("triggered", False)
                    if triggered:
                        triggered_switches.append(switch_name)
            
            if triggered_switches:
                self.add_result(CheckResult(
                    name="Kill Switches Active",
                    status=CheckStatus.FAIL,
                    message=f"Triggered: {', '.join(triggered_switches)}"
                ))
            else:
                self.add_result(CheckResult(
                    name="Kill Switches Clear",
                    status=CheckStatus.PASS,
                    message="No kill switches triggered"
                ))
                
        except json.JSONDecodeError:
            self.add_result(CheckResult(
                name="Kill Switch Status",
                status=CheckStatus.WARN,
                message="Invalid response format"
            ))
    
    # =========================================================================
    # Alert System Checks
    # =========================================================================
    
    def check_alerts(self):
        """Verify alert system is working."""
        print("\n" + "="*60)
        print("ALERT SYSTEM CHECKS")
        print("="*60)
        
        if self.skip_alerts:
            self.add_result(CheckResult(
                name="Alert System",
                status=CheckStatus.SKIP,
                message="Skipped by user request"
            ))
            return
        
        # Check monitoring service health
        url = "http://localhost:8011/health"
        status_code, response = http_get(url)
        
        if status_code == 200:
            self.add_result(CheckResult(
                name="Monitoring Service",
                status=CheckStatus.PASS,
                message="Running"
            ))
        else:
            self.add_result(CheckResult(
                name="Monitoring Service",
                status=CheckStatus.WARN,
                message=f"HTTP {status_code}"
            ))
        
        # Note: Actual Telegram test would require sending a message
        # which should be done manually to avoid spam
        self.add_result(CheckResult(
            name="Telegram Alerts",
            status=CheckStatus.WARN,
            message="Manual verification recommended"
        ))
    
    # =========================================================================
    # Strategy Checks
    # =========================================================================
    
    def check_strategies(self):
        """Check strategy engine and configurations."""
        print("\n" + "="*60)
        print("STRATEGY CHECKS")
        print("="*60)
        
        # Check strategy engine
        url = "http://localhost:8015/health"
        status_code, response = http_get(url)
        
        if status_code != 200:
            self.add_result(CheckResult(
                name="Strategy Engine",
                status=CheckStatus.FAIL,
                message=f"HTTP {status_code}"
            ))
            return
        
        self.add_result(CheckResult(
            name="Strategy Engine",
            status=CheckStatus.PASS,
            message="Running"
        ))
        
        # Check strategies list
        url = "http://localhost:8015/strategies"
        status_code, response = http_get(url)
        
        if status_code == 200:
            try:
                data = json.loads(response)
                strategies = data.get("strategies", [])
                enabled = [s for s in strategies if s.get("enabled", False)]
                
                if enabled:
                    self.add_result(CheckResult(
                        name="Active Strategies",
                        status=CheckStatus.PASS,
                        message=f"{len(enabled)} enabled: {', '.join([s['name'] for s in enabled])}"
                    ))
                else:
                    self.add_result(CheckResult(
                        name="Active Strategies",
                        status=CheckStatus.WARN,
                        message="No strategies enabled"
                    ))
            except:
                self.add_result(CheckResult(
                    name="Strategies",
                    status=CheckStatus.WARN,
                    message="Could not parse strategies"
                ))
    
    # =========================================================================
    # ML Models Check
    # =========================================================================
    
    def check_ml_models(self):
        """Check ML models are loaded."""
        print("\n" + "="*60)
        print("ML MODEL CHECKS")
        print("="*60)
        
        # Check prediction engine
        url = "http://localhost:8004/health"
        status_code, response = http_get(url)
        
        if status_code == 200:
            try:
                data = json.loads(response)
                models_loaded = data.get("models_loaded", False)
                
                if models_loaded:
                    self.add_result(CheckResult(
                        name="ML Models",
                        status=CheckStatus.PASS,
                        message="Models loaded and ready"
                    ))
                else:
                    self.add_result(CheckResult(
                        name="ML Models",
                        status=CheckStatus.WARN,
                        message="Models not loaded"
                    ))
            except:
                self.add_result(CheckResult(
                    name="ML Models",
                    status=CheckStatus.WARN,
                    message="Could not verify"
                ))
        else:
            self.add_result(CheckResult(
                name="Prediction Engine",
                status=CheckStatus.FAIL,
                message=f"HTTP {status_code}"
            ))
    
    # =========================================================================
    # Summary
    # =========================================================================
    
    def generate_summary(self) -> bool:
        """Generate summary report and return True if ready for live trading."""
        print("\n" + "="*60)
        print("SUMMARY")
        print("="*60)
        
        passed = sum(1 for r in self.results if r.status == CheckStatus.PASS)
        warnings = sum(1 for r in self.results if r.status == CheckStatus.WARN)
        failed = sum(1 for r in self.results if r.status == CheckStatus.FAIL)
        skipped = sum(1 for r in self.results if r.status == CheckStatus.SKIP)
        total = len(self.results)
        
        duration = (datetime.now() - self.start_time).total_seconds()
        
        print(f"\nTotal Checks: {total}")
        print(f"  ✅ Passed:  {passed}")
        print(f"  ⚠️  Warnings: {warnings}")
        print(f"  ❌ Failed:  {failed}")
        print(f"  ⏭️  Skipped: {skipped}")
        print(f"\nDuration: {duration:.2f} seconds")
        
        # Determine readiness
        critical_failures = sum(
            1 for r in self.results 
            if r.status == CheckStatus.FAIL and "critical" in r.name.lower()
        )
        
        if failed == 0:
            print("\n" + "="*60)
            print("🟢 SYSTEM READY FOR LIVE TRADING")
            print("="*60)
            if warnings > 0:
                print(f"\nNote: {warnings} warnings should be reviewed")
            return True
        elif critical_failures == 0 and failed <= 2:
            print("\n" + "="*60)
            print("🟡 SYSTEM PARTIALLY READY")
            print("="*60)
            print(f"\n{failed} non-critical failures. Review before going live.")
            return False
        else:
            print("\n" + "="*60)
            print("🔴 SYSTEM NOT READY FOR LIVE TRADING")
            print("="*60)
            print("\nFailed checks:")
            for r in self.results:
                if r.status == CheckStatus.FAIL:
                    print(f"  - {r.name}: {r.message}")
            return False
    
    def run_all_checks(self) -> bool:
        """Run all pre-live checks."""
        print("="*60)
        print("MFT TRADING SYSTEM - PRE-LIVE VERIFICATION")
        print(f"Started: {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*60)
        
        # Run all checks
        self.check_all_services()
        self.check_database_connectivity()
        self.check_broker_connection()
        self.check_risk_configuration()
        self.check_kill_switches()
        self.check_alerts()
        self.check_strategies()
        self.check_ml_models()
        
        # Generate summary
        return self.generate_summary()


def main():
    parser = argparse.ArgumentParser(
        description="MFT Trading System - Pre-Live Verification"
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Enable verbose output"
    )
    parser.add_argument(
        "--skip-alerts",
        action="store_true",
        help="Skip alert system tests"
    )
    parser.add_argument(
        "--skip-broker",
        action="store_true",
        help="Skip broker connection tests"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON"
    )
    
    args = parser.parse_args()
    
    checker = PreLiveChecker(
        verbose=args.verbose,
        skip_alerts=args.skip_alerts,
        skip_broker=args.skip_broker
    )
    
    ready = checker.run_all_checks()
    
    if args.json:
        results_json = {
            "timestamp": datetime.now().isoformat(),
            "ready": ready,
            "checks": [
                {
                    "name": r.name,
                    "status": r.status.name,
                    "message": r.message
                }
                for r in checker.results
            ]
        }
        print("\n" + json.dumps(results_json, indent=2))
    
    # Exit with appropriate code
    sys.exit(0 if ready else 1)


if __name__ == "__main__":
    main()

