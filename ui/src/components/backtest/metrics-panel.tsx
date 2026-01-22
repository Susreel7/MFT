'use client';

import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import { TrendingUp, TrendingDown, Target, BarChart3, Clock, Percent, Activity, Award } from 'lucide-react';

interface BacktestMetrics {
  // Return Metrics
  totalReturn: number;
  totalReturnPercent: number;
  cagr: number;
  monthlyAvg: number;
  // Risk Metrics
  maxDrawdown: number;
  maxDrawdownPercent: number;
  sharpeRatio: number;
  sortinoRatio: number;
  calmarRatio: number;
  // Trade Metrics
  totalTrades: number;
  winningTrades: number;
  losingTrades: number;
  winRate: number;
  profitFactor: number;
  avgWin: number;
  avgLoss: number;
  expectancy: number;
  // Holding Metrics
  avgHoldTime: string;
  maxConsecutiveWins: number;
  maxConsecutiveLosses: number;
  avgTradesPerMonth: number;
}

interface MetricsPanelProps {
  metrics?: BacktestMetrics;
}

interface MetricItem {
  label: string;
  value: string;
  highlight?: boolean;
  positive?: boolean;
  negative?: boolean;
}

const DEFAULT_METRICS: BacktestMetrics = {
  totalReturn: 75090,
  totalReturnPercent: 0.3755,
  cagr: 0.65,
  monthlyAvg: 0.052,
  maxDrawdown: 6400,
  maxDrawdownPercent: -0.032,
  sharpeRatio: 2.45,
  sortinoRatio: 3.12,
  calmarRatio: 11.73,
  totalTrades: 49,
  winningTrades: 48,
  losingTrades: 1,
  winRate: 0.98,
  profitFactor: 5.82,
  avgWin: 1564,
  avgLoss: 1137,
  expectancy: 1532,
  avgHoldTime: '18m',
  maxConsecutiveWins: 23,
  maxConsecutiveLosses: 1,
  avgTradesPerMonth: 8.2,
};

export function MetricsPanel({ metrics = DEFAULT_METRICS }: MetricsPanelProps) {
  const sections: { title: string; icon: typeof TrendingUp; metrics: MetricItem[] }[] = [
    {
      title: 'Return Metrics',
      icon: TrendingUp,
      metrics: [
        { label: 'Total Return', value: formatCurrency(metrics.totalReturn), highlight: true, positive: metrics.totalReturn > 0 },
        { label: 'Return %', value: formatPercent(metrics.totalReturnPercent), positive: metrics.totalReturnPercent > 0 },
        { label: 'CAGR', value: formatPercent(metrics.cagr) },
        { label: 'Monthly Avg', value: formatPercent(metrics.monthlyAvg) },
      ],
    },
    {
      title: 'Risk Metrics',
      icon: BarChart3,
      metrics: [
        { label: 'Max Drawdown', value: formatCurrency(metrics.maxDrawdown), negative: true },
        { label: 'Max DD %', value: formatPercent(metrics.maxDrawdownPercent), negative: true },
        { label: 'Sharpe Ratio', value: metrics.sharpeRatio.toFixed(2), highlight: true },
        { label: 'Sortino Ratio', value: metrics.sortinoRatio.toFixed(2) },
        { label: 'Calmar Ratio', value: metrics.calmarRatio.toFixed(2) },
      ],
    },
    {
      title: 'Trade Metrics',
      icon: Target,
      metrics: [
        { label: 'Total Trades', value: metrics.totalTrades.toString() },
        { label: 'Winning', value: metrics.winningTrades.toString(), positive: true },
        { label: 'Losing', value: metrics.losingTrades.toString(), negative: true },
        { label: 'Win Rate', value: formatPercent(metrics.winRate), highlight: true },
        { label: 'Profit Factor', value: metrics.profitFactor.toFixed(2) },
        { label: 'Avg Win', value: formatCurrency(metrics.avgWin), positive: true },
        { label: 'Avg Loss', value: formatCurrency(metrics.avgLoss), negative: true },
        { label: 'Expectancy', value: formatCurrency(metrics.expectancy) },
      ],
    },
    {
      title: 'Holding Metrics',
      icon: Clock,
      metrics: [
        { label: 'Avg Hold Time', value: metrics.avgHoldTime },
        { label: 'Max Consec. Wins', value: metrics.maxConsecutiveWins.toString(), positive: true },
        { label: 'Max Consec. Losses', value: metrics.maxConsecutiveLosses.toString(), negative: true },
        { label: 'Trades/Month', value: metrics.avgTradesPerMonth.toFixed(1) },
      ],
    },
  ];

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Performance Metrics</h3>
      </div>

      <div className="divide-y divide-border">
        {sections.map((section) => (
          <div key={section.title} className="p-4">
            <div className="flex items-center gap-2 mb-3">
              <section.icon className="w-4 h-4 text-muted-foreground" />
              <h4 className="text-sm font-medium text-muted-foreground">{section.title}</h4>
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              {section.metrics.map((metric) => (
                <div key={metric.label} className="p-2 rounded bg-muted/30">
                  <p className="text-xs text-muted-foreground mb-1">{metric.label}</p>
                  <p
                    className={cn(
                      'font-mono font-bold',
                      metric.highlight && 'text-lg',
                      metric.positive && 'text-green-500',
                      metric.negative && 'text-red-500'
                    )}
                  >
                    {metric.value}
                  </p>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

