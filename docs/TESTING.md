# MFT Trading System - Testing Guide

## Overview

The MFT Trading System includes a comprehensive testing framework with **495 tests** covering:
- Unit tests for strategies and ML models
- Performance and latency tests
- Stress and chaos engineering tests
- Backtesting validation tests
- Advanced feature engineering tests
- Instrument configuration tests

### Test Summary

| Test Category | Tests | Status |
|--------------|-------|--------|
| Unit Tests - Strategies | 45 + 33 + 25 | Pass |
| Unit Tests - ML Models | 32 + 31 + 37 | Pass |
| Unit Tests - Backtest Metrics | 31 | Pass |
| Unit Tests - Advanced Features | 29 | Pass |
| Unit Tests - Instrument Config | 30 | Pass |
| Unit Tests - Risk Engine | 88 | Pass |
| Unit Tests - Order Management | 43 | Pass |
| Performance Tests | 9 | Pass |
| Stress Tests | 12 | Pass |
| Backtesting Validation | 50 | Pass |
| **Total** | **495** | **Pass** |

---

## Quick Start

### Prerequisites

```bash
# Install test dependencies
pip install -r requirements-test.txt

# Or install core testing packages only
pip install pytest pytest-cov pytest-asyncio numpy
```

### Run All Tests

```bash
cd C:\Users\susreels\Desktop\MFT

# Run full test suite
python -m pytest tests/python/ -v --tb=short

# Run with summary only (faster output)
python -m pytest tests/python/ -q

# Run with coverage report
python -m pytest tests/python/ --cov=docker/services --cov=ml --cov-report=term-missing
```

---

## Test Categories

### 1. Strategy Unit Tests (45 tests)

Test all 13 trading strategies for entry/exit logic.

```bash
# Run all strategy tests
python -m pytest tests/python/test_strategies/ -v

# Run specific strategy
python -m pytest tests/python/test_strategies/test_all_strategies.py::TestBullCallSpreadStrategy -v
python -m pytest tests/python/test_strategies/test_all_strategies.py::TestIronCondorStrategy -v

# Run with verbose output
python -m pytest tests/python/test_strategies/ -v -s
```

**Strategies Tested:**
- BullCallSpreadStrategy
- BearPutSpreadStrategy
- IronCondorStrategy
- IronButterflyStrategy
- LongStraddleStrategy
- VIXSpikeReversionStrategy
- ShortStrangleStrategy
- EODThetaStrategy
- JadeLizardStrategy
- RatioSpreadStrategy

---

### 2. ML Model Tests (63 tests)

Test regime classifier and direction prediction models.

```bash
# Run all ML model tests
python -m pytest tests/python/ml_models/ -v

# Run regime classifier tests only
python -m pytest tests/python/ml_models/test_regime_classifier.py -v

# Run direction model tests only
python -m pytest tests/python/ml_models/test_direction_model.py -v
```

**What's Tested:**
- Model loading
- Prediction shape and format
- Probability outputs
- Performance metrics validation
- Feature-to-prediction mapping

---

### 3. Backtest Tests (81 tests)

Test backtesting metrics and accuracy.

```bash
# Run all backtest tests
python -m pytest tests/python/backtest/ -v

# Run metrics calculation tests
python -m pytest tests/python/backtest/test_metrics.py -v

# Run backtesting accuracy tests
python -m pytest tests/python/backtest/test_backtest_accuracy.py -v

# Run metrics validation tests
python -m pytest tests/python/backtest/test_metrics_validation.py -v
```

**What's Tested:**
- Sharpe ratio formula
- Max drawdown calculation
- Win rate and profit factor
- P&L calculation accuracy
- No look-ahead bias
- Fill simulation realism

---

### 4. Advanced Feature Tests (29 tests)

Test the advanced feature engineering modules.

```bash
# Run all feature tests
python -m pytest tests/python/features/ -v

# Run specific feature module tests
python -m pytest tests/python/features/test_advanced_features.py::TestMicrostructureFeatures -v
python -m pytest tests/python/features/test_advanced_features.py::TestOptionsFlowFeatures -v
python -m pytest tests/python/features/test_advanced_features.py::TestTechnicalPatterns -v
```

**What's Tested:**
- Order flow imbalance (OFI)
- Trade flow toxicity (VPIN)
- Price impact and Kyle's Lambda
- Spread dynamics
- Gamma Exposure (GEX)
- Max Pain calculation
- IV surface slope
- Opening Range Breakout (ORB)
- Support/Resistance detection
- Volume Profile (POC, VAH, VAL)
- VWAP bands
- Trend exhaustion signals

---

### 5. Instrument Configuration Tests (30 tests)

Test multi-instrument support (NIFTY, BANKNIFTY, SENSEX, FINNIFTY).

