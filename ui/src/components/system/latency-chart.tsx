'use client';

import { useState, useEffect } from 'react';
import { cn } from '@/lib/utils';
import { Activity, TrendingUp, AlertTriangle } from 'lucide-react';

interface LatencyChartProps {
  service?: string;
  p50?: number;
  p95?: number;
  p99?: number;
  threshold?: number;
  historyData?: number[];
}

export function LatencyChart({
  service = 'Gateway Tick Processing',
  p50 = 2.1,
  p95 = 4.8,
  p99 = 5.9,
  threshold = 10,
  historyData,
}: LatencyChartProps) {
  const [data, setData] = useState<number[]>(historyData || []);
  const [selectedService, setSelectedService] = useState(service);

  const services = [
    'Gateway Tick Processing',
    'Feature Calculation',
    'Prediction Latency',
    'Order Execution',
  ];

  // Generate sample histogram data
  useEffect(() => {
    if (!historyData) {
      const generateData = () =>
        Array.from({ length: 50 }, () => Math.random() * 8 + 1);
      setData(generateData());

      const interval = setInterval(() => {
        setData((prev) => [...prev.slice(1), Math.random() * 8 + 1]);
      }, 1000);

      return () => clearInterval(interval);
    }
  }, [historyData]);

  const maxValue = Math.max(...data, threshold);
  const avgLatency = data.length > 0 ? data.reduce((a, b) => a + b, 0) / data.length : 0;
  const isOverThreshold = p99 > threshold;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Latency Metrics</h3>
        </div>
        <select
          value={selectedService}
          onChange={(e) => setSelectedService(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          {services.map((s) => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>

      {/* Percentile Stats */}
      <div className="px-4 py-3 border-b border-border grid grid-cols-4 gap-4">
        <div>
          <p className="text-xs text-muted-foreground">P50</p>
          <p className="text-xl font-bold font-mono text-green-500">{p50.toFixed(1)}μs</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">P95</p>
          <p className="text-xl font-bold font-mono text-yellow-500">{p95.toFixed(1)}μs</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">P99</p>
          <p className={cn(
            'text-xl font-bold font-mono',
            isOverThreshold ? 'text-red-500' : 'text-orange-500'
          )}>
            {p99.toFixed(1)}μs
          </p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Threshold</p>
          <p className="text-xl font-bold font-mono text-muted-foreground">{threshold}μs</p>
        </div>
      </div>

      {/* Alert Banner */}
      {isOverThreshold && (
        <div className="px-4 py-2 bg-red-500/10 border-b border-red-500/30 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-red-500" />
          <span className="text-sm text-red-500">P99 latency exceeds threshold</span>
        </div>
      )}

      {/* Histogram */}
      <div className="p-4">
        <div className="h-32 flex items-end gap-0.5 relative">
          {/* Threshold Line */}
          <div
            className="absolute left-0 right-0 border-t-2 border-dashed border-red-500/50"
            style={{ bottom: `${(threshold / maxValue) * 100}%` }}
          >
            <span className="absolute -top-5 right-0 text-[10px] text-red-500">threshold</span>
          </div>

          {data.map((value, i) => {
            const height = (value / maxValue) * 100;
            const isRecent = i > data.length - 5;
            return (
              <div
                key={i}
                className={cn(
                  'flex-1 rounded-t transition-all',
                  value > threshold
                    ? 'bg-red-500'
                    : value > threshold * 0.8
                    ? 'bg-yellow-500'
                    : 'bg-green-500',
                  isRecent && 'opacity-100',
                  !isRecent && 'opacity-60'
                )}
                style={{ height: `${height}%` }}
                title={`${value.toFixed(2)}μs`}
              />
            );
          })}
        </div>

        {/* Time Scale */}
        <div className="flex justify-between mt-2 text-[10px] text-muted-foreground">
          <span>-50s</span>
          <span>-25s</span>
          <span>Now</span>
        </div>
      </div>

      {/* Historical Comparison */}
      <div className="px-4 pb-4">
        <h4 className="text-xs font-medium text-muted-foreground mb-2">vs Last Hour</h4>
        <div className="flex items-center gap-2">
          <div className="flex-1">
            <div className="h-2 bg-muted rounded-full overflow-hidden">
              <div
                className="h-full bg-green-500 rounded-full"
                style={{ width: '65%' }}
              />
            </div>
          </div>
          <span className="text-xs text-green-500 flex items-center gap-1">
            <TrendingUp className="w-3 h-3" />
            12% faster
          </span>
        </div>
      </div>
    </div>
  );
}

