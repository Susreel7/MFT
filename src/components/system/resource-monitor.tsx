'use client';

import { cn } from '@/lib/utils';
import { Cpu, MemoryStick, HardDrive, Network, ChevronDown, ChevronUp } from 'lucide-react';
import { useState } from 'react';

interface ResourceData {
  cpu: { usage: number; cores: number };
  memory: { used: number; total: number };
  disk: { used: number; total: number };
  network: { in: number; out: number };
  containers?: { name: string; cpu: number; memory: number }[];
}

interface ResourceMonitorProps {
  data?: ResourceData;
}

const DEFAULT_DATA: ResourceData = {
  cpu: { usage: 23, cores: 8 },
  memory: { used: 4.2, total: 16 },
  disk: { used: 45, total: 100 },
  network: { in: 125.5, out: 45.2 },
  containers: [
    { name: 'gateway', cpu: 5.2, memory: 256 },
    { name: 'orderbook', cpu: 3.1, memory: 128 },
    { name: 'feature-engine', cpu: 8.5, memory: 512 },
    { name: 'prediction', cpu: 12.3, memory: 1024 },
    { name: 'strategy', cpu: 4.2, memory: 384 },
    { name: 'timescaledb', cpu: 6.8, memory: 1536 },
    { name: 'redis', cpu: 2.1, memory: 128 },
  ],
};

function ResourceGauge({
  label,
  value,
  max,
  unit,
  icon: Icon,
  warningThreshold = 70,
  criticalThreshold = 90,
}: {
  label: string;
  value: number;
  max: number;
  unit: string;
  icon: any;
  warningThreshold?: number;
  criticalThreshold?: number;
}) {
  const percent = (value / max) * 100;
  const getColor = () => {
    if (percent >= criticalThreshold) return 'text-red-500';
    if (percent >= warningThreshold) return 'text-yellow-500';
    return 'text-green-500';
  };

  return (
    <div className="p-4 bg-muted/30 rounded-lg">
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-2 text-muted-foreground">
          <Icon className="w-4 h-4" />
          <span className="text-sm">{label}</span>
        </div>
        <span className={cn('font-mono font-bold', getColor())}>{percent.toFixed(0)}%</span>
      </div>
      <div className="h-3 bg-muted rounded-full overflow-hidden mb-2">
        <div
          className={cn(
            'h-full rounded-full transition-all',
            percent >= criticalThreshold
              ? 'bg-red-500'
              : percent >= warningThreshold
              ? 'bg-yellow-500'
              : 'bg-green-500'
          )}
          style={{ width: `${percent}%` }}
        />
      </div>
      <p className="text-xs text-muted-foreground">
        {value.toFixed(1)}{unit} / {max}{unit}
      </p>
    </div>
  );
}

export function ResourceMonitor({ data = DEFAULT_DATA }: ResourceMonitorProps) {
  const [showContainers, setShowContainers] = useState(false);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Resource Usage</h3>
      </div>

      {/* Main Gauges */}
      <div className="p-4 grid grid-cols-2 md:grid-cols-4 gap-4">
        <ResourceGauge
          label="CPU"
          value={data.cpu.usage}
          max={100}
          unit="%"
          icon={Cpu}
        />
        <ResourceGauge
          label="Memory"
          value={data.memory.used}
          max={data.memory.total}
          unit="GB"
          icon={MemoryStick}
        />
        <ResourceGauge
          label="Disk"
          value={data.disk.used}
          max={data.disk.total}
          unit="GB"
          icon={HardDrive}
        />
        <div className="p-4 bg-muted/30 rounded-lg">
          <div className="flex items-center gap-2 text-muted-foreground mb-2">
            <Network className="w-4 h-4" />
            <span className="text-sm">Network I/O</span>
          </div>
          <div className="space-y-1">
            <div className="flex items-center justify-between text-sm">
              <span className="text-green-500">↓ In</span>
              <span className="font-mono">{data.network.in.toFixed(1)} MB/s</span>
            </div>
            <div className="flex items-center justify-between text-sm">
              <span className="text-blue-500">↑ Out</span>
              <span className="font-mono">{data.network.out.toFixed(1)} MB/s</span>
            </div>
          </div>
        </div>
      </div>

      {/* Container Breakdown */}
      {data.containers && (
        <div className="border-t border-border">
          <button
            onClick={() => setShowContainers(!showContainers)}
            className="w-full px-4 py-2 flex items-center justify-between hover:bg-muted/30 transition-colors"
          >
            <span className="text-sm font-medium">Per-Container Breakdown</span>
            {showContainers ? (
              <ChevronUp className="w-4 h-4 text-muted-foreground" />
            ) : (
              <ChevronDown className="w-4 h-4 text-muted-foreground" />
            )}
          </button>

          {showContainers && (
            <div className="px-4 pb-4">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-muted/30">
                    <tr>
                      <th className="px-3 py-2 text-left">Container</th>
                      <th className="px-3 py-2 text-right">CPU %</th>
                      <th className="px-3 py-2 text-right">Memory</th>
                      <th className="px-3 py-2 text-left w-24">CPU</th>
                      <th className="px-3 py-2 text-left w-24">Memory</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.containers.map((container) => (
                      <tr key={container.name} className="border-b border-border/50">
                        <td className="px-3 py-2 font-medium">{container.name}</td>
                        <td className="px-3 py-2 text-right font-mono">{container.cpu.toFixed(1)}%</td>
                        <td className="px-3 py-2 text-right font-mono">{container.memory}MB</td>
                        <td className="px-3 py-2">
                          <div className="h-2 bg-muted rounded-full overflow-hidden">
                            <div
                              className={cn(
                                'h-full rounded-full',
                                container.cpu > 80 ? 'bg-red-500' : container.cpu > 50 ? 'bg-yellow-500' : 'bg-green-500'
                              )}
                              style={{ width: `${container.cpu}%` }}
                            />
                          </div>
                        </td>
                        <td className="px-3 py-2">
                          <div className="h-2 bg-muted rounded-full overflow-hidden">
                            <div
                              className="h-full bg-blue-500 rounded-full"
                              style={{ width: `${(container.memory / 2048) * 100}%` }}
                            />
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

