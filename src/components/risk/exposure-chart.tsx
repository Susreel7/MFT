'use client';

import { useEffect, useRef } from 'react';
import { createChart, IChartApi, ColorType } from 'lightweight-charts';
import { cn, formatCurrency } from '@/lib/utils';
import { TrendingUp, TrendingDown, Target } from 'lucide-react';

interface ExposureChartProps {
  currentPrice?: number;
  breakevens?: number[];
  maxProfit?: number;
  maxLoss?: number;
  data?: { price: number; pnl: number }[];
}

// Generate payoff diagram data
function generatePayoffData(
  spotPrice: number,
  callStrike: number,
  putStrike: number,
  premium: number
): { price: number; pnl: number }[] {
  const data: { price: number; pnl: number }[] = [];
  const range = spotPrice * 0.1; // ±10% range

  for (let price = spotPrice - range; price <= spotPrice + range; price += 10) {
    let pnl = -premium * 2; // Initial cost (straddle)

    // Long call payoff
    if (price > callStrike) {
      pnl += (price - callStrike) * 50; // 50 qty
    }

    // Long put payoff
    if (price < putStrike) {
      pnl += (putStrike - price) * 50;
    }

    data.push({ price: Math.round(price), pnl: Math.round(pnl) });
  }

  return data;
}

export function ExposureChart({
  currentPrice = 24480,
  breakevens = [24350, 24610],
  maxProfit,
  maxLoss = -4500,
  data,
}: ExposureChartProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);

  const payoffData = data || generatePayoffData(currentPrice, 24500, 24500, 45);

  // Find breakevens and extremes
  const calculatedBreakevens = payoffData.filter((d, i, arr) => {
    if (i === 0 || i === arr.length - 1) return false;
    return (arr[i - 1].pnl < 0 && d.pnl >= 0) || (arr[i - 1].pnl > 0 && d.pnl <= 0);
  }).map(d => d.price);

  const finalBreakevens = breakevens.length ? breakevens : calculatedBreakevens;
  const profitZone = payoffData.filter(d => d.pnl > 0);
  const calculatedMaxProfit = maxProfit || (profitZone.length ? Math.max(...profitZone.map(d => d.pnl)) : 0);

  useEffect(() => {
    if (!chartContainerRef.current) return;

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
        visible: false,
      },
      crosshair: {
        vertLine: { labelBackgroundColor: '#1e293b' },
        horzLine: { labelBackgroundColor: '#1e293b' },
      },
    });

    // Create area series
    const areaSeries = chart.addAreaSeries({
      lineColor: '#3b82f6',
      topColor: 'rgba(34, 197, 94, 0.3)',
      bottomColor: 'rgba(239, 68, 68, 0.3)',
      lineWidth: 2,
      crosshairMarkerVisible: true,
      lastValueVisible: false,
      priceLineVisible: false,
    });

    // Set data - using price as 'time' for x-axis
    const chartData = payoffData.map((d, i) => ({
      time: i as any,
      value: d.pnl,
    }));
    areaSeries.setData(chartData);

    // Add zero line
    const priceLine = areaSeries.createPriceLine({
      price: 0,
      color: '#64748b',
      lineWidth: 1,
      lineStyle: 2,
      axisLabelVisible: true,
      title: 'Breakeven',
    });

    // Current price marker
    const currentIdx = payoffData.findIndex(d => d.price >= currentPrice);
    if (currentIdx > 0) {
      areaSeries.setMarkers([{
        time: currentIdx as any,
        position: 'inBar',
        color: '#fbbf24',
        shape: 'circle',
        size: 2,
      }]);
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
  }, [payoffData, currentPrice]);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Position P&L vs Spot Price</h3>
        <p className="text-xs text-muted-foreground">Payoff diagram at expiry</p>
      </div>

      {/* Key Levels */}
      <div className="px-4 py-3 grid grid-cols-4 gap-4 border-b border-border">
        <div>
          <p className="text-xs text-muted-foreground">Current Price</p>
          <p className="font-mono font-bold">{formatCurrency(currentPrice)}</p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Breakevens</p>
          <p className="font-mono text-sm">
            {finalBreakevens.map(b => formatCurrency(b)).join(' / ')}
          </p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Max Profit</p>
          <p className="font-mono font-bold text-green-500">
            {calculatedMaxProfit ? formatCurrency(calculatedMaxProfit) : 'Unlimited'}
          </p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Max Loss</p>
          <p className="font-mono font-bold text-red-500">
            {formatCurrency(maxLoss)}
          </p>
        </div>
      </div>

      {/* Chart */}
      <div ref={chartContainerRef} className="h-64" />

      {/* Legend */}
      <div className="px-4 py-3 border-t border-border flex items-center gap-6 text-xs">
        <div className="flex items-center gap-2">
          <div className="w-3 h-3 rounded-full bg-green-500/50" />
          <span className="text-muted-foreground">Profit Zone</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-3 h-3 rounded-full bg-red-500/50" />
          <span className="text-muted-foreground">Loss Zone</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-3 h-3 rounded-full bg-yellow-500" />
          <span className="text-muted-foreground">Current Price</span>
        </div>
        <div className="flex items-center gap-2">
          <div className="w-8 h-0.5 bg-muted-foreground border-dashed" />
          <span className="text-muted-foreground">Breakeven</span>
        </div>
      </div>
    </div>
  );
}

