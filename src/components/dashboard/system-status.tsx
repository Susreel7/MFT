'use client';

import type { ServiceHealth } from '@/types';
import { cn } from '@/lib/utils';
import { Activity, CheckCircle, AlertTriangle, XCircle } from 'lucide-react';

interface SystemStatusProps {
  services: ServiceHealth[];
}

export function SystemStatus({ services }: SystemStatusProps) {
  const healthyCount = services.filter((s) => s.status === 'healthy').length;
  const total = services.length;

  const getStatusIcon = (status: string) => {
    switch (status) {
      case 'healthy':
        return <CheckCircle className="w-4 h-4 text-green-500" />;
      case 'degraded':
        return <AlertTriangle className="w-4 h-4 text-yellow-500" />;
      default:
        return <XCircle className="w-4 h-4 text-red-500" />;
    }
  };

  return (
    <div className="bg-card rounded-lg border border-border p-4">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Activity className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">System Status</h3>
        </div>
        <span
          className={cn(
            'text-sm font-medium px-2 py-1 rounded',
            healthyCount === total
              ? 'bg-green-500/10 text-green-500'
              : healthyCount > total / 2
              ? 'bg-yellow-500/10 text-yellow-500'
              : 'bg-red-500/10 text-red-500'
          )}
        >
          {healthyCount}/{total} Healthy
        </span>
      </div>

      <div className="space-y-2">
        {services.slice(0, 6).map((service) => (
          <div
            key={service.service}
            className="flex items-center justify-between py-1.5 px-2 rounded hover:bg-muted/50"
          >
            <div className="flex items-center gap-2">
              {getStatusIcon(service.status)}
              <span className="text-sm capitalize">{service.service}</span>
            </div>
            <span
              className={cn(
                'text-xs',
                service.status === 'healthy' && 'text-green-500',
                service.status === 'degraded' && 'text-yellow-500',
                service.status === 'unhealthy' && 'text-red-500'
              )}
            >
              {service.status}
            </span>
          </div>
        ))}
        {services.length > 6 && (
          <p className="text-sm text-muted-foreground text-center pt-2">
            +{services.length - 6} more services
          </p>
        )}
      </div>
    </div>
  );
}

