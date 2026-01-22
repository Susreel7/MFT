'use client';

import { cn, getRelativeTime, formatDateTime } from '@/lib/utils';
import { History, CheckCircle2, XCircle, AlertTriangle, Clock, TrendingUp, TrendingDown, RefreshCw } from 'lucide-react';

interface TestRun {
  id: string;
  timestamp: string;
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  duration: number;
  trigger: 'manual' | 'ci' | 'scheduled';
  branch?: string;
  commit?: string;
}

interface FlakyTest {
  name: string;
  failureRate: number;
  recentResults: ('passed' | 'failed')[];
}

interface TestHistoryProps {
  runs?: TestRun[];
  flakyTests?: FlakyTest[];
  onRerun?: (runId: string) => void;
}

const DEFAULT_RUNS: TestRun[] = [
  { id: '1', timestamp: new Date(Date.now() - 1800000).toISOString(), total: 330, passed: 328, failed: 2, skipped: 0, duration: 45.2, trigger: 'manual', branch: 'main' },
  { id: '2', timestamp: new Date(Date.now() - 7200000).toISOString(), total: 330, passed: 330, failed: 0, skipped: 0, duration: 44.8, trigger: 'ci', branch: 'main', commit: 'abc123' },
  { id: '3', timestamp: new Date(Date.now() - 14400000).toISOString(), total: 328, passed: 325, failed: 3, skipped: 0, duration: 48.1, trigger: 'ci', branch: 'feature/ml-improvements', commit: 'def456' },
  { id: '4', timestamp: new Date(Date.now() - 28800000).toISOString(), total: 325, passed: 320, failed: 5, skipped: 0, duration: 52.3, trigger: 'scheduled' },
  { id: '5', timestamp: new Date(Date.now() - 43200000).toISOString(), total: 325, passed: 325, failed: 0, skipped: 0, duration: 43.5, trigger: 'ci', branch: 'main', commit: 'ghi789' },
];

const DEFAULT_FLAKY_TESTS: FlakyTest[] = [
  { name: 'test_websocket_reconnection', failureRate: 0.15, recentResults: ['passed', 'passed', 'failed', 'passed', 'failed', 'passed', 'passed', 'passed', 'failed', 'passed'] },
  { name: 'test_concurrent_order_submission', failureRate: 0.08, recentResults: ['passed', 'passed', 'passed', 'passed', 'failed', 'passed', 'passed', 'passed', 'passed', 'passed'] },
];

const TRIGGER_CONFIG = {
  manual: { label: 'Manual', color: 'text-blue-500', bg: 'bg-blue-500/10' },
  ci: { label: 'CI', color: 'text-purple-500', bg: 'bg-purple-500/10' },
  scheduled: { label: 'Scheduled', color: 'text-orange-500', bg: 'bg-orange-500/10' },
};

