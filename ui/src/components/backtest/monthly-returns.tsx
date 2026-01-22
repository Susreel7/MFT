'use client';

import { cn, formatPercent } from '@/lib/utils';

interface MonthlyReturn {
  year: number;
  month: number;
  return: number;
}

interface MonthlyReturnsProps {
  data?: MonthlyReturn[];
  onMonthClick?: (year: number, month: number) => void;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

// Generate sample data
function generateSampleData(): MonthlyReturn[] {
  const data: MonthlyReturn[] = [];
  const currentYear = new Date().getFullYear();

  for (let year = currentYear - 1; year <= currentYear; year++) {
    for (let month = 0; month < 12; month++) {
      if (year === currentYear && month > new Date().getMonth()) continue;
      data.push({
        year,
        month,
        return: (Math.random() - 0.3) * 0.15,
      });
    }
  }

  return data;
}

export function MonthlyReturns({ data, onMonthClick }: MonthlyReturnsProps) {
  const returns = data || generateSampleData();
  const years = Array.from(new Set(returns.map((r) => r.year))).sort();

  const getColorIntensity = (value: number) => {
    const absValue = Math.abs(value);
    const intensity = Math.min(1, absValue / 0.1);
    if (value >= 0) {
      return `rgba(34, 197, 94, ${0.2 + intensity * 0.6})`;
    }
    return `rgba(239, 68, 68, ${0.2 + intensity * 0.6})`;
  };

  const yearlyReturns = years.map((year) => {
    const yearData = returns.filter((r) => r.year === year);
    const total = yearData.reduce((sum, r) => sum + r.return, 0);
    return { year, total };
  });

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Monthly Returns Heatmap</h3>
      </div>

      <div className="p-4 overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr>
              <th className="px-2 py-2 text-left text-sm font-medium text-muted-foreground">Year</th>
              {MONTHS.map((month) => (
                <th key={month} className="px-2 py-2 text-center text-sm font-medium text-muted-foreground w-16">
                  {month}
                </th>
              ))}
              <th className="px-2 py-2 text-center text-sm font-medium text-muted-foreground w-20">YTD</th>
            </tr>
          </thead>
          <tbody>
            {years.map((year) => {
              const yearData = yearlyReturns.find((y) => y.year === year);
              return (
                <tr key={year}>
                  <td className="px-2 py-2 font-mono text-sm">{year}</td>
                  {MONTHS.map((_, monthIndex) => {
                    const monthData = returns.find((r) => r.year === year && r.month === monthIndex);
                    return (
                      <td key={monthIndex} className="px-1 py-1">
                        {monthData ? (
                          <button
                            onClick={() => onMonthClick?.(year, monthIndex)}
                            className="w-full h-10 rounded flex items-center justify-center text-xs font-mono transition-transform hover:scale-105"
                            style={{ backgroundColor: getColorIntensity(monthData.return) }}
                          >
                            {formatPercent(monthData.return)}
                          </button>
                        ) : (
                          <div className="w-full h-10 rounded bg-muted/20" />
                        )}
                      </td>
                    );
                  })}
                  <td className="px-1 py-1">
                    <div
                      className={cn(
                        'w-full h-10 rounded flex items-center justify-center text-xs font-mono font-bold',
                        yearData && yearData.total >= 0 ? 'bg-green-500/30 text-green-500' : 'bg-red-500/30 text-red-500'
                      )}
                    >
                      {yearData ? formatPercent(yearData.total) : '—'}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Legend */}
      <div className="px-4 py-3 border-t border-border flex items-center justify-center gap-4">
        <div className="flex items-center gap-2">
          <div className="w-20 h-3 rounded" style={{ background: 'linear-gradient(to right, rgba(239, 68, 68, 0.8), rgba(239, 68, 68, 0.2))' }} />
          <span className="text-xs text-muted-foreground">Loss</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-20 h-3 rounded" style={{ background: 'linear-gradient(to right, rgba(34, 197, 94, 0.2), rgba(34, 197, 94, 0.8))' }} />
          <span className="text-xs text-muted-foreground">Profit</span>
        </div>
      </div>
    </div>
  );
}

