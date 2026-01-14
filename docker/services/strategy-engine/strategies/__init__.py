"""
MFT Trading System - Strategy Collection
=========================================

All options trading strategies for NIFTY/BANKNIFTY organized by category:

DIRECTIONAL (spreads.py):
- BullCallSpreadStrategy: Bullish debit spread
- BearPutSpreadStrategy: Bearish debit spread
- JadeLizardStrategy: Skewed credit (bullish bias)
- RatioSpreadStrategy: Directional with extra premium

PREMIUM COLLECTION (premium.py):
- IronCondorStrategy: Range-bound premium collection
- IronButterflyStrategy: ATM premium collection (expiry day)
- ShortStrangleStrategy: OTM premium selling
- EODThetaStrategy: End of day theta decay

VOLATILITY (volatility.py):
- LongStraddleStrategy: Volatility breakout play
- VIXSpikeReversionStrategy: Mean reversion on fear spikes

INTRADAY (intraday.py):
- OpeningRangeBreakoutStrategy: 9:20 AM ORB strategy
- MomentumScalpStrategy: Quick directional scalps

SENTIMENT (sentiment.py):
- PCRExtremeStrategy: Put-Call ratio contrarian
"""

from .base import (
    BaseStrategy,
    TradeSetup,
    OptionLeg,
    OptionType,
    OrderSide,
)

from .spreads import (
    BullCallSpreadStrategy,
    BearPutSpreadStrategy,
    JadeLizardStrategy,
    RatioSpreadStrategy,
)

from .premium import (
    IronCondorStrategy,
    IronButterflyStrategy,
    ShortStrangleStrategy,
    EODThetaStrategy,
)

from .volatility import (
    LongStraddleStrategy,
    VIXSpikeReversionStrategy,
)

from .intraday import (
    OpeningRangeBreakoutStrategy,
    MomentumScalpStrategy,
)

from .sentiment import (
    PCRExtremeStrategy,
)


# Strategy registry for easy access
STRATEGY_REGISTRY = {
    # Directional
    'bull_call_spread': BullCallSpreadStrategy,
    'bear_put_spread': BearPutSpreadStrategy,
    'jade_lizard': JadeLizardStrategy,
    'ratio_spread': RatioSpreadStrategy,
    
    # Premium Collection
    'iron_condor': IronCondorStrategy,
    'iron_butterfly': IronButterflyStrategy,
    'short_strangle': ShortStrangleStrategy,
    'eod_theta': EODThetaStrategy,
    
    # Volatility
    'long_straddle': LongStraddleStrategy,
    'vix_spike_reversion': VIXSpikeReversionStrategy,
    
    # Intraday
    'orb_breakout': OpeningRangeBreakoutStrategy,
    'momentum_scalp': MomentumScalpStrategy,
    
    # Sentiment
    'pcr_extreme': PCRExtremeStrategy,
}


def get_all_strategies(config: dict = None) -> dict:
    """Get instances of all strategies"""
    config = config or {}
    return {
        name: cls(config.get(name, {}))
        for name, cls in STRATEGY_REGISTRY.items()
    }


def get_strategy(name: str, config: dict = None) -> BaseStrategy:
    """Get a single strategy instance"""
    if name not in STRATEGY_REGISTRY:
        raise ValueError(f"Unknown strategy: {name}")
    return STRATEGY_REGISTRY[name](config or {})


__all__ = [
    # Base
    'BaseStrategy',
    'TradeSetup',
    'OptionLeg',
    'OptionType',
    'OrderSide',
    
    # Spreads
    'BullCallSpreadStrategy',
    'BearPutSpreadStrategy',
    'JadeLizardStrategy',
    'RatioSpreadStrategy',
    
    # Premium
    'IronCondorStrategy',
    'IronButterflyStrategy',
    'ShortStrangleStrategy',
    'EODThetaStrategy',
    
    # Volatility
    'LongStraddleStrategy',
    'VIXSpikeReversionStrategy',
    
    # Intraday
    'OpeningRangeBreakoutStrategy',
    'MomentumScalpStrategy',
    
    # Sentiment
    'PCRExtremeStrategy',
    
    # Registry
    'STRATEGY_REGISTRY',
    'get_all_strategies',
    'get_strategy',
]
