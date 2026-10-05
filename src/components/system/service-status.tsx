'use client';

import { useState } from 'react';
import { cn, getRelativeTime } from '@/lib/utils';
import { Server, RefreshCw, CheckCircle, AlertTriangle, XCircle, Loader2, ExternalLink } from 'lucide-react';

interface Service {
  name: string;
  port: number;
  status: 'healthy' | 'degraded' | 'unhealthy';
  latency: number;
  lastCheck: string;
  uptime?: string;
  version?: string;
}

interface ServiceStatusProps {
  services?: Service[];
  onRestart?: (serviceName: string) => void;
  onViewDetails?: (serviceName: string) => void;
}

const DEFAULT_SERVICES: Service[] = [
  { name: 'Market Data Gateway', port: 8001, status: 'healthy', latency: 5.2, lastCheck: new Date().toISOString(), uptime: '3d 5h', version: '1.2.0' },
  { name: 'Order Book Service', port: 8002, status: 'healthy', latency: 3.1, lastCheck: new Date().toISOString(), uptime: '3d 5h', version: '1.1.0' },
  { name: 'Feature Engine', port: 8003, status: 'healthy', latency: 12.5, lastCheck: new Date().toISOString(), uptime: '3d 4h', version: '1.3.0' },
  { name: 'Prediction Engine', port: 8004, status: 'healthy', latency: 45.2, lastCheck: new Date().toISOString(), uptime: '3d 5h', version: '1.0.0' },
  { name: 'Strategy Engine', port: 8010, status: 'healthy', latency: 8.3, lastCheck: new Date().toISOString(), uptime: '3d 5h', version: '2.0.0' },
  { name: 'Simulator Engine', port: 8006, status: 'degraded', latency: 150.1, lastCheck: new Date().toISOString(), uptime: '1d 2h', version: '1.0.0' },
  { name: 'ML Engine', port: 8007, status: 'healthy', latency: 22.4, lastCheck: new Date().toISOString(), uptime: '3d 5h', version: '1.1.0' },
  { name: 'TimescaleDB', port: 5434, status: 'healthy', latency: 2.1, lastCheck: new Date().toISOString(), uptime: '5d 12h', version: '2.11' },
  { name: 'Redis Master', port: 6379, status: 'healthy', latency: 0.8, lastCheck: new Date().toISOString(), uptime: '5d 12h', version: '7.2' },
  { name: 'PostgreSQL', port: 5432, status: 'healthy', latency: 1.5, lastCheck: new Date().toISOString(), uptime: '5d 12h', version: '15.4' },
];

const STATUS_CONFIG = {
  healthy: { icon: CheckCircle, color: 'text-green-500', bg: 'bg-green-500/10', label: 'Healthy' },
  degraded: { icon: AlertTriangle, color: 'text-yellow-500', bg: 'bg-yellow-500/10', label: 'Degraded' },
  unhealthy: { icon: XCircle, color: 'text-red-500', bg: 'bg-red-500/10', label: 'Unhealthy' },
};

export function ServiceStatus({ services = DEFAULT_SERVICES, onRestart, onViewDetails }: ServiceStatusProps) {
  const [restartingService, setRestartingService] = useState<string | null>(null);
  const [showConfirm, setShowConfirm] = useState<string | null>(null);

  const handleRestart = async (serviceName: string) => {
    setRestartingService(serviceName);
    setShowConfirm(null);
    await new Promise((r) => setTimeout(r, 2000));
    onRestart?.(serviceName);
    setRestartingService(null);
  };

  const healthyCount = services.filter((s) => s.status === 'healthy').length;
  const degradedCount = services.filter((s) => s.status === 'degraded').length;
  const unhealthyCount = services.filter((s) => s.status === 'unhealthy').length;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Server className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Service Status</h3>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="text-green-500">{healthyCount} healthy</span>
          {degradedCount > 0 && <span className="text-yellow-500">{degradedCount} degraded</span>}
          {unhealthyCount > 0 && <span className="text-red-500">{unhealthyCount} unhealthy</span>}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/30">
            <tr>
              <th className="px-4 py-2 text-left">Service</th>
              <th className="px-4 py-2 text-center">Port</th>
              <th className="px-4 py-2 text-center">Status</th>
              <th className="px-4 py-2 text-right">Latency</th>
              <th className="px-4 py-2 text-right">Uptime</th>
              <th className="px-4 py-2 text-center">Actions</th>
            </tr>
          </thead>
          <tbody>
            {services.map((service) => {
              const config = STATUS_CONFIG[service.status];
              const Icon = config.icon;

              return (
                <tr key={service.name} className="border-b border-border/50 hover:bg-muted/30">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2">
                      <span className={cn('w-2 h-2 rounded-full', config.bg.replace('/10', ''))} />
                      <span className="font-medium">{service.name}</span>
                      {service.version && (
                        <span className="text-xs text-muted-foreground px-1 py-0.5 bg-muted rounded">
                          v{service.version}
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-center font-mono text-muted-foreground">{service.port}</td>
                  <td className="px-4 py-3 text-center">
                    <span className={cn('inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs', config.bg, config.color)}>
                      <Icon className="w-3 h-3" />
                      {config.label}
                    </span>
                  </td>
                  <td className={cn(
                    'px-4 py-3 text-right font-mono',
                    service.latency > 100 ? 'text-yellow-500' : service.latency > 50 ? 'text-muted-foreground' : 'text-green-500'
                  )}>
                    {service.latency.toFixed(1)}ms
                  </td>
                  <td className="px-4 py-3 text-right text-muted-foreground">{service.uptime}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center justify-center gap-1">
                      <button
                        onClick={() => onViewDetails?.(service.name)}
                        className="p-1.5 hover:bg-muted rounded transition-colors"
                        title="View Details"
                      >
                        <ExternalLink className="w-4 h-4 text-muted-foreground" />
                      </button>

                      {showConfirm === service.name ? (
                        <div className="flex items-center gap-1">
                          <button
                            onClick={() => setShowConfirm(null)}
                            className="px-2 py-1 text-xs border border-border rounded hover:bg-muted"
                          >
                            Cancel
                          </button>
                          <button
                            onClick={() => handleRestart(service.name)}
                            className="px-2 py-1 text-xs bg-yellow-500 text-black rounded font-medium"
                          >
                            Confirm
                          </button>
                        </div>
                      ) : (
                        <button
                          onClick={() => setShowConfirm(service.name)}
                          disabled={restartingService === service.name}
                          className="p-1.5 hover:bg-muted rounded transition-colors disabled:opacity-50"
                          title="Restart Service"
                        >
                          {restartingService === service.name ? (
                            <Loader2 className="w-4 h-4 animate-spin text-yellow-500" />
                          ) : (
                            <RefreshCw className="w-4 h-4 text-muted-foreground" />
                          )}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="px-4 py-2 border-t border-border text-xs text-muted-foreground">
        Last updated: {getRelativeTime(new Date().toISOString())}
      </div>
    </div>
  );
}