```bash
# Run all instrument config tests
python -m pytest tests/python/test_config/ -v

# Run specific test class
python -m pytest tests/python/test_config/test_instruments.py::TestInstrumentConfigs -v
python -m pytest tests/python/test_config/test_instruments.py::TestExpiryLogic -v
```

**What's Tested:**
- NIFTY, BANKNIFTY, SENSEX, FINNIFTY configurations
- ATM strike calculation
- Strike range generation
- Next expiry calculation
- Expiry day detection
- Options exchange routing (NFO vs BFO)
- Lot sizes and tick sizes
- Instrument helper functions

---

### 6. Performance Tests (9 tests)

Test latency requirements for HFT/MFT.

```bash
# Run performance tests
python -m pytest tests/python/performance/ -v -s

# Run with detailed timing output
python -m pytest tests/python/performance/test_latency.py -v -s
```

**Latency Requirements:**
| Operation | Requirement | Typical |
|-----------|-------------|---------|
| Strategy entry check | < 500μs | ~15μs |
| Feature calculation | < 1ms | ~150μs |
| End-to-end tick-to-signal | < 5ms | ~200μs |
| Throughput | > 1,000 TPS | ~50,000 TPS |

---

### 7. Stress Tests (12 tests)

Test system under extreme conditions.

```bash
# Run stress tests
python -m pytest tests/python/stress/ -v -s

# Run specific stress test category
python -m pytest tests/python/stress/test_stress.py::TestHighThroughput -v -s
python -m pytest tests/python/stress/test_stress.py::TestChaosEngineering -v -s
python -m pytest tests/python/stress/test_stress.py::TestMemoryPressure -v -s
```

**Stress Scenarios:**
- 10x tick rate (50,000 ops/sec)
- Sustained 10-second load
- Multi-threaded execution
- Memory pressure
- Feature corruption
- Extreme market conditions
- Burst traffic spikes

---

### 8. Risk Engine Tests (71 tests)

Test pre-trade validation, real-time risk monitoring, and kill switches.

```bash
# Run all risk engine tests
python -m pytest tests/python/test_risk/ -v

# Run pre-trade checks tests
python -m pytest tests/python/test_risk/test_pre_trade_checks.py -v

# Run position monitor tests
python -m pytest tests/python/test_risk/test_position_monitor.py -v

# Run kill switch tests
python -m pytest tests/python/test_risk/test_kill_switch.py -v
```

**Pre-Trade Checks (22 tests):**
- Max loss validation (0.3% of capital)
- Liquidity checks (bid-ask spread, order imbalance)
- Slippage estimation
- Margin utilization (<40%)
- Position limits (max 1, 3 trades/day)
- Time window (09:20-14:45)
- Regime-strategy compatibility

**Position Monitor (21 tests):**
- Greeks calculation (Black-Scholes)
- ATM/ITM/OTM delta validation
- Gamma, theta, vega calculations
- P&L calculation (realized/unrealized)
- Greek limit breaches (Delta ±50, Gamma ±10, Vega ±100)
- Portfolio aggregation

**Kill Switch Tests (28 tests):**
- Daily loss limit trigger and recovery
- Consecutive loss tracking and pause
- API health monitoring
- IV spike detection
- End of day force exit
- Emergency stop with force reset
- Multiple simultaneous switches
- Event logging

**Unified Risk Engine Tests (17 tests):**
- Signal validation flow
- Kill switch integration
- Pre-trade checker integration
- Telegram alerts
- Metrics reporting
- Stats tracking

### Order Management Tests (43 tests)

```bash
pytest tests/python/test_oms/ -v
```

**Order Data Structure Tests (43 tests):**
- Order status lifecycle (PENDING → SENT → ACKNOWLEDGED → FILLED)
- Order ID auto-generation
- Fill rate and slippage calculation
- Kite API parameter conversion
- Spread order management
- Spread leg execution sequencing (hedge first)
- Iron Condor spread structure
- Bull Call and Bear Put spreads
- Straddle creation

---

## Running Specific Test Subsets

### By Test Marker

```bash
# Run only slow tests
python -m pytest tests/python/ -m slow -v

# Skip slow tests
python -m pytest tests/python/ -m "not slow" -v

# Run integration tests (requires services)
python -m pytest tests/python/ -m integration -v

# Run performance tests only
python -m pytest tests/python/ -m performance -v
```

### By Pattern

```bash
# Run tests matching pattern
python -m pytest tests/python/ -k "momentum" -v
python -m pytest tests/python/ -k "sharpe" -v
python -m pytest tests/python/ -k "entry" -v

# Exclude pattern
python -m pytest tests/python/ -k "not slow" -v
```

### By File

```bash
# Single test file
python -m pytest tests/python/test_strategies/test_all_strategies.py -v

# Single test class
python -m pytest tests/python/test_strategies/test_all_strategies.py::TestBullCallSpreadStrategy -v

# Single test function
python -m pytest tests/python/test_strategies/test_all_strategies.py::TestBullCallSpreadStrategy::test_entry_bullish_conditions -v
```

