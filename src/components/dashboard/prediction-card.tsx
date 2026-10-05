'use client';

import type { Prediction } from '@/types';
import { cn } from '@/lib/utils';
import { Brain, TrendingUp, TrendingDown, Minus, Activity } from 'lucide-react';

interface PredictionCardProps {
  prediction: Prediction | null | undefined;
}

export function PredictionCard({ prediction }: PredictionCardProps) {
  const getDirectionIcon = (direction: string) => {
    switch (direction?.toLowerCase()) {
      case 'bullish':
        return <TrendingUp className="w-6 h-6 text-green-500" />;
      case 'bearish':
        return <TrendingDown className="w-6 h-6 text-red-500" />;
      default:
        return <Minus className="w-6 h-6 text-yellow-500" />;
    }
  };

  const getDirectionColor = (direction: string) => {
    switch (direction?.toLowerCase()) {
      case 'bullish':
        return 'text-green-500';
      case 'bearish':
        return 'text-red-500';
      default:
        return 'text-yellow-500';
    }
  };

  const getRegimeColor = (regime: string) => {
    switch (regime?.toLowerCase()) {
      case 'trending':
        return 'bg-blue-500/10 text-blue-500';
      case 'ranging':
        return 'bg-purple-500/10 text-purple-500';
      case 'volatile':
        return 'bg-orange-500/10 text-orange-500';
      default:
        return 'bg-muted text-muted-foreground';
    }
  };

  return (
    <div className="bg-card rounded-lg border border-border p-4">
      <div className="flex items-center gap-2 mb-4">
        <Brain className="w-5 h-5 text-primary" />
        <h3 className="font-semibold">ML Prediction</h3>
      </div>

      {!prediction ? (
        <div className="text-center py-4 text-muted-foreground">
          <Brain className="w-8 h-8 mx-auto mb-2 opacity-50" />
          <p className="text-sm">Loading prediction...</p>
        </div>
      ) : (
        <div className="space-y-4">
          {/* Market Regime */}
          <div className="p-3 rounded-lg bg-muted/30">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm text-muted-foreground">Market Regime</span>
              <span className={cn('px-2 py-0.5 rounded text-xs font-medium', getRegimeColor(prediction.regime))}>
                {prediction.regime}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-muted-foreground" />
              <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                <div
                  className="h-full bg-primary rounded-full transition-all"
                  style={{ width: `${prediction.regimeConfidence * 100}%` }}
                />
              </div>
              <span className="text-sm font-mono">
                {(prediction.regimeConfidence * 100).toFixed(0)}%
              </span>
            </div>
          </div>

          {/* Direction Prediction */}
          <div className="p-3 rounded-lg bg-muted/30">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm text-muted-foreground">Direction</span>
              <div className="flex items-center gap-2">
                {getDirectionIcon(prediction.direction)}
                <span className={cn('font-medium capitalize', getDirectionColor(prediction.direction))}>
                  {prediction.direction}
                </span>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-sm text-muted-foreground">Confidence:</span>
              <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                <div
                  className={cn(
                    'h-full rounded-full transition-all',
                    prediction.direction === 'bullish' && 'bg-green-500',
                    prediction.direction === 'bearish' && 'bg-red-500',
                    prediction.direction === 'neutral' && 'bg-yellow-500'
                  )}
                  style={{ width: `${prediction.directionConfidence * 100}%` }}
                />
              </div>
              <span className="text-sm font-mono">
                {(prediction.directionConfidence * 100).toFixed(0)}%
              </span>
            </div>
          </div>

          {/* Signal Strength Indicator */}
          <div className="text-center pt-2">
            <p className="text-xs text-muted-foreground">
              Signal generated {prediction.timestamp ? new Date(prediction.timestamp).toLocaleTimeString() : 'recently'}
            </p>
          </div>
        </div>
      )}
    </div>
  );
}

