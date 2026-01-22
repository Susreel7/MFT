'use client';

import { useState } from 'react';
import { cn, getRelativeTime } from '@/lib/utils';
import { Bell, AlertTriangle, AlertCircle, Info, Check, Settings, ChevronDown } from 'lucide-react';

interface Alert {
  id: string;
  timestamp: string;
  severity: 'info' | 'warning' | 'critical';
  title: string;
  message: string;
  acknowledged?: boolean;
  service?: string;
}

interface AlertsPanelProps {
  alerts?: Alert[];
  onAcknowledge?: (id: string) => void;
  onConfigureRules?: () => void;
}

const SAMPLE_ALERTS: Alert[] = [
  {
    id: '1',
    timestamp: new Date(Date.now() - 60000).toISOString(),
    severity: 'critical',
    title: 'High CPU Usage',
    message: 'ML Engine CPU usage exceeded 90% for 5 minutes',
    service: 'ml-engine',
  },
  {
    id: '2',
    timestamp: new Date(Date.now() - 300000).toISOString(),
    severity: 'warning',
    title: 'Elevated Latency',
    message: 'Gateway tick processing P99 latency > 10μs',
    service: 'gateway',
    acknowledged: true,
  },
  {
    id: '3',
    timestamp: new Date(Date.now() - 600000).toISOString(),
    severity: 'warning',
    title: 'Memory Pressure',
    message: 'TimescaleDB memory usage at 85%',
    service: 'timescaledb',
  },
  {
    id: '4',
    timestamp: new Date(Date.now() - 900000).toISOString(),
    severity: 'info',
    title: 'Model Retrained',
    message: 'Regime classifier retrained with new data',
    service: 'ml-engine',
    acknowledged: true,
  },
  {
    id: '5',
    timestamp: new Date(Date.now() - 1800000).toISOString(),
    severity: 'info',
    title: 'Configuration Updated',
    message: 'Risk limits updated by admin',
    service: 'risk',
    acknowledged: true,
  },
];

const SEVERITY_CONFIG = {
  info: { icon: Info, color: 'text-blue-500', bg: 'bg-blue-500/10', border: 'border-blue-500/30' },
  warning: { icon: AlertTriangle, color: 'text-yellow-500', bg: 'bg-yellow-500/10', border: 'border-yellow-500/30' },
  critical: { icon: AlertCircle, color: 'text-red-500', bg: 'bg-red-500/10', border: 'border-red-500/30' },
};

export function AlertsPanel({ alerts = SAMPLE_ALERTS, onAcknowledge, onConfigureRules }: AlertsPanelProps) {
  const [showAcknowledged, setShowAcknowledged] = useState(false);
  const [showHistory, setShowHistory] = useState(false);

  const filteredAlerts = showAcknowledged
    ? alerts
    : alerts.filter((a) => !a.acknowledged);

  const unacknowledgedCount = alerts.filter((a) => !a.acknowledged).length;
  const criticalCount = alerts.filter((a) => a.severity === 'critical' && !a.acknowledged).length;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Bell className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Alerts</h3>
          {unacknowledgedCount > 0 && (
            <span className={cn(
              'px-1.5 py-0.5 rounded-full text-xs font-medium',
              criticalCount > 0 ? 'bg-red-500 text-white' : 'bg-yellow-500 text-black'
            )}>
              {unacknowledgedCount}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={onConfigureRules}
            className="p-2 hover:bg-muted rounded transition-colors"
            title="Configure Alert Rules"
          >
            <Settings className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="px-4 py-2 border-b border-border flex items-center gap-4 text-sm">
        <label className="flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={showAcknowledged}
            onChange={(e) => setShowAcknowledged(e.target.checked)}
            className="rounded border-border"
          />
          <span className="text-muted-foreground">Show acknowledged</span>
        </label>
        <button
          onClick={() => setShowHistory(!showHistory)}
          className="text-muted-foreground hover:text-foreground flex items-center gap-1"
        >
          History
          <ChevronDown className={cn('w-4 h-4 transition-transform', showHistory && 'rotate-180')} />
        </button>
      </div>

      {/* Alerts List */}
      <div className="max-h-96 overflow-y-auto divide-y divide-border/50">
        {filteredAlerts.length === 0 ? (
          <div className="px-4 py-8 text-center text-muted-foreground">
            <Bell className="w-8 h-8 mx-auto mb-2 opacity-50" />
            <p>No active alerts</p>
          </div>
        ) : (
          filteredAlerts.map((alert) => {
            const config = SEVERITY_CONFIG[alert.severity];
            const Icon = config.icon;

            return (
              <div
                key={alert.id}
                className={cn(
                  'p-4 transition-colors',
                  alert.acknowledged ? 'opacity-60' : 'hover:bg-muted/30'
                )}
              >
                <div className="flex items-start gap-3">
                  <div className={cn('p-1.5 rounded', config.bg)}>
                    <Icon className={cn('w-4 h-4', config.color)} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <h4 className={cn(
                        'font-medium truncate',
                        alert.acknowledged && 'text-muted-foreground'
                      )}>
                        {alert.title}
                      </h4>
                      <span className="text-xs text-muted-foreground shrink-0">
                        {getRelativeTime(alert.timestamp)}
                      </span>
                    </div>
                    <p className="text-sm text-muted-foreground mb-2">{alert.message}</p>
                    <div className="flex items-center justify-between">
                      {alert.service && (
                        <span className="text-xs px-2 py-0.5 bg-muted rounded">{alert.service}</span>
                      )}
                      {!alert.acknowledged ? (
                        <button
                          onClick={() => onAcknowledge?.(alert.id)}
                          className="text-xs text-primary hover:text-primary/80 flex items-center gap-1"
                        >
                          <Check className="w-3 h-3" />
                          Acknowledge
                        </button>
                      ) : (
                        <span className="text-xs text-muted-foreground flex items-center gap-1">
                          <Check className="w-3 h-3" />
                          Acknowledged
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

