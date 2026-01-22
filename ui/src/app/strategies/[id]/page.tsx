'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { cn, formatCurrency, formatPercent, formatDate } from '@/lib/utils';
import { StrategyConfig } from '@/components/strategies/strategy-config';
import {
  ArrowLeft,
  Settings,
  FlaskConical,
  TrendingUp,
  TrendingDown,
  Target,
  BarChart3,
  Clock,
  Percent,
  Activity,
} from 'lucide-react';

// Sample strategy data
const getStrategyData = (id: string) => ({
  id,
  name: id.replace(/-/g, '_'),
  type: 'debit_spread',
  enabled: true,
  description: 'Trades breakouts after ATR compression with ML confirmation',
  totalReturn: 0.35,
  winRate: 0.45,
  sharpeRatio: 1.2,
  sortinoRatio: 1.8,
  maxDrawdown: -0.08,
  calmarRatio: 4.4,
  avgProfit: 2500,
  avgLoss: 1500,
  profitFactor: 1.67,
  tradesTotal: 156,
  avgHoldTime: '18m',
  consecutiveWins: 8,
  consecutiveLosses: 3,
  monthlyReturns: [
    { month: 'Jul 2025', return: 0.045 },
    { month: 'Aug 2025', return: 0.032 },
    { month: 'Sep 2025', return: -0.015 },
    { month: 'Oct 2025', return: 0.058 },
    { month: 'Nov 2025', return: 0.042 },
    { month: 'Dec 2025', return: 0.038 },
    { month: 'Jan 2026', return: 0.025 },
  ],
  recentTrades: [
    { date: '2026-01-16', direction: 'bullish', pnl: 2500, holdTime: '15m' },
    { date: '2026-01-16', direction: 'bearish', pnl: -1200, holdTime: '8m' },
    { date: '2026-01-15', direction: 'bullish', pnl: 1800, holdTime: '22m' },
    { date: '2026-01-15', direction: 'bullish', pnl: 3200, holdTime: '35m' },
    { date: '2026-01-14', direction: 'bearish', pnl: -800, holdTime: '12m' },
  ],
});