export function TestHistory({
  runs = DEFAULT_RUNS,
  flakyTests = DEFAULT_FLAKY_TESTS,
  onRerun,
}: TestHistoryProps) {
  // Calculate pass rate trend
  const passRates = runs.map((run) => (run.passed / run.total) * 100);
  const avgPassRate = passRates.reduce((a, b) => a + b, 0) / passRates.length;
  const latestPassRate = passRates[0] || 0;
  const passRateTrend = latestPassRate - avgPassRate;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold flex items-center gap-2">
          <History className="w-5 h-5 text-muted-foreground" />
          Test History
        </h3>
        <div className={cn(
          'flex items-center gap-1 text-sm',
          passRateTrend >= 0 ? 'text-green-500' : 'text-red-500'
        )}>
          {passRateTrend >= 0 ? <TrendingUp className="w-4 h-4" /> : <TrendingDown className="w-4 h-4" />}
          {passRateTrend >= 0 ? '+' : ''}{passRateTrend.toFixed(1)}% avg
        </div>
      </div>

      {/* Pass Rate Trend Mini Chart */}
      <div className="px-4 py-3 border-b border-border">
        <p className="text-xs text-muted-foreground mb-2">Pass Rate Trend (Last {runs.length} runs)</p>
        <div className="h-8 flex items-end gap-1">
          {[...runs].reverse().map((run, i) => {
            const passRate = (run.passed / run.total) * 100;
            const height = ((passRate - 90) / 10) * 100; // Scale from 90-100%
            return (
              <div
                key={run.id}
                className={cn(
                  'flex-1 rounded-t transition-all',
                  passRate === 100 ? 'bg-green-500' : passRate >= 95 ? 'bg-yellow-500' : 'bg-red-500'
                )}
                style={{ height: `${Math.max(height, 10)}%` }}
                title={`${formatDateTime(run.timestamp)}: ${passRate.toFixed(1)}%`}
              />
            );
          })}
        </div>
      </div>

      {/* Flaky Tests */}
      {flakyTests.length > 0 && (
        <div className="px-4 py-3 border-b border-border bg-yellow-500/5">
          <h4 className="text-sm font-medium text-yellow-500 mb-3 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4" />
            Flaky Tests Detected
          </h4>
          <div className="space-y-2">
            {flakyTests.map((test) => (
              <div key={test.name} className="flex items-center justify-between">
                <div>
                  <p className="font-mono text-sm">{test.name}</p>
                  <p className="text-xs text-muted-foreground">
                    Failure rate: {(test.failureRate * 100).toFixed(0)}%
                  </p>
                </div>
                <div className="flex gap-0.5">
                  {test.recentResults.map((result, i) => (
                    <div
                      key={i}
                      className={cn(
                        'w-2 h-4 rounded-sm',
                        result === 'passed' ? 'bg-green-500' : 'bg-red-500'
                      )}
                      title={result}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Historical Runs */}
      <div className="divide-y divide-border/50">
        {runs.map((run) => {
          const passRate = (run.passed / run.total) * 100;
          const triggerConfig = TRIGGER_CONFIG[run.trigger];

          return (
            <div key={run.id} className="px-4 py-3 hover:bg-muted/30 transition-colors">
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-3">
                  {run.failed === 0 ? (
                    <CheckCircle2 className="w-5 h-5 text-green-500" />
                  ) : (
                    <XCircle className="w-5 h-5 text-red-500" />
                  )}
                  <div>
                    <p className="text-sm font-medium">
                      {run.passed}/{run.total} passed
                      {run.failed > 0 && (
                        <span className="text-red-500 ml-2">({run.failed} failed)</span>
                      )}
                    </p>
                    <div className="flex items-center gap-2 text-xs text-muted-foreground">
                      <span>{getRelativeTime(run.timestamp)}</span>
                      {run.branch && <span>• {run.branch}</span>}
                      {run.commit && <span>• {run.commit.substring(0, 7)}</span>}
                    </div>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <span className={cn(
                    'px-2 py-0.5 rounded text-xs font-medium',
                    triggerConfig.bg,
                    triggerConfig.color
                  )}>
                    {triggerConfig.label}
                  </span>
                  <span className="text-sm text-muted-foreground flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    {run.duration.toFixed(1)}s
                  </span>
                  <button
                    onClick={() => onRerun?.(run.id)}
                    className="p-1.5 hover:bg-muted rounded transition-colors"
                    title="Rerun"
                  >
                    <RefreshCw className="w-4 h-4 text-muted-foreground" />
                  </button>
                </div>
              </div>

              {/* Mini Progress Bar */}
              <div className="h-1.5 bg-muted rounded-full overflow-hidden flex">
                <div
                  className="h-full bg-green-500"
                  style={{ width: `${(run.passed / run.total) * 100}%` }}
                />
                <div
                  className="h-full bg-red-500"
                  style={{ width: `${(run.failed / run.total) * 100}%` }}
                />
                <div
                  className="h-full bg-yellow-500"
                  style={{ width: `${(run.skipped / run.total) * 100}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

