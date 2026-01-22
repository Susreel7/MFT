'use client';

import type { Position } from '@/types';
import { cn, formatCurrency, getRelativeTime } from '@/lib/utils';
import { Package, TrendingUp, TrendingDown, Clock } from 'lucide-react';

interface PositionCardProps {
  position: Position | null | undefined;
}

export function PositionCard({ position }: PositionCardProps) {
  if (!position) {
    return (
      <div className="bg-card rounded-lg border border-border p-6">
        <div className="flex items-center gap-2 mb-4">
          <Package className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Current Position</h3>
        </div>
        <div className="text-center py-8 text-muted-foreground">
          <Package className="w-12 h-12 mx-auto mb-3 opacity-50" />
          <p className="text-lg font-medium">No Open Position</p>
          <p className="text-sm mt-1">Waiting for next trade signal</p>
        </div>
      </div>
    );
  }

  const pnl = position.unrealizedPnl;
  const pnlPercent = position.entryPrice > 0 
    ? (pnl / (position.entryPrice * position.quantity)) * 100 
    : 0;

  return (
    <div
      className={cn(
        'bg-card rounded-lg border p-6',
        pnl >= 0 ? 'border-green-500/50' : 'border-red-500/50'
      )}
    >
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Package className="w-5 h-5 text-primary" />
          <h3 className="font-semibold">Current Position</h3>
        </div>
        <span
          className={cn(
            'px-3 py-1 rounded-full text-sm font-medium',
            pnl >= 0 ? 'bg-green-500/10 text-green-500' : 'bg-red-500/10 text-red-500'
          )}
        >
          {position.status}
        </span>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
        {/* Symbol */}
        <div>
          <p className="text-sm text-muted-foreground">Symbol</p>
          <p className="text-lg font-bold">{position.symbol}</p>
        </div>

        {/* Structure */}
        <div>
          <p className="text-sm text-muted-foreground">Structure</p>
          <p className="text-lg font-medium capitalize">{position.structure.replace(/_/g, ' ')}</p>
        </div>

        {/* Entry Price */}
        <div>
          <p className="text-sm text-muted-foreground">Entry Price</p>
          <p className="text-lg font-mono">{formatCurrency(position.entryPrice)}</p>
        </div>

        {/* Current Price */}
        <div>
          <p className="text-sm text-muted-foreground">Current Price</p>
          <p className="text-lg font-mono">{formatCurrency(position.currentPrice)}</p>
        </div>
      </div>

      {/* P&L Section */}
      <div
        className={cn(
          'p-4 rounded-lg',
          pnl >= 0 ? 'bg-green-500/10' : 'bg-red-500/10'
        )}
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            {pnl >= 0 ? (
              <TrendingUp className="w-5 h-5 text-green-500" />
            ) : (
              <TrendingDown className="w-5 h-5 text-red-500" />
            )}
            <span className="text-sm text-muted-foreground">Unrealized P&L</span>
          </div>
          <div className="text-right">
            <p
              className={cn(
                'text-2xl font-bold font-mono',
                pnl >= 0 ? 'text-green-500' : 'text-red-500'
              )}
            >
              {formatCurrency(pnl, { showSign: true })}
            </p>
            <p
              className={cn(
                'text-sm',
                pnl >= 0 ? 'text-green-500/80' : 'text-red-500/80'
              )}
            >
              {pnlPercent >= 0 ? '+' : ''}{pnlPercent.toFixed(2)}%
            </p>
          </div>
        </div>
      </div>

      {/* Position Legs */}
      {position.legs && position.legs.length > 0 && (
        <div className="mt-4">
          <p className="text-sm text-muted-foreground mb-2">Position Legs</p>
          <div className="space-y-2">
            {position.legs.map((leg, index) => (
              <div
                key={index}
                className="flex items-center justify-between py-2 px-3 bg-muted/30 rounded"
              >
                <div className="flex items-center gap-2">
                  <span
                    className={cn(
                      'px-2 py-0.5 rounded text-xs font-medium',
                      leg.side === 'BUY' ? 'bg-green-500/20 text-green-500' : 'bg-red-500/20 text-red-500'
                    )}
                  >
                    {leg.side}
                  </span>
                  <span className="font-mono">
                    {leg.strike} {leg.type}
                  </span>
                </div>
                <span className="text-sm text-muted-foreground">
                  x{leg.quantity}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Time Info */}
      <div className="mt-4 flex items-center gap-2 text-sm text-muted-foreground">
        <Clock className="w-4 h-4" />
        <span>Opened {getRelativeTime(position.entryTime)}</span>
      </div>
    </div>
  );
}

