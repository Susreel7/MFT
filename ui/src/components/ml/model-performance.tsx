'use client';

import { useState } from 'react';
import { cn, formatPercent } from '@/lib/utils';
import { X, BarChart3, PieChart, LineChart, Table2 } from 'lucide-react';

interface ModelPerformanceProps {
  modelName: string;
  isOpen: boolean;
  onClose: () => void;
}

// Sample confusion matrix data
const CONFUSION_MATRIX = {
  labels: ['TRENDING_UP', 'TRENDING_DOWN', 'RANGE_BOUND', 'VOLATILE'],
  matrix: [
    [245, 32, 18, 12],
    [28, 198, 22, 15],
    [15, 18, 312, 25],
    [10, 12, 28, 156],
  ],
};

// Sample classification report
const CLASSIFICATION_REPORT = [
  { class: 'TRENDING_UP', precision: 0.82, recall: 0.80, f1: 0.81, support: 307 },
  { class: 'TRENDING_DOWN', precision: 0.76, recall: 0.75, f1: 0.76, support: 263 },
  { class: 'RANGE_BOUND', precision: 0.82, recall: 0.84, f1: 0.83, support: 370 },
  { class: 'VOLATILE', precision: 0.75, recall: 0.76, f1: 0.75, support: 206 },
];

// Sample walk-forward results
const WALK_FORWARD_RESULTS = [
  { fold: 1, trainAccuracy: 0.72, testAccuracy: 0.68 },
  { fold: 2, trainAccuracy: 0.71, testAccuracy: 0.67 },
  { fold: 3, trainAccuracy: 0.73, testAccuracy: 0.69 },
  { fold: 4, trainAccuracy: 0.70, testAccuracy: 0.66 },
  { fold: 5, trainAccuracy: 0.74, testAccuracy: 0.68 },
];

