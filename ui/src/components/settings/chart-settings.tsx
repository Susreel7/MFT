'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { LineChart, BarChart3, CandlestickChart, Grid, Save, RotateCcw } from 'lucide-react';

interface ChartSettings {
  defaultTimeframe: string;
  chartStyle: 'candle' | 'line' | 'area' | 'bars';
  showGrid: boolean;
  showVolume: boolean;
  showCrosshair: boolean;
  autoScale: boolean;
  colorScheme: 'default' | 'colorblind' | 'monochrome';
  indicators: {
    sma: { enabled: boolean; period: number };
    ema: { enabled: boolean; period: number };
    rsi: { enabled: boolean; period: number };
    macd: { enabled: boolean };
    bollinger: { enabled: boolean; period: number; stdDev: number };
  };
}

interface ChartSettingsProps {
  settings?: Partial<ChartSettings>;
  onSave?: (settings: ChartSettings) => void;
  onReset?: () => void;
}

const DEFAULT_SETTINGS: ChartSettings = {
  defaultTimeframe: '5m',
  chartStyle: 'candle',
  showGrid: true,
  showVolume: true,
  showCrosshair: true,
  autoScale: true,
  colorScheme: 'default',
  indicators: {
    sma: { enabled: false, period: 20 },
    ema: { enabled: false, period: 9 },
    rsi: { enabled: false, period: 14 },
    macd: { enabled: false },
    bollinger: { enabled: false, period: 20, stdDev: 2 },
  },
};

const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w'];
const CHART_STYLES = [
  { value: 'candle', label: 'Candlestick', icon: CandlestickChart },
  { value: 'line', label: 'Line', icon: LineChart },
  { value: 'area', label: 'Area', icon: LineChart },
  { value: 'bars', label: 'OHLC Bars', icon: BarChart3 },
];

const COLOR_SCHEMES = [
  { value: 'default', label: 'Default', colors: ['#22c55e', '#ef4444'] },
  { value: 'colorblind', label: 'Colorblind Safe', colors: ['#0072B2', '#D55E00'] },
  { value: 'monochrome', label: 'Monochrome', colors: ['#4ade80', '#f87171'] },
];

