'use client';

import { useState, Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { BacktestForm } from '@/components/backtest/backtest-form';
import { EquityCurve } from '@/components/backtest/equity-curve';
import { MetricsPanel } from '@/components/backtest/metrics-panel';
import { TradeLog } from '@/components/backtest/trade-log';
import { MonthlyReturns } from '@/components/backtest/monthly-returns';
import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import {
  FlaskConical,
  TrendingUp,
  Target,
  BarChart3,
  Download,
  Share2,
  RotateCcw,
  CheckCircle,
  XCircle,
  Clock,
  Loader2,
} from 'lucide-react';

interface BacktestRun {
  id: string;
  status: 'completed' | 'running' | 'failed';
  strategy: string;
  winRate: number;
  totalReturn: number;
  date: string;
}

// Sample recent runs
const RECENT_RUNS: BacktestRun[] = [
  { id: '1', status: 'completed', strategy: 'Long Straddle', winRate: 0.98, totalReturn: 75090, date: '2026-01-16' },
  { id: '2', status: 'completed', strategy: 'Iron Condor', winRate: 0.62, totalReturn: 12500, date: '2026-01-15' },
  { id: '3', status: 'failed', strategy: 'Momentum', winRate: 0.35, totalReturn: -25000, date: '2026-01-14' },
  { id: '4', status: 'completed', strategy: 'Range Trading', winRate: 0.55, totalReturn: 8200, date: '2026-01-13' },
];

function BacktestContent() {
  const searchParams = useSearchParams();
  const preselectedStrategy = searchParams.get('strategy');

  const [isRunning, setIsRunning] = useState(false);
  const [progress, setProgress] = useState(0);
  const [hasResults, setHasResults] = useState(true); // Show sample results initially
  const [selectedRun, setSelectedRun] = useState<string | null>('1');
  const [activeTab, setActiveTab] = useState<'overview' | 'trades' | 'monthly'>('overview');

  const handleRunBacktest = async (config: any) => {
    setIsRunning(true);
    setProgress(0);

    // Simulate backtest progress
    const interval = setInterval(() => {
      setProgress((p) => {
        if (p >= 1) {
          clearInterval(interval);
          setIsRunning(false);
          setHasResults(true);
          return 1;
        }
        return p + 0.05;
      });
    }, 200);
  };

  const tabs = [
    { id: 'overview', label: 'Overview' },
    { id: 'trades', label: 'Trade Log' },
    { id: 'monthly', label: 'Monthly Returns' },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Backtesting Engine</h1>
          <p className="text-muted-foreground">Test strategies on historical data</p>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column - Form & Recent Runs */}
        <div className="space-y-6">
          {/* Backtest Form */}
          <BacktestForm
            onSubmit={handleRunBacktest}
            isRunning={isRunning}
            progress={progress}
          />

          {/* Recent Runs */}
          <div className="bg-card rounded-lg border border-border overflow-hidden">
            <div className="px-4 py-3 border-b border-border bg-muted/30">
              <h3 className="font-semibold">Recent Runs</h3>
            </div>
            <div className="divide-y divide-border">
              {RECENT_RUNS.map((run) => (
                <button
                  key={run.id}
                  onClick={() => setSelectedRun(run.id)}
                  className={cn(
                    'w-full p-3 text-left transition-colors',
                    selectedRun === run.id ? 'bg-primary/10' : 'hover:bg-muted/50'
                  )}
                >
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-medium text-sm">{run.strategy}</span>
                    {run.status === 'completed' && <CheckCircle className="w-4 h-4 text-green-500" />}
                    {run.status === 'failed' && <XCircle className="w-4 h-4 text-red-500" />}
                    {run.status === 'running' && <Clock className="w-4 h-4 text-yellow-500 animate-pulse" />}
                  </div>
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-muted-foreground">{run.date}</span>
                    <div className="flex items-center gap-2">
                      <span>{formatPercent(run.winRate)} WR</span>
                      <span
                        className={cn(
                          'font-mono font-bold',
                          run.totalReturn >= 0 ? 'text-green-500' : 'text-red-500'
                        )}
                      >
                        {formatCurrency(run.totalReturn, { showSign: true, compact: true })}
                      </span>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right Column - Results */}
        <div className="lg:col-span-2 space-y-6">
          {hasResults ? (
            <>
              {/* Results Header */}
              <div className="bg-card rounded-lg border border-border p-4">
                <div className="flex items-center justify-between mb-4">
                  <div>
                    <p className="text-sm text-muted-foreground">Backtest Results</p>
                    <h2 className="text-lg font-bold">Run #20260114_181502</h2>
                  </div>
                  <div className="flex items-center gap-2">
                    <button className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted">
                      <Download className="w-4 h-4" />
                      Download
                    </button>
                    <button className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted">
                      <Share2 className="w-4 h-4" />
                      Share
                    </button>
                    <button
                      onClick={() => handleRunBacktest({})}
                      className="flex items-center gap-1.5 px-3 py-1.5 text-sm bg-primary text-primary-foreground rounded-lg hover:bg-primary/90"
                    >
                      <RotateCcw className="w-4 h-4" />
                      Run Again
                    </button>
                  </div>
                </div>

                {/* Key Metrics Summary */}
                <div className="grid grid-cols-4 gap-4">
                  <div className="p-3 rounded-lg bg-muted/30">
                    <div className="flex items-center gap-2 text-muted-foreground mb-1">
                      <TrendingUp className="w-4 h-4" />
                      <span className="text-xs">Total P&L</span>
                    </div>
                    <p className="text-xl font-bold font-mono text-green-500">+₹75,090</p>
                    <p className="text-xs text-green-500">+37.55%</p>
                  </div>
                  <div className="p-3 rounded-lg bg-muted/30">
                    <div className="flex items-center gap-2 text-muted-foreground mb-1">
                      <Target className="w-4 h-4" />
                      <span className="text-xs">Win Rate</span>
                    </div>
                    <p className="text-xl font-bold font-mono">98.0%</p>
                    <p className="text-xs text-muted-foreground">48W / 1L</p>
                  </div>
                  <div className="p-3 rounded-lg bg-muted/30">
                    <div className="flex items-center gap-2 text-muted-foreground mb-1">
                      <BarChart3 className="w-4 h-4" />
                      <span className="text-xs">Sharpe</span>
                    </div>
                    <p className="text-xl font-bold font-mono">2.45</p>
                    <p className="text-xs text-muted-foreground">Risk-adjusted</p>
                  </div>
                  <div className="p-3 rounded-lg bg-muted/30">
                    <div className="flex items-center gap-2 text-muted-foreground mb-1">
                      <FlaskConical className="w-4 h-4" />
                      <span className="text-xs">Max Drawdown</span>
                    </div>
                    <p className="text-xl font-bold font-mono text-red-500">-3.2%</p>
                    <p className="text-xs text-muted-foreground">₹6,400</p>
                  </div>
                </div>
              </div>

              {/* Strategy Breakdown */}
              <div className="bg-card rounded-lg border border-border overflow-hidden">
                <div className="px-4 py-3 border-b border-border bg-muted/30">
                  <h3 className="font-semibold">Strategy Breakdown</h3>
                </div>
                <div className="p-4">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-border">
                        <th className="px-4 py-2 text-left font-medium">Strategy</th>
                        <th className="px-4 py-2 text-right font-medium">Trades</th>
                        <th className="px-4 py-2 text-right font-medium">Win %</th>
                        <th className="px-4 py-2 text-right font-medium">P&L</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr className="hover:bg-muted/30">
                        <td className="px-4 py-2">Long Straddle</td>
                        <td className="px-4 py-2 text-right font-mono">48</td>
                        <td className="px-4 py-2 text-right font-mono">98%</td>
                        <td className="px-4 py-2 text-right font-mono text-green-500">+₹73,953</td>
                      </tr>
                      <tr className="hover:bg-muted/30">
                        <td className="px-4 py-2">Iron Condor</td>
                        <td className="px-4 py-2 text-right font-mono">1</td>
                        <td className="px-4 py-2 text-right font-mono">100%</td>
                        <td className="px-4 py-2 text-right font-mono text-green-500">+₹1,136</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Tab Navigation */}
              <div className="flex items-center gap-2 border-b border-border">
                {tabs.map((tab) => (
                  <button
                    key={tab.id}
                    onClick={() => setActiveTab(tab.id as typeof activeTab)}
                    className={cn(
                      'px-4 py-2 border-b-2 transition-colors',
                      activeTab === tab.id
                        ? 'border-primary text-primary'
                        : 'border-transparent text-muted-foreground hover:text-foreground'
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {/* Tab Content */}
              {activeTab === 'overview' && (
                <div className="space-y-6">
                  <EquityCurve />
                  <MetricsPanel />
                </div>
              )}

              {activeTab === 'trades' && <TradeLog />}

              {activeTab === 'monthly' && <MonthlyReturns />}
            </>
          ) : (
            <div className="bg-card rounded-lg border border-border p-12 text-center">
              <FlaskConical className="w-16 h-16 mx-auto mb-4 text-muted-foreground opacity-50" />
              <h3 className="text-lg font-semibold mb-2">No Results Yet</h3>
              <p className="text-muted-foreground max-w-md mx-auto">
                Configure your backtest parameters and click &quot;Run Backtest&quot; to see results here.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function LoadingFallback() {
  return (
    <div className="flex items-center justify-center min-h-screen">
      <div className="flex flex-col items-center gap-4">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
        <p className="text-muted-foreground">Loading backtest...</p>
      </div>
    </div>
  );
}

export default function BacktestPage() {
  return (
    <Suspense fallback={<LoadingFallback />}>
      <BacktestContent />
    </Suspense>
  );
}
