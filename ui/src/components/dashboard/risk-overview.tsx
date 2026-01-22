'use client';

import type { RiskMetrics, KillSwitchStatus } from '@/types';
import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import { Shield, AlertTriangle, CheckCircle } from 'lucide-react';

interface RiskOverviewProps {
  metrics: RiskMetrics | null | undefined;
  killSwitch: KillSwitchStatus | null | undefined;
}

export function RiskOverview({ metrics, killSwitch }: RiskOverviewProps) {
  const canTrade = killSwitch?.canTrade ?? true;
  const dailyLossUsed = metrics?.dailyPnl ?? 0;
  const dailyLossLimit = metrics?.dailyLossLimit ?? 3000;
  const lossPercentage = Math.abs(Math.min(0, dailyLossUsed)) / dailyLossLimit;

  return (
    <div className="bg-card rounded-lg border border-border p-4">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Shield className="w-5 h-5 text-primary" />
          <h3 className="font-semibold">Risk Status</h3>
        </div>
        {canTrade ? (
          <span className="flex items-center gap-1 text-sm text-green-500">
            <CheckCircle className="w-4 h-4" />
            Trading OK
          </span>
        ) : (
          <span className="flex items-center gap-1 text-sm text-red-500">
            <AlertTriangle className="w-4 h-4" />
            Blocked
          </span>
        )}
      </div>

      <div className="space-y-4">
        {/* Daily Loss Progress */}
        <div>
          <div className="flex items-center justify-between text-sm mb-1">
            <span className="text-muted-foreground">Daily Loss Used</span>
            <span className={cn('font-mono', dailyLossUsed < 0 ? 'text-red-500' : 'text-green-500')}>
              {formatCurrency(Math.abs(Math.min(0, dailyLossUsed)))} / {formatCurrency(dailyLossLimit)}
            </span>
          </div>
          <div className="h-2 bg-muted rounded-full overflow-hidden">
            <div
              className={cn(
                'h-full rounded-full transition-all',
                lossPercentage < 0.5 ? 'bg-green-500' : lossPercentage < 0.8 ? 'bg-yellow-500' : 'bg-red-500'
              )}
              style={{ width: `${Math.min(100, lossPercentage * 100)}%` }}
            />
          </div>
        </div>

        {/* Margin Usage */}
        <div className="grid grid-cols-2 gap-4">
          <div className="p-2 rounded bg-muted/30">
            <p className="text-xs text-muted-foreground">Margin Used</p>
            <p className="font-mono font-medium">{formatCurrency(metrics?.marginUsed ?? 0)}</p>
          </div>
          <div className="p-2 rounded bg-muted/30">
            <p className="text-xs text-muted-foreground">Available</p>
            <p className="font-mono font-medium">{formatCurrency(metrics?.marginAvailable ?? 0)}</p>
          </div>
        </div>

        {/* Greeks (if available) */}
        {metrics?.greeks && (
          <div className="grid grid-cols-4 gap-2">
            {['delta', 'gamma', 'theta', 'vega'].map((greek) => (
              <div key={greek} className="text-center p-2 rounded bg-muted/30">
                <p className="text-xs text-muted-foreground capitalize">{greek}</p>
                <p className="font-mono text-sm">
                  {(metrics.greeks as any)[greek]?.toFixed(1) ?? '-'}
                </p>
              </div>
            ))}
          </div>
        )}

        {/* Kill Switch Status */}
        {killSwitch && Object.keys(killSwitch.switches || {}).length > 0 && (
          <div className="pt-2 border-t border-border">
            <p className="text-xs text-muted-foreground mb-2">Kill Switches</p>
            <div className="flex flex-wrap gap-2">
              {Object.entries(killSwitch.switches).map(([name, state]) => (
                <span
                  key={name}
                  className={cn(
                    'px-2 py-1 rounded text-xs',
                    state.triggered ? 'bg-red-500/10 text-red-500' : 'bg-green-500/10 text-green-500'
                  )}
                >
                  {name.replace(/_/g, ' ')}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

