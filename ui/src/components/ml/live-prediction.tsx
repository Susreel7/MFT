'use client';

import { cn, formatPercent } from '@/lib/utils';
import { Brain, TrendingUp, TrendingDown, Minus, Clock, Zap, Target } from 'lucide-react';

interface LivePredictionProps {
  regime?: 'TRENDING_UP' | 'TRENDING_DOWN' | 'RANGE_BOUND' | 'VOLATILE_CHOPPY';
  direction?: 'UP' | 'DOWN' | 'NEUTRAL';
  regimeConfidence?: number;
  directionConfidence?: number;
  latency?: number;
  historicalAccuracy?: number;
  featureContributions?: { name: string; contribution: number }[];
}

const REGIME_COLORS = {
  TRENDING_UP: 'text-green-500 bg-green-500/10 border-green-500/30',
  TRENDING_DOWN: 'text-red-500 bg-red-500/10 border-red-500/30',
  RANGE_BOUND: 'text-yellow-500 bg-yellow-500/10 border-yellow-500/30',
  VOLATILE_CHOPPY: 'text-orange-500 bg-orange-500/10 border-orange-500/30',
};

const DIRECTION_ICONS = {
  UP: TrendingUp,
  DOWN: TrendingDown,
  NEUTRAL: Minus,
};

const SAMPLE_CONTRIBUTIONS = [
  { name: 'VIX', contribution: 0.18 },
  { name: 'ATR_5m', contribution: 0.15 },
  { name: 'momentum_5m', contribution: 0.12 },
  { name: 'rsi_14', contribution: 0.10 },
  { name: 'volume_ratio', contribution: 0.08 },
  { name: 'bid_ask_imbalance', contribution: 0.07 },
  { name: 'ema_cross', contribution: 0.06 },
  { name: 'iv_rank', contribution: 0.05 },
];

export function LivePrediction({
  regime = 'RANGE_BOUND',
  direction = 'NEUTRAL',
  regimeConfidence = 0.72,
  directionConfidence = 0.58,
  latency = 12,
  historicalAccuracy = 0.67,
  featureContributions = SAMPLE_CONTRIBUTIONS,
}: LivePredictionProps) {
  const DirectionIcon = DIRECTION_ICONS[direction];

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Brain className="w-5 h-5 text-primary" />
          <h3 className="font-semibold">Live Prediction</h3>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Clock className="w-3 h-3" />
          <span>{latency}ms</span>
        </div>
      </div>

      <div className="p-4 space-y-4">
        {/* Regime Prediction */}
        <div className="grid grid-cols-2 gap-4">
          <div className={cn('p-4 rounded-lg border-2', REGIME_COLORS[regime])}>
            <p className="text-xs opacity-70 mb-1">Current Regime</p>
            <p className="text-lg font-bold">{regime.replace('_', ' ')}</p>
            <div className="mt-2 flex items-center gap-2">
              <div className="flex-1 h-2 bg-black/20 rounded-full overflow-hidden">
                <div
                  className="h-full bg-current rounded-full"
                  style={{ width: `${regimeConfidence * 100}%` }}
                />
              </div>
              <span className="text-sm font-mono">{(regimeConfidence * 100).toFixed(0)}%</span>
            </div>
          </div>

          <div className={cn(
            'p-4 rounded-lg border-2',
            direction === 'UP' && 'text-green-500 bg-green-500/10 border-green-500/30',
            direction === 'DOWN' && 'text-red-500 bg-red-500/10 border-red-500/30',
            direction === 'NEUTRAL' && 'text-muted-foreground bg-muted/30 border-border'
          )}>
            <p className="text-xs opacity-70 mb-1">Direction</p>
            <div className="flex items-center gap-2">
              <DirectionIcon className="w-6 h-6" />
              <p className="text-lg font-bold">{direction}</p>
            </div>
            <div className="mt-2 flex items-center gap-2">
              <div className="flex-1 h-2 bg-black/20 rounded-full overflow-hidden">
                <div
                  className="h-full bg-current rounded-full"
                  style={{ width: `${directionConfidence * 100}%` }}
                />
              </div>
              <span className="text-sm font-mono">{(directionConfidence * 100).toFixed(0)}%</span>
            </div>
          </div>
        </div>

        {/* Historical Accuracy */}
        <div className="p-3 rounded-lg bg-muted/30 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Target className="w-4 h-4 text-muted-foreground" />
            <span className="text-sm">Historical Accuracy (30d)</span>
          </div>
          <span className="font-mono font-bold">{(historicalAccuracy * 100).toFixed(1)}%</span>
        </div>

        {/* Feature Contributions */}
        <div>
          <h4 className="text-sm font-medium mb-3 flex items-center gap-2">
            <Zap className="w-4 h-4 text-muted-foreground" />
            Feature Contributions
          </h4>
          <div className="space-y-2">
            {featureContributions.slice(0, 6).map((feature) => (
              <div key={feature.name} className="flex items-center gap-2">
                <span className="text-xs w-24 truncate text-muted-foreground">{feature.name}</span>
                <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                  <div
                    className={cn(
                      'h-full rounded-full',
                      feature.contribution > 0 ? 'bg-blue-500' : 'bg-red-500'
                    )}
                    style={{ width: `${Math.abs(feature.contribution) * 500}%` }}
                  />
                </div>
                <span className="text-xs font-mono w-12 text-right">
                  {(feature.contribution * 100).toFixed(1)}%
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Regime Confidence Pie Visualization */}
        <div>
          <h4 className="text-sm font-medium mb-3">Regime Probabilities</h4>
          <div className="flex items-center gap-4">
            <div className="relative w-20 h-20">
              <svg className="w-full h-full transform -rotate-90" viewBox="0 0 32 32">
                {[
                  { regime: 'TRENDING_UP', prob: 0.18, color: '#22c55e' },
                  { regime: 'TRENDING_DOWN', prob: 0.12, color: '#ef4444' },
                  { regime: 'RANGE_BOUND', prob: 0.52, color: '#eab308' },
                  { regime: 'VOLATILE', prob: 0.18, color: '#f97316' },
                ].reduce((acc, item, i, arr) => {
                  const offset = arr.slice(0, i).reduce((sum, x) => sum + x.prob * 100, 0);
                  acc.push(
                    <circle
                      key={item.regime}
                      cx="16"
                      cy="16"
                      r="10"
                      fill="transparent"
                      stroke={item.color}
                      strokeWidth="4"
                      strokeDasharray={`${item.prob * 62.83} 62.83`}
                      strokeDashoffset={-offset * 0.6283}
                    />
                  );
                  return acc;
                }, [] as JSX.Element[])}
              </svg>
            </div>
            <div className="flex-1 grid grid-cols-2 gap-2 text-xs">
              {[
                { regime: 'TRENDING_UP', prob: 0.18, color: 'bg-green-500' },
                { regime: 'TRENDING_DOWN', prob: 0.12, color: 'bg-red-500' },
                { regime: 'RANGE_BOUND', prob: 0.52, color: 'bg-yellow-500' },
                { regime: 'VOLATILE', prob: 0.18, color: 'bg-orange-500' },
              ].map((item) => (
                <div key={item.regime} className="flex items-center gap-1">
                  <div className={cn('w-2 h-2 rounded', item.color)} />
                  <span className="text-muted-foreground">{item.regime.split('_')[0]}</span>
                  <span className="font-mono ml-auto">{(item.prob * 100).toFixed(0)}%</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

