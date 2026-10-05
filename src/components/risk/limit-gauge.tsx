'use client';

import { cn } from '@/lib/utils';

interface LimitGaugeProps {
  label: string;
  current: number;
  limit: number;
  unit?: string;
  warningThreshold?: number;
  criticalThreshold?: number;
  isInverted?: boolean; // true for limits like loss where lower is worse
  showLimit?: boolean;
  size?: 'sm' | 'md' | 'lg';
}

export function LimitGauge({
  label,
  current,
  limit,
  unit = '',
  warningThreshold = 0.7,
  criticalThreshold = 0.9,
  isInverted = false,
  showLimit = true,
  size = 'md',
}: LimitGaugeProps) {
  const percentage = Math.min(Math.abs(current) / Math.abs(limit), 1);

  const getColor = () => {
    if (isInverted) {
      if (percentage >= criticalThreshold) return 'bg-red-500';
      if (percentage >= warningThreshold) return 'bg-yellow-500';
      return 'bg-green-500';
    }
    if (percentage >= criticalThreshold) return 'bg-red-500';
    if (percentage >= warningThreshold) return 'bg-yellow-500';
    return 'bg-green-500';
  };

  const getTextColor = () => {
    if (isInverted) {
      if (percentage >= criticalThreshold) return 'text-red-500';
      if (percentage >= warningThreshold) return 'text-yellow-500';
      return 'text-green-500';
    }
    if (percentage >= criticalThreshold) return 'text-red-500';
    if (percentage >= warningThreshold) return 'text-yellow-500';
    return 'text-green-500';
  };

  const formatValue = (val: number) => {
    if (Math.abs(val) >= 1000) {
      return `${(val / 1000).toFixed(1)}K`;
    }
    return val.toFixed(val % 1 === 0 ? 0 : 2);
  };

  const sizeClasses = {
    sm: { container: 'p-2', label: 'text-xs', value: 'text-lg', bar: 'h-1.5' },
    md: { container: 'p-3', label: 'text-sm', value: 'text-xl', bar: 'h-2' },
    lg: { container: 'p-4', label: 'text-base', value: 'text-2xl', bar: 'h-3' },
  };

  const styles = sizeClasses[size];

  return (
    <div className={cn('bg-card rounded-lg border border-border', styles.container)}>
      <p className={cn('text-muted-foreground mb-1', styles.label)}>{label}</p>
      <p className={cn('font-bold font-mono', styles.value, getTextColor())}>
        {current < 0 && '-'}₹{formatValue(Math.abs(current))}{unit}
      </p>

      {/* Progress Bar */}
      <div className={cn('bg-muted rounded-full overflow-hidden my-2', styles.bar)}>
        <div
          className={cn('h-full rounded-full transition-all', getColor())}
          style={{ width: `${percentage * 100}%` }}
        />
      </div>

      {/* Threshold Markers */}
      <div className="relative h-1 mb-2">
        <div
          className="absolute h-2 w-0.5 bg-yellow-500 -top-0.5"
          style={{ left: `${warningThreshold * 100}%` }}
        />
        <div
          className="absolute h-2 w-0.5 bg-red-500 -top-0.5"
          style={{ left: `${criticalThreshold * 100}%` }}
        />
      </div>

      {showLimit && (
        <p className={cn('text-muted-foreground', styles.label === 'text-xs' ? 'text-[10px]' : 'text-xs')}>
          Limit: {limit < 0 && '-'}₹{formatValue(Math.abs(limit))}
        </p>
      )}
    </div>
  );
}

// Circular gauge variant
export function CircularGauge({
  label,
  current,
  limit,
  unit = '',
  warningThreshold = 0.7,
  criticalThreshold = 0.9,
}: Omit<LimitGaugeProps, 'size' | 'showLimit' | 'isInverted'>) {
  const percentage = Math.min(Math.abs(current) / Math.abs(limit), 1);
  const circumference = 2 * Math.PI * 40;
  const dashOffset = circumference * (1 - percentage);

  const getColor = () => {
    if (percentage >= criticalThreshold) return 'stroke-red-500';
    if (percentage >= warningThreshold) return 'stroke-yellow-500';
    return 'stroke-green-500';
  };

  return (
    <div className="bg-card rounded-lg border border-border p-4 flex flex-col items-center">
      <div className="relative">
        <svg className="w-24 h-24 transform -rotate-90" viewBox="0 0 100 100">
          <circle
            cx="50"
            cy="50"
            r="40"
            fill="none"
            className="stroke-muted"
            strokeWidth="8"
          />
          <circle
            cx="50"
            cy="50"
            r="40"
            fill="none"
            className={cn('transition-all', getColor())}
            strokeWidth="8"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
          />
        </svg>
        <div className="absolute inset-0 flex items-center justify-center">
          <span className="text-lg font-bold font-mono">{(percentage * 100).toFixed(0)}%</span>
        </div>
      </div>
      <p className="mt-2 text-sm text-muted-foreground">{label}</p>
      <p className="text-sm font-mono">
        {current}{unit} / {limit}{unit}
      </p>
    </div>
  );
}

