"""
MFT Trading System - RL Strategy Selector Training
===================================================

Train PPO agent for dynamic strategy selection.

The agent learns to:
- Select optimal strategy for current market conditions
- Balance profit vs risk
- Avoid overtrading
- Respect risk management rules

Training uses:
- Parallel environments for speed
- Tensorboard logging for monitoring
- Periodic evaluation on held-out data
"""

import os
import sys
import json
import numpy as np
import pandas as pd
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import warnings
warnings.filterwarnings('ignore')

# Add project paths
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from stable_baselines3 import PPO, A2C
    from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv
    from stable_baselines3.common.callbacks import EvalCallback, CheckpointCallback
    from stable_baselines3.common.monitor import Monitor
    HAS_SB3 = True
except ImportError:
    HAS_SB3 = False
    print("WARNING: stable_baselines3 not installed. Training disabled.")
    print("Install with: pip install stable-baselines3")

try:
    import psycopg2
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False

import yaml

from ml.models.strategy_rl import TradingEnv, RLStrategySelector, STRATEGY_REGISTRY


def load_credentials():
    """Load database credentials"""
    cred_path = os.path.join(os.path.dirname(__file__), '..', 'config', 'credentials.yaml')
    try:
        with open(cred_path, 'r') as f:
            return yaml.safe_load(f)
    except:
        return None


def load_training_data() -> Tuple[np.ndarray, np.ndarray]:
    """
    Load training data from TimescaleDB or generate synthetic.
    
    Returns:
        features: (n_samples, n_features) array
        returns: (n_samples,) array of returns
    """
    creds = load_credentials()
    
    if creds and HAS_PSYCOPG2:
        try:
            conn = psycopg2.connect(
                host=creds['timescaledb']['host'],
                port=creds['timescaledb']['port'],
                database=creds['timescaledb']['database'],
                user=creds['timescaledb']['user'],
                password=creds['timescaledb']['password']
            )
            
            query = """
            SELECT timestamp, open, high, low, close, volume
            FROM spot_ohlcv
            WHERE symbol = 'NIFTY'
            ORDER BY timestamp
            """
            
            df = pd.read_sql(query, conn)
            conn.close()
            
            if len(df) >= 1000:
                return create_features_from_ohlcv(df)
        except Exception as e:
            print(f"Database error: {e}")
    
    print("Using synthetic data for training")
    return generate_synthetic_data()


def create_features_from_ohlcv(df: pd.DataFrame) -> Tuple[np.ndarray, np.ndarray]:
    """Create features from OHLCV data"""
    features = []
    returns = []
    
    for i in range(50, len(df)):
        window = df.iloc[i-50:i]
        
        # Calculate features
        close = window['close'].values
        high = window['high'].values
        low = window['low'].values
        volume = window['volume'].values
        
        # Momentum features
        momentum_5 = (close[-1] / close[-5] - 1) * 100
        momentum_10 = (close[-1] / close[-10] - 1) * 100
        momentum_20 = (close[-1] / close[-20] - 1) * 100
        
        # Volatility features
        returns_arr = np.diff(close) / close[:-1]
        volatility = np.std(returns_arr) * 100
        
        # ATR
        tr = np.maximum(high - low, np.maximum(
            np.abs(high[1:] - close[:-1]),
            np.abs(low[1:] - close[:-1])
        ))
        atr = np.mean(tr[-14:])
        atr_pct = atr / close[-1] * 100
        
        # Volume
        volume_ratio = volume[-1] / np.mean(volume)
        
        # RSI
        gains = np.where(returns_arr > 0, returns_arr, 0)
        losses = np.where(returns_arr < 0, -returns_arr, 0)
        avg_gain = np.mean(gains[-14:])
        avg_loss = np.mean(losses[-14:])
        rs = avg_gain / (avg_loss + 1e-8)
        rsi = 100 - (100 / (1 + rs))
        
        # Price position
        high_20 = np.max(high[-20:])
        low_20 = np.min(low[-20:])
        position = (close[-1] - low_20) / (high_20 - low_20 + 1e-8)
        
        # Create feature vector (pad to 80)
        feat = [
            momentum_5, momentum_10, momentum_20,
            volatility, atr_pct, volume_ratio,
            rsi, position,
            np.mean(returns_arr[-5:]) * 100,  # Recent momentum
            np.std(returns_arr[-5:]) * 100,   # Recent volatility
        ]
        
        # Pad to 80 features
        feat = feat + [0.0] * (80 - len(feat))
        features.append(feat)
        
        # Return for next period
        if i + 1 < len(df):
            ret = (df.iloc[i+1]['close'] - df.iloc[i]['close']) / df.iloc[i]['close']
            returns.append(ret)
        else:
            returns.append(0)
    
    return np.array(features, dtype=np.float32), np.array(returns, dtype=np.float32)


