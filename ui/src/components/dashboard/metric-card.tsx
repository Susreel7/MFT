'use client';

import { cn } from '@/lib/utils';
import { LucideIcon } from 'lucide-react';

interface MetricCardProps {
  title: string;
  value: string;
  subtitle?: string;
  icon: LucideIcon;
  trend?: 'up' | 'down' | 'neutral';
  loading?: boolean;
}

export function MetricCard({
  title,
  value,
  subtitle,
  icon: Icon,
  trend,
  loading,
}: MetricCardProps) {
  return (
    <div className="bg-card rounded-lg border border-border p-4">
      <div className="flex items-start justify-between">
        <div className="space-y-1">
          <p className="text-sm text-muted-foreground">{title}</p>
          {loading ? (
            <div className="h-8 w-24 bg-muted animate-pulse rounded" />
          ) : (
            <p
              className={cn(
                'text-2xl font-bold font-mono',
                trend === 'up' && 'text-green-500',
                trend === 'down' && 'text-red-500'
              )}
            >
              {value}
            </p>
          )}
          {subtitle && (
            <p
              className={cn(
                'text-sm',
                trend === 'up' && 'text-green-500/80',
                trend === 'down' && 'text-red-500/80',
                !trend && 'text-muted-foreground'
              )}
            >
              {subtitle}
            </p>
          )}
        </div>
        <div
          className={cn(
            'p-2 rounded-lg',
            trend === 'up' && 'bg-green-500/10',
            trend === 'down' && 'bg-red-500/10',
            !trend && 'bg-muted'
          )}
        >
          <Icon
            className={cn(
              'w-5 h-5',
              trend === 'up' && 'text-green-500',
              trend === 'down' && 'text-red-500',
              !trend && 'text-muted-foreground'
            )}
          />
        </div>
      </div>
    </div>
  );
}

