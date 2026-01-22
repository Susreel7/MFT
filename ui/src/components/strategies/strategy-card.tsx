'use client';

import { useState } from 'react';
import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import {
  Power,
  Settings,
  FlaskConical,
  History,
  TrendingUp,
  TrendingDown,
  Clock,
  Zap,
  AlertTriangle,
} from 'lucide-react';

interface StrategyCardProps {
  id: string;
  name: string;
  type: 'debit_spread' | 'credit_spread' | 'straddle' | 'iron_condor' | 'directional';
  enabled: boolean;
  status: 'waiting' | 'in_trade' | 'disabled';
  winRate: number;
  sharpeRatio: number;
  tradesToday: number;
  pnlToday: number;
  tradesTotal: number;
  pnlTotal: number;
  onToggle?: (enabled: boolean) => void;
  onConfigure?: () => void;
  onBacktest?: () => void;
  onViewHistory?: () => void;
}

const TYPE_LABELS: Record<string, { label: string; color: string }> = {
  debit_spread: { label: 'Debit Spread', color: 'bg-blue-500/10 text-blue-500' },
  credit_spread: { label: 'Credit Spread', color: 'bg-purple-500/10 text-purple-500' },
  straddle: { label: 'Straddle', color: 'bg-orange-500/10 text-orange-500' },
  iron_condor: { label: 'Iron Condor', color: 'bg-cyan-500/10 text-cyan-500' },
  directional: { label: 'Directional', color: 'bg-green-500/10 text-green-500' },
};

export function StrategyCard({
  id,
  name,
  type,
  enabled,
  status,
  winRate,
  sharpeRatio,
  tradesToday,
  pnlToday,
  tradesTotal,
  pnlTotal,
  onToggle,
  onConfigure,
  onBacktest,
  onViewHistory,
}: StrategyCardProps) {
  const [showConfirm, setShowConfirm] = useState(false);
  const typeInfo = TYPE_LABELS[type] || TYPE_LABELS.directional;

  const handleToggle = () => {
    if (enabled) {
      setShowConfirm(true);
    } else {
      onToggle?.(true);
    }
  };

  const confirmDisable = () => {
    onToggle?.(false);
    setShowConfirm(false);
  };

  const getStatusIndicator = () => {
    switch (status) {
      case 'in_trade':
        return (
          <div className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
            <span className="text-xs text-green-500 font-medium">In Trade</span>
          </div>
        );
      case 'waiting':
        return (
          <div className="flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-yellow-500" />
            <span className="text-xs text-yellow-500 font-medium">Waiting</span>
          </div>
        );
      default:
        return (
          <div className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-muted" />
            <span className="text-xs text-muted-foreground">Disabled</span>
          </div>
        );
    }
  };

  return (
    <div
      className={cn(
        'bg-card rounded-lg border-2 transition-all overflow-hidden',
        enabled ? 'border-primary/30 hover:border-primary/50' : 'border-border opacity-75'
      )}
    >
      {/* Header */}
      <div className="px-4 py-3 bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Zap className={cn('w-5 h-5', enabled ? 'text-primary' : 'text-muted-foreground')} />
          <div>
            <h3 className="font-semibold capitalize">{name.replace(/_/g, ' ')}</h3>
            <span className={cn('text-xs px-2 py-0.5 rounded', typeInfo.color)}>
              {typeInfo.label}
            </span>
          </div>
        </div>

        {/* Toggle Switch */}
        <button
          onClick={handleToggle}
          className={cn(
            'relative w-12 h-6 rounded-full transition-colors',
            enabled ? 'bg-primary' : 'bg-muted'
          )}
        >
          <span
            className={cn(
              'absolute top-1 w-4 h-4 rounded-full bg-white transition-transform shadow',
              enabled ? 'translate-x-7' : 'translate-x-1'
            )}
          />
        </button>
      </div>

      {/* Disable Confirmation */}
      {showConfirm && (
        <div className="px-4 py-2 bg-yellow-500/10 border-y border-yellow-500/30 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-yellow-500" />
            <span className="text-sm text-yellow-500">Disable this strategy?</span>
          </div>
          <div className="flex gap-2">
            <button
              onClick={() => setShowConfirm(false)}
              className="px-2 py-1 text-xs rounded hover:bg-muted"
            >
              Cancel
            </button>
            <button
              onClick={confirmDisable}
              className="px-2 py-1 text-xs bg-yellow-500 text-black rounded font-medium"
            >
              Disable
            </button>
          </div>
        </div>
      )}

      {/* Status & Key Metrics */}
      <div className="px-4 py-3 border-b border-border">
        <div className="flex items-center justify-between mb-3">
          {getStatusIndicator()}
          <div className="flex items-center gap-4 text-sm">
            <div>
              <span className="text-muted-foreground">Win Rate:</span>{' '}
              <span className="font-bold">{(winRate * 100).toFixed(0)}%</span>
            </div>
            <div>
              <span className="text-muted-foreground">Sharpe:</span>{' '}
              <span className="font-bold">{sharpeRatio.toFixed(2)}</span>
            </div>
          </div>
        </div>

        {/* Today's Stats */}
        <div className="grid grid-cols-2 gap-4">
          <div className="p-2 rounded bg-muted/30">
            <p className="text-xs text-muted-foreground mb-1">Today</p>
            <div className="flex items-center justify-between">
              <span className="text-sm">{tradesToday} trades</span>
              <span
                className={cn(
                  'font-bold font-mono',
                  pnlToday > 0 && 'text-green-500',
                  pnlToday < 0 && 'text-red-500'
                )}
              >
                {pnlToday !== 0 ? formatCurrency(pnlToday, { showSign: true }) : '—'}
              </span>
            </div>
          </div>
          <div className="p-2 rounded bg-muted/30">
            <p className="text-xs text-muted-foreground mb-1">All Time</p>
            <div className="flex items-center justify-between">
              <span className="text-sm">{tradesTotal} trades</span>
              <span
                className={cn(
                  'font-bold font-mono',
                  pnlTotal > 0 && 'text-green-500',
                  pnlTotal < 0 && 'text-red-500'
                )}
              >
                {formatCurrency(pnlTotal, { showSign: true })}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* Action Buttons */}
      <div className="px-4 py-3 flex items-center gap-2">
        <button
          onClick={onConfigure}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted transition-colors"
        >
          <Settings className="w-4 h-4" />
          Configure
        </button>
        <button
          onClick={onBacktest}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted transition-colors"
        >
          <FlaskConical className="w-4 h-4" />
          Backtest
        </button>
        <button
          onClick={onViewHistory}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted transition-colors"
        >
          <History className="w-4 h-4" />
          Signals
        </button>
      </div>
    </div>
  );
}

