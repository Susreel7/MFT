'use client';

import type { TradeSignal } from '@/types';
import { cn, formatTime, getDirectionColorClass } from '@/lib/utils';
import { Zap, TrendingUp, TrendingDown, Minus } from 'lucide-react';

interface RecentSignalsProps {
  signals: TradeSignal[];
}

export function RecentSignals({ signals }: RecentSignalsProps) {
  const getDirectionIcon = (direction: string) => {
    switch (direction.toLowerCase()) {
      case 'bullish':
        return <TrendingUp className="w-4 h-4 text-green-500" />;
      case 'bearish':
        return <TrendingDown className="w-4 h-4 text-red-500" />;
      default:
        return <Minus className="w-4 h-4 text-yellow-500" />;
    }
  };

  const getStatusBadge = (status: string) => {
    const styles = {
      pending: 'bg-yellow-500/10 text-yellow-500',
      approved: 'bg-blue-500/10 text-blue-500',
      executed: 'bg-green-500/10 text-green-500',
      rejected: 'bg-red-500/10 text-red-500',
      cancelled: 'bg-muted text-muted-foreground',
    };
    return styles[status as keyof typeof styles] || styles.pending;
  };

  return (
    <div className="bg-card rounded-lg border border-border p-4">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Zap className="w-5 h-5 text-yellow-500" />
          <h3 className="font-semibold">Recent Signals</h3>
        </div>
        <span className="text-sm text-muted-foreground">Last 5</span>
      </div>

      {signals.length === 0 ? (
        <div className="text-center py-8 text-muted-foreground">
          <Zap className="w-8 h-8 mx-auto mb-2 opacity-50" />
          <p className="text-sm">No recent signals</p>
        </div>
      ) : (
        <div className="space-y-3">
          {signals.map((signal) => (
            <div
              key={signal.signalId}
              className={cn(
                'p-3 rounded-lg border-l-4',
                signal.direction === 'bullish' && 'border-l-green-500 bg-green-500/5',
                signal.direction === 'bearish' && 'border-l-red-500 bg-red-500/5',
                signal.direction === 'neutral' && 'border-l-yellow-500 bg-yellow-500/5'
              )}
            >
              <div className="flex items-start justify-between">
                <div className="flex items-center gap-2">
                  {getDirectionIcon(signal.direction)}
                  <div>
                    <p className="font-medium">{signal.symbol}</p>
                    <p className="text-xs text-muted-foreground">{signal.structure}</p>
                  </div>
                </div>
                <div className="text-right">
                  <span className={cn('text-xs px-2 py-0.5 rounded', getStatusBadge(signal.status))}>
                    {signal.status}
                  </span>
                  <p className="text-xs text-muted-foreground mt-1">
                    {formatTime(signal.timestamp)}
                  </p>
                </div>
              </div>
              <div className="mt-2 flex items-center gap-4 text-xs text-muted-foreground">
                <span>Strategy: {signal.strategy}</span>
                <span>Confidence: {(signal.confidence * 100).toFixed(0)}%</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