def generate_synthetic_data(n_samples: int = 50000) -> Tuple[np.ndarray, np.ndarray]:
    """Generate synthetic training data"""
    np.random.seed(42)
    
    # Generate features
    features = np.random.randn(n_samples, 80).astype(np.float32)
    
    # Add some structure
    # Momentum features (0-2) are correlated with returns
    momentum = np.random.randn(n_samples) * 0.5
    features[:, 0] = momentum + np.random.randn(n_samples) * 0.3
    features[:, 1] = momentum * 0.8 + np.random.randn(n_samples) * 0.3
    features[:, 2] = momentum * 0.6 + np.random.randn(n_samples) * 0.3
    
    # Volatility features (3-5)
    volatility = np.abs(np.random.randn(n_samples)) * 0.5
    features[:, 3] = volatility
    features[:, 4] = volatility * 0.9 + np.random.randn(n_samples) * 0.1
    features[:, 5] = volatility * 0.8 + np.random.randn(n_samples) * 0.1
    
    # Generate returns based on features
    returns = momentum * 0.01 + np.random.randn(n_samples) * 0.005
    
    return features, returns.astype(np.float32)


def make_env(data: np.ndarray, returns: np.ndarray, rank: int = 0) -> TradingEnv:
    """Create a single environment instance"""
    def _init():
        env = TradingEnv(
            data=data,
            returns=returns,
            initial_capital=100000.0,
            max_position_pct=0.02,
            transaction_cost=0.001
        )
        return env
    return _init


