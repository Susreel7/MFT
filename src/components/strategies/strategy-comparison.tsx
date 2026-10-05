'use client';

import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import { BarChart3, TrendingUp, TrendingDown, Target, Percent } from 'lucide-react';

interface StrategyMetrics {
  name: string;
  totalReturn: number;
  winRate: number;
  sharpeRatio: number;
  maxDrawdown: number;
  avgProfit: number;
  avgLoss: number;
  profitFactor: number;
  tradesCount: number;
}

interface StrategyComparisonProps {
  strategies?: StrategyMetrics[];
}

const SAMPLE_STRATEGIES: StrategyMetrics[] = [
  {
    name: 'momentum_breakout',
    totalReturn: 0.35,
    winRate: 0.45,
    sharpeRatio: 1.2,
    maxDrawdown: -0.08,
    avgProfit: 2500,
    avgLoss: 1500,
    profitFactor: 1.67,
    tradesCount: 156,
  },
  {
    name: 'range_trading',
    totalReturn: 0.22,
    winRate: 0.65,
    sharpeRatio: 0.9,
    maxDrawdown: -0.05,
    avgProfit: 1200,
    avgLoss: 1800,
    profitFactor: 1.35,
    tradesCount: 245,
  },
  {
    name: 'iron_condor',
    totalReturn: 0.18,
    winRate: 0.72,
    sharpeRatio: 1.5,
    maxDrawdown: -0.03,
    avgProfit: 800,
    avgLoss: 2500,
    profitFactor: 1.25,
    tradesCount: 89,
  },
  {
    name: 'expiry_day',
    totalReturn: 0.45,
    winRate: 0.38,
    sharpeRatio: 0.7,
    maxDrawdown: -0.12,
    avgProfit: 4500,
    avgLoss: 2000,
    profitFactor: 1.45,
    tradesCount: 48,
  },
];

export function StrategyComparison({ strategies = SAMPLE_STRATEGIES }: StrategyComparisonProps) {
  const maxReturn = Math.max(...strategies.map((s) => s.totalReturn));
  const maxSharpe = Math.max(...strategies.map((s) => s.sharpeRatio));

  const metrics = [
    { key: 'totalReturn', label: 'Total Return', format: (v: number) => formatPercent(v), icon: TrendingUp },
    { key: 'winRate', label: 'Win Rate', format: (v: number) => formatPercent(v), icon: Target },
    { key: 'sharpeRatio', label: 'Sharpe Ratio', format: (v: number) => v.toFixed(2), icon: BarChart3 },
    { key: 'maxDrawdown', label: 'Max Drawdown', format: (v: number) => formatPercent(v), icon: TrendingDown },
    { key: 'profitFactor', label: 'Profit Factor', format: (v: number) => v.toFixed(2), icon: Percent },
  ];

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Strategy Comparison</h3>
        <p className="text-sm text-muted-foreground">Compare performance metrics across strategies</p>
      </div>

      {/* Comparison Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/30">
            <tr>
              <th className="px-4 py-3 text-left font-medium">Strategy</th>
              {metrics.map((m) => (
                <th key={m.key} className="px-4 py-3 text-right font-medium">
                  {m.label}
                </th>
              ))}
              <th className="px-4 py-3 text-right font-medium">Trades</th>
            </tr>
          </thead>
          <tbody>
            {strategies.map((strategy, i) => (
              <tr key={strategy.name} className="border-b border-border/50 hover:bg-muted/30">
                <td className="px-4 py-3">
                  <div className="flex items-center gap-2">
                    <div
                      className="w-3 h-3 rounded"
                      style={{
                        backgroundColor: `hsl(${i * 60}, 70%, 50%)`,
                      }}
                    />
                    <span className="font-medium capitalize">{strategy.name.replace(/_/g, ' ')}</span>
                  </div>
                </td>
                <td className="px-4 py-3 text-right">
                  <span
                    className={cn(
                      'font-mono font-bold',
                      strategy.totalReturn === maxReturn && 'text-green-500'
                    )}
                  >
                    {formatPercent(strategy.totalReturn)}
                  </span>
                </td>
                <td className="px-4 py-3 text-right font-mono">{formatPercent(strategy.winRate)}</td>
                <td className="px-4 py-3 text-right">
                  <span
                    className={cn(
                      'font-mono font-bold',
                      strategy.sharpeRatio === maxSharpe && 'text-green-500'
                    )}
                  >
                    {strategy.sharpeRatio.toFixed(2)}
                  </span>
                </td>
                <td className="px-4 py-3 text-right font-mono text-red-500">
                  {formatPercent(strategy.maxDrawdown)}
                </td>
                <td className="px-4 py-3 text-right font-mono">{strategy.profitFactor.toFixed(2)}</td>
                <td className="px-4 py-3 text-right font-mono">{strategy.tradesCount}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Visual Comparison Bars */}
      <div className="p-4 border-t border-border">
        <h4 className="text-sm font-medium mb-4">Performance Comparison</h4>
        <div className="space-y-4">
          {strategies.map((strategy, i) => (
            <div key={strategy.name} className="space-y-1">
              <div className="flex items-center justify-between text-sm">
                <span className="capitalize">{strategy.name.replace(/_/g, ' ')}</span>
                <span className="font-mono">{formatPercent(strategy.totalReturn)}</span>
              </div>
              <div className="h-4 bg-muted rounded-full overflow-hidden">
                <div
                  className="h-full rounded-full transition-all"
                  style={{
                    width: `${(strategy.totalReturn / maxReturn) * 100}%`,
                    backgroundColor: `hsl(${i * 60}, 70%, 50%)`,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Drawdown Comparison */}
      <div className="p-4 border-t border-border">
        <h4 className="text-sm font-medium mb-4">Drawdown Comparison</h4>
        <div className="flex items-end gap-4 h-24">
          {strategies.map((strategy, i) => {
            const heightPercent = (Math.abs(strategy.maxDrawdown) / 0.15) * 100;
            return (
              <div key={strategy.name} className="flex-1 flex flex-col items-center">
                <div
                  className="w-full rounded-t transition-all"
                  style={{
                    height: `${heightPercent}%`,
                    backgroundColor: `hsl(0, 70%, ${50 + heightPercent * 0.3}%)`,
                  }}
                />
                <span className="text-xs text-muted-foreground mt-2 truncate w-full text-center">
                  {strategy.name.split('_')[0]}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Correlation Note */}
      <div className="px-4 py-3 border-t border-border bg-muted/20 text-sm text-muted-foreground">
        <strong>Note:</strong> Lower correlation between strategies improves portfolio diversification.
        Consider combining high Sharpe ratio strategies with low correlation.
      </div>
    </div>
  );
}

