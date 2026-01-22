'use client';

import { useEffect, useRef, useState } from 'react';
import { createChart, IChartApi, ColorType, LineStyle } from 'lightweight-charts';
import { cn } from '@/lib/utils';

interface EquityPoint {
  time: string | number;
  value: number;
}

interface EquityCurveProps {
  data?: EquityPoint[];
  benchmarkData?: EquityPoint[];
  drawdownData?: EquityPoint[];
  showDrawdown?: boolean;
  showBenchmark?: boolean;
  trades?: { time: string | number; pnl: number }[];
}

// Generate sample equity curve
function generateSampleEquityCurve(initialCapital: number, months: number): EquityPoint[] {
  const points: EquityPoint[] = [];
  let value = initialCapital;
  const startDate = new Date();
  startDate.setMonth(startDate.getMonth() - months);

  for (let i = 0; i <= months * 22; i++) {
    const date = new Date(startDate.getTime() + i * 24 * 60 * 60 * 1000);
    const dailyReturn = (Math.random() - 0.45) * 0.02;
    value = value * (1 + dailyReturn);
    points.push({
      time: date.toISOString().split('T')[0],
      value: Math.round(value),
    });
  }

  return points;
}

function generateDrawdownData(equityData: EquityPoint[]): EquityPoint[] {
  let peak = equityData[0].value;
  return equityData.map((point) => {
    if (point.value > peak) peak = point.value;
    const drawdown = ((point.value - peak) / peak) * 100;
    return { time: point.time, value: drawdown };
  });
}

export function EquityCurve({
  data,
  benchmarkData,
  drawdownData,
  showDrawdown = false,
  showBenchmark = false,
  trades,
}: EquityCurveProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [displayDrawdown, setDisplayDrawdown] = useState(showDrawdown);
  const [displayBenchmark, setDisplayBenchmark] = useState(showBenchmark);

  useEffect(() => {
    if (!chartContainerRef.current) return;

    const equityData = data || generateSampleEquityCurve(200000, 6);
    const ddData = drawdownData || generateDrawdownData(equityData);

    const chart = createChart(chartContainerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: '#94a3b8',
      },
      grid: {
        vertLines: { color: 'rgba(148, 163, 184, 0.08)' },
        horzLines: { color: 'rgba(148, 163, 184, 0.08)' },
      },
      rightPriceScale: {
        borderColor: 'rgba(148, 163, 184, 0.2)',
      },
      timeScale: {
        borderColor: 'rgba(148, 163, 184, 0.2)',
        timeVisible: true,
      },
      crosshair: {
        vertLine: { labelBackgroundColor: '#1e293b' },
        horzLine: { labelBackgroundColor: '#1e293b' },
      },
    });

    // Equity line
    const equitySeries = chart.addAreaSeries({
      lineColor: '#3b82f6',
      topColor: 'rgba(59, 130, 246, 0.3)',
      bottomColor: 'rgba(59, 130, 246, 0.0)',
      lineWidth: 2,
      priceFormat: { type: 'price', precision: 0, minMove: 1 },
    });
    equitySeries.setData(equityData as any);

    // Benchmark line (buy & hold)
    if (displayBenchmark && benchmarkData) {
      const benchmarkSeries = chart.addLineSeries({
        color: '#94a3b8',
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
      });
      benchmarkSeries.setData(benchmarkData as any);
    }

    // Trade markers
    if (trades && trades.length > 0) {
      const markers = trades.map((trade) => ({
        time: trade.time as any,
        position: (trade.pnl >= 0 ? 'aboveBar' : 'belowBar') as 'aboveBar' | 'belowBar',
        color: trade.pnl >= 0 ? '#22c55e' : '#ef4444',
        shape: (trade.pnl >= 0 ? 'arrowUp' : 'arrowDown') as 'arrowUp' | 'arrowDown',
        text: '',
      }));
      equitySeries.setMarkers(markers as any);
    }

    chart.timeScale().fitContent();
    chartRef.current = chart;

    const handleResize = () => {
      if (chartContainerRef.current) {
        chart.applyOptions({
          width: chartContainerRef.current.clientWidth,
          height: chartContainerRef.current.clientHeight,
        });
      }
    };

    window.addEventListener('resize', handleResize);
    handleResize();

    return () => {
      window.removeEventListener('resize', handleResize);
      chart.remove();
    };
  }, [data, benchmarkData, drawdownData, displayDrawdown, displayBenchmark, trades]);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border flex items-center justify-between bg-muted/30">
        <h3 className="font-semibold">Equity Curve</h3>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setDisplayDrawdown(!displayDrawdown)}
            className={cn(
              'px-2 py-1 text-xs rounded transition-colors',
              displayDrawdown ? 'bg-red-500/20 text-red-500' : 'bg-muted text-muted-foreground'
            )}
          >
            Drawdown
          </button>
          <button
            onClick={() => setDisplayBenchmark(!displayBenchmark)}
            className={cn(
              'px-2 py-1 text-xs rounded transition-colors',
              displayBenchmark ? 'bg-muted-foreground/20 text-muted-foreground' : 'bg-muted text-muted-foreground'
            )}
          >
            Benchmark
          </button>
        </div>
      </div>

      {/* Chart */}
      <div ref={chartContainerRef} className="h-80" />

      {/* Legend */}
      <div className="px-4 py-2 border-t border-border flex items-center gap-4 text-xs">
        <div className="flex items-center gap-1">
          <div className="w-3 h-0.5 bg-blue-500" />
          <span className="text-muted-foreground">Portfolio</span>
        </div>
        {displayBenchmark && (
          <div className="flex items-center gap-1">
            <div className="w-3 h-0.5 bg-muted-foreground border-dashed" />
            <span className="text-muted-foreground">Buy & Hold</span>
          </div>
        )}
        <div className="flex items-center gap-1">
          <div className="w-2 h-2 rounded-full bg-green-500" />
          <span className="text-muted-foreground">Winning Trade</span>
        </div>
        <div className="flex items-center gap-1">
          <div className="w-2 h-2 rounded-full bg-red-500" />
          <span className="text-muted-foreground">Losing Trade</span>
        </div>
      </div>
    </div>
  );
}

