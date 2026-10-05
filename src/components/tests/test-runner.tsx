'use client';

import { useState, useEffect } from 'react';
import { cn } from '@/lib/utils';
import { Play, Square, Loader2, Terminal, CheckCircle2, XCircle, Clock } from 'lucide-react';

interface TestRunnerProps {
  selectedSuites?: string[];
  onRunComplete?: (results: any) => void;
  onStop?: () => void;
}

interface RunningTest {
  name: string;
  status: 'running' | 'passed' | 'failed';
}

export function TestRunner({ selectedSuites = [], onRunComplete, onStop }: TestRunnerProps) {
  const [isRunning, setIsRunning] = useState(false);
  const [progress, setProgress] = useState(0);
  const [currentTest, setCurrentTest] = useState<RunningTest | null>(null);
  const [output, setOutput] = useState<string[]>([]);
  const [parallel, setParallel] = useState(false);
  const [startTime, setStartTime] = useState<number | null>(null);
  const [elapsedTime, setElapsedTime] = useState(0);

  // Simulated test names for demo
  const testNames = [
    'test_feature_calculation',
    'test_prediction_model',
    'test_risk_limits',
    'test_order_validation',
    'test_gateway_connection',
    'test_momentum_strategy_entry_conditions',
    'test_range_strategy_iv_threshold',
    'test_regime_strategy_signals',
  ];

  // Timer for elapsed time
  useEffect(() => {
    let interval: NodeJS.Timeout;
    if (isRunning && startTime) {
      interval = setInterval(() => {
        setElapsedTime(Math.floor((Date.now() - startTime) / 1000));
      }, 1000);
    }
    return () => clearInterval(interval);
  }, [isRunning, startTime]);

  const runTests = async () => {
    setIsRunning(true);
    setProgress(0);
    setOutput([]);
    setStartTime(Date.now());
    setElapsedTime(0);

    addOutput('===== MFT Test Runner =====');
    addOutput(`Running ${selectedSuites.length > 0 ? selectedSuites.join(', ') : 'all'} tests...`);
    addOutput(parallel ? 'Mode: Parallel execution' : 'Mode: Sequential execution');
    addOutput('');

    const totalTests = testNames.length;
    let passed = 0;
    let failed = 0;

    for (let i = 0; i < totalTests; i++) {
      const testName = testNames[i];
      setCurrentTest({ name: testName, status: 'running' });
      addOutput(`Running ${testName}...`);

      await new Promise((r) => setTimeout(r, 300 + Math.random() * 500));

      const testPassed = Math.random() > 0.2;
      if (testPassed) {
        passed++;
        setCurrentTest({ name: testName, status: 'passed' });
        addOutput(`  ✓ ${testName} (${(Math.random() * 2).toFixed(2)}s)`);
      } else {
        failed++;
        setCurrentTest({ name: testName, status: 'failed' });
        addOutput(`  ✗ ${testName}`);
        addOutput(`    AssertionError: Expected value to match`);
      }

      setProgress(((i + 1) / totalTests) * 100);
    }

    addOutput('');
    addOutput('===== Test Summary =====');
    addOutput(`Total: ${totalTests} | Passed: ${passed} | Failed: ${failed}`);
    addOutput(`Duration: ${elapsedTime}s`);

    setIsRunning(false);
    setCurrentTest(null);
    onRunComplete?.({ total: totalTests, passed, failed });
  };

  const stopTests = () => {
    setIsRunning(false);
    setCurrentTest(null);
    addOutput('');
    addOutput('===== Tests Stopped =====');
    onStop?.();
  };

  const addOutput = (line: string) => {
    setOutput((prev) => [...prev, line]);
  };

  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return mins > 0 ? `${mins}m ${secs}s` : `${secs}s`;
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold flex items-center gap-2">
          <Terminal className="w-5 h-5 text-muted-foreground" />
          Test Runner
        </h3>
        <div className="flex items-center gap-4">
          {isRunning && (
            <span className="text-sm text-muted-foreground flex items-center gap-1">
              <Clock className="w-4 h-4" />
              {formatTime(elapsedTime)}
            </span>
          )}
        </div>
      </div>

      {/* Controls */}
      <div className="px-4 py-3 border-b border-border flex items-center justify-between">
        <div className="flex items-center gap-4">
          {!isRunning ? (
            <button
              onClick={runTests}
              disabled={selectedSuites.length === 0}
              className={cn(
                'px-4 py-2 rounded flex items-center gap-2 font-medium',
                selectedSuites.length === 0
                  ? 'bg-muted text-muted-foreground cursor-not-allowed'
                  : 'bg-green-500 text-white hover:bg-green-600'
              )}
            >
              <Play className="w-4 h-4" />
              Run Selected
            </button>
          ) : (
            <button
              onClick={stopTests}
              className="px-4 py-2 bg-red-500 text-white rounded flex items-center gap-2 font-medium hover:bg-red-600"
            >
              <Square className="w-4 h-4" />
              Stop
            </button>
          )}

          <label className="flex items-center gap-2 text-sm cursor-pointer">
            <input
              type="checkbox"
              checked={parallel}
              onChange={(e) => setParallel(e.target.checked)}
              disabled={isRunning}
              className="rounded border-border"
            />
            Parallel execution
          </label>
        </div>

        {selectedSuites.length > 0 && (
          <span className="text-sm text-muted-foreground">
            {selectedSuites.length} suite(s) selected
          </span>
        )}
      </div>

      {/* Progress */}
      {isRunning && (
        <div className="px-4 py-3 border-b border-border">
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm text-muted-foreground">Progress</span>
            <span className="text-sm font-mono">{progress.toFixed(0)}%</span>
          </div>
          <div className="h-2 bg-muted rounded-full overflow-hidden">
            <div
              className="h-full bg-primary rounded-full transition-all"
              style={{ width: `${progress}%` }}
            />
          </div>
          {currentTest && (
            <div className="mt-2 flex items-center gap-2 text-sm">
              {currentTest.status === 'running' ? (
                <Loader2 className="w-4 h-4 animate-spin text-primary" />
              ) : currentTest.status === 'passed' ? (
                <CheckCircle2 className="w-4 h-4 text-green-500" />
              ) : (
                <XCircle className="w-4 h-4 text-red-500" />
              )}
              <span className="font-mono text-muted-foreground">{currentTest.name}</span>
            </div>
          )}
        </div>
      )}

      {/* Output */}
      <div className="bg-black/30 font-mono text-xs p-4 max-h-64 overflow-y-auto">
        {output.length === 0 ? (
          <span className="text-muted-foreground">
            Select test suites and click &quot;Run Selected&quot; to start
          </span>
        ) : (
          output.map((line, i) => (
            <div
              key={i}
              className={cn(
                line.startsWith('  ✓') ? 'text-green-400' :
                line.startsWith('  ✗') ? 'text-red-400' :
                line.startsWith('    ') ? 'text-red-300' :
                'text-gray-300'
              )}
            >
              {line || '\u00A0'}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