def train_ppo_agent(
    total_timesteps: int = 500_000,
    n_envs: int = 4,
    learning_rate: float = 3e-4,
    save_path: str = None
) -> Optional[object]:
    """
    Train PPO agent for strategy selection.
    
    Args:
        total_timesteps: Total training steps
        n_envs: Number of parallel environments
        learning_rate: Learning rate
        save_path: Where to save trained model
    
    Returns:
        Trained PPO model
    """
    if not HAS_SB3:
        print("stable_baselines3 not installed. Cannot train.")
        return None
    
    print("=" * 60)
    print("TRAINING PPO STRATEGY SELECTOR")
    print("=" * 60)
    
    # Load data
    print("Loading training data...")
    features, returns = load_training_data()
    print(f"  Features shape: {features.shape}")
    print(f"  Returns shape: {returns.shape}")
    
    # Split into train/eval
    split_idx = int(len(features) * 0.8)
    train_features = features[:split_idx]
    train_returns = returns[:split_idx]
    eval_features = features[split_idx:]
    eval_returns = returns[split_idx:]
    
    print(f"  Train samples: {len(train_features)}")
    print(f"  Eval samples: {len(eval_features)}")
    
    # Create vectorized environments
    print(f"\nCreating {n_envs} parallel environments...")
    
    train_envs = DummyVecEnv([
        make_env(train_features, train_returns, i)
        for i in range(n_envs)
    ])
    
    eval_env = DummyVecEnv([
        make_env(eval_features, eval_returns, 0)
    ])
    
    # Setup save path
    if save_path is None:
        save_path = os.path.join(os.path.dirname(__file__), 'models')
    os.makedirs(save_path, exist_ok=True)
    
    # Setup logging
    log_path = os.path.join(save_path, 'rl_logs')
    os.makedirs(log_path, exist_ok=True)
    
    # Callbacks
    eval_callback = EvalCallback(
        eval_env,
        best_model_save_path=os.path.join(save_path, 'best_model'),
        log_path=log_path,
        eval_freq=10000,
        deterministic=True,
        render=False
    )
    
    checkpoint_callback = CheckpointCallback(
        save_freq=50000,
        save_path=os.path.join(save_path, 'checkpoints'),
        name_prefix='ppo_strategy'
    )
    
    # Create PPO model
    print("\nInitializing PPO model...")
    model = PPO(
        "MlpPolicy",
        train_envs,
        learning_rate=learning_rate,
        n_steps=2048,
        batch_size=64,
        n_epochs=10,
        gamma=0.99,
        gae_lambda=0.95,
        clip_range=0.2,
        ent_coef=0.01,  # Encourage exploration
        vf_coef=0.5,
        max_grad_norm=0.5,
        verbose=1,
        tensorboard_log=log_path
    )
    
    # Train
    print(f"\nTraining for {total_timesteps:,} timesteps...")
    print("=" * 60)
    
    try:
        model.learn(
            total_timesteps=total_timesteps,
            callback=[eval_callback, checkpoint_callback],
            progress_bar=True
        )
    except KeyboardInterrupt:
        print("\nTraining interrupted by user")
    
    # Save final model
    final_path = os.path.join(save_path, 'strategy_selector_ppo')
    model.save(final_path)
    print(f"\nModel saved to {final_path}")
    
    # Cleanup
    train_envs.close()
    eval_env.close()
    
    return model


def evaluate_agent(
    model,
    eval_features: np.ndarray,
    eval_returns: np.ndarray,
    n_episodes: int = 10
) -> Dict:
    """
    Evaluate trained agent.
    
    Args:
        model: Trained PPO model
        eval_features: Evaluation features
        eval_returns: Evaluation returns
        n_episodes: Number of evaluation episodes
    
    Returns:
        Evaluation metrics
    """
    print("\n" + "=" * 60)
    print("EVALUATING AGENT")
    print("=" * 60)
    
    env = TradingEnv(
        data=eval_features,
        returns=eval_returns,
        initial_capital=100000.0
    )
    
    episode_rewards = []
    episode_trades = []
    episode_pnls = []
    strategy_counts = {name: 0 for name in STRATEGY_REGISTRY.values()}
    
    for ep in range(n_episodes):
        obs, _ = env.reset(seed=ep)
        done = False
        total_reward = 0
        
        while not done:
            action, _ = model.predict(obs, deterministic=True)
            obs, reward, terminated, truncated, info = env.step(action)
            done = terminated or truncated
            total_reward += reward
            
            # Track strategy usage
            strategy = STRATEGY_REGISTRY.get(action, 'Unknown')
            strategy_counts[strategy] += 1
        
        episode_rewards.append(total_reward)
        episode_trades.append(env.episode_trades)
        episode_pnls.append(env.episode_pnl)
        
        print(f"  Episode {ep+1}: Reward={total_reward:.2f}, "
              f"Trades={env.episode_trades}, P&L=${env.episode_pnl:,.2f}")
    
    # Calculate statistics
    results = {
        'avg_reward': np.mean(episode_rewards),
        'std_reward': np.std(episode_rewards),
        'avg_trades': np.mean(episode_trades),
        'avg_pnl': np.mean(episode_pnls),
        'win_rate': np.mean([p > 0 for p in episode_pnls]),
        'strategy_distribution': {
            k: v / sum(strategy_counts.values())
            for k, v in strategy_counts.items()
            if v > 0
        },
    }
    
    print("\n" + "-" * 40)
    print("EVALUATION RESULTS")
    print("-" * 40)
    print(f"  Average Reward: {results['avg_reward']:.2f} +/- {results['std_reward']:.2f}")
    print(f"  Average Trades: {results['avg_trades']:.1f}")
    print(f"  Average P&L: ${results['avg_pnl']:,.2f}")
    print(f"  Win Rate: {results['win_rate']:.1%}")
    print("\n  Strategy Distribution:")
    for strategy, pct in sorted(results['strategy_distribution'].items(), key=lambda x: -x[1]):
        print(f"    {strategy}: {pct:.1%}")
    
    return results


