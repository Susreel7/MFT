'use client';

import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import { BarChart3, Clock, TrendingUp, TrendingDown, Target } from 'lucide-react';

interface ExecutionStatsProps {
  fillRate?: number;
  avgSlippage?: number;
  avgExecutionTime?: number;
  totalOrders?: number;
  filledOrders?: number;
  algoBreakdown?: { algo: string; orders: number; avgSlippage: number; avgTime: number }[];
}

const DEFAULT_ALGO_BREAKDOWN = [
  { algo: 'PASSIVE', orders: 45, avgSlippage: 0.02, avgTime: 12500 },
  { algo: 'AGGRESSIVE', orders: 28, avgSlippage: 0.15, avgTime: 450 },
  { algo: 'SMART', orders: 32, avgSlippage: 0.08, avgTime: 2800 },
];

export function ExecutionStats({
  fillRate = 0.94,
  avgSlippage = 0.08,
  avgExecutionTime = 4500,
  totalOrders = 105,
  filledOrders = 99,
  algoBreakdown = DEFAULT_ALGO_BREAKDOWN,
}: ExecutionStatsProps) {
  const formatTime = (ms: number) => {
    if (ms < 1000) return `${ms}ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`;
    return `${(ms / 60000).toFixed(1)}m`;
  };

  const maxOrders = Math.max(...algoBreakdown.map((a) => a.orders));

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Execution Statistics</h3>
        <p className="text-xs text-muted-foreground">Today&apos;s performance</p>
      </div>

      {/* Summary Stats */}
      <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="p-3 bg-muted/30 rounded-lg">
          <div className="flex items-center gap-2 text-muted-foreground mb-1">
            <Target className="w-4 h-4" />
            <span className="text-xs">Fill Rate</span>
          </div>
          <p className="text-xl font-bold font-mono text-green-500">{(fillRate * 100).toFixed(1)}%</p>
          <p className="text-xs text-muted-foreground">{filledOrders}/{totalOrders} orders</p>
        </div>

        <div className="p-3 bg-muted/30 rounded-lg">
          <div className="flex items-center gap-2 text-muted-foreground mb-1">
            <TrendingDown className="w-4 h-4" />
            <span className="text-xs">Avg Slippage</span>
          </div>
          <p className={cn(
            'text-xl font-bold font-mono',
            avgSlippage > 0.1 ? 'text-red-500' : avgSlippage > 0.05 ? 'text-yellow-500' : 'text-green-500'
          )}>
            {(avgSlippage * 100).toFixed(2)}%
          </p>
          <p className="text-xs text-muted-foreground">vs limit price</p>
        </div>

        <div className="p-3 bg-muted/30 rounded-lg">
          <div className="flex items-center gap-2 text-muted-foreground mb-1">
            <Clock className="w-4 h-4" />
            <span className="text-xs">Avg Exec Time</span>
          </div>
          <p className="text-xl font-bold font-mono">{formatTime(avgExecutionTime)}</p>
          <p className="text-xs text-muted-foreground">order to fill</p>
        </div>

        <div className="p-3 bg-muted/30 rounded-lg">
          <div className="flex items-center gap-2 text-muted-foreground mb-1">
            <BarChart3 className="w-4 h-4" />
            <span className="text-xs">Total Orders</span>
          </div>
          <p className="text-xl font-bold font-mono">{totalOrders}</p>
          <p className="text-xs text-muted-foreground">today</p>
        </div>
      </div>

      {/* Algo Comparison */}
      <div className="px-4 pb-4">
        <h4 className="text-sm font-medium mb-3">By Execution Algorithm</h4>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-muted/30">
              <tr>
                <th className="px-3 py-2 text-left">Algorithm</th>
                <th className="px-3 py-2 text-right">Orders</th>
                <th className="px-3 py-2 text-right">Avg Slippage</th>
                <th className="px-3 py-2 text-right">Avg Time</th>
              </tr>
            </thead>
            <tbody>
              {algoBreakdown.map((algo) => (
                <tr key={algo.algo} className="border-b border-border/50">
                  <td className="px-3 py-2 font-medium">{algo.algo}</td>
                  <td className="px-3 py-2 text-right">
                    <div className="flex items-center justify-end gap-2">
                      <div className="w-16 h-2 bg-muted rounded-full overflow-hidden">
                        <div
                          className="h-full bg-primary rounded-full"
                          style={{ width: `${(algo.orders / maxOrders) * 100}%` }}
                        />
                      </div>
                      <span className="font-mono w-6 text-right">{algo.orders}</span>
                    </div>
                  </td>
                  <td className={cn(
                    'px-3 py-2 text-right font-mono',
                    algo.avgSlippage > 0.1 ? 'text-red-500' : algo.avgSlippage > 0.05 ? 'text-yellow-500' : 'text-green-500'
                  )}>
                    {(algo.avgSlippage * 100).toFixed(2)}%
                  </td>
                  <td className="px-3 py-2 text-right font-mono">{formatTime(algo.avgTime)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Time Distribution */}
      <div className="px-4 pb-4">
        <h4 className="text-sm font-medium mb-3">Execution Time Distribution</h4>
        <div className="h-24 flex items-end gap-1">
          {Array.from({ length: 12 }).map((_, i) => {
            const height = Math.random() * 0.8 + 0.2;
            return (
              <div
                key={i}
                className="flex-1 bg-primary rounded-t transition-all hover:bg-primary/80"
                style={{ height: `${height * 100}%` }}
              />
            );
          })}
        </div>
        <div className="flex justify-between text-[10px] text-muted-foreground mt-1">
          <span>&lt;100ms</span>
          <span>1s</span>
          <span>5s</span>
          <span>30s</span>
          <span>&gt;1m</span>
        </div>
      </div>
    </div>
  );
}

