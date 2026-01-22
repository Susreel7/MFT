'use client';

import { useState } from 'react';
import { cn, getRelativeTime } from '@/lib/utils';
import { ChevronRight, ChevronDown, CheckCircle2, XCircle, Circle, Clock } from 'lucide-react';

interface TestCase {
  id: string;
  name: string;
  status: 'passed' | 'failed' | 'skipped' | 'not_run';
  duration?: number;
}

interface TestSuite {
  id: string;
  name: string;
  tests: TestCase[];
  status: 'passed' | 'failed' | 'partial' | 'not_run';
  lastRun?: string;
  duration?: number;
  selected?: boolean;
}

interface TestSuiteListProps {
  suites?: TestSuite[];
  onSelect?: (suiteId: string, selected: boolean) => void;
  onSelectTest?: (suiteId: string, testId: string, selected: boolean) => void;
  selectedSuites?: string[];
}

const STATUS_CONFIG = {
  passed: { icon: CheckCircle2, color: 'text-green-500', label: 'All Pass' },
  failed: { icon: XCircle, color: 'text-red-500', label: 'Failed' },
  partial: { icon: CheckCircle2, color: 'text-yellow-500', label: 'Partial' },
  not_run: { icon: Circle, color: 'text-muted-foreground', label: 'Not Run' },
  skipped: { icon: Circle, color: 'text-muted-foreground', label: 'Skipped' },
};

const DEFAULT_SUITES: TestSuite[] = [
  {
    id: 'unit',
    name: 'Unit Tests',
    status: 'passed',
    lastRun: new Date(Date.now() - 3600000).toISOString(),
    duration: 12.5,
    tests: [
      { id: 'u1', name: 'test_feature_calculation', status: 'passed', duration: 0.5 },
      { id: 'u2', name: 'test_prediction_model', status: 'passed', duration: 1.2 },
      { id: 'u3', name: 'test_risk_limits', status: 'passed', duration: 0.3 },
      { id: 'u4', name: 'test_order_validation', status: 'passed', duration: 0.8 },
    ],
  },
  {
    id: 'integration',
    name: 'Integration Tests',
    status: 'passed',
    lastRun: new Date(Date.now() - 7200000).toISOString(),
    duration: 25.3,
    tests: [
      { id: 'i1', name: 'test_gateway_connection', status: 'passed', duration: 3.2 },
      { id: 'i2', name: 'test_database_operations', status: 'passed', duration: 5.1 },
      { id: 'i3', name: 'test_websocket_streaming', status: 'passed', duration: 8.5 },
    ],
  },
  {
    id: 'strategy',
    name: 'Strategy Tests',
    status: 'failed',
    lastRun: new Date(Date.now() - 1800000).toISOString(),
    duration: 18.7,
    tests: [
      { id: 's1', name: 'test_momentum_strategy_entry_conditions', status: 'failed', duration: 2.3 },
      { id: 's2', name: 'test_range_strategy_iv_threshold', status: 'failed', duration: 1.8 },
      { id: 's3', name: 'test_regime_strategy_signals', status: 'passed', duration: 4.5 },
      { id: 's4', name: 'test_exit_conditions', status: 'passed', duration: 3.2 },
    ],
  },
  {
    id: 'api',
    name: 'API Tests',
    status: 'passed',
    lastRun: new Date(Date.now() - 5400000).toISOString(),
    duration: 35.2,
    tests: [
      { id: 'a1', name: 'test_rest_endpoints', status: 'passed', duration: 12.5 },
      { id: 'a2', name: 'test_authentication', status: 'passed', duration: 8.3 },
      { id: 'a3', name: 'test_rate_limiting', status: 'passed', duration: 5.1 },
    ],
  },
  {
    id: 'performance',
    name: 'Performance Tests',
    status: 'not_run',
    tests: [
      { id: 'p1', name: 'test_tick_processing_latency', status: 'not_run' },
      { id: 'p2', name: 'test_feature_calculation_throughput', status: 'not_run' },
      { id: 'p3', name: 'test_concurrent_orders', status: 'not_run' },
    ],
  },
];

