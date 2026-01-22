'use client';

import { cn } from '@/lib/utils';
import { CheckCircle2, XCircle, Clock, AlertTriangle, ChevronDown, ChevronRight, Code2, Bug } from 'lucide-react';
import { useState } from 'react';

interface FailedTest {
  name: string;
  file: string;
  line: number;
  expected?: string;
  actual?: string;
  error: string;
  stackTrace?: string;
}

interface TestResultsProps {
  total?: number;
  passed?: number;
  failed?: number;
  skipped?: number;
  duration?: number;
  failedTests?: FailedTest[];
  onViewTest?: (testName: string) => void;
  onDebugTest?: (testName: string) => void;
  onSkipTest?: (testName: string) => void;
}

const DEFAULT_FAILED_TESTS: FailedTest[] = [
  {
    name: 'test_momentum_strategy_entry_conditions',
    file: 'tests/strategies/test_momentum.py',
    line: 45,
    expected: 'momentum > 0.1',
    actual: '0.08',
    error: 'AssertionError: Expected momentum > 0.1, got 0.08',
    stackTrace: `Traceback (most recent call last):
  File "tests/strategies/test_momentum.py", line 45, in test_momentum_strategy_entry_conditions
    assert momentum > 0.1, f"Expected momentum > 0.1, got {momentum}"
AssertionError: Expected momentum > 0.1, got 0.08`,
  },
  {
    name: 'test_range_strategy_iv_threshold',
    file: 'tests/strategies/test_range.py',
    line: 78,
    expected: 'iv_rank >= 40',
    actual: '38',
    error: 'AssertionError: IV rank 38 below threshold 40',
    stackTrace: `Traceback (most recent call last):
  File "tests/strategies/test_range.py", line 78, in test_range_strategy_iv_threshold
    assert iv_rank >= 40, f"IV rank {iv_rank} below threshold 40"
AssertionError: IV rank 38 below threshold 40`,
  },
];

