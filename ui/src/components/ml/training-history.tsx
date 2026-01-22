'use client';

import { useState } from 'react';
import { cn, formatDate, formatDateTime } from '@/lib/utils';
import { History, RotateCcw, Check, X, Download, ChevronDown, ChevronUp } from 'lucide-react';

interface TrainingRun {
  id: string;
  modelType: string;
  version: string;
  date: string;
  accuracy: number;
  f1Score: number;
  samples: number;
  duration: string;
  status: 'completed' | 'failed' | 'rollback';
  isActive: boolean;
  hyperparams: {
    nEstimators: number;
    maxDepth: number;
    learningRate: number;
  };
}

interface TrainingHistoryProps {
  runs?: TrainingRun[];
  onRollback?: (runId: string) => void;
  onExport?: (runId: string) => void;
}

const SAMPLE_RUNS: TrainingRun[] = [
  {
    id: '1',
    modelType: 'Regime Classifier',
    version: 'v3',
    date: '2026-01-16T10:30:00',
    accuracy: 0.672,
    f1Score: 0.65,
    samples: 15432,
    duration: '4m 32s',
    status: 'completed',
    isActive: true,
    hyperparams: { nEstimators: 100, maxDepth: 10, learningRate: 0.1 },
  },
  {
    id: '2',
    modelType: 'Regime Classifier',
    version: 'v2',
    date: '2026-01-10T14:15:00',
    accuracy: 0.658,
    f1Score: 0.64,
    samples: 14200,
    duration: '4m 15s',
    status: 'completed',
    isActive: false,
    hyperparams: { nEstimators: 80, maxDepth: 8, learningRate: 0.1 },
  },
  {
    id: '3',
    modelType: 'Regime Classifier',
    version: 'v1',
    date: '2026-01-05T09:45:00',
    accuracy: 0.642,
    f1Score: 0.62,
    samples: 12500,
    duration: '3m 48s',
    status: 'rollback',
    isActive: false,
    hyperparams: { nEstimators: 50, maxDepth: 6, learningRate: 0.15 },
  },
  {
    id: '4',
    modelType: 'Direction Model',
    version: 'v2',
    date: '2026-01-14T11:20:00',
    accuracy: 0.584,
    f1Score: 0.56,
    samples: 12156,
    duration: '3m 22s',
    status: 'completed',
    isActive: true,
    hyperparams: { nEstimators: 100, maxDepth: 8, learningRate: 0.1 },
  },
  {
    id: '5',
    modelType: 'Direction Model',
    version: 'v1',
    date: '2026-01-08T16:00:00',
    accuracy: 0.562,
    f1Score: 0.54,
    samples: 11000,
    duration: '3m 05s',
    status: 'completed',
    isActive: false,
    hyperparams: { nEstimators: 80, maxDepth: 6, learningRate: 0.12 },
  },
];

export function TrainingHistory({ runs = SAMPLE_RUNS, onRollback, onExport }: TrainingHistoryProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [filterModel, setFilterModel] = useState<string>('all');

  const modelTypes = Array.from(new Set(runs.map((r) => r.modelType)));
  const filteredRuns = runs.filter((r) => filterModel === 'all' || r.modelType === filterModel);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <History className="w-5 h-5 text-primary" />
          <h3 className="font-semibold">Training History</h3>
        </div>
        <select
          value={filterModel}
          onChange={(e) => setFilterModel(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="all">All Models</option>
          {modelTypes.map((type) => (
            <option key={type} value={type}>{type}</option>
          ))}
        </select>
      </div>

      <div className="divide-y divide-border">
        {filteredRuns.map((run) => (
          <div key={run.id}>
            <button
              onClick={() => setExpandedId(expandedId === run.id ? null : run.id)}
              className={cn(
                'w-full p-4 text-left hover:bg-muted/30 transition-colors',
                run.isActive && 'bg-primary/5'
              )}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  {run.status === 'completed' && <Check className="w-4 h-4 text-green-500" />}
                  {run.status === 'failed' && <X className="w-4 h-4 text-red-500" />}
                  {run.status === 'rollback' && <RotateCcw className="w-4 h-4 text-yellow-500" />}
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-medium">{run.modelType}</span>
                      <span className="text-xs px-1.5 py-0.5 bg-muted rounded font-mono">{run.version}</span>
                      {run.isActive && (
                        <span className="text-xs px-1.5 py-0.5 bg-green-500/10 text-green-500 rounded">Active</span>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">{formatDateTime(run.date)}</p>
                  </div>
                </div>
                <div className="flex items-center gap-4">
                  <div className="text-right">
                    <p className="font-mono font-bold">{(run.accuracy * 100).toFixed(1)}%</p>
                    <p className="text-xs text-muted-foreground">accuracy</p>
                  </div>
                  {expandedId === run.id ? (
                    <ChevronUp className="w-4 h-4 text-muted-foreground" />
                  ) : (
                    <ChevronDown className="w-4 h-4 text-muted-foreground" />
                  )}
                </div>
              </div>
            </button>

            {expandedId === run.id && (
              <div className="px-4 pb-4 bg-muted/20">
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
                  <div className="p-3 bg-card rounded-lg">
                    <p className="text-xs text-muted-foreground">F1 Score</p>
                    <p className="font-mono font-bold">{(run.f1Score * 100).toFixed(1)}%</p>
                  </div>
                  <div className="p-3 bg-card rounded-lg">
                    <p className="text-xs text-muted-foreground">Samples</p>
                    <p className="font-mono font-bold">{run.samples.toLocaleString()}</p>
                  </div>
                  <div className="p-3 bg-card rounded-lg">
                    <p className="text-xs text-muted-foreground">Duration</p>
                    <p className="font-mono font-bold">{run.duration}</p>
                  </div>
                  <div className="p-3 bg-card rounded-lg">
                    <p className="text-xs text-muted-foreground">Status</p>
                    <p className={cn(
                      'font-bold capitalize',
                      run.status === 'completed' && 'text-green-500',
                      run.status === 'failed' && 'text-red-500',
                      run.status === 'rollback' && 'text-yellow-500'
                    )}>
                      {run.status}
                    </p>
                  </div>
                </div>

                <div className="p-3 bg-card rounded-lg mb-4">
                  <p className="text-xs text-muted-foreground mb-2">Hyperparameters</p>
                  <div className="flex flex-wrap gap-2">
                    <span className="text-xs px-2 py-1 bg-muted rounded font-mono">
                      n_estimators={run.hyperparams.nEstimators}
                    </span>
                    <span className="text-xs px-2 py-1 bg-muted rounded font-mono">
                      max_depth={run.hyperparams.maxDepth}
                    </span>
                    <span className="text-xs px-2 py-1 bg-muted rounded font-mono">
                      learning_rate={run.hyperparams.learningRate}
                    </span>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  {!run.isActive && run.status === 'completed' && (
                    <button
                      onClick={() => onRollback?.(run.id)}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
                    >
                      <RotateCcw className="w-4 h-4" />
                      Rollback to this version
                    </button>
                  )}
                  <button
                    onClick={() => onExport?.(run.id)}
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

      {filteredRuns.length === 0 && (
        <div className="p-8 text-center text-muted-foreground">
          No training runs found
        </div>
      )}
    </div>
  );
}