export function TestSuiteList({
  suites = DEFAULT_SUITES,
  onSelect,
  selectedSuites = [],
}: TestSuiteListProps) {
  const [expandedSuites, setExpandedSuites] = useState<string[]>([]);
  const [localSelected, setLocalSelected] = useState<string[]>(selectedSuites);

  const toggleExpand = (suiteId: string) => {
    setExpandedSuites((prev) =>
      prev.includes(suiteId) ? prev.filter((id) => id !== suiteId) : [...prev, suiteId]
    );
  };

  const toggleSelect = (suiteId: string) => {
    const newSelected = localSelected.includes(suiteId)
      ? localSelected.filter((id) => id !== suiteId)
      : [...localSelected, suiteId];
    setLocalSelected(newSelected);
    onSelect?.(suiteId, !localSelected.includes(suiteId));
  };

  const getTestCounts = (suite: TestSuite) => {
    const passed = suite.tests.filter((t) => t.status === 'passed').length;
    const failed = suite.tests.filter((t) => t.status === 'failed').length;
    return { passed, failed, total: suite.tests.length };
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Test Suites</h3>
      </div>

      <div className="divide-y divide-border/50">
        {suites.map((suite) => {
          const config = STATUS_CONFIG[suite.status];
          const Icon = config.icon;
          const isExpanded = expandedSuites.includes(suite.id);
          const isSelected = localSelected.includes(suite.id);
          const counts = getTestCounts(suite);

          return (
            <div key={suite.id}>
              {/* Suite Row */}
              <div className="flex items-center gap-3 px-4 py-3 hover:bg-muted/30 transition-colors">
                <input
                  type="checkbox"
                  checked={isSelected}
                  onChange={() => toggleSelect(suite.id)}
                  className="rounded border-border"
                />
                <button
                  onClick={() => toggleExpand(suite.id)}
                  className="p-1 hover:bg-muted rounded"
                >
                  {isExpanded ? (
                    <ChevronDown className="w-4 h-4 text-muted-foreground" />
                  ) : (
                    <ChevronRight className="w-4 h-4 text-muted-foreground" />
                  )}
                </button>
                <div className="flex-1">
                  <span className="font-medium">{suite.name}</span>
                </div>
                <span className="text-sm text-muted-foreground">
                  {counts.total} tests
                </span>
                <span className={cn('flex items-center gap-1 text-sm', config.color)}>
                  <Icon className="w-4 h-4" />
                  {suite.status === 'failed' ? `${counts.failed} Failed` : config.label}
                </span>
              </div>

              {/* Tests List */}
              {isExpanded && (
                <div className="bg-muted/20 px-4 pb-3">
                  {suite.lastRun && (
                    <div className="text-xs text-muted-foreground mb-2 flex items-center gap-4 pl-10">
                      <span>Last run: {getRelativeTime(suite.lastRun)}</span>
                      {suite.duration && (
                        <span className="flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {suite.duration.toFixed(1)}s
                        </span>
                      )}
                    </div>
                  )}
                  <div className="space-y-1 pl-10">
                    {suite.tests.map((test) => {
                      const testConfig = STATUS_CONFIG[test.status];
                      const TestIcon = testConfig.icon;
                      return (
                        <div
                          key={test.id}
                          className={cn(
                            'flex items-center justify-between py-1.5 px-3 rounded text-sm',
                            test.status === 'failed' && 'bg-red-500/10'
                          )}
                        >
                          <div className="flex items-center gap-2">
                            <TestIcon className={cn('w-4 h-4', testConfig.color)} />
                            <span className={test.status === 'failed' ? 'text-red-500' : ''}>
                              {test.name}
                            </span>
                          </div>
                          {test.duration && (
                            <span className="text-xs text-muted-foreground font-mono">
                              {test.duration.toFixed(2)}s
                            </span>
                          )}
                        </div>
                      );
                    })}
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

