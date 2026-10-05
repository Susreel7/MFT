'use client';

import { useState } from 'react';
import { cn, getRelativeTime } from '@/lib/utils';
import { Container, RefreshCw, Square, Play, ChevronDown, Loader2, Terminal } from 'lucide-react';

interface DockerContainer {
  id: string;
  name: string;
  image: string;
  status: 'running' | 'stopped' | 'restarting';
  cpu: number;
  memory: { used: number; limit: number };
  uptime?: string;
  ports: string[];
}

interface DockerStatusProps {
  containers?: DockerContainer[];
  onRestart?: (id: string) => void;
  onStop?: (id: string) => void;
  onStart?: (id: string) => void;
  onViewLogs?: (id: string) => void;
}

const DEFAULT_CONTAINERS: DockerContainer[] = [
  { id: '1', name: 'mft-gateway', image: 'mft/gateway:1.2.0', status: 'running', cpu: 5.2, memory: { used: 256, limit: 512 }, uptime: '3d 5h', ports: ['8001:8001'] },
  { id: '2', name: 'mft-orderbook', image: 'mft/orderbook:1.1.0', status: 'running', cpu: 3.1, memory: { used: 128, limit: 256 }, uptime: '3d 5h', ports: ['8002:8002'] },
  { id: '3', name: 'mft-feature-engine', image: 'mft/feature-engine:1.3.0', status: 'running', cpu: 8.5, memory: { used: 512, limit: 1024 }, uptime: '3d 4h', ports: ['8003:8003'] },
  { id: '4', name: 'mft-prediction', image: 'mft/prediction:1.0.0', status: 'running', cpu: 12.3, memory: { used: 1024, limit: 2048 }, uptime: '3d 5h', ports: ['8004:8004'] },
  { id: '5', name: 'mft-strategy', image: 'mft/strategy:2.0.0', status: 'running', cpu: 4.2, memory: { used: 384, limit: 512 }, uptime: '3d 5h', ports: ['8010:8010'] },
  { id: '6', name: 'mft-simulator', image: 'mft/simulator:1.0.0', status: 'restarting', cpu: 0, memory: { used: 0, limit: 512 }, ports: ['8006:8006'] },
  { id: '7', name: 'mft-ml-engine', image: 'mft/ml-engine:1.1.0', status: 'running', cpu: 22.4, memory: { used: 1536, limit: 4096 }, uptime: '3d 5h', ports: ['8007:8007'] },
  { id: '8', name: 'timescaledb', image: 'timescale/timescaledb:2.11-pg15', status: 'running', cpu: 6.8, memory: { used: 1536, limit: 4096 }, uptime: '5d 12h', ports: ['5434:5432'] },
  { id: '9', name: 'redis', image: 'redis:7.2-alpine', status: 'running', cpu: 2.1, memory: { used: 128, limit: 256 }, uptime: '5d 12h', ports: ['6379:6379'] },
  { id: '10', name: 'postgres', image: 'postgres:15-alpine', status: 'running', cpu: 3.5, memory: { used: 256, limit: 512 }, uptime: '5d 12h', ports: ['5432:5432'] },
];

const STATUS_CONFIG = {
  running: { color: 'text-green-500', bg: 'bg-green-500' },
  stopped: { color: 'text-red-500', bg: 'bg-red-500' },
  restarting: { color: 'text-yellow-500', bg: 'bg-yellow-500' },
};