export function TestResults({
  total = 330,
  passed = 328,
  failed = 2,
  skipped = 0,
  duration = 45.2,
  failedTests = DEFAULT_FAILED_TESTS,
  onViewTest,
  onDebugTest,
  onSkipTest,
}: TestResultsProps) {
  const [expandedTests, setExpandedTests] = useState<string[]>([]);

  const toggleExpand = (testName: string) => {
    setExpandedTests((prev) =>
      prev.includes(testName) ? prev.filter((t) => t !== testName) : [...prev, testName]
    );
  };

  const passRate = total > 0 ? ((passed / total) * 100).toFixed(1) : '0.0';

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Test Results</h3>
      </div>

      {/* Summary Stats */}
      <div className="p-4 border-b border-border">
        <div className="grid grid-cols-5 gap-4 text-center">
          <div>
            <p className="text-2xl font-bold">{total}</p>
            <p className="text-xs text-muted-foreground">Total</p>
          </div>
          <div>
            <p className="text-2xl font-bold text-green-500">{passed}</p>
            <p className="text-xs text-muted-foreground">Passed</p>
          </div>
          <div>
            <p className={cn('text-2xl font-bold', failed > 0 ? 'text-red-500' : 'text-muted-foreground')}>{failed}</p>
            <p className="text-xs text-muted-foreground">Failed</p>
          </div>
          <div>
            <p className={cn('text-2xl font-bold', skipped > 0 ? 'text-yellow-500' : 'text-muted-foreground')}>{skipped}</p>
            <p className="text-xs text-muted-foreground">Skipped</p>
          </div>
          <div>
            <p className="text-2xl font-bold font-mono">{duration.toFixed(1)}s</p>
            <p className="text-xs text-muted-foreground">Duration</p>
          </div>
        </div>

        {/* Pass Rate Bar */}
        <div className="mt-4">
          <div className="flex items-center justify-between mb-1">
            <span className="text-sm text-muted-foreground">Pass Rate</span>
            <span className={cn(
              'text-sm font-medium',
              Number(passRate) >= 95 ? 'text-green-500' : Number(passRate) >= 80 ? 'text-yellow-500' : 'text-red-500'
            )}>
              {passRate}%
            </span>
          </div>
          <div className="h-2 bg-muted rounded-full overflow-hidden flex">
            <div
              className="h-full bg-green-500"
              style={{ width: `${(passed / total) * 100}%` }}
            />
            <div
              className="h-full bg-red-500"
              style={{ width: `${(failed / total) * 100}%` }}
            />
            <div
              className="h-full bg-yellow-500"
              style={{ width: `${(skipped / total) * 100}%` }}
            />
          </div>
        </div>
      </div>

      {/* Failed Tests */}
      {failedTests.length > 0 && (
        <div className="p-4">
          <h4 className="text-sm font-medium text-red-500 mb-3 flex items-center gap-2">
            <XCircle className="w-4 h-4" />
            Failed Tests ({failedTests.length})
          </h4>

          <div className="space-y-3">
            {failedTests.map((test) => {
              const isExpanded = expandedTests.includes(test.name);
              return (
                <div key={test.name} className="border border-red-500/30 rounded-lg overflow-hidden">
                  {/* Test Header */}
                  <button
                    onClick={() => toggleExpand(test.name)}
                    className="w-full px-4 py-3 bg-red-500/10 flex items-center gap-3 hover:bg-red-500/15 transition-colors"
                  >
                    {isExpanded ? (
                      <ChevronDown className="w-4 h-4 text-red-500" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-red-500" />
                    )}
                    <XCircle className="w-4 h-4 text-red-500" />
                    <span className="font-mono text-sm flex-1 text-left">{test.name}</span>
                  </button>

                  {/* Test Details */}
                  {isExpanded && (
                    <div className="p-4 space-y-3">
                      {/* Error Message */}
                      <div className="p-3 bg-red-500/10 rounded text-sm text-red-400">
                        {test.error}
                      </div>

                      {/* Expected vs Actual */}
                      {test.expected && test.actual && (
                        <div className="grid grid-cols-2 gap-4">
                          <div>
                            <p className="text-xs text-muted-foreground mb-1">Expected</p>
                            <code className="text-sm text-green-400 bg-green-500/10 px-2 py-1 rounded">
                              {test.expected}
                            </code>
                          </div>
                          <div>
                            <p className="text-xs text-muted-foreground mb-1">Actual</p>
                            <code className="text-sm text-red-400 bg-red-500/10 px-2 py-1 rounded">
                              {test.actual}
                            </code>
                          </div>
                        </div>
                      )}

                      {/* File Location */}
                      <div className="text-sm">
                        <span className="text-muted-foreground">File: </span>
                        <code className="text-primary">{test.file}:{test.line}</code>
                      </div>

                      {/* Stack Trace */}
                      {test.stackTrace && (
                        <div>
                          <p className="text-xs text-muted-foreground mb-1">Stack Trace</p>
                          <pre className="text-xs bg-black/30 p-3 rounded overflow-x-auto text-gray-400 font-mono">
                            {test.stackTrace}
                          </pre>
                        </div>
                      )}

                      {/* Actions */}
                      <div className="flex items-center gap-2 pt-2">
                        <button
                          onClick={() => onViewTest?.(test.name)}
                          className="px-3 py-1.5 text-xs bg-muted hover:bg-muted/80 rounded flex items-center gap-1"
                        >
                          <Code2 className="w-3 h-3" />
                          View
                        </button>
                        <button
                          onClick={() => onDebugTest?.(test.name)}
                          className="px-3 py-1.5 text-xs bg-primary/10 text-primary hover:bg-primary/20 rounded flex items-center gap-1"
                        >
                          <Bug className="w-3 h-3" />
                          Debug
                        </button>
                        <button
                          onClick={() => onSkipTest?.(test.name)}
                          className="px-3 py-1.5 text-xs bg-yellow-500/10 text-yellow-500 hover:bg-yellow-500/20 rounded flex items-center gap-1"
                        >
                          <AlertTriangle className="w-3 h-3" />
                          Skip
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

