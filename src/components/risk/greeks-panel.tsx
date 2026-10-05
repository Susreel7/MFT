'use client';

import { cn, formatCurrency } from '@/lib/utils';
import { AlertTriangle, TrendingUp, TrendingDown } from 'lucide-react';

interface Greek {
  name: string;
  value: number;
  limit?: number;
  unit?: string;
}

interface Position {
  instrument: string;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
}

interface GreeksPanelProps {
  greeks?: Greek[];
  positions?: Position[];
  onWhatIf?: () => void;
}

const DEFAULT_GREEKS: Greek[] = [
  { name: 'Net Delta', value: 25.5, limit: 50, unit: '' },
  { name: 'Net Gamma', value: 2.3, limit: 10, unit: '' },
  { name: 'Net Theta', value: -125, unit: '/day' },
  { name: 'Net Vega', value: 45, limit: 100, unit: '' },
];

const SAMPLE_POSITIONS: Position[] = [
  { instrument: 'NIFTY 24500 CE', delta: 35, gamma: 1.5, theta: -80, vega: 25 },
  { instrument: 'NIFTY 24500 PE', delta: -10, gamma: 0.8, theta: -45, vega: 20 },
];

export function GreeksPanel({
  greeks = DEFAULT_GREEKS,
  positions = SAMPLE_POSITIONS,
  onWhatIf,
}: GreeksPanelProps) {
  const getGreekColor = (greek: Greek) => {
    if (!greek.limit) return 'text-foreground';
    const pct = Math.abs(greek.value) / greek.limit;
    if (pct >= 0.9) return 'text-red-500';
    if (pct >= 0.7) return 'text-yellow-500';
    return 'text-green-500';
  };

  const isNearLimit = (greek: Greek) => {
    if (!greek.limit) return false;
    return Math.abs(greek.value) / greek.limit >= 0.8;
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold">Portfolio Greeks</h3>
        {onWhatIf && (
          <button
            onClick={onWhatIf}
            className="px-3 py-1 text-sm border border-border rounded-lg hover:bg-muted"
          >
            What-If Calculator
          </button>
        )}
      </div>

      {/* Greeks Overview */}
      <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-4">
        {greeks.map((greek) => (
          <div
            key={greek.name}
            className={cn(
              'p-3 rounded-lg bg-muted/30 relative',
              isNearLimit(greek) && 'border border-yellow-500/50'
            )}
          >
            {isNearLimit(greek) && (
              <AlertTriangle className="absolute top-2 right-2 w-4 h-4 text-yellow-500" />
            )}
            <p className="text-xs text-muted-foreground">{greek.name}</p>
            <p className={cn('text-xl font-bold font-mono', getGreekColor(greek))}>
              {greek.value > 0 && '+'}
              {greek.value.toFixed(1)}
              <span className="text-sm text-muted-foreground">{greek.unit}</span>
            </p>
            {greek.limit && (
              <div className="mt-2">
                <div className="h-1.5 bg-muted rounded-full overflow-hidden">
                  <div
                    className={cn(
                      'h-full rounded-full',
                      getGreekColor(greek).replace('text-', 'bg-')
                    )}
                    style={{ width: `${Math.min(100, (Math.abs(greek.value) / greek.limit) * 100)}%` }}
                  />
                </div>
                <p className="text-[10px] text-muted-foreground mt-1">Limit: ±{greek.limit}</p>
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Position Breakdown */}
      <div className="px-4 pb-4">
        <h4 className="text-sm font-medium mb-2">Position Contribution</h4>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-muted/30">
              <tr>
                <th className="px-3 py-2 text-left">Instrument</th>
                <th className="px-3 py-2 text-right">Delta</th>
                <th className="px-3 py-2 text-right">Gamma</th>
                <th className="px-3 py-2 text-right">Theta</th>
                <th className="px-3 py-2 text-right">Vega</th>
              </tr>
            </thead>
            <tbody>
              {positions.map((pos) => (
                <tr key={pos.instrument} className="border-b border-border/50">
                  <td className="px-3 py-2 font-medium">{pos.instrument}</td>
                  <td className={cn('px-3 py-2 text-right font-mono', pos.delta > 0 ? 'text-green-500' : 'text-red-500')}>
                    {pos.delta > 0 && '+'}
                    {pos.delta.toFixed(1)}
                  </td>
                  <td className="px-3 py-2 text-right font-mono">{pos.gamma.toFixed(2)}</td>
                  <td className="px-3 py-2 text-right font-mono text-red-500">{pos.theta.toFixed(0)}</td>
                  <td className="px-3 py-2 text-right font-mono">{pos.vega.toFixed(1)}</td>
                </tr>
              ))}
              <tr className="bg-muted/20 font-bold">
                <td className="px-3 py-2">Total</td>
                <td className="px-3 py-2 text-right font-mono">
                  {positions.reduce((sum, p) => sum + p.delta, 0).toFixed(1)}
                </td>
                <td className="px-3 py-2 text-right font-mono">
                  {positions.reduce((sum, p) => sum + p.gamma, 0).toFixed(2)}
                </td>
                <td className="px-3 py-2 text-right font-mono text-red-500">
                  {positions.reduce((sum, p) => sum + p.theta, 0).toFixed(0)}
                </td>
                <td className="px-3 py-2 text-right font-mono">
                  {positions.reduce((sum, p) => sum + p.vega, 0).toFixed(1)}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      {/* Greeks Over Time */}
      <div className="px-4 pb-4">
        <h4 className="text-sm font-medium mb-2">Delta Trend (Last Hour)</h4>
        <div className="h-16 flex items-end gap-1">
          {Array.from({ length: 12 }).map((_, i) => {
            const value = 20 + Math.random() * 15;
            const height = (value / 50) * 100;
            return (
              <div
                key={i}
                className={cn(
                  'flex-1 rounded-t transition-all',
                  value > 40 ? 'bg-yellow-500' : 'bg-green-500'
                )}
                style={{ height: `${height}%` }}
              />
            );
          })}
        </div>
        <div className="flex justify-between text-[10px] text-muted-foreground mt-1">
          <span>-1h</span>
          <span>Now</span>
        </div>
      </div>
    </div>
  );
}

