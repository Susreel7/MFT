'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import {
  createChart,
  IChartApi,
  ISeriesApi,
  CandlestickData,
  ColorType,
  LineStyle,
  CrosshairMode,
} from 'lightweight-charts';
import { cn } from '@/lib/utils';

interface TradeMarker {
  time: number;
  position: 'aboveBar' | 'belowBar';
  color: string;
  shape: 'arrowUp' | 'arrowDown' | 'circle';
  text: string;
}

interface PriceChartProps {
  data?: CandlestickData[];
  markers?: TradeMarker[];
  vwapData?: { time: number; value: number }[];
  timeframe?: string;
  onTimeframeChange?: (tf: string) => void;
  showVolume?: boolean;
  showVWAP?: boolean;
}

// Generate sample OHLCV data
function generateSampleData(): { candles: CandlestickData[]; volume: any[] } {
  const candles: CandlestickData[] = [];
  const volume: any[] = [];
  let basePrice = 24500;
  const now = Math.floor(Date.now() / 1000);

  for (let i = 200; i >= 0; i--) {
    const time = now - i * 300;
    const volatility = 15 + Math.random() * 25;
    const open = basePrice + (Math.random() - 0.5) * volatility;
    const close = open + (Math.random() - 0.5) * volatility;
    const high = Math.max(open, close) + Math.random() * volatility * 0.5;
    const low = Math.min(open, close) - Math.random() * volatility * 0.5;
    const vol = 50000 + Math.random() * 100000;

    candles.push({ time: time as any, open, high, low, close });
    volume.push({
      time: time as any,
      value: vol,
      color: close >= open ? 'rgba(34, 197, 94, 0.5)' : 'rgba(239, 68, 68, 0.5)',
    });

    basePrice = close;
  }

  return { candles, volume };
}

// Generate VWAP data
function generateVWAPData(candles: CandlestickData[]): { time: any; value: number }[] {
  let cumVolPrice = 0;
  let cumVol = 0;
  
  return candles.map((candle, i) => {
    const typicalPrice = (candle.high + candle.low + candle.close) / 3;
    const vol = 50000 + Math.random() * 100000;
    cumVolPrice += typicalPrice * vol;
    cumVol += vol;
    return { time: candle.time, value: cumVolPrice / cumVol };
  });
}

export function TradingPriceChart({
  data,
  markers = [],
  vwapData,
  timeframe = '5m',
  onTimeframeChange,
  showVolume = true,
  showVWAP = true,
}: PriceChartProps) {
  const chartContainerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null);
  const vwapSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [selectedTimeframe, setSelectedTimeframe] = useState(timeframe);

  const timeframes = ['1m', '5m', '15m', '1h', '4h', '1D'];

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
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          width: 1,
          color: 'rgba(148, 163, 184, 0.5)',
          style: LineStyle.Dashed,
          labelBackgroundColor: '#1e293b',
        },
        horzLine: {
          width: 1,
          color: 'rgba(148, 163, 184, 0.5)',
          style: LineStyle.Dashed,
          labelBackgroundColor: '#1e293b',
        },
      },
      rightPriceScale: {
        borderColor: 'rgba(148, 163, 184, 0.2)',
        scaleMargins: { top: 0.1, bottom: 0.25 },
      },
      timeScale: {
        borderColor: 'rgba(148, 163, 184, 0.2)',
        timeVisible: true,
        secondsVisible: false,
      },
    });

    // Candlestick series
    const candlestickSeries = chart.addCandlestickSeries({
      upColor: '#22c55e',
      downColor: '#ef4444',
      borderUpColor: '#22c55e',
      borderDownColor: '#ef4444',
      wickUpColor: '#22c55e',
      wickDownColor: '#ef4444',
    });

    // Volume series
    const volumeSeries = chart.addHistogramSeries({
      color: '#3b82f6',
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });

    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    });

    // VWAP line
    const vwapSeries = chart.addLineSeries({
      color: '#f59e0b',
      lineWidth: 2,
      lineStyle: LineStyle.Solid,
      priceLineVisible: false,
      lastValueVisible: true,
      title: 'VWAP',
    });

    chartRef.current = chart;
    candleSeriesRef.current = candlestickSeries;
    volumeSeriesRef.current = volumeSeries;
    vwapSeriesRef.current = vwapSeries;

    // Set data
    const { candles, volume } = data ? { candles: data, volume: [] } : generateSampleData();
    const vwap = vwapData || generateVWAPData(candles);

    candlestickSeries.setData(candles);
    if (showVolume) volumeSeries.setData(volume);
    if (showVWAP) vwapSeries.setData(vwap);

    // Add sample trade markers
    if (markers.length === 0) {
      const sampleMarkers = [
        {
          time: candles[candles.length - 50].time,
          position: 'belowBar' as const,
          color: '#22c55e',
          shape: 'arrowUp' as const,
          text: 'BUY',
        },
        {
          time: candles[candles.length - 20].time,
          position: 'aboveBar' as const,
          color: '#ef4444',
          shape: 'arrowDown' as const,
          text: 'SELL',
        },
      ];
      candlestickSeries.setMarkers(sampleMarkers as any);
    } else {
      candlestickSeries.setMarkers(markers as any);
    }

    chart.timeScale().fitContent();
    setIsLoading(false);

    // Handle resize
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
  }, [data, markers, vwapData, showVolume, showVWAP]);

  const handleTimeframeChange = (tf: string) => {
    setSelectedTimeframe(tf);
    onTimeframeChange?.(tf);
  };

  return (
    <div className="relative w-full h-full flex flex-col">
      {/* Toolbar */}
      <div className="flex items-center justify-between px-2 py-1 border-b border-border bg-muted/30">
        {/* Timeframe Selector */}
        <div className="flex items-center gap-1">
          {timeframes.map((tf) => (
            <button
              key={tf}
              onClick={() => handleTimeframeChange(tf)}
              className={cn(
                'px-3 py-1 text-xs font-medium rounded transition-colors',
                selectedTimeframe === tf
                  ? 'bg-primary text-primary-foreground'
                  : 'hover:bg-muted text-muted-foreground'
              )}
            >
              {tf}
            </button>
          ))}
        </div>

        {/* Indicators */}
        <div className="flex items-center gap-2">
          <button
            className={cn(
              'px-2 py-1 text-xs rounded',
              showVWAP ? 'bg-yellow-500/20 text-yellow-500' : 'text-muted-foreground'
            )}
          >
            VWAP
          </button>
          <button
            className={cn(
              'px-2 py-1 text-xs rounded',
              showVolume ? 'bg-blue-500/20 text-blue-500' : 'text-muted-foreground'
            )}
          >
            VOL
          </button>
        </div>
      </div>

      {/* Chart */}
      <div className="flex-1 relative">
        {isLoading && (
          <div className="absolute inset-0 flex items-center justify-center bg-card z-10">
            <div className="animate-spin w-8 h-8 border-2 border-primary border-t-transparent rounded-full" />
          </div>
        )}
        <div ref={chartContainerRef} className="w-full h-full" />
      </div>
    </div>
  );
}