---

## Test Output Options

### Verbosity Levels

```bash
# Quiet - just pass/fail
python -m pytest tests/python/ -q

# Normal - test names
python -m pytest tests/python/ -v

# Very verbose - includes setup/teardown
python -m pytest tests/python/ -vv

# With print statements
python -m pytest tests/python/ -v -s
```

### Failure Handling

```bash
# Stop on first failure
python -m pytest tests/python/ -x

# Stop after N failures
python -m pytest tests/python/ --maxfail=3

# Show locals on failure
python -m pytest tests/python/ -l

# Short traceback
python -m pytest tests/python/ --tb=short

# Long traceback
python -m pytest tests/python/ --tb=long
```

---

## Coverage Reports

```bash
# Terminal coverage report
python -m pytest tests/python/ --cov=docker/services --cov=ml --cov-report=term

# HTML coverage report
python -m pytest tests/python/ --cov=docker/services --cov=ml --cov-report=html
# Open htmlcov/index.html in browser

# XML coverage (for CI)
python -m pytest tests/python/ --cov=docker/services --cov=ml --cov-report=xml
```

---

## Smoke Testing (Services Health)

After starting Docker services:

```bash
# Start services
docker-compose up -d

# Wait for services to start
sleep 30

# Run smoke test
python scripts/smoke_test.py

# Test specific services
python scripts/smoke_test.py --services gateway,strategy

# With retries
python scripts/smoke_test.py --retries 5 --retry-delay 10

# List available services
python scripts/smoke_test.py --list
```

---

## Performance Benchmarking

```bash
# Run benchmarks (if pytest-benchmark installed)
python -m pytest tests/python/performance/ --benchmark-json=benchmark.json -v

# Check for performance regression
python scripts/check_performance.py benchmark.json

# Compare with baseline
python scripts/check_performance.py benchmark.json --baseline baseline.json --threshold 20
```

---

## CI/CD Integration

The GitHub Actions workflow (`.github/workflows/test.yml`) runs:

1. **Unit Tests** - All strategy, ML, and backtest tests
2. **Performance Tests** - Latency and throughput validation
3. **Integration Tests** - With Redis and PostgreSQL services
4. **Docker Build** - Build all services and run smoke tests
5. **Code Quality** - Black, isort, flake8
6. **Security Scan** - bandit, safety

To trigger locally (simulate CI):

```bash
# Run unit tests like CI
python -m pytest tests/python/test_strategies/ tests/python/backtest/ tests/python/ml_models/ \
  -v --cov=docker/services --cov=ml --tb=short

# Run integration tests (requires services)
python -m pytest tests/python/test_integration.py -v
```

---

## Troubleshooting

### Common Issues

**1. Import errors:**
```bash
# Ensure project root is in PYTHONPATH
set PYTHONPATH=C:\Users\susreels\Desktop\MFT
python -m pytest tests/python/ -v
```

**2. Model not found:**
```bash
# Ensure models are trained
python ml/train_regime_classifier.py
python ml/train_direction_model.py
```

**3. Timeout on stress tests:**
```bash
# Increase timeout
python -m pytest tests/python/stress/ --timeout=120 -v
```

**4. Memory errors on large data tests:**
```bash
# Run with garbage collection
python -m pytest tests/python/stress/test_stress.py::TestMemoryPressure -v --gc
```

---

## Test File Locations

```
tests/
└── python/
    ├── conftest.py                    # Shared fixtures
    ├── pytest.ini                     # Pytest configuration
    ├── test_integration.py            # Integration tests
    │
    ├── strategies/
    │   ├── conftest.py
    │   └── test_all_strategies.py     # 45 strategy tests
    │
    ├── ml_models/
    │   ├── test_regime_classifier.py  # 18 regime tests
    │   └── test_direction_model.py    # 14 direction tests
    │
    ├── backtest/
    │   ├── test_metrics.py            # 31 metrics tests
    │   ├── test_backtest_accuracy.py  # 21 accuracy tests
    │   └── test_metrics_validation.py # 29 validation tests
    │
    ├── performance/
    │   └── test_latency.py            # 9 latency tests
    │
    └── stress/
        └── test_stress.py             # 12 stress tests
```

---

## Summary

| Category | Tests | Command |
|----------|-------|---------|
| All Tests | 179 | `pytest tests/python/ -v` |
| Strategies | 45 | `pytest tests/python/test_strategies/ -v` |
| ML Models | 32 | `pytest tests/python/ml_models/ -v` |
| Backtest | 81 | `pytest tests/python/backtest/ -v` |
| Performance | 9 | `pytest tests/python/performance/ -v` |
| Stress | 12 | `pytest tests/python/stress/ -v` |

**Quick validation:**
```bash
python -m pytest tests/python/ -q --tb=line
```

Expected output: `179 passed`

