'use client';

import { useState } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { FlaskConical, Calendar, Wallet, Settings, Play, Loader2 } from 'lucide-react';

interface BacktestFormProps {
  onSubmit: (config: BacktestConfig) => void;
  isRunning?: boolean;
  progress?: number;
}

interface BacktestConfig {
  strategies: string[];
  startDate: string;
  endDate: string;
  initialCapital: number;
  includeSlippage: boolean;
  includeCosts: boolean;
  realtimeSimulation: boolean;
  slippageBps: number;
  commissionPerTrade: number;
}

const STRATEGIES = [
  { id: 'all', name: 'All Strategies' },
  { id: 'momentum_breakout', name: 'Momentum Breakout' },
  { id: 'range_trading', name: 'Range Trading' },
  { id: 'iron_condor', name: 'Iron Condor' },
  { id: 'expiry_day_straddle', name: 'Expiry Day Straddle' },
  { id: 'iv_crush', name: 'IV Crush' },
  { id: 'trend_following', name: 'Trend Following' },
];

const DATE_PRESETS = [
  { label: '1M', days: 30 },
  { label: '3M', days: 90 },
  { label: '6M', days: 180 },
  { label: '1Y', days: 365 },
  { label: 'YTD', days: -1 },
];

export function BacktestForm({ onSubmit, isRunning = false, progress = 0 }: BacktestFormProps) {
  const [config, setConfig] = useState<BacktestConfig>({
    strategies: ['all'],
    startDate: '2025-07-01',
    endDate: '2026-01-14',
    initialCapital: 200000,
    includeSlippage: true,
    includeCosts: true,
    realtimeSimulation: false,
    slippageBps: 2.0,
    commissionPerTrade: 20,
  });
  const [showAdvanced, setShowAdvanced] = useState(false);

  const applyDatePreset = (days: number) => {
    const end = new Date();
    let start: Date;

    if (days === -1) {
      // YTD
      start = new Date(end.getFullYear(), 0, 1);
    } else {
      start = new Date(end.getTime() - days * 24 * 60 * 60 * 1000);
    }

    setConfig({
      ...config,
      startDate: start.toISOString().split('T')[0],
      endDate: end.toISOString().split('T')[0],
    });
  };

  const handleStrategyToggle = (strategyId: string) => {
    if (strategyId === 'all') {
      setConfig({ ...config, strategies: ['all'] });
    } else {
      const newStrategies = config.strategies.includes('all')
        ? [strategyId]
        : config.strategies.includes(strategyId)
        ? config.strategies.filter((s) => s !== strategyId)
        : [...config.strategies, strategyId];

      setConfig({ ...config, strategies: newStrategies.length ? newStrategies : ['all'] });
    }
  };

  const handleSubmit = () => {
    onSubmit(config);
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-6 py-4 border-b border-border bg-muted/30 flex items-center gap-2">
        <FlaskConical className="w-5 h-5 text-primary" />
        <h2 className="font-semibold">New Backtest</h2>
      </div>

      <div className="p-6 space-y-6">
        {/* Strategy Selection */}
        <div>
          <label className="block text-sm font-medium mb-2">Strategy</label>
          <div className="flex flex-wrap gap-2">
            {STRATEGIES.map((strategy) => (
              <button
                key={strategy.id}
                onClick={() => handleStrategyToggle(strategy.id)}
                className={cn(
                  'px-3 py-1.5 rounded-lg text-sm transition-colors',
                  config.strategies.includes(strategy.id) || (strategy.id === 'all' && config.strategies.includes('all'))
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-muted hover:bg-muted/80'
                )}
              >
                {strategy.name}
              </button>
            ))}
          </div>
        </div>

        {/* Date Range */}
        <div>
          <label className="block text-sm font-medium mb-2">Date Range</label>
          <div className="flex items-center gap-2 mb-2">
            {DATE_PRESETS.map((preset) => (
              <button
                key={preset.label}
                onClick={() => applyDatePreset(preset.days)}
                className="px-3 py-1 text-xs bg-muted hover:bg-muted/80 rounded transition-colors"
              >
                {preset.label}
              </button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Start Date</label>
              <input
                type="date"
                value={config.startDate}
                onChange={(e) => setConfig({ ...config, startDate: e.target.value })}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">End Date</label>
              <input
                type="date"
                value={config.endDate}
                onChange={(e) => setConfig({ ...config, endDate: e.target.value })}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
              />
            </div>
          </div>
        </div>

        {/* Initial Capital */}
        <div>
          <label className="block text-sm font-medium mb-2">Initial Capital</label>
          <div className="relative">
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">₹</span>
            <input
              type="number"
              value={config.initialCapital}
              onChange={(e) => setConfig({ ...config, initialCapital: parseInt(e.target.value) })}
              className="w-full pl-8 pr-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
            />
          </div>
        </div>

        {/* Options */}
        <div className="space-y-3">
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.includeSlippage}
              onChange={(e) => setConfig({ ...config, includeSlippage: e.target.checked })}
              className="w-4 h-4 rounded"
            />
            <span className="text-sm">Include slippage</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.includeCosts}
              onChange={(e) => setConfig({ ...config, includeCosts: e.target.checked })}
              className="w-4 h-4 rounded"
            />
            <span className="text-sm">Include costs (brokerage, taxes)</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={config.realtimeSimulation}
              onChange={(e) => setConfig({ ...config, realtimeSimulation: e.target.checked })}
              className="w-4 h-4 rounded"
            />
            <span className="text-sm">Real-time simulation (slower)</span>
          </label>
        </div>

        {/* Advanced Options */}
        <div>
          <button
            onClick={() => setShowAdvanced(!showAdvanced)}
            className="flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
          >
            <Settings className="w-4 h-4" />
            Advanced Options
          </button>
          {showAdvanced && (
            <div className="mt-4 p-4 bg-muted/30 rounded-lg space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">Slippage (bps)</label>
                  <input
                    type="number"
                    step="0.5"
                    value={config.slippageBps}
                    onChange={(e) => setConfig({ ...config, slippageBps: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">Commission (₹/trade)</label>
                  <input
                    type="number"
                    value={config.commissionPerTrade}
                    onChange={(e) => setConfig({ ...config, commissionPerTrade: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Progress Bar (when running) */}
        {isRunning && (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span>Running backtest...</span>
              <span className="font-mono">{(progress * 100).toFixed(0)}%</span>
            </div>
            <div className="h-2 bg-muted rounded-full overflow-hidden">
              <div
                className="h-full bg-primary rounded-full transition-all"
                style={{ width: `${progress * 100}%` }}
              />
            </div>
          </div>
        )}

        {/* Submit Button */}
        <button
          onClick={handleSubmit}
          disabled={isRunning}
          className={cn(
            'w-full py-3 rounded-lg font-bold flex items-center justify-center gap-2 transition-all',
            isRunning
              ? 'bg-muted text-muted-foreground cursor-not-allowed'
              : 'bg-primary text-primary-foreground hover:bg-primary/90 active:scale-[0.98]'
          )}
        >
          {isRunning ? (
            <>
              <Loader2 className="w-5 h-5 animate-spin" />
              Running...
            </>
          ) : (
            <>
              <Play className="w-5 h-5" />
              Run Backtest
            </>
          )}
        </button>
      </div>
    </div>
  );
}