export function ModelPerformance({ modelName, isOpen, onClose }: ModelPerformanceProps) {
  const [activeTab, setActiveTab] = useState<'confusion' | 'report' | 'walkforward' | 'regime'>('confusion');

  if (!isOpen) return null;

  const tabs = [
    { id: 'confusion', label: 'Confusion Matrix', icon: Table2 },
    { id: 'report', label: 'Classification', icon: BarChart3 },
    { id: 'walkforward', label: 'Walk-Forward', icon: LineChart },
    { id: 'regime', label: 'Regime Dist.', icon: PieChart },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" onClick={onClose} />

      <div className="relative bg-card border border-border rounded-lg shadow-xl w-full max-w-4xl max-h-[90vh] overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-border flex items-center justify-between bg-muted/30">
          <div>
            <h2 className="text-lg font-bold">Model Performance</h2>
            <p className="text-sm text-muted-foreground">{modelName}</p>
          </div>
          <button onClick={onClose} className="p-2 hover:bg-muted rounded-lg">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tabs */}
        <div className="px-6 py-2 border-b border-border flex items-center gap-1 overflow-x-auto">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as any)}
              className={cn(
                'flex items-center gap-2 px-4 py-2 text-sm rounded-lg transition-colors whitespace-nowrap',
                activeTab === tab.id
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:bg-muted'
              )}
            >
              <tab.icon className="w-4 h-4" />
              {tab.label}
            </button>
          ))}
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto max-h-[calc(90vh-180px)]">
          {/* Confusion Matrix */}
          {activeTab === 'confusion' && (
            <div>
              <h3 className="font-semibold mb-4">Confusion Matrix</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr>
                      <th className="px-3 py-2 text-left">Actual \ Pred</th>
                      {CONFUSION_MATRIX.labels.map((label) => (
                        <th key={label} className="px-3 py-2 text-center text-xs">{label}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {CONFUSION_MATRIX.labels.map((label, i) => (
                      <tr key={label}>
                        <td className="px-3 py-2 text-xs font-medium">{label}</td>
                        {CONFUSION_MATRIX.matrix[i].map((value, j) => {
                          const isDiagonal = i === j;
                          const rowSum = CONFUSION_MATRIX.matrix[i].reduce((a, b) => a + b, 0);
                          const intensity = value / rowSum;
                          return (
                            <td
                              key={j}
                              className={cn(
                                'px-3 py-2 text-center font-mono text-sm',
                                isDiagonal && 'font-bold'
                              )}
                              style={{
                                backgroundColor: isDiagonal
                                  ? `rgba(34, 197, 94, ${intensity})`
                                  : `rgba(239, 68, 68, ${intensity * 0.5})`,
                              }}
                            >
                              {value}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-4 text-sm text-muted-foreground">
                Overall Accuracy: <span className="font-bold text-foreground">67.2%</span>
              </p>
            </div>
          )}

          {/* Classification Report */}
          {activeTab === 'report' && (
            <div>
              <h3 className="font-semibold mb-4">Classification Report</h3>
              <table className="w-full text-sm">
                <thead className="bg-muted/30">
                  <tr>
                    <th className="px-4 py-2 text-left">Class</th>
                    <th className="px-4 py-2 text-right">Precision</th>
                    <th className="px-4 py-2 text-right">Recall</th>
                    <th className="px-4 py-2 text-right">F1-Score</th>
                    <th className="px-4 py-2 text-right">Support</th>
                  </tr>
                </thead>
                <tbody>
                  {CLASSIFICATION_REPORT.map((row) => (
                    <tr key={row.class} className="border-b border-border">
                      <td className="px-4 py-2 font-medium">{row.class}</td>
                      <td className="px-4 py-2 text-right font-mono">{formatPercent(row.precision - 1)}</td>
                      <td className="px-4 py-2 text-right font-mono">{formatPercent(row.recall - 1)}</td>
                      <td className="px-4 py-2 text-right font-mono">{formatPercent(row.f1 - 1)}</td>
                      <td className="px-4 py-2 text-right font-mono">{row.support}</td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* Visual Bars */}
              <div className="mt-6 space-y-3">
                {CLASSIFICATION_REPORT.map((row) => (
                  <div key={row.class}>
                    <div className="flex items-center justify-between text-sm mb-1">
                      <span>{row.class}</span>
                      <span className="font-mono">{(row.f1 * 100).toFixed(0)}% F1</span>
                    </div>
                    <div className="h-4 bg-muted rounded-full overflow-hidden">
                      <div
                        className="h-full bg-primary rounded-full"
                        style={{ width: `${row.f1 * 100}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Walk-Forward Validation */}
          {activeTab === 'walkforward' && (
            <div>
              <h3 className="font-semibold mb-4">Walk-Forward Validation Results</h3>
              <table className="w-full text-sm mb-6">
                <thead className="bg-muted/30">
                  <tr>
                    <th className="px-4 py-2 text-left">Fold</th>
                    <th className="px-4 py-2 text-right">Train Accuracy</th>
                    <th className="px-4 py-2 text-right">Test Accuracy</th>
                    <th className="px-4 py-2 text-right">Overfit Gap</th>
                  </tr>
                </thead>
                <tbody>
                  {WALK_FORWARD_RESULTS.map((row) => (
                    <tr key={row.fold} className="border-b border-border">
                      <td className="px-4 py-2">Fold {row.fold}</td>
                      <td className="px-4 py-2 text-right font-mono">{(row.trainAccuracy * 100).toFixed(1)}%</td>
                      <td className="px-4 py-2 text-right font-mono">{(row.testAccuracy * 100).toFixed(1)}%</td>
                      <td className="px-4 py-2 text-right font-mono text-yellow-500">
                        {((row.trainAccuracy - row.testAccuracy) * 100).toFixed(1)}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* Visual Chart */}
              <div className="h-48 flex items-end gap-2">
                {WALK_FORWARD_RESULTS.map((row) => (
                  <div key={row.fold} className="flex-1 flex flex-col items-center gap-1">
                    <div className="w-full flex gap-1 items-end h-40">
                      <div
                        className="flex-1 bg-blue-500 rounded-t"
                        style={{ height: `${row.trainAccuracy * 100}%` }}
                        title="Train"
                      />
                      <div
                        className="flex-1 bg-green-500 rounded-t"
                        style={{ height: `${row.testAccuracy * 100}%` }}
                        title="Test"
                      />
                    </div>
                    <span className="text-xs text-muted-foreground">F{row.fold}</span>
                  </div>
                ))}
              </div>
              <div className="flex items-center justify-center gap-4 mt-4">
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded bg-blue-500" />
                  <span className="text-sm text-muted-foreground">Train</span>
                </div>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded bg-green-500" />
                  <span className="text-sm text-muted-foreground">Test</span>
                </div>
              </div>
            </div>
          )}

          {/* Regime Distribution */}
          {activeTab === 'regime' && (
            <div>
              <h3 className="font-semibold mb-4">Regime Distribution</h3>
              <div className="grid grid-cols-2 gap-6">
                <div>
                  <h4 className="text-sm font-medium mb-3">Training Data</h4>
                  <div className="space-y-2">
                    {[
                      { regime: 'TRENDING_UP', pct: 0.27, color: 'bg-green-500' },
                      { regime: 'TRENDING_DOWN', pct: 0.23, color: 'bg-red-500' },
                      { regime: 'RANGE_BOUND', pct: 0.32, color: 'bg-yellow-500' },
                      { regime: 'VOLATILE', pct: 0.18, color: 'bg-orange-500' },
                    ].map((item) => (
                      <div key={item.regime}>
                        <div className="flex justify-between text-sm mb-1">
                          <span>{item.regime}</span>
                          <span>{(item.pct * 100).toFixed(0)}%</span>
                        </div>
                        <div className="h-3 bg-muted rounded-full overflow-hidden">
                          <div
                            className={cn('h-full rounded-full', item.color)}
                            style={{ width: `${item.pct * 100}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
                <div>
                  <h4 className="text-sm font-medium mb-3">Predictions (Last 30d)</h4>
                  <div className="space-y-2">
                    {[
                      { regime: 'TRENDING_UP', pct: 0.31, color: 'bg-green-500' },
                      { regime: 'TRENDING_DOWN', pct: 0.19, color: 'bg-red-500' },
                      { regime: 'RANGE_BOUND', pct: 0.35, color: 'bg-yellow-500' },
                      { regime: 'VOLATILE', pct: 0.15, color: 'bg-orange-500' },
                    ].map((item) => (
                      <div key={item.regime}>
                        <div className="flex justify-between text-sm mb-1">
                          <span>{item.regime}</span>
                          <span>{(item.pct * 100).toFixed(0)}%</span>
                        </div>
                        <div className="h-3 bg-muted rounded-full overflow-hidden">
                          <div
                            className={cn('h-full rounded-full', item.color)}
                            style={{ width: `${item.pct * 100}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

