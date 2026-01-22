"""
MFT Trading System - Shared Configuration Loader
=================================================

Common configuration loader for all Python services.
Loads settings from YAML config files with environment variable overrides.

Config Files:
- config/services_config.yaml - Service ports, database, redis
- config/trading_config.yaml - Trading rules, order settings
- config/risk_config.yaml - Risk limits, alerting
- config/credentials.yaml - Sensitive credentials (not in git)

Usage:
    from config_loader import ConfigLoader
    
    config = ConfigLoader()
    
    # Get Redis config
    redis_host = config.get_redis_host()
    redis_port = config.get_redis_port()
    
    # Get service-specific config
    port = config.get_service_port('risk_engine')
    
    # Get any config value
    timeout = config.get('order_settings.order_timeout_seconds', default=30)
"""

import os
import yaml
import logging
from typing import Any, Dict, Optional, List
from pathlib import Path

logger = logging.getLogger(__name__)


class ConfigLoader:
    """
    Unified configuration loader for MFT services.
    
    Loads from YAML files with environment variable overrides.
    Config files are searched in order:
      1. /app/config/ (Docker container)
      2. ../../config/ (relative to service)
      3. config/ (project root)
    """
    
    # Singleton instance
    _instance: Optional['ConfigLoader'] = None
    _initialized: bool = False
    
    def __new__(cls) -> 'ConfigLoader':
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if ConfigLoader._initialized:
            return
        
        self._configs: Dict[str, Dict] = {}
        self._load_all_configs()
        ConfigLoader._initialized = True
    
    def _find_config_dir(self) -> Path:
        """Find the config directory"""
        search_paths = [
            Path('/app/config'),
            Path(__file__).parent.parent.parent.parent / 'config',
            Path.cwd() / 'config',
        ]
        
        for path in search_paths:
            if path.exists() and path.is_dir():
                return path
        
        logger.warning("Config directory not found, using defaults")
        return Path.cwd() / 'config'
    
    def _load_yaml(self, filename: str) -> Dict:
        """Load a YAML config file"""
        config_dir = self._find_config_dir()
        config_path = config_dir / filename
        
        if not config_path.exists():
            logger.debug(f"Config file not found: {config_path}")
            return {}
        
        try:
            with open(config_path, 'r') as f:
                config = yaml.safe_load(f) or {}
                logger.info(f"Loaded config from: {config_path}")
                return config
        except Exception as e:
            logger.error(f"Failed to load {config_path}: {e}")
            return {}
    
    def _load_all_configs(self):
        """Load all configuration files"""
        self._configs = {
            'services': self._load_yaml('services_config.yaml'),
            'trading': self._load_yaml('trading_config.yaml'),
            'risk': self._load_yaml('risk_config.yaml'),
            'strategy': self._load_yaml('strategy_config.yaml'),
            'credentials': self._load_yaml('credentials.yaml'),
        }
    
    def reload(self):
        """Reload all configuration files"""
        ConfigLoader._initialized = False
        self._load_all_configs()
        ConfigLoader._initialized = True
    
    # =========================================================================
    # Generic Getters
    # =========================================================================
    
    def get(self, path: str, default: Any = None, config_name: str = None) -> Any:
        """
        Get a configuration value by dot-separated path.
        
        Args:
            path: Dot-separated path (e.g., 'redis.host', 'order_settings.timeout')
            default: Default value if not found
            config_name: Specific config file to search (services, trading, risk, etc.)
        
        Returns:
            Configuration value or default
        """
        parts = path.split('.')
        
        # If specific config specified, search only there
        if config_name:
            configs_to_search = [self._configs.get(config_name, {})]
        else:
            configs_to_search = list(self._configs.values())
        
        for config in configs_to_search:
            value = config
            try:
                for part in parts:
                    value = value[part]
                return value
            except (KeyError, TypeError):
                continue
        
        return default
    
    def get_env(self, name: str, default: Any = None) -> str:
        """Get environment variable with default"""
        return os.getenv(name, default)
    
    def get_env_int(self, name: str, default: int = 0) -> int:
        """Get integer environment variable"""
        try:
            return int(os.getenv(name, default))
        except (ValueError, TypeError):
            return default
    
    def get_env_bool(self, name: str, default: bool = False) -> bool:
        """Get boolean environment variable"""
        val = os.getenv(name, str(default)).lower()
        return val in ('true', '1', 'yes', 'on')
    
    # =========================================================================
    # Service Configuration
    # =========================================================================
    
    def get_service_config(self, service_name: str) -> Dict:
        """Get configuration for a specific service"""
        return self.get(f'services.{service_name}', {}, 'services')
    
    def get_service_port(self, service_name: str, env_var: str = None, default: int = 8000) -> int:
        """Get service port with env override"""
        if env_var:
            env_port = os.getenv(env_var)
            if env_port:
                return int(env_port)
        
        port = os.getenv('PORT')
        if port:
            return int(port)
        
        return self.get(f'services.{service_name}.port', default, 'services')
    
    def get_service_host(self, service_name: str, default: str = '0.0.0.0') -> str:
        """Get service host"""
        return os.getenv('HOST', self.get(f'services.{service_name}.host', default, 'services'))
    
    # =========================================================================
    # Redis Configuration
    # =========================================================================
    
    def get_redis_host(self, default: str = 'localhost') -> str:
        """Get Redis host with env override"""
        return os.getenv('REDIS_HOST', self.get('redis.host', default, 'services'))
    
    def get_redis_port(self, default: int = 6379) -> int:
        """Get Redis port with env override"""
        return self.get_env_int('REDIS_PORT', self.get('redis.port', default, 'services'))
    
    def get_redis_password(self) -> str:
        """Get Redis password (env only for security)"""
        return os.getenv('REDIS_PASSWORD', '')
    
    def get_redis_stream(self, stream_name: str, default: str = None) -> str:
        """Get Redis stream name"""
        env_key = f'{stream_name.upper()}_STREAM'
        env_val = os.getenv(env_key)
        if env_val:
            return env_val
        return self.get(f'redis.streams.{stream_name}', default or f'mft:{stream_name}', 'services')
    
    # =========================================================================
    # Database Configuration
    # =========================================================================
    
    def get_db_host(self, db_type: str = 'timescale', default: str = 'localhost') -> str:
        """Get database host"""
        env_key = f'{db_type.upper()}_HOST' if db_type != 'timescale' else 'DB_HOST'
        return os.getenv(env_key, self.get(f'database.{db_type}.host', default, 'services'))
    
    def get_db_port(self, db_type: str = 'timescale', default: int = 5432) -> int:
        """Get database port"""
        env_key = f'{db_type.upper()}_PORT' if db_type != 'timescale' else 'DB_PORT'
        return self.get_env_int(env_key, self.get(f'database.{db_type}.port', default, 'services'))
    
    def get_db_name(self, db_type: str = 'timescale', default: str = 'mft_trading') -> str:
        """Get database name"""
        env_key = f'{db_type.upper()}_DB' if db_type != 'timescale' else 'DB_NAME'
        return os.getenv(env_key, self.get(f'database.{db_type}.name', default, 'services'))
    
    def get_db_user(self, db_type: str = 'timescale', default: str = 'mft_user') -> str:
        """Get database user"""
        env_key = f'{db_type.upper()}_USER' if db_type != 'timescale' else 'DB_USER'
        return os.getenv(env_key, self.get(f'database.{db_type}.user', default, 'services'))
    
    def get_db_password(self, db_type: str = 'timescale') -> str:
        """Get database password (env only for security)"""
        env_key = f'{db_type.upper()}_PASSWORD' if db_type != 'timescale' else 'DB_PASSWORD'
        return os.getenv(env_key, '')
    
    # =========================================================================
    # Trading Configuration
    # =========================================================================
    
    def get_order_timeout(self, default: int = 30) -> int:
        """Get order timeout in seconds"""
        return self.get_env_int('ORDER_TIMEOUT_SECONDS', 
                                self.get('order_settings.order_timeout_seconds', default, 'trading'))
    
    def get_partial_fill_threshold(self, default: float = 0.60) -> float:
        """Get partial fill threshold"""
        env_val = os.getenv('PARTIAL_FILL_THRESHOLD')
        if env_val:
            return float(env_val)
        return self.get('order_settings.partial_fill_threshold', default, 'trading')
    
    def get_max_order_retries(self, default: int = 3) -> int:
        """Get max order retries"""
        return self.get_env_int('MAX_ORDER_RETRIES',
                                self.get('order_settings.max_order_retries', default, 'trading'))
    
    def get_trading_hours(self) -> Dict:
        """Get trading hours configuration"""
        return self.get('trading_hours', {}, 'trading')
    
    def get_instruments(self) -> Dict:
        """Get instruments configuration"""
        return self.get('instruments', {}, 'trading')
    
    def get_capital(self) -> Dict:
        """Get capital configuration"""
        return self.get('capital', {}, 'trading')
    
    # =========================================================================
    # Risk Configuration
    # =========================================================================
    
    def get_kill_switches(self) -> Dict:
        """Get kill switch configuration"""
        return self.get('kill_switches', {}, 'risk')
    
    def get_greek_limits(self) -> Dict:
        """Get Greek limits"""
        return self.get('greek_limits', {}, 'risk')
    
    def get_alerting_config(self) -> Dict:
        """Get alerting configuration"""
        return self.get('alerting', {}, 'risk')
    
    # =========================================================================
    # Telegram Configuration
    # =========================================================================
    
    def is_telegram_enabled(self) -> bool:
        """Check if Telegram is enabled"""
        return self.get_env_bool('TELEGRAM_ENABLED', 
                                 self.get('alerting.telegram.enabled', False, 'risk'))
    
    def get_telegram_bot_token(self) -> str:
        """Get Telegram bot token (env or credentials.yaml)"""
        return os.getenv('TELEGRAM_BOT_TOKEN', 
                         self.get('telegram.bot_token', '', 'credentials'))
    
    def get_telegram_chat_id(self, priority: str = 'high') -> str:
        """Get Telegram chat ID for priority level"""
        env_val = os.getenv('TELEGRAM_CHAT_ID')
        if env_val:
            return env_val
        return self.get(f'telegram.chat_ids.{priority}', '', 'credentials')
    
    def get_telegram_throttle(self, default: int = 60) -> int:
        """Get Telegram throttle in seconds"""
        return self.get('alerting.telegram.throttle_seconds', default, 'risk')
    
    # =========================================================================
    # Execution Configuration
    # =========================================================================
    
    def get_execution_config(self) -> Dict:
        """Get execution algorithm configuration"""
        return self.get('execution', {}, 'services')
    
    def get_slippage_config(self) -> Dict:
        """Get slippage estimation configuration"""
        return self.get('slippage_estimation', {}, 'services')


# Global singleton instance for easy import
config = ConfigLoader()


# Convenience functions for backward compatibility
def get_redis_host() -> str:
    return config.get_redis_host()

def get_redis_port() -> int:
    return config.get_redis_port()

def get_redis_password() -> str:
    return config.get_redis_password()

def get_service_port(service_name: str, default: int = 8000) -> int:
    return config.get_service_port(service_name, default=default)

def is_telegram_enabled() -> bool:
    return config.is_telegram_enabled()

def get_telegram_config() -> Dict:
    return {
        'enabled': config.is_telegram_enabled(),
        'bot_token': config.get_telegram_bot_token(),
        'chat_id': config.get_telegram_chat_id(),
        'throttle_seconds': config.get_telegram_throttle(),
    }

