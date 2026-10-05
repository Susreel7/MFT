'use client';

import { cn, formatDate } from '@/lib/utils';
import { Brain, TrendingUp, RotateCcw, BarChart3, Download, Trash2, Loader2 } from 'lucide-react';

interface ModelCardProps {
  id: string;
  name: string;
  type: 'regime' | 'direction' | 'volatility';
  version: string;
  status: 'loaded' | 'unloaded' | 'training';
  accuracy: number;
  f1Score?: number;
  lastTrained: string;
  samples: number;
  onRetrain?: () => void;
  onPerformance?: () => void;
  onExport?: () => void;
  onDelete?: () => void;
  isRetraining?: boolean;
}

const TYPE_ICONS = {
  regime: Brain,
  direction: TrendingUp,
  volatility: BarChart3,
};

const TYPE_COLORS = {
  regime: 'text-purple-500 bg-purple-500/10',
  direction: 'text-blue-500 bg-blue-500/10',
  volatility: 'text-orange-500 bg-orange-500/10',
};

export function ModelCard({
  id,
  name,
  type,
  version,
  status,
  accuracy,
  f1Score,
  lastTrained,
  samples,
  onRetrain,
  onPerformance,
  onExport,
  onDelete,
  isRetraining = false,
}: ModelCardProps) {
  const Icon = TYPE_ICONS[type];

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className={cn('w-10 h-10 rounded-lg flex items-center justify-center', TYPE_COLORS[type])}>
            <Icon className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-semibold">{name}</h3>
              <span className="text-xs px-1.5 py-0.5 bg-muted rounded font-mono">{version}</span>
            </div>
            <p className="text-xs text-muted-foreground capitalize">{type} Model</p>
          </div>
        </div>

        {/* Status Badge */}
        <div className="flex items-center gap-2">
          <span
            className={cn(
              'w-2 h-2 rounded-full',
              status === 'loaded' && 'bg-green-500',
              status === 'unloaded' && 'bg-muted-foreground',
              status === 'training' && 'bg-yellow-500 animate-pulse'
            )}
          />
          <span
            className={cn(
              'text-xs font-medium uppercase',
              status === 'loaded' && 'text-green-500',
              status === 'unloaded' && 'text-muted-foreground',
              status === 'training' && 'text-yellow-500'
            )}
          >
            {status}
          </span>
        </div>
      </div>

      {/* Metrics */}
      <div className="px-4 py-3 border-b border-border">
        <div className="grid grid-cols-2 gap-4">
          <div>
            <p className="text-xs text-muted-foreground">Accuracy</p>
            <p className="text-xl font-bold font-mono">{(accuracy * 100).toFixed(1)}%</p>
            {f1Score && (
              <p className="text-xs text-muted-foreground">F1: {(f1Score * 100).toFixed(1)}%</p>
            )}
          </div>
          <div>
            <p className="text-xs text-muted-foreground">Training Data</p>
            <p className="text-xl font-bold font-mono">{samples.toLocaleString()}</p>
            <p className="text-xs text-muted-foreground">samples</p>
          </div>
        </div>
        <div className="mt-3 pt-3 border-t border-border">
          <p className="text-xs text-muted-foreground">
            Last trained: {formatDate(lastTrained)}
          </p>
        </div>
      </div>

      {/* Actions */}
      <div className="px-4 py-3 flex items-center gap-2">
        <button
          onClick={onRetrain}
          disabled={isRetraining || status === 'training'}
          className={cn(
            'flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted transition-colors',
            (isRetraining || status === 'training') && 'opacity-50 cursor-not-allowed'
          )}
        >
          {isRetraining || status === 'training' ? (
            <Loader2 className="w-4 h-4 animate-spin" />
          ) : (
            <RotateCcw className="w-4 h-4" />
          )}
          Retrain
        </button>
        <button
          onClick={onPerformance}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted transition-colors"
        >
          <BarChart3 className="w-4 h-4" />
          Performance
        </button>
        <button
          onClick={onExport}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted transition-colors"
        >
          <Download className="w-4 h-4" />
          Export
        </button>
        <button
          onClick={onDelete}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-red-500/50 text-red-500 hover:bg-red-500/10 transition-colors ml-auto"
        >
          <Trash2 className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}

