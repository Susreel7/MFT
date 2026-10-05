'use client';

import { useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '@/lib/api-client';
import type { Strategy } from '@/types';
import { cn, formatCurrency } from '@/lib/utils';
import { Zap, Power, CheckCircle, Clock, PauseCircle } from 'lucide-react';

interface StrategySummaryProps {
  strategies: Strategy[];
}

export function StrategySummary({ strategies }: StrategySummaryProps) {
  const queryClient = useQueryClient();

  // Toggle strategy mutation
  const toggleMutation = useMutation({
    mutationFn: async ({ name, enabled }: { name: string; enabled: boolean }) => {
      if (enabled) {
        await apiClient.enableStrategy(name);
      } else {
        await apiClient.disableStrategy(name);
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['strategies'] });
    },
  });

  const enabledCount = strategies.filter((s) => s.enabled).length;
  const totalCount = strategies.length;

  const getStatusIndicator = (strategy: Strategy) => {
    if (!strategy.enabled) {
      return {
        icon: <PauseCircle className="w-4 h-4 text-muted-foreground" />,
        text: 'Disabled',
        color: 'text-muted-foreground',
      };
    }
    if (strategy.tradesToday > 0) {
      return {
        icon: <CheckCircle className="w-4 h-4 text-green-500" />,
        text: 'Active',
        color: 'text-green-500',
      };
    }
    return {
      icon: <Clock className="w-4 h-4 text-yellow-500" />,
      text: 'Waiting',
      color: 'text-yellow-500',
    };
  };

  return (
    <div className="bg-card rounded-lg border border-border p-4">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Zap className="w-5 h-5 text-yellow-500" />
          <h3 className="font-semibold">Active Strategies</h3>
        </div>
        <span className="text-sm">
          <span className="font-bold text-primary">{enabledCount}</span>
          <span className="text-muted-foreground">/{totalCount} enabled</span>
        </span>
      </div>

      {/* Strategy List */}
      {strategies.length === 0 ? (
        <div className="text-center py-6 text-muted-foreground">
          <Zap className="w-8 h-8 mx-auto mb-2 opacity-50" />
          <p className="text-sm">No strategies available</p>
        </div>
      ) : (
        <div className="space-y-2">
          {strategies.map((strategy) => {
            const status = getStatusIndicator(strategy);
            return (
              <div
                key={strategy.id}
                className={cn(
                  'flex items-center justify-between p-3 rounded-lg transition-all',
                  strategy.enabled ? 'bg-muted/30 hover:bg-muted/50' : 'bg-muted/10 opacity-60'
                )}
              >
                {/* Left side - Strategy info */}
                <div className="flex items-center gap-3 flex-1">
                  {/* Toggle Switch */}
                  <button
                    onClick={() =>
                      toggleMutation.mutate({
                        name: strategy.name,
                        enabled: !strategy.enabled,
                      })
                    }
                    disabled={toggleMutation.isPending}
                    className={cn(
                      'relative w-10 h-6 rounded-full transition-colors',
                      strategy.enabled ? 'bg-primary' : 'bg-muted'
                    )}
                  >
                    <span
                      className={cn(
                        'absolute top-1 w-4 h-4 rounded-full bg-white transition-transform',
                        strategy.enabled ? 'translate-x-5' : 'translate-x-1'
                      )}
                    />
                  </button>

                  <div>
                    <p className="font-medium text-sm capitalize">
                      {strategy.name.replace(/_/g, ' ')}
                    </p>
                    <div className="flex items-center gap-1">
                      {status.icon}
                      <span className={cn('text-xs', status.color)}>{status.text}</span>
                    </div>
                  </div>
                </div>

                {/* Right side - Performance */}
                <div className="text-right">
                  <p
                    className={cn(
                      'text-sm font-mono font-bold',
                      strategy.pnlToday > 0 && 'text-green-500',
                      strategy.pnlToday < 0 && 'text-red-500',
                      strategy.pnlToday === 0 && 'text-muted-foreground'
                    )}
                  >
                    {strategy.pnlToday !== 0
                      ? formatCurrency(strategy.pnlToday, { showSign: true })
                      : '—'}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {strategy.tradesToday} trades
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Footer Summary */}
      {strategies.length > 0 && (
        <div className="mt-4 pt-4 border-t border-border flex items-center justify-between text-sm">
          <span className="text-muted-foreground">Total Trades Today</span>
          <span className="font-bold">
            {strategies.reduce((sum, s) => sum + s.tradesToday, 0)}
          </span>
        </div>
      )}
    </div>
  );
}