export function ChartSettingsPanel({
  settings: initialSettings,
  onSave,
  onReset,
}: ChartSettingsProps) {
  const [settings, setSettings] = useState<ChartSettings>({
    ...DEFAULT_SETTINGS,
    ...initialSettings,
  });
  const [hasChanges, setHasChanges] = useState(false);

  const updateSetting = <K extends keyof ChartSettings>(
    key: K,
    value: ChartSettings[K]
  ) => {
    setSettings((prev) => ({ ...prev, [key]: value }));
    setHasChanges(true);
  };

  const updateIndicator = (
    indicator: keyof ChartSettings['indicators'],
    updates: Partial<ChartSettings['indicators'][typeof indicator]>
  ) => {
    setSettings((prev) => ({
      ...prev,
      indicators: {
        ...prev.indicators,
        [indicator]: { ...prev.indicators[indicator], ...updates },
      },
    }));
    setHasChanges(true);
  };

  const handleSave = () => {
    onSave?.(settings);
    setHasChanges(false);
  };

  const handleReset = () => {
    setSettings(DEFAULT_SETTINGS);
    setHasChanges(false);
    onReset?.();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center gap-2">
        <LineChart className="w-5 h-5 text-muted-foreground" />
        <h3 className="font-semibold">Chart Settings</h3>
      </div>

      <div className="p-4 space-y-6">
        {/* Default Timeframe */}
        <div>
          <label className="text-sm font-medium mb-2 block">Default Timeframe</label>
          <div className="flex flex-wrap gap-2">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                onClick={() => updateSetting('defaultTimeframe', tf)}
                className={cn(
                  'px-3 py-1.5 text-sm rounded transition-colors',
                  settings.defaultTimeframe === tf
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-muted hover:bg-muted/80'
                )}
              >
                {tf}
              </button>
            ))}
          </div>
        </div>

        {/* Chart Style */}
        <div>
          <label className="text-sm font-medium mb-2 block">Chart Style</label>
          <div className="grid grid-cols-4 gap-2">
            {CHART_STYLES.map((style) => (
              <button
                key={style.value}
                onClick={() => updateSetting('chartStyle', style.value as any)}
                className={cn(
                  'p-3 rounded-lg border-2 transition-colors flex flex-col items-center gap-1',
                  settings.chartStyle === style.value
                    ? 'border-primary bg-primary/10'
                    : 'border-transparent bg-muted hover:border-muted-foreground/30'
                )}
              >
                <style.icon className="w-5 h-5" />
                <span className="text-xs">{style.label}</span>
              </button>
            ))}
          </div>
        </div>

        {/* Display Options */}
        <div>
          <label className="text-sm font-medium mb-2 block">Display Options</label>
          <div className="space-y-2">
            {[
              { key: 'showGrid', label: 'Show Grid Lines' },
              { key: 'showVolume', label: 'Show Volume' },
              { key: 'showCrosshair', label: 'Show Crosshair' },
              { key: 'autoScale', label: 'Auto-Scale Price' },
            ].map((option) => (
              <label key={option.key} className="flex items-center gap-3 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings[option.key as keyof ChartSettings] as boolean}
                  onChange={(e) => updateSetting(option.key as any, e.target.checked)}
                  className="rounded border-border"
                />
                <span className="text-sm">{option.label}</span>
              </label>
            ))}
          </div>
        </div>

        {/* Color Scheme */}
        <div>
          <label className="text-sm font-medium mb-2 block">Color Scheme</label>
          <div className="space-y-2">
            {COLOR_SCHEMES.map((scheme) => (
              <button
                key={scheme.value}
                onClick={() => updateSetting('colorScheme', scheme.value as any)}
                className={cn(
                  'w-full flex items-center gap-3 p-3 rounded-lg border-2 transition-colors',
                  settings.colorScheme === scheme.value
                    ? 'border-primary bg-primary/10'
                    : 'border-transparent bg-muted hover:border-muted-foreground/30'
                )}
              >
                <div className="flex gap-1">
                  {scheme.colors.map((color, i) => (
                    <div
                      key={i}
                      className="w-4 h-4 rounded"
                      style={{ backgroundColor: color }}
                    />
                  ))}
                </div>
                <span className="text-sm">{scheme.label}</span>
              </button>
            ))}
          </div>
        </div>

        {/* Indicators */}
        <div>
          <label className="text-sm font-medium mb-2 block">Default Indicators</label>
          <div className="space-y-3">
            {/* SMA */}
            <div className="flex items-center gap-3 p-3 bg-muted rounded-lg">
              <input
                type="checkbox"
                checked={settings.indicators.sma.enabled}
                onChange={(e) => updateIndicator('sma', { enabled: e.target.checked })}
                className="rounded border-border"
              />
              <span className="flex-1 text-sm">SMA</span>
              <input
                type="number"
                value={settings.indicators.sma.period}
                onChange={(e) => updateIndicator('sma', { period: Number(e.target.value) })}
                disabled={!settings.indicators.sma.enabled}
                className="w-16 px-2 py-1 text-sm bg-background border border-border rounded text-center disabled:opacity-50"
              />
            </div>

            {/* EMA */}
            <div className="flex items-center gap-3 p-3 bg-muted rounded-lg">
              <input
                type="checkbox"
                checked={settings.indicators.ema.enabled}
                onChange={(e) => updateIndicator('ema', { enabled: e.target.checked })}
                className="rounded border-border"
              />
              <span className="flex-1 text-sm">EMA</span>
              <input
                type="number"
                value={settings.indicators.ema.period}
                onChange={(e) => updateIndicator('ema', { period: Number(e.target.value) })}
                disabled={!settings.indicators.ema.enabled}
                className="w-16 px-2 py-1 text-sm bg-background border border-border rounded text-center disabled:opacity-50"
              />
            </div>

            {/* RSI */}
            <div className="flex items-center gap-3 p-3 bg-muted rounded-lg">
              <input
                type="checkbox"
                checked={settings.indicators.rsi.enabled}
                onChange={(e) => updateIndicator('rsi', { enabled: e.target.checked })}
                className="rounded border-border"
              />
              <span className="flex-1 text-sm">RSI</span>
              <input
                type="number"
                value={settings.indicators.rsi.period}
                onChange={(e) => updateIndicator('rsi', { period: Number(e.target.value) })}
                disabled={!settings.indicators.rsi.enabled}
                className="w-16 px-2 py-1 text-sm bg-background border border-border rounded text-center disabled:opacity-50"
              />
            </div>

            {/* MACD */}
            <div className="flex items-center gap-3 p-3 bg-muted rounded-lg">
              <input
                type="checkbox"
                checked={settings.indicators.macd.enabled}
                onChange={(e) => updateIndicator('macd', { enabled: e.target.checked })}
                className="rounded border-border"
              />
              <span className="flex-1 text-sm">MACD</span>
              <span className="text-xs text-muted-foreground">12, 26, 9</span>
            </div>

            {/* Bollinger Bands */}
            <div className="flex items-center gap-3 p-3 bg-muted rounded-lg">
              <input
                type="checkbox"
                checked={settings.indicators.bollinger.enabled}
                onChange={(e) => updateIndicator('bollinger', { enabled: e.target.checked })}
                className="rounded border-border"
              />
              <span className="flex-1 text-sm">Bollinger Bands</span>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  value={settings.indicators.bollinger.period}
                  onChange={(e) => updateIndicator('bollinger', { period: Number(e.target.value) })}
                  disabled={!settings.indicators.bollinger.enabled}
                  className="w-12 px-2 py-1 text-sm bg-background border border-border rounded text-center disabled:opacity-50"
                  title="Period"
                />
                <span className="text-xs text-muted-foreground">σ</span>
                <input
                  type="number"
                  value={settings.indicators.bollinger.stdDev}
                  onChange={(e) => updateIndicator('bollinger', { stdDev: Number(e.target.value) })}
                  disabled={!settings.indicators.bollinger.enabled}
                  className="w-12 px-2 py-1 text-sm bg-background border border-border rounded text-center disabled:opacity-50"
                  title="Standard Deviation"
                  step="0.5"
                />
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Actions */}
      <div className="px-4 py-3 border-t border-border bg-muted/30 flex items-center justify-between">
        <button
          onClick={handleReset}
          className="px-3 py-1.5 text-sm hover:bg-muted rounded flex items-center gap-1"
        >
          <RotateCcw className="w-4 h-4" />
          Reset to Default
        </button>
        <button
          onClick={handleSave}
          disabled={!hasChanges}
          className={cn(
            'px-4 py-1.5 text-sm rounded flex items-center gap-1',
            hasChanges
              ? 'bg-primary text-primary-foreground hover:bg-primary/90'
              : 'bg-muted text-muted-foreground cursor-not-allowed'
          )}
        >
          <Save className="w-4 h-4" />
          Save Settings
        </button>
      </div>
    </div>
  );
}

