'use client';

import { cn, getRelativeTime } from '@/lib/utils';
import { Activity, TrendingUp, TrendingDown, Minus, Zap } from 'lucide-react';

interface RegimeCardProps {
  regime: string;
  confidence: number;
  direction?: string;
  directionConfidence?: number;
  regimeStartTime?: string;
}

export function RegimeCard({
  regime = 'unknown',
  confidence = 0,
  direction = 'neutral',
  directionConfidence = 0,
  regimeStartTime,
}: RegimeCardProps) {
  // Regime color mapping
  const getRegimeStyle = (regime: string) => {
    switch (regime?.toLowerCase()) {
      case 'trending':
      case 'trending_up':
        return {
          bg: 'bg-green-500/10',
          border: 'border-green-500/50',
          text: 'text-green-500',
          icon: <TrendingUp className="w-10 h-10 text-green-500" />,
          label: 'TRENDING',
        };
      case 'trending_down':
        return {
          bg: 'bg-red-500/10',
          border: 'border-red-500/50',
          text: 'text-red-500',
          icon: <TrendingDown className="w-10 h-10 text-red-500" />,
          label: 'TRENDING DOWN',
        };
      case 'ranging':
      case 'range_bound':
        return {
          bg: 'bg-yellow-500/10',
          border: 'border-yellow-500/50',
          text: 'text-yellow-500',
          icon: <Minus className="w-10 h-10 text-yellow-500" />,
          label: 'RANGE BOUND',
        };
      case 'volatile':
      case 'volatile_choppy':
        return {
          bg: 'bg-orange-500/10',
          border: 'border-orange-500/50',
          text: 'text-orange-500',
          icon: <Zap className="w-10 h-10 text-orange-500" />,
          label: 'VOLATILE',
        };
      default:
        return {
          bg: 'bg-muted/30',
          border: 'border-border',
          text: 'text-muted-foreground',
          icon: <Activity className="w-10 h-10 text-muted-foreground" />,
          label: 'UNKNOWN',
        };
    }
  };

  const getDirectionStyle = (direction: string) => {
    switch (direction?.toLowerCase()) {
      case 'bullish':
      case 'up':
        return { text: 'text-green-500', icon: <TrendingUp className="w-5 h-5" /> };
      case 'bearish':
      case 'down':
        return { text: 'text-red-500', icon: <TrendingDown className="w-5 h-5" /> };
      default:
        return { text: 'text-yellow-500', icon: <Minus className="w-5 h-5" /> };
    }
  };

  const regimeStyle = getRegimeStyle(regime);
  const directionStyle = getDirectionStyle(direction);

  return (
    <div className={cn('rounded-lg border-2 p-6', regimeStyle.bg, regimeStyle.border)}>
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-medium text-muted-foreground">Market Regime</h3>
        {regimeStyle.icon}
      </div>

      {/* Regime Display */}
      <div className="mb-4">
        <p className={cn('text-2xl font-bold', regimeStyle.text)}>
          {regimeStyle.label}
        </p>
        <div className="flex items-center gap-2 mt-2">
          <span className="text-sm text-muted-foreground">Confidence:</span>
          <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden max-w-32">
            <div
              className={cn('h-full rounded-full transition-all', regimeStyle.text.replace('text-', 'bg-'))}
              style={{ width: `${confidence * 100}%` }}
            />
          </div>
          <span className={cn('text-sm font-mono font-bold', regimeStyle.text)}>
            {(confidence * 100).toFixed(0)}%
          </span>
        </div>
      </div>

      {/* Direction Prediction */}
      <div className="pt-4 border-t border-border/50">
        <div className="flex items-center justify-between">
          <div>
            <p className="text-xs text-muted-foreground mb-1">Direction Bias</p>
            <div className="flex items-center gap-2">
              <span className={directionStyle.text}>{directionStyle.icon}</span>
              <span className={cn('text-lg font-bold capitalize', directionStyle.text)}>
                {direction}
              </span>
            </div>
          </div>
          <div className="text-right">
            <p className="text-xs text-muted-foreground mb-1">Confidence</p>
            <p className={cn('text-lg font-mono font-bold', directionStyle.text)}>
              {(directionConfidence * 100).toFixed(0)}%
            </p>
          </div>
        </div>
      </div>

      {/* Time in Regime */}
      {regimeStartTime && (
        <div className="mt-4 pt-4 border-t border-border/50">
          <p className="text-xs text-muted-foreground">
            In this regime since: {getRelativeTime(regimeStartTime)}
          </p>
        </div>
      )}
    </div>
  );
}

