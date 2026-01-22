"""
MFT Trading System - Option Subscription Manager
==================================================

Manages dynamic subscription to option instrument tokens for real-time price tracking.

When a trade signal is generated:
1. Resolves instrument tokens from strike/expiry/option_type
2. Subscribes to option tokens via Market Data Gateway
3. Tracks subscription lifecycle (subscribe on entry, unsubscribe on exit)
"""

import logging
import requests
from typing import List, Dict, Set, Optional
from datetime import date

logger = logging.getLogger(__name__)


class OptionSubscriptionManager:
    """
    Manages dynamic subscription to option tokens.
    
    When a position opens, subscribes to all option legs.
    When a position closes, unsubscribes from those tokens.
    """
    
    def __init__(self, gateway_url: str, kite_client=None):
        """
        Initialize subscription manager.
        
        Args:
            gateway_url: Market Data Gateway API URL (e.g., "http://market-data-gateway:8000")
            kite_client: Optional KiteConnect client for token resolution
        """
        self.gateway_url = gateway_url.rstrip('/')
        self.kite_client = kite_client
        self.subscribed_tokens: Set[int] = set()
        self.position_tokens: Dict[str, List[int]] = {}  # position_id -> [tokens]
        
    def resolve_option_token(
        self, 
        symbol: str, 
        strike: int, 
        expiry: date, 
        option_type: str
    ) -> Optional[int]:
        """
        Resolve instrument token from option parameters.
        
        Args:
            symbol: Underlying symbol (NIFTY, BANKNIFTY)
            strike: Strike price
            expiry: Expiry date
            option_type: CE or PE
            
        Returns:
            Instrument token or None if not found
        """
        if not self.kite_client:
            logger.warning("Kite client not available for token resolution")
            return None
        
        try:
            # Format trading symbol
            expiry_str = expiry.strftime('%y%b').upper()
            tradingsymbol = f"{symbol}{expiry_str}{strike}{option_type}"
            
            # Get instruments from NFO
            instruments = self.kite_client.instruments("NFO")
            
            # Find matching instrument
            for inst in instruments:
                if (inst['name'] == symbol and 
                    inst['instrument_type'] == option_type and
                    inst['strike'] == strike and
                    inst['expiry'] == expiry):
                    token = inst['instrument_token']
                    logger.info(f"Resolved {tradingsymbol} -> token {token}")
                    return token
            
            logger.warning(f"Token not found for {tradingsymbol}")
            return None
            
        except Exception as e:
            logger.error(f"Error resolving token for {symbol} {strike} {option_type}: {e}")
            return None
    
    def subscribe_to_tokens(self, tokens: List[int]) -> bool:
        """
        Subscribe to option tokens via Market Data Gateway.
        
        Args:
            tokens: List of instrument tokens to subscribe
            
        Returns:
            True if successful
        """
        if not tokens:
            return True
        
        # Filter out already subscribed tokens
        new_tokens = [t for t in tokens if t not in self.subscribed_tokens]
        if not new_tokens:
            logger.debug(f"All tokens already subscribed: {tokens}")
            return True
        
        try:
            response = requests.post(
                f"{self.gateway_url}/subscribe",
                json={'instruments': new_tokens},
                timeout=5
            )
            
            if response.status_code == 200:
                result = response.json()
                subscribed_count = len(new_tokens)
                self.subscribed_tokens.update(new_tokens)
                logger.info(f"Subscribed to {subscribed_count} option tokens (total: {len(self.subscribed_tokens)})")
                return True
            else:
                logger.error(f"Subscribe failed: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            logger.error(f"Error subscribing to tokens: {e}")
            return False
    
    def unsubscribe_from_tokens(self, tokens: List[int]) -> bool:
        """
        Unsubscribe from option tokens.
        
        Args:
            tokens: List of instrument tokens to unsubscribe
            
        Returns:
            True if successful
        """
        if not tokens:
            return True
        
        # Note: Kite WebSocket doesn't support unsubscribe, but we track locally
        self.subscribed_tokens.difference_update(tokens)
        logger.info(f"Unsubscribed from {len(tokens)} tokens (remaining: {len(self.subscribed_tokens)})")
        return True
    
    def subscribe_to_position(self, position_id: str, legs: List[Dict]) -> bool:
        """
        Subscribe to all option tokens for a position.
        
        Args:
            position_id: Unique position identifier
            legs: List of leg dictionaries with strike, option_type, expiry, instrument_token
            
        Returns:
            True if successful
        """
        tokens = []
        
        for leg in legs:
            # Try to get token from leg if already resolved
            token = leg.get('instrument_token')
            
            if not token:
                # Resolve token if not present
                symbol = leg.get('symbol', 'NIFTY')
                strike = leg.get('strike')
                expiry_str = leg.get('expiry')
                option_type = leg.get('option_type')
                
                if strike and expiry_str and option_type:
                    # Parse expiry date
                    try:
                        from datetime import datetime
                        expiry = datetime.strptime(expiry_str, '%Y-%m-%d').date()
                        token = self.resolve_option_token(symbol, strike, expiry, option_type)
                    except Exception as e:
                        logger.error(f"Error parsing expiry {expiry_str}: {e}")
                        continue
            
            if token:
                tokens.append(token)
        
        if tokens:
            success = self.subscribe_to_tokens(tokens)
            if success:
                self.position_tokens[position_id] = tokens
            return success
        else:
            logger.warning(f"No tokens found for position {position_id}")
            return False
    
    def unsubscribe_from_position(self, position_id: str) -> bool:
        """
        Unsubscribe from all tokens for a position.
        
        Args:
            position_id: Position identifier
            
        Returns:
            True if successful
        """
        tokens = self.position_tokens.pop(position_id, [])
        if tokens:
            return self.unsubscribe_from_tokens(tokens)
        return True
    
    def get_subscribed_tokens(self) -> List[int]:
        """Get list of currently subscribed tokens."""
        return list(self.subscribed_tokens)
    
    def get_position_tokens(self, position_id: str) -> List[int]:
        """Get tokens for a specific position."""
        return self.position_tokens.get(position_id, [])

