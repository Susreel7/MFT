"""
MFT Trading System - Backtest CLI Runner
=========================================

Command-line interface for running backtests.

Usage:
    python -m ml.backtest.run --strategy debit_spread --start 2024-01-01 --end 2024-12-31
    python -m ml.backtest.run --strategy momentum --symbol BANKNIFTY --capital 500000
    python -m ml.backtest.run --list-strategies

Examples:
    # Run debit spread strategy on NIFTY for 2024
    python -m ml.backtest.run --strategy debit_spread --start 2024-01-01 --end 2024-12-31

    # Run momentum strategy on BANKNIFTY with ₹5L capital
    python -m ml.backtest.run --strategy momentum --symbol BANKNIFTY --capital 500000

    # Generate report only (from existing result JSON)
    python -m ml.backtest.run --report-only result.json
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional
import logging

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from ml.backtest.backtest_engine import (
    BacktestEngine,
    Strategy,
    DebitSpreadStrategy,
    MomentumStrategy,
    Signal,
    SignalType
)
from ml.backtest.report_generator import ReportGenerator

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# Registry of available strategies
STRATEGIES = {
    'debit_spread': DebitSpreadStrategy,
    'momentum': MomentumStrategy,
}


class VIXMeanReversionStrategy(Strategy):
    """
    VIX Mean Reversion Strategy.
    
    Entry: Go long when VIX spikes above threshold (fear = opportunity)
    Exit: VIX returns to normal or target/stoploss hit
    """
    
    def __init__(self, params: Dict = None):
        super().__init__("VIXMeanReversion", params)
        self.params = params or {
            'vix_entry_threshold': 20,
            'vix_exit_threshold': 15,
            'target_pct': 0.03,
            'stoploss_pct': 0.015
        }
    
    def on_bar(self, bar, features, position, data_slice=None):
        vix = features.get('vix', 0)
        
        if position.is_long:
            # Exit when VIX normalizes
            if vix < self.params['vix_exit_threshold']:
                return Signal(SignalType.EXIT_LONG, bar.close, bar.timestamp)
        else:
            # Entry when VIX spikes
            if vix > self.params['vix_entry_threshold']:
                return Signal(
                    signal_type=SignalType.LONG,
                    price=bar.close,
                    timestamp=bar.timestamp,
                    target=bar.close * (1 + self.params['target_pct']),
                    stoploss=bar.close * (1 - self.params['stoploss_pct'])
                )
        
        return Signal(SignalType.NONE, bar.close, bar.timestamp)


class PCRBasedStrategy(Strategy):
    """
    Put-Call Ratio Based Strategy.
    
    Entry: Go long when PCR > 1.2 (more puts = bullish contrarian)
    Exit: PCR normalizes or target/stoploss
    """
    
    def __init__(self, params: Dict = None):
        super().__init__("PCRBased", params)
        self.params = params or {
            'pcr_bullish_threshold': 1.2,
            'pcr_bearish_threshold': 0.7,
            'target_pct': 0.025,
            'stoploss_pct': 0.012
        }
    
    def on_bar(self, bar, features, position, data_slice=None):
        pcr = features.get('pcr_oi', 1.0)
        
        if position.is_long:
            # Exit when PCR normalizes
            if 0.8 < pcr < 1.1:
                return Signal(SignalType.EXIT_LONG, bar.close, bar.timestamp)
        elif position.is_short:
            if 0.8 < pcr < 1.1:
                return Signal(SignalType.EXIT_SHORT, bar.close, bar.timestamp)
        else:
            # Bullish entry (high PCR = contrarian bullish)
            if pcr > self.params['pcr_bullish_threshold']:
                return Signal(
                    signal_type=SignalType.LONG,
                    price=bar.close,
                    timestamp=bar.timestamp,
                    target=bar.close * (1 + self.params['target_pct']),
                    stoploss=bar.close * (1 - self.params['stoploss_pct'])
                )
            # Bearish entry (low PCR = contrarian bearish)
            elif pcr < self.params['pcr_bearish_threshold']:
                return Signal(
                    signal_type=SignalType.SHORT,
                    price=bar.close,
                    timestamp=bar.timestamp,
                    target=bar.close * (1 - self.params['target_pct']),
                    stoploss=bar.close * (1 + self.params['stoploss_pct'])
                )
        
        return Signal(SignalType.NONE, bar.close, bar.timestamp)


class BreakoutStrategy(Strategy):
    """
    Range Breakout Strategy.
    
    Entry: Price breaks out of N-bar range
    Exit: Trailing stop or target
    """
    
    def __init__(self, params: Dict = None):
        super().__init__("Breakout", params)
        self.params = params or {
            'lookback': 20,
            'breakout_pct': 0.005,
            'target_pct': 0.02,
            'stoploss_pct': 0.01
        }
        self.price_history = []
    
    def on_bar(self, bar, features, position, data_slice=None):
        self.price_history.append(bar.close)
        if len(self.price_history) > self.params['lookback']:
            self.price_history.pop(0)
        
        if len(self.price_history) < self.params['lookback']:
            return Signal(SignalType.NONE, bar.close, bar.timestamp)
        
        if position.is_long or position.is_short:
            return Signal(SignalType.NONE, bar.close, bar.timestamp)
        
        range_high = max(self.price_history[:-1])
        range_low = min(self.price_history[:-1])
        breakout_threshold = range_high * self.params['breakout_pct']
        
        # Bullish breakout
        if bar.close > range_high + breakout_threshold:
            return Signal(
                signal_type=SignalType.LONG,
                price=bar.close,
                timestamp=bar.timestamp,
                target=bar.close * (1 + self.params['target_pct']),
                stoploss=bar.close * (1 - self.params['stoploss_pct'])
            )
        
        # Bearish breakdown
        elif bar.close < range_low - breakout_threshold:
            return Signal(
                signal_type=SignalType.SHORT,
                price=bar.close,
                timestamp=bar.timestamp,
                target=bar.close * (1 - self.params['target_pct']),
                stoploss=bar.close * (1 + self.params['stoploss_pct'])
            )
        
        return Signal(SignalType.NONE, bar.close, bar.timestamp)


# Add additional strategies to registry
STRATEGIES.update({
    'vix_reversion': VIXMeanReversionStrategy,
    'pcr_based': PCRBasedStrategy,
    'breakout': BreakoutStrategy,
})


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='MFT Backtesting Framework',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --strategy debit_spread --start 2024-01-01 --end 2024-12-31
  %(prog)s --strategy momentum --symbol BANKNIFTY --capital 500000
  %(prog)s --list-strategies
        """
    )
    
    parser.add_argument(
        '--strategy',
        type=str,
        choices=list(STRATEGIES.keys()),
        help='Strategy to backtest'
    )
    
    parser.add_argument(
        '--symbol',
        type=str,
        default='NIFTY',
        help='Symbol to trade (default: NIFTY)'
    )
    
    parser.add_argument(
        '--start',
        type=str,
        help='Start date (YYYY-MM-DD)'
    )
    
    parser.add_argument(
        '--end',
        type=str,
        help='End date (YYYY-MM-DD)'
    )
    
    parser.add_argument(
        '--capital',
        type=float,
        default=200000,
        help='Initial capital in INR (default: 200000)'
    )
    
    parser.add_argument(
        '--interval',
        type=str,
        default='5minute',
        choices=['5minute', '15minute', '30minute', '60minute', 'day'],
        help='Data interval (default: 5minute)'
    )
    
    parser.add_argument(
        '--no-options',
        action='store_true',
        help='Exclude options data'
    )
    
    parser.add_argument(
        '--output',
        type=str,
        help='Output path for report'
    )
    
    parser.add_argument(
        '--json',
        action='store_true',
        help='Output results as JSON'
    )
    
    parser.add_argument(
        '--list-strategies',
        action='store_true',
        help='List available strategies'
    )
    
    parser.add_argument(
        '--report-only',
        type=str,
        help='Generate report from existing result JSON file'
    )
    
    parser.add_argument(
        '--params',
        type=str,
        help='Strategy parameters as JSON string'
    )
    
    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='Verbose output'
    )
    
    return parser.parse_args()