export default function StrategyDetailPage() {
  const params = useParams();
  const strategyId = params.id as string;
  const [showConfig, setShowConfig] = useState(false);

  const strategy = getStrategyData(strategyId);

  const metrics = [
    { label: 'Total Return', value: formatPercent(strategy.totalReturn), icon: TrendingUp, color: 'text-green-500' },
    { label: 'Win Rate', value: formatPercent(strategy.winRate), icon: Target },
    { label: 'Sharpe Ratio', value: strategy.sharpeRatio.toFixed(2), icon: BarChart3 },
    { label: 'Max Drawdown', value: formatPercent(strategy.maxDrawdown), icon: TrendingDown, color: 'text-red-500' },
    { label: 'Profit Factor', value: strategy.profitFactor.toFixed(2), icon: Percent },
    { label: 'Avg Hold Time', value: strategy.avgHoldTime, icon: Clock },
  ];

  return (
    <div className="space-y-6">
      {/* Back Navigation */}
      <Link
        href="/strategies"
        className="inline-flex items-center gap-2 text-muted-foreground hover:text-foreground transition-colors"
      >
        <ArrowLeft className="w-4 h-4" />
        Back to Strategies
      </Link>

      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold capitalize">{strategy.name.replace(/_/g, ' ')}</h1>
          <p className="text-muted-foreground mt-1">{strategy.description}</p>
          <div className="flex items-center gap-3 mt-3">
            <span className="px-3 py-1 bg-blue-500/10 text-blue-500 rounded-full text-sm capitalize">
              {strategy.type.replace(/_/g, ' ')}
            </span>
            {strategy.enabled ? (
              <span className="px-3 py-1 bg-green-500/10 text-green-500 rounded-full text-sm flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
                Enabled
              </span>
            ) : (
              <span className="px-3 py-1 bg-muted text-muted-foreground rounded-full text-sm">
                Disabled
              </span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowConfig(true)}
            className="flex items-center gap-2 px-4 py-2 border border-border rounded-lg hover:bg-muted"
          >
            <Settings className="w-4 h-4" />
            Configure
          </button>
          <Link
            href={`/backtest?strategy=${strategy.name}`}
            className="flex items-center gap-2 px-4 py-2 bg-primary text-primary-foreground rounded-lg hover:bg-primary/90"
          >
            <FlaskConical className="w-4 h-4" />
            Run Backtest
          </Link>
        </div>
      </div>

      {/* Key Metrics Grid */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
        {metrics.map((metric) => (
          <div key={metric.label} className="bg-card rounded-lg border border-border p-4">
            <div className="flex items-center gap-2 text-muted-foreground mb-2">
              <metric.icon className="w-4 h-4" />
              <span className="text-xs">{metric.label}</span>
            </div>
            <p className={cn('text-xl font-bold font-mono', metric.color)}>{metric.value}</p>
          </div>
        ))}
      </div>

      {/* Performance Chart Placeholder */}
      <div className="bg-card rounded-lg border border-border p-6">
        <h2 className="text-lg font-semibold mb-4">Historical Performance</h2>
        <div className="h-64 bg-muted/30 rounded-lg flex items-center justify-center">
          <div className="text-center text-muted-foreground">
            <Activity className="w-12 h-12 mx-auto mb-2 opacity-50" />
            <p>Equity curve chart</p>
            <p className="text-sm">Connect to backtest service for historical data</p>
          </div>
        </div>
      </div>

      {/* Two Column Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Monthly Returns */}
        <div className="bg-card rounded-lg border border-border p-4">
          <h3 className="font-semibold mb-4">Monthly Returns</h3>
          <div className="space-y-2">
            {strategy.monthlyReturns.map((month) => (
              <div key={month.month} className="flex items-center justify-between py-2 border-b border-border last:border-0">
                <span className="text-sm">{month.month}</span>
                <div className="flex items-center gap-2">
                  <div className="w-24 h-2 bg-muted rounded-full overflow-hidden">
                    <div
                      className={cn(
                        'h-full rounded-full',
                        month.return >= 0 ? 'bg-green-500' : 'bg-red-500'
                      )}
                      style={{ width: `${Math.min(100, Math.abs(month.return) * 1000)}%` }}
                    />
                  </div>
                  <span
                    className={cn(
                      'font-mono text-sm font-bold w-16 text-right',
                      month.return >= 0 ? 'text-green-500' : 'text-red-500'
                    )}
                  >
                    {formatPercent(month.return)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Recent Trades */}
        <div className="bg-card rounded-lg border border-border p-4">
          <h3 className="font-semibold mb-4">Recent Trades</h3>
          <div className="space-y-2">
            {strategy.recentTrades.map((trade, i) => (
              <div key={i} className="flex items-center justify-between py-2 border-b border-border last:border-0">
                <div className="flex items-center gap-3">
                  {trade.direction === 'bullish' ? (
                    <TrendingUp className="w-4 h-4 text-green-500" />
                  ) : (
                    <TrendingDown className="w-4 h-4 text-red-500" />
                  )}
                  <div>
                    <p className="text-sm capitalize">{trade.direction}</p>
                    <p className="text-xs text-muted-foreground">{trade.date}</p>
                  </div>
                </div>
                <div className="text-right">
                  <p
                    className={cn(
                      'font-mono font-bold',
                      trade.pnl >= 0 ? 'text-green-500' : 'text-red-500'
                    )}
                  >
                    {formatCurrency(trade.pnl, { showSign: true })}
                  </p>
                  <p className="text-xs text-muted-foreground">{trade.holdTime}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Additional Stats */}
      <div className="bg-card rounded-lg border border-border p-4">
        <h3 className="font-semibold mb-4">Detailed Statistics</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Total Trades</p>
            <p className="text-xl font-bold font-mono">{strategy.tradesTotal}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Avg Profit</p>
            <p className="text-xl font-bold font-mono text-green-500">{formatCurrency(strategy.avgProfit)}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Avg Loss</p>
            <p className="text-xl font-bold font-mono text-red-500">{formatCurrency(strategy.avgLoss)}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Sortino Ratio</p>
            <p className="text-xl font-bold font-mono">{strategy.sortinoRatio.toFixed(2)}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Calmar Ratio</p>
            <p className="text-xl font-bold font-mono">{strategy.calmarRatio.toFixed(2)}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Max Consecutive Wins</p>
            <p className="text-xl font-bold font-mono text-green-500">{strategy.consecutiveWins}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Max Consecutive Losses</p>
            <p className="text-xl font-bold font-mono text-red-500">{strategy.consecutiveLosses}</p>
          </div>
          <div className="p-3 bg-muted/30 rounded-lg">
            <p className="text-xs text-muted-foreground">Avg Hold Time</p>
            <p className="text-xl font-bold font-mono">{strategy.avgHoldTime}</p>
          </div>
        </div>
      </div>

      {/* Config Modal */}
      <StrategyConfig
        strategyName={strategy.name}
        isOpen={showConfig}
        onClose={() => setShowConfig(false)}
      />
    </div>
  );
}

