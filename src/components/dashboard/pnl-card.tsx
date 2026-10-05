'use client';

import { useQuery } from '@tanstack/react-query';
import { apiClient } from '@/lib/api-client';
import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import { TrendingUp, TrendingDown, Minus, Trophy, Target } from 'lucide-react';

interface PnLCardProps {
  dailyPnl?: number;
  unrealizedPnl?: number;
  wins?: number;
  losses?: number;
  previousDayPnl?: number;
}

export function PnLCard({
  dailyPnl = 0,
  unrealizedPnl = 0,
  wins = 0,
  losses = 0,
  previousDayPnl = 0,
}: PnLCardProps) {
  const totalPnl = dailyPnl + unrealizedPnl;
  const pnlChange = dailyPnl - previousDayPnl;
  const pnlChangePercent = previousDayPnl !== 0 ? (pnlChange / Math.abs(previousDayPnl)) * 100 : 0;

  const getTrendIcon = () => {
    if (totalPnl > 0) return <TrendingUp className="w-8 h-8 text-green-500" />;
    if (totalPnl < 0) return <TrendingDown className="w-8 h-8 text-red-500" />;
    return <Minus className="w-8 h-8 text-muted-foreground" />;
  };

  return (
    <div className="bg-card rounded-lg border border-border p-6">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-medium text-muted-foreground">Today&apos;s P&amp;L</h3>
        {getTrendIcon()}
      </div>

      {/* Main P&L Value */}
      <div className="mb-4">
        <p
          className={cn(
            'text-4xl font-bold font-mono tracking-tight',
            totalPnl > 0 && 'text-green-500',
            totalPnl < 0 && 'text-red-500',
            totalPnl === 0 && 'text-foreground'
          )}
        >
          {formatCurrency(totalPnl, { showSign: true })}
        </p>
        
        {/* Comparison with previous day */}
        {previousDayPnl !== 0 && (
          <div className="flex items-center gap-2 mt-2">
            {pnlChange >= 0 ? (
              <TrendingUp className="w-4 h-4 text-green-500" />
            ) : (
              <TrendingDown className="w-4 h-4 text-red-500" />
            )}
            <span
              className={cn(
                'text-sm',
                pnlChange >= 0 ? 'text-green-500' : 'text-red-500'
              )}
            >
              {formatCurrency(pnlChange, { showSign: true })} vs yesterday
            </span>
          </div>
        )}
      </div>

      {/* P&L Breakdown */}
      <div className="grid grid-cols-2 gap-4 mb-4 pt-4 border-t border-border">
        <div>
          <p className="text-xs text-muted-foreground mb-1">Realized</p>
          <p
            className={cn(
              'text-lg font-bold font-mono',
              dailyPnl > 0 && 'text-green-500',
              dailyPnl < 0 && 'text-red-500'
            )}
          >
            {formatCurrency(dailyPnl, { showSign: true })}
          </p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground mb-1">Unrealized</p>
          <p
            className={cn(
              'text-lg font-bold font-mono',
              unrealizedPnl > 0 && 'text-green-500',
              unrealizedPnl < 0 && 'text-red-500',
              unrealizedPnl === 0 && 'text-muted-foreground'
            )}
          >
            {unrealizedPnl !== 0 ? formatCurrency(unrealizedPnl, { showSign: true }) : '—'}
          </p>
        </div>
      </div>

      {/* Win/Loss Stats */}
      <div className="flex items-center justify-between pt-4 border-t border-border">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <Trophy className="w-4 h-4 text-green-500" />
            <span className="text-sm">
              <span className="font-bold text-green-500">{wins}</span>
              <span className="text-muted-foreground"> wins</span>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Target className="w-4 h-4 text-red-500" />
            <span className="text-sm">
              <span className="font-bold text-red-500">{losses}</span>
              <span className="text-muted-foreground"> losses</span>
            </span>
          </div>
        </div>
        <div className="text-right">
          <span className="text-xs text-muted-foreground">Win Rate</span>
          <p className="font-bold text-sm">
            {wins + losses > 0 ? ((wins / (wins + losses)) * 100).toFixed(0) : 0}%
          </p>
        </div>
      </div>
    </div>
  );
}