def list_strategies():
    """Print available strategies"""
    print("\n[*] Available Strategies:")
    print("=" * 50)
    
    for name, cls in STRATEGIES.items():
        strategy = cls()
        print(f"\n  {name}:")
        print(f"    Name: {strategy.name}")
        print(f"    Parameters: {strategy.params}")
    
    print("\n" + "=" * 50)


def run_backtest(args):
    """Run backtest with given arguments"""
    
    # Parse dates
    try:
        start_date = datetime.strptime(args.start, '%Y-%m-%d')
    except (ValueError, TypeError):
        logger.error("Invalid start date. Use YYYY-MM-DD format.")
        return None
    
    try:
        end_date = datetime.strptime(args.end, '%Y-%m-%d')
    except (ValueError, TypeError):
        logger.error("Invalid end date. Use YYYY-MM-DD format.")
        return None
    
    # Parse strategy parameters
    params = None
    if args.params:
        try:
            params = json.loads(args.params)
        except json.JSONDecodeError:
            logger.error("Invalid JSON for --params")
            return None
    
    # Create strategy
    strategy_class = STRATEGIES.get(args.strategy)
    if not strategy_class:
        logger.error(f"Unknown strategy: {args.strategy}")
        return None
    
    strategy = strategy_class(params=params)
    
    # Create engine
    engine = BacktestEngine(
        start_date=start_date,
        end_date=end_date,
        capital=args.capital
    )
    
    # Run backtest
    print(f"\n[>] Running backtest: {strategy.name}")
    print(f"   Symbol: {args.symbol}")
    print(f"   Period: {args.start} to {args.end}")
    print(f"   Capital: Rs.{args.capital:,.0f}")
    print("-" * 50)
    
    result = engine.run(
        strategy=strategy,
        symbol=args.symbol,
        interval=args.interval,
        include_options=not args.no_options
    )
    
    return result