export function DockerStatus({
  containers = DEFAULT_CONTAINERS,
  onRestart,
  onStop,
  onStart,
  onViewLogs,
}: DockerStatusProps) {
  const [expandedContainer, setExpandedContainer] = useState<string | null>(null);
  const [actionInProgress, setActionInProgress] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<{ id: string; action: 'restart' | 'stop' } | null>(null);

  const runningCount = containers.filter((c) => c.status === 'running').length;
  const stoppedCount = containers.filter((c) => c.status === 'stopped').length;

  const handleAction = async (id: string, action: 'restart' | 'stop' | 'start') => {
    setActionInProgress(id);
    setConfirmAction(null);
    await new Promise((r) => setTimeout(r, 2000));
    
    if (action === 'restart') onRestart?.(id);
    else if (action === 'stop') onStop?.(id);
    else if (action === 'start') onStart?.(id);
    
    setActionInProgress(null);
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Container className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Docker Containers</h3>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="text-green-500">{runningCount} running</span>
          {stoppedCount > 0 && <span className="text-red-500">{stoppedCount} stopped</span>}
        </div>
      </div>

      <div className="divide-y divide-border/50">
        {containers.map((container) => {
          const config = STATUS_CONFIG[container.status];
          const memoryPercent = (container.memory.used / container.memory.limit) * 100;
          const isExpanded = expandedContainer === container.id;

          return (
            <div key={container.id}>
              {/* Container Row */}
              <div
                className={cn(
                  'px-4 py-3 hover:bg-muted/30 cursor-pointer transition-colors',
                  container.status === 'stopped' && 'opacity-60'
                )}
                onClick={() => setExpandedContainer(isExpanded ? null : container.id)}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <span className={cn('w-2 h-2 rounded-full', config.bg)} />
                    <div>
                      <p className="font-medium">{container.name}</p>
                      <p className="text-xs text-muted-foreground">{container.image}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-4">
                    {container.status === 'running' && (
                      <>
                        <div className="text-right">
                          <p className="text-xs text-muted-foreground">CPU</p>
                          <p className="font-mono text-sm">{container.cpu.toFixed(1)}%</p>
                        </div>
                        <div className="text-right">
                          <p className="text-xs text-muted-foreground">Memory</p>
                          <p className="font-mono text-sm">{container.memory.used}MB</p>
                        </div>
                      </>
                    )}
                    <ChevronDown className={cn(
                      'w-4 h-4 text-muted-foreground transition-transform',
                      isExpanded && 'rotate-180'
                    )} />
                  </div>
                </div>
              </div>

              {/* Expanded Details */}
              {isExpanded && (
                <div className="px-4 pb-4 bg-muted/20">
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
                    <div>
                      <p className="text-xs text-muted-foreground">Status</p>
                      <p className={cn('font-medium capitalize', config.color)}>{container.status}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Uptime</p>
                      <p className="font-medium">{container.uptime || 'N/A'}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Ports</p>
                      <p className="font-mono text-sm">{container.ports.join(', ')}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Memory</p>
                      <div className="flex items-center gap-2">
                        <div className="flex-1 h-2 bg-muted rounded-full overflow-hidden">
                          <div
                            className={cn(
                              'h-full rounded-full',
                              memoryPercent > 80 ? 'bg-red-500' : memoryPercent > 50 ? 'bg-yellow-500' : 'bg-green-500'
                            )}
                            style={{ width: `${memoryPercent}%` }}
                          />
                        </div>
                        <span className="text-xs font-mono">
                          {container.memory.used}/{container.memory.limit}MB
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        onViewLogs?.(container.id);
                      }}
                      className="px-3 py-1.5 text-sm bg-muted hover:bg-muted/80 rounded flex items-center gap-1"
                    >
                      <Terminal className="w-4 h-4" />
                      Logs
                    </button>

                    {confirmAction?.id === container.id ? (
                      <div className="flex items-center gap-2">
                        <span className="text-sm text-muted-foreground">
                          {confirmAction.action === 'stop' ? 'Stop' : 'Restart'} container?
                        </span>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setConfirmAction(null);
                          }}
                          className="px-2 py-1 text-xs border border-border rounded hover:bg-muted"
                        >
                          Cancel
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleAction(container.id, confirmAction.action);
                          }}
                          className={cn(
                            'px-2 py-1 text-xs rounded font-medium',
                            confirmAction.action === 'stop' ? 'bg-red-500 text-white' : 'bg-yellow-500 text-black'
                          )}
                        >
                          Confirm
                        </button>
                      </div>
                    ) : actionInProgress === container.id ? (
                      <Loader2 className="w-5 h-5 animate-spin text-muted-foreground" />
                    ) : container.status === 'running' ? (
                      <>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setConfirmAction({ id: container.id, action: 'restart' });
                          }}
                          className="px-3 py-1.5 text-sm bg-yellow-500/10 text-yellow-500 hover:bg-yellow-500/20 rounded flex items-center gap-1"
                        >
                          <RefreshCw className="w-4 h-4" />
                          Restart
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setConfirmAction({ id: container.id, action: 'stop' });
                          }}
                          className="px-3 py-1.5 text-sm bg-red-500/10 text-red-500 hover:bg-red-500/20 rounded flex items-center gap-1"
                        >
                          <Square className="w-4 h-4" />
                          Stop
                        </button>
                      </>
                    ) : (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          handleAction(container.id, 'start');
                        }}
                        className="px-3 py-1.5 text-sm bg-green-500/10 text-green-500 hover:bg-green-500/20 rounded flex items-center gap-1"
                      >
                        <Play className="w-4 h-4" />
                        Start
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