def train_a2c_agent(
    total_timesteps: int = 500_000,
    n_envs: int = 4,
    learning_rate: float = 7e-4,
    save_path: str = None
) -> Optional[object]:
    """
    Train A2C agent as alternative to PPO.
    
    A2C is simpler and sometimes works better for trading.
    """
    if not HAS_SB3:
        print("stable_baselines3 not installed. Cannot train.")
        return None
    
    print("=" * 60)
    print("TRAINING A2C STRATEGY SELECTOR")
    print("=" * 60)
    
    # Load data
    features, returns = load_training_data()
    
    # Split
    split_idx = int(len(features) * 0.8)
    train_features = features[:split_idx]
    train_returns = returns[:split_idx]
    
    # Create environments
    train_envs = DummyVecEnv([
        make_env(train_features, train_returns, i)
        for i in range(n_envs)
    ])
    
    # Setup save path
    if save_path is None:
        save_path = os.path.join(os.path.dirname(__file__), 'models')
    os.makedirs(save_path, exist_ok=True)
    
    # Create A2C model
    model = A2C(
        "MlpPolicy",
        train_envs,
        learning_rate=learning_rate,
        n_steps=5,
        gamma=0.99,
        gae_lambda=1.0,
        ent_coef=0.01,
        vf_coef=0.5,
        max_grad_norm=0.5,
        verbose=1
    )
    
    # Train
    print(f"Training for {total_timesteps:,} timesteps...")
    model.learn(total_timesteps=total_timesteps, progress_bar=True)
    
    # Save
    final_path = os.path.join(save_path, 'strategy_selector_a2c')
    model.save(final_path)
    print(f"Model saved to {final_path}")
    
    train_envs.close()
    return model


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Train RL strategy selector")
    parser.add_argument("--algo", choices=['ppo', 'a2c'], default='ppo',
                       help="Algorithm to use")
    parser.add_argument("--timesteps", type=int, default=500000,
                       help="Total training timesteps")
    parser.add_argument("--envs", type=int, default=4,
                       help="Number of parallel environments")
    parser.add_argument("--lr", type=float, default=3e-4,
                       help="Learning rate")
    parser.add_argument("--eval-only", action="store_true",
                       help="Only evaluate existing model")
    
    args = parser.parse_args()
    
    if args.eval_only:
        # Load and evaluate existing model
        model_path = os.path.join(os.path.dirname(__file__), 'models', 
                                 f'strategy_selector_{args.algo}')
        if not HAS_SB3:
            print("Cannot evaluate: stable_baselines3 not installed")
        else:
            try:
                if args.algo == 'ppo':
                    model = PPO.load(model_path)
                else:
                    model = A2C.load(model_path)
                
                features, returns = load_training_data()
                evaluate_agent(model, features[-10000:], returns[-10000:])
            except Exception as e:
                print(f"Error loading model: {e}")
    else:
        # Train new model
        if args.algo == 'ppo':
            model = train_ppo_agent(
                total_timesteps=args.timesteps,
                n_envs=args.envs,
                learning_rate=args.lr
            )
        else:
            model = train_a2c_agent(
                total_timesteps=args.timesteps,
                n_envs=args.envs,
                learning_rate=args.lr
            )
        
        # Evaluate if trained
        if model is not None:
            features, returns = load_training_data()
            evaluate_agent(model, features[-10000:], returns[-10000:])