def print_summary(result: Dict):
    """Print backtest summary to console"""
    metrics = result.get('metrics', {})
    
    print("\n" + "=" * 50)
    print("[*] BACKTEST RESULTS")
    print("=" * 50)
    
    print(f"\n[+] Returns:")
    print(f"   Initial Capital: Rs.{result.get('initial_capital', 0):,.0f}")
    print(f"   Final Capital:   Rs.{result.get('final_capital', 0):,.0f}")
    print(f"   Net Profit:      Rs.{metrics.get('net_profit', 0):,.0f}")
    print(f"   Total Return:    {metrics.get('total_return_pct', 0):.2f}%")
    print(f"   CAGR:            {metrics.get('cagr', 0):.2f}%")
    
    print(f"\n[-] Risk:")
    print(f"   Max Drawdown:    {metrics.get('max_drawdown_pct', 0):.2f}%")
    print(f"   Sharpe Ratio:    {metrics.get('sharpe_ratio', 0):.2f}")
    print(f"   Sortino Ratio:   {metrics.get('sortino_ratio', 0):.2f}")
    
    print(f"\n[*] Trades:")
    print(f"   Total Trades:    {metrics.get('total_trades', 0)}")
    print(f"   Win Rate:        {metrics.get('win_rate', 0):.1f}%")
    print(f"   Profit Factor:   {metrics.get('profit_factor', 0):.2f}")
    print(f"   Avg Win:         Rs.{metrics.get('avg_win', 0):,.0f}")
    print(f"   Avg Loss:        Rs.{metrics.get('avg_loss', 0):,.0f}")
    
    print("\n" + "=" * 50)


def main():
    """Main entry point"""
    args = parse_args()
    
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    
    # List strategies
    if args.list_strategies:
        list_strategies()
        return
    
    # Generate report from existing JSON
    if args.report_only:
        try:
            with open(args.report_only, 'r') as f:
                result = json.load(f)
            
            generator = ReportGenerator()
            report_path = generator.generate(result, args.output)
            print(f"[OK] Report generated: {report_path}")
            return
        except Exception as e:
            logger.error(f"Failed to generate report: {e}")
            return
    
    # Validate required arguments
    if not args.strategy:
        print("Error: --strategy is required")
        print("Use --list-strategies to see available strategies")
        return
    
    if not args.start or not args.end:
        print("Error: --start and --end dates are required")
        return
    
    # Run backtest
    result = run_backtest(args)
    
    if result is None:
        print("[X] Backtest failed")
        return
    
    # Output results
    if args.json:
        # JSON output
        output_file = args.output or f"backtest_{args.strategy}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(output_file, 'w') as f:
            json.dump(result, f, indent=2, default=str)
        print(f"[OK] Results saved to: {output_file}")
    else:
        # Console summary + HTML report
        print_summary(result)
        
        # Generate HTML report
        generator = ReportGenerator()
        report_path = generator.generate(result, args.output)
        print(f"\n[OK] Report generated: {report_path}")
    
    # Return exit code based on profitability
    return 0 if result.get('metrics', {}).get('net_profit', 0) >= 0 else 1


if __name__ == '__main__':
    sys.exit(main() or 0)

