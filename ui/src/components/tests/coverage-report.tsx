'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { FileCode, ChevronDown, ChevronRight, TrendingUp, TrendingDown, Minus } from 'lucide-react';

interface ModuleCoverage {
  name: string;
  coverage: number;
  lines: { covered: number; total: number };
  branches?: { covered: number; total: number };
  uncoveredLines?: number[];
}

interface CoverageReportProps {
  totalCoverage?: number;
  previousCoverage?: number;
  modules?: ModuleCoverage[];
  trend?: { date: string; coverage: number }[];
}

const DEFAULT_MODULES: ModuleCoverage[] = [
  { name: 'mft/gateway', coverage: 92.5, lines: { covered: 185, total: 200 }, branches: { covered: 45, total: 52 } },
  { name: 'mft/orderbook', coverage: 88.3, lines: { covered: 212, total: 240 }, branches: { covered: 38, total: 45 } },
  { name: 'mft/features', coverage: 85.2, lines: { covered: 426, total: 500 }, branches: { covered: 62, total: 78 }, uncoveredLines: [45, 67, 89, 123, 156] },
  { name: 'mft/prediction', coverage: 78.5, lines: { covered: 314, total: 400 }, branches: { covered: 45, total: 62 }, uncoveredLines: [34, 56, 78, 90, 102, 145, 167] },
  { name: 'mft/strategies', coverage: 72.1, lines: { covered: 289, total: 401 }, branches: { covered: 35, total: 52 }, uncoveredLines: [23, 45, 67, 89, 112, 134, 156, 178, 189] },
  { name: 'mft/risk', coverage: 95.2, lines: { covered: 238, total: 250 }, branches: { covered: 48, total: 50 } },
  { name: 'mft/ml_engine', coverage: 68.4, lines: { covered: 342, total: 500 }, branches: { covered: 42, total: 65 }, uncoveredLines: [12, 34, 56, 78, 100, 122, 144, 166, 188, 210] },
];

const DEFAULT_TREND = [
  { date: '2024-01-10', coverage: 72.5 },
  { date: '2024-01-11', coverage: 74.2 },
  { date: '2024-01-12', coverage: 75.8 },
  { date: '2024-01-13', coverage: 76.1 },
  { date: '2024-01-14', coverage: 77.5 },
  { date: '2024-01-15', coverage: 78.2 },
  { date: '2024-01-16', coverage: 78.5 },
];

function getCoverageColor(coverage: number): string {
  if (coverage >= 80) return 'text-green-500';
  if (coverage >= 60) return 'text-yellow-500';
  return 'text-red-500';
}

function getCoverageBgColor(coverage: number): string {
  if (coverage >= 80) return 'bg-green-500';
  if (coverage >= 60) return 'bg-yellow-500';
  return 'bg-red-500';
}

