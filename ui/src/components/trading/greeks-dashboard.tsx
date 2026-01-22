'use client';

import { cn, formatCurrency } from '@/lib/utils';
import { Activity, AlertTriangle, TrendingUp, TrendingDown } from 'lucide-react';

interface Greeks {
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
}

interface GreekLimits {
  delta: { min: number; max: number };
  gamma: { min: number; max: number };
  theta: { min: number; max: number };
  vega: { min: number; max: number };
}

interface GreeksDashboardProps {
  greeks?: Greeks;
  limits?: GreekLimits;
  netPremium?: number;
  maxProfit?: number;
  maxLoss?: number;
  breakeven?: number[];
}

const DEFAULT_GREEKS: Greeks = {
  delta: 15.5,
  gamma: 2.3,
  theta: -125,
  vega: 45,
};

const DEFAULT_LIMITS: GreekLimits = {
  delta: { min: -50, max: 50 },
  gamma: { min: -10, max: 10 },
  theta: { min: -500, max: 500 },
  vega: { min: -100, max: 100 },
};

function GreekGauge({
  name,
  value,
  min,
  max,
  unit = '',
  color,
}: {
  name: string;
  value: number;
  min: number;
  max: number;
  unit?: string;
  color: string;
}) {
  const range = max - min;
  const normalizedValue = ((value - min) / range) * 100;
  const isWarning = normalizedValue < 15 || normalizedValue > 85;
  const isCritical = normalizedValue < 5 || normalizedValue > 95;

  return (
    <div className="p-3 rounded-lg bg-muted/30">
      <div className="flex items-center justify-between mb-2">
        <span className="text-sm text-muted-foreground">{name}</span>
        {isCritical && <AlertTriangle className="w-4 h-4 text-red-500" />}
        {isWarning && !isCritical && <AlertTriangle className="w-4 h-4 text-yellow-500" />}
      </div>

      <div className="flex items-end gap-2 mb-2">
        <span
          className={cn(
            'text-2xl font-bold font-mono',
            value > 0 ? 'text-green-500' : value < 0 ? 'text-red-500' : ''
          )}
        >
          {value > 0 ? '+' : ''}{value.toFixed(1)}
        </span>
        {unit && <span className="text-sm text-muted-foreground mb-0.5">{unit}</span>}
      </div>

      {/* Gauge Bar */}
      <div className="relative h-2 bg-muted rounded-full overflow-hidden">
        {/* Range indicator */}
        <div
          className={cn('absolute h-full rounded-full', color)}
          style={{
            left: `${Math.max(0, Math.min(100, normalizedValue) - 2)}%`,
            width: '4%',
          }}
        />
        {/* Center line */}
        <div className="absolute left-1/2 top-0 w-0.5 h-full bg-muted-foreground/50" />
      </div>

      <div className="flex justify-between text-xs text-muted-foreground mt-1">
        <span>{min}</span>
        <span>{max}</span>
      </div>
    </div>
  );
}

export function GreeksDashboard({
  greeks = DEFAULT_GREEKS,
  limits = DEFAULT_LIMITS,
  netPremium = 15500,
  maxProfit = 8500,
  maxLoss = 6500,
  breakeven = [24350, 24650],
}: GreeksDashboardProps) {
  const greekConfigs = [
    {
      name: 'Delta',
      value: greeks.delta,
      min: limits.delta.min,
      max: limits.delta.max,
      color: 'bg-blue-500',
      description: 'Directional exposure',
    },
    {
      name: 'Gamma',
      value: greeks.gamma,
      min: limits.gamma.min,
      max: limits.gamma.max,
      color: 'bg-purple-500',
      description: 'Delta sensitivity',
    },
    {
      name: 'Theta',
      value: greeks.theta,
      min: limits.theta.min,
      max: limits.theta.max,
      unit: '₹/day',
      color: 'bg-orange-500',
      description: 'Time decay',
    },
    {
      name: 'Vega',
      value: greeks.vega,
      min: limits.vega.min,
      max: limits.vega.max,
      color: 'bg-cyan-500',
      description: 'IV sensitivity',
    },
  ];

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border flex items-center gap-2 bg-muted/30">
        <Activity className="w-5 h-5 text-primary" />
        <h3 className="font-semibold">Portfolio Greeks</h3>
      </div>

      <div className="p-4 space-y-4">
        {/* Greek Gauges */}
        <div className="grid grid-cols-2 gap-3">
          {greekConfigs.map((config) => (
            <GreekGauge
              key={config.name}
              name={config.name}
              value={config.value}
              min={config.min}
              max={config.max}
              unit={config.unit}
              color={config.color}
            />
          ))}
        </div>

        {/* Position Summary */}
        <div className="pt-4 border-t border-border space-y-3">
          {/* Net Premium */}
          <div className="flex justify-between items-center">
            <span className="text-sm text-muted-foreground">Net Premium</span>
            <span className="font-bold font-mono">{formatCurrency(netPremium)}</span>
          </div>

          {/* Max Profit / Loss */}
          <div className="grid grid-cols-2 gap-3">
            <div className="p-2 rounded bg-green-500/10 border border-green-500/30">
              <div className="flex items-center gap-1 text-green-500 mb-1">
                <TrendingUp className="w-4 h-4" />
                <span className="text-xs">Max Profit</span>
              </div>
              <span className="font-bold font-mono text-green-500">
                {formatCurrency(maxProfit)}
              </span>
            </div>
            <div className="p-2 rounded bg-red-500/10 border border-red-500/30">
              <div className="flex items-center gap-1 text-red-500 mb-1">
                <TrendingDown className="w-4 h-4" />
                <span className="text-xs">Max Loss</span>
              </div>
              <span className="font-bold font-mono text-red-500">
                {formatCurrency(maxLoss)}
              </span>
            </div>
          </div>

          {/* Breakeven Points */}
          <div className="flex justify-between items-center">
            <span className="text-sm text-muted-foreground">Breakeven</span>
            <div className="flex gap-2">
              {breakeven.map((be, i) => (
                <span key={i} className="font-mono text-sm px-2 py-0.5 bg-muted rounded">
                  {formatCurrency(be)}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* Delta Exposure Chart (Simplified) */}
        <div className="pt-4 border-t border-border">
          <p className="text-xs text-muted-foreground mb-2">Delta Exposure vs Spot</p>
          <div className="h-12 bg-muted/30 rounded flex items-center justify-center">
            <div className="flex items-end gap-1 h-8">
              {Array.from({ length: 20 }).map((_, i) => {
                const height = Math.abs(Math.sin((i - 10) * 0.3) * 100);
                const isPositive = i >= 10;
                return (
                  <div
                    key={i}
                    className={cn(
                      'w-2 rounded-sm transition-all',
                      isPositive ? 'bg-green-500' : 'bg-red-500'
                    )}
                    style={{ height: `${height}%` }}
                  />
                );
              })}
            </div>
          </div>
          <div className="flex justify-between text-xs text-muted-foreground mt-1">
            <span>-500</span>
            <span>ATM</span>
            <span>+500</span>
          </div>
        </div>
      </div>
    </div>
  );
}

