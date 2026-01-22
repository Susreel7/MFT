'use client';

import { useState } from 'react';
import { cn, formatDateTime, getRelativeTime } from '@/lib/utils';
import { History, RotateCcw, Eye, GitBranch } from 'lucide-react';

interface ConfigChange {
  id: string;
  version: string;
  timestamp: string;
  author: string;
  description: string;
  changes: { field: string; oldValue: any; newValue: any }[];
}

interface ConfigHistoryProps {
  history?: ConfigChange[];
  onRollback?: (version: string) => void;
  onViewDiff?: (version: string) => void;
}

const SAMPLE_HISTORY: ConfigChange[] = [
  {
    id: '1',
    version: 'v1.4',
    timestamp: '2026-01-16T10:30:00',
    author: 'System',
    description: 'Updated trading hours',
    changes: [
      { field: 'tradingHours.stopNewEntry', oldValue: '15:00', newValue: '14:45' },
    ],
  },
  {
    id: '2',
    version: 'v1.3',
    timestamp: '2026-01-15T14:20:00',
    author: 'Admin',
    description: 'Adjusted risk limits',
    changes: [
      { field: 'dailyLossLimit.absolute', oldValue: 2500, newValue: 3000 },
      { field: 'perTradeRisk.maxLoss', oldValue: 800, newValue: 1000 },
    ],
  },
  {
    id: '3',
    version: 'v1.2',
    timestamp: '2026-01-14T09:15:00',
    author: 'System',
    description: 'Enabled BANKNIFTY trading',
    changes: [
      { field: 'instruments.BANKNIFTY.enabled', oldValue: false, newValue: true },
    ],
  },
  {
    id: '4',
    version: 'v1.1',
    timestamp: '2026-01-10T11:00:00',
    author: 'Admin',
    description: 'Initial configuration',
    changes: [],
  },
];

export function ConfigHistory({ history = SAMPLE_HISTORY, onRollback, onViewDiff }: ConfigHistoryProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [showConfirmRollback, setShowConfirmRollback] = useState<string | null>(null);

  const handleRollback = (version: string) => {
    onRollback?.(version);
    setShowConfirmRollback(null);
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center gap-2">
        <History className="w-5 h-5 text-muted-foreground" />
        <h3 className="font-semibold">Configuration History</h3>
      </div>

      <div className="divide-y divide-border">
        {history.map((change, i) => (
          <div key={change.id}>
            <div
              className="px-4 py-3 flex items-center justify-between cursor-pointer hover:bg-muted/30 transition-colors"
              onClick={() => setExpandedId(expandedId === change.id ? null : change.id)}
            >
              <div className="flex items-center gap-3">
                <div className="relative">
                  <div className={cn(
                    'w-8 h-8 rounded-full flex items-center justify-center',
                    i === 0 ? 'bg-green-500/10 text-green-500' : 'bg-muted text-muted-foreground'
                  )}>
                    <GitBranch className="w-4 h-4" />
                  </div>
                  {i < history.length - 1 && (
                    <div className="absolute top-8 left-1/2 w-0.5 h-6 bg-border -translate-x-1/2" />
                  )}
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{change.version}</span>
                    {i === 0 && (
                      <span className="text-xs px-1.5 py-0.5 bg-green-500/10 text-green-500 rounded">Current</span>
                    )}
                  </div>
                  <p className="text-sm text-muted-foreground">{change.description}</p>
                </div>
              </div>
              <div className="text-right">
                <p className="text-xs text-muted-foreground">{getRelativeTime(change.timestamp)}</p>
                <p className="text-xs text-muted-foreground">by {change.author}</p>
              </div>
            </div>

            {expandedId === change.id && (
              <div className="px-4 pb-4 bg-muted/20">
                {/* Changes */}
                {change.changes.length > 0 && (
                  <div className="mb-4">
                    <h4 className="text-xs font-medium text-muted-foreground mb-2">Changes</h4>
                    <div className="space-y-2">
                      {change.changes.map((c, j) => (
                        <div key={j} className="p-2 bg-muted rounded-lg text-sm">
                          <p className="text-xs text-muted-foreground mb-1 font-mono">{c.field}</p>
                          <div className="flex items-center gap-2">
                            <span className="text-red-500 line-through">{JSON.stringify(c.oldValue)}</span>
                            <span className="text-muted-foreground">→</span>
                            <span className="text-green-500">{JSON.stringify(c.newValue)}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Actions */}
                {i > 0 && (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => onViewDiff?.(change.version)}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
                    >
                      <Eye className="w-4 h-4" />
                      View Diff
                    </button>

                    {showConfirmRollback === change.id ? (
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-muted-foreground">Rollback to this version?</span>
                        <button
                          onClick={() => setShowConfirmRollback(null)}
                          className="px-2 py-1 text-xs border border-border rounded hover:bg-muted"
                        >
                          Cancel
                        </button>
                        <button
                          onClick={() => handleRollback(change.version)}
                          className="px-2 py-1 text-xs bg-yellow-500 text-black rounded font-medium"
                        >
                          Confirm
                        </button>
                      </div>
                    ) : (
                      <button
                        onClick={() => setShowConfirmRollback(change.id)}
                        className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-yellow-500/50 text-yellow-500 rounded-lg hover:bg-yellow-500/10"
                      >
                        <RotateCcw className="w-4 h-4" />
                        Rollback
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