export function CoverageReport({
  totalCoverage = 78.5,
  previousCoverage = 77.2,
  modules = DEFAULT_MODULES,
  trend = DEFAULT_TREND,
}: CoverageReportProps) {
  const [expandedModule, setExpandedModule] = useState<string | null>(null);

  const coverageDiff = totalCoverage - previousCoverage;
  const TrendIcon = coverageDiff > 0 ? TrendingUp : coverageDiff < 0 ? TrendingDown : Minus;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Coverage Report</h3>
      </div>

      {/* Overall Coverage */}
      <div className="p-4 border-b border-border">
        <div className="flex items-center justify-between mb-4">
          <div>
            <p className="text-4xl font-bold">
              <span className={getCoverageColor(totalCoverage)}>{totalCoverage.toFixed(1)}%</span>
            </p>
            <p className="text-sm text-muted-foreground">Overall Coverage</p>
          </div>
          <div className={cn(
            'flex items-center gap-1 px-3 py-1.5 rounded-full text-sm',
            coverageDiff > 0 ? 'bg-green-500/10 text-green-500' :
            coverageDiff < 0 ? 'bg-red-500/10 text-red-500' :
            'bg-muted text-muted-foreground'
          )}>
            <TrendIcon className="w-4 h-4" />
            {coverageDiff > 0 ? '+' : ''}{coverageDiff.toFixed(1)}%
          </div>
        </div>

        {/* Coverage Bar */}
        <div className="h-4 bg-muted rounded-full overflow-hidden mb-2">
          <div
            className={cn('h-full rounded-full transition-all', getCoverageBgColor(totalCoverage))}
            style={{ width: `${totalCoverage}%` }}
          />
        </div>

        {/* Coverage Badges */}
        <div className="flex items-center gap-2 mt-4">
          <span className={cn(
            'px-2 py-1 rounded text-xs font-medium',
            totalCoverage >= 80 ? 'bg-green-500/10 text-green-500' : 'bg-muted text-muted-foreground'
          )}>
            ≥80%: Good
          </span>
          <span className={cn(
            'px-2 py-1 rounded text-xs font-medium',
            totalCoverage >= 60 && totalCoverage < 80 ? 'bg-yellow-500/10 text-yellow-500' : 'bg-muted text-muted-foreground'
          )}>
            60-80%: Fair
          </span>
          <span className={cn(
            'px-2 py-1 rounded text-xs font-medium',
            totalCoverage < 60 ? 'bg-red-500/10 text-red-500' : 'bg-muted text-muted-foreground'
          )}>
            &lt;60%: Poor
          </span>
        </div>
      </div>

      {/* Coverage Trend */}
      <div className="p-4 border-b border-border">
        <h4 className="text-sm font-medium text-muted-foreground mb-3">Coverage Trend</h4>
        <div className="h-16 flex items-end gap-1">
          {trend.map((point, i) => {
            const height = ((point.coverage - 70) / 30) * 100; // Scale from 70-100%
            const isLatest = i === trend.length - 1;
            return (
              <div
                key={point.date}
                className="flex-1 flex flex-col items-center gap-1"
                title={`${point.date}: ${point.coverage}%`}
              >
                <div
                  className={cn(
                    'w-full rounded-t transition-all',
                    isLatest ? getCoverageBgColor(point.coverage) : 'bg-muted-foreground/30'
                  )}
                  style={{ height: `${Math.max(height, 5)}%` }}
                />
              </div>
            );
          })}
        </div>
        <div className="flex justify-between text-[10px] text-muted-foreground mt-1">
          <span>{trend[0]?.date}</span>
          <span>{trend[trend.length - 1]?.date}</span>
        </div>
      </div>

      {/* Module Coverage */}
      <div className="divide-y divide-border/50">
        {modules.map((module) => {
          const isExpanded = expandedModule === module.name;
          return (
            <div key={module.name}>
              <button
                onClick={() => setExpandedModule(isExpanded ? null : module.name)}
                className="w-full px-4 py-3 flex items-center gap-3 hover:bg-muted/30 transition-colors"
              >
                {isExpanded ? (
                  <ChevronDown className="w-4 h-4 text-muted-foreground" />
                ) : (
                  <ChevronRight className="w-4 h-4 text-muted-foreground" />
                )}
                <FileCode className="w-4 h-4 text-muted-foreground" />
                <span className="flex-1 text-left font-mono text-sm">{module.name}</span>
                <span className={cn('font-medium', getCoverageColor(module.coverage))}>
                  {module.coverage.toFixed(1)}%
                </span>
              </button>

              {isExpanded && (
                <div className="px-4 pb-4 bg-muted/20">
                  <div className="pl-9 space-y-3">
                    {/* Coverage Details */}
                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <p className="text-xs text-muted-foreground">Lines</p>
                        <p className="font-mono">
                          {module.lines.covered}/{module.lines.total}
                          <span className="text-muted-foreground ml-2">
                            ({((module.lines.covered / module.lines.total) * 100).toFixed(1)}%)
                          </span>
                        </p>
                      </div>
                      {module.branches && (
                        <div>
                          <p className="text-xs text-muted-foreground">Branches</p>
                          <p className="font-mono">
                            {module.branches.covered}/{module.branches.total}
                            <span className="text-muted-foreground ml-2">
                              ({((module.branches.covered / module.branches.total) * 100).toFixed(1)}%)
                            </span>
                          </p>
                        </div>
                      )}
                    </div>

                    {/* Coverage Bar */}
                    <div>
                      <div className="h-2 bg-muted rounded-full overflow-hidden">
                        <div
                          className={cn('h-full rounded-full', getCoverageBgColor(module.coverage))}
                          style={{ width: `${module.coverage}%` }}
                        />
                      </div>
                    </div>

                    {/* Uncovered Lines */}
                    {module.uncoveredLines && module.uncoveredLines.length > 0 && (
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">Uncovered Lines</p>
                        <div className="flex flex-wrap gap-1">
                          {module.uncoveredLines.slice(0, 10).map((line) => (
                            <span
                              key={line}
                              className="px-1.5 py-0.5 bg-red-500/10 text-red-500 text-xs rounded font-mono"
                            >
                              L{line}
                            </span>
                          ))}
                          {module.uncoveredLines.length > 10 && (
                            <span className="px-1.5 py-0.5 bg-muted text-muted-foreground text-xs rounded">
                              +{module.uncoveredLines.length - 10} more
                            </span>
                          )}
                        </div>
                      </div>
                    )}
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

