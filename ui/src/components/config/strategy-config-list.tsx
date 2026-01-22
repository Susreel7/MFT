'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { Zap, Settings, Copy, Download, Upload, Power, ChevronDown, ChevronUp } from 'lucide-react';

interface StrategyConfig {
  id: string;
  name: string;
  enabled: boolean;
  type: string;
  params: Record<string, any>;
}

interface StrategyConfigListProps {
  strategies?: StrategyConfig[];
  onToggle?: (id: string, enabled: boolean) => void;
  onEdit?: (id: string) => void;
  onClone?: (id: string) => void;
  onExport?: (id: string) => void;
  onImport?: () => void;
}

const SAMPLE_STRATEGIES: StrategyConfig[] = [
  {
    id: '1',
    name: 'momentum_breakout',
    enabled: true,
    type: 'debit_spread',
    params: { atrThreshold: 0.7, minConfidence: 0.65, vixMin: 11, vixMax: 20 },
  },
  {
    id: '2',
    name: 'range_trading',
    enabled: true,
    type: 'credit_spread',
    params: { rangePercent: 0.5, ivRankMin: 30, expiryDays: 7 },
  },
  {
    id: '3',
    name: 'iron_condor',
    enabled: true,
    type: 'iron_condor',
    params: { wingWidth: 100, deltaTarget: 0.15, maxDaysToExpiry: 30 },
  },
  {
    id: '4',
    name: 'expiry_day_straddle',
    enabled: false,
    type: 'straddle',
    params: { entryTime: '09:20', exitTime: '15:15', maxLoss: 50 },
  },
];

export function StrategyConfigList({
  strategies = SAMPLE_STRATEGIES,
  onToggle,
  onEdit,
  onClone,
  onExport,
  onImport,
}: StrategyConfigListProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Zap className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Strategy Configurations</h3>
        </div>
        <button
          onClick={onImport}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
        >
          <Upload className="w-4 h-4" />
          Import
        </button>
      </div>

      <div className="divide-y divide-border">
        {strategies.map((strategy) => (
          <div key={strategy.id}>
            <div
              className={cn(
                'px-4 py-3 flex items-center justify-between cursor-pointer hover:bg-muted/30 transition-colors',
                strategy.enabled && 'bg-green-500/5'
              )}
              onClick={() => setExpandedId(expandedId === strategy.id ? null : strategy.id)}
            >
              <div className="flex items-center gap-3">
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onToggle?.(strategy.id, !strategy.enabled);
                  }}
                  className={cn(
                    'w-10 h-5 rounded-full transition-colors relative',
                    strategy.enabled ? 'bg-green-500' : 'bg-muted'
                  )}
                >
                  <span
                    className={cn(
                      'absolute top-0.5 w-4 h-4 rounded-full bg-white shadow transition-transform',
                      strategy.enabled ? 'translate-x-5' : 'translate-x-0.5'
                    )}
                  />
                </button>
                <div>
                  <p className="font-medium capitalize">{strategy.name.replace(/_/g, ' ')}</p>
                  <p className="text-xs text-muted-foreground capitalize">{strategy.type.replace(/_/g, ' ')}</p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span
                  className={cn(
                    'text-xs px-2 py-0.5 rounded',
                    strategy.enabled ? 'bg-green-500/10 text-green-500' : 'bg-muted text-muted-foreground'
                  )}
                >
                  {strategy.enabled ? 'Enabled' : 'Disabled'}
                </span>
                {expandedId === strategy.id ? (
                  <ChevronUp className="w-4 h-4 text-muted-foreground" />
                ) : (
                  <ChevronDown className="w-4 h-4 text-muted-foreground" />
                )}
              </div>
            </div>

            {expandedId === strategy.id && (
              <div className="px-4 pb-4 bg-muted/20">
                {/* Parameters */}
                <div className="mb-4">
                  <h4 className="text-xs font-medium text-muted-foreground mb-2">Parameters</h4>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                    {Object.entries(strategy.params).map(([key, value]) => (
                      <div key={key} className="p-2 bg-muted rounded-lg">
                        <p className="text-[10px] text-muted-foreground">{key}</p>
                        <p className="text-sm font-mono">{value}</p>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Actions */}
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => onEdit?.(strategy.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
                  >
                    <Settings className="w-4 h-4" />
                    Edit
                  </button>
                  <button
                    onClick={() => onClone?.(strategy.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
                  >
                    <Copy className="w-4 h-4" />
                    Clone
                  </button>
                  <button
                    onClick={() => onExport?.(strategy.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
                  >
                    <Download className="w-4 h-4" />
                    Export
                  </button>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

