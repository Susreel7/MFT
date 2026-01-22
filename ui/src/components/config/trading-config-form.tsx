'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { Clock, Target, TrendingUp, Save, RotateCcw, Plus, X } from 'lucide-react';

interface TradingConfig {
  tradingHours: {
    startTime: string;
    stopNewEntry: string;
    forceExit: string;
  };
  positionLimits: {
    maxOpenPositions: number;
    maxTradesPerDay: number;
    maxLotsPerTrade: number;
  };
  instruments: {
    symbol: string;
    enabled: boolean;
    lotSize: number;
    token: number;
  }[];
}

interface TradingConfigFormProps {
  config?: TradingConfig;
  onSave?: (config: TradingConfig) => void;
  onReset?: () => void;
}

const DEFAULT_CONFIG: TradingConfig = {
  tradingHours: {
    startTime: '09:25',
    stopNewEntry: '14:45',
    forceExit: '15:15',
  },
  positionLimits: {
    maxOpenPositions: 1,
    maxTradesPerDay: 3,
    maxLotsPerTrade: 2,
  },
  instruments: [
    { symbol: 'NIFTY', enabled: true, lotSize: 25, token: 256265 },
    { symbol: 'BANKNIFTY', enabled: true, lotSize: 15, token: 260105 },
    { symbol: 'FINNIFTY', enabled: false, lotSize: 25, token: 257801 },
  ],
};

export function TradingConfigForm({ config = DEFAULT_CONFIG, onSave, onReset }: TradingConfigFormProps) {
  const [formData, setFormData] = useState<TradingConfig>(config);
  const [hasChanges, setHasChanges] = useState(false);

  const updateConfig = (path: string, value: any) => {
    const keys = path.split('.');
    const newData = { ...formData };
    let current: any = newData;

    for (let i = 0; i < keys.length - 1; i++) {
      current[keys[i]] = { ...current[keys[i]] };
      current = current[keys[i]];
    }
    current[keys[keys.length - 1]] = value;

    setFormData(newData);
    setHasChanges(true);
  };

  const toggleInstrument = (symbol: string) => {
    setFormData({
      ...formData,
      instruments: formData.instruments.map((inst) =>
        inst.symbol === symbol ? { ...inst, enabled: !inst.enabled } : inst
      ),
    });
    setHasChanges(true);
  };

  const handleSave = () => {
    onSave?.(formData);
    setHasChanges(false);
  };

  const handleReset = () => {
    setFormData(DEFAULT_CONFIG);
    setHasChanges(false);
    onReset?.();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold">Trading Configuration</h3>
        {hasChanges && (
          <span className="text-xs px-2 py-0.5 bg-yellow-500/10 text-yellow-500 rounded">Unsaved Changes</span>
        )}
      </div>

      <div className="p-4 space-y-6">
        {/* Trading Hours */}
        <div>
          <div className="flex items-center gap-2 mb-3">
            <Clock className="w-4 h-4 text-muted-foreground" />
            <h4 className="font-medium">Trading Hours</h4>
          </div>
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Start Time</label>
              <input
                type="time"
                value={formData.tradingHours.startTime}
                onChange={(e) => updateConfig('tradingHours.startTime', e.target.value)}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Stop New Entry</label>
              <input
                type="time"
                value={formData.tradingHours.stopNewEntry}
                onChange={(e) => updateConfig('tradingHours.stopNewEntry', e.target.value)}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Force Exit</label>
              <input
                type="time"
                value={formData.tradingHours.forceExit}
                onChange={(e) => updateConfig('tradingHours.forceExit', e.target.value)}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
          </div>
        </div>

        {/* Position Limits */}
        <div>
          <div className="flex items-center gap-2 mb-3">
            <Target className="w-4 h-4 text-muted-foreground" />
            <h4 className="font-medium">Position Limits</h4>
          </div>
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Max Open Positions</label>
              <input
                type="number"
                value={formData.positionLimits.maxOpenPositions}
                onChange={(e) => updateConfig('positionLimits.maxOpenPositions', parseInt(e.target.value))}
                min={1}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Max Trades/Day</label>
              <input
                type="number"
                value={formData.positionLimits.maxTradesPerDay}
                onChange={(e) => updateConfig('positionLimits.maxTradesPerDay', parseInt(e.target.value))}
                min={1}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Max Lots/Trade</label>
              <input
                type="number"
                value={formData.positionLimits.maxLotsPerTrade}
                onChange={(e) => updateConfig('positionLimits.maxLotsPerTrade', parseInt(e.target.value))}
                min={1}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
          </div>
        </div>

        {/* Instruments */}
        <div>
          <div className="flex items-center gap-2 mb-3">
            <TrendingUp className="w-4 h-4 text-muted-foreground" />
            <h4 className="font-medium">Instruments</h4>
          </div>
          <div className="space-y-2">
            {formData.instruments.map((inst) => (
              <div
                key={inst.symbol}
                className={cn(
                  'p-3 rounded-lg border flex items-center justify-between',
                  inst.enabled ? 'bg-green-500/5 border-green-500/30' : 'bg-muted/30 border-border'
                )}
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={inst.enabled}
                    onChange={() => toggleInstrument(inst.symbol)}
                    className="w-4 h-4 rounded"
                  />
                  <div>
                    <p className="font-medium">{inst.symbol}</p>
                    <p className="text-xs text-muted-foreground">
                      Lot: {inst.lotSize} | Token: {inst.token}
                    </p>
                  </div>
                </div>
                <span
                  className={cn(
                    'text-xs px-2 py-0.5 rounded',
                    inst.enabled ? 'bg-green-500/10 text-green-500' : 'bg-muted text-muted-foreground'
                  )}
                >
                  {inst.enabled ? 'Enabled' : 'Disabled'}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Actions */}
      <div className="px-4 py-3 border-t border-border flex items-center justify-between bg-muted/30">
        <button
          onClick={handleReset}
          className="flex items-center gap-2 px-4 py-2 text-sm rounded-lg hover:bg-muted transition-colors"
        >
          <RotateCcw className="w-4 h-4" />
          Reset to Default
        </button>
        <button
          onClick={handleSave}
          disabled={!hasChanges}
          className={cn(
            'flex items-center gap-2 px-6 py-2 rounded-lg font-medium transition-colors',
            hasChanges
              ? 'bg-primary text-primary-foreground hover:bg-primary/90'
              : 'bg-muted text-muted-foreground cursor-not-allowed'
          )}
        >
          <Save className="w-4 h-4" />
          Save Changes
        </button>
      </div>
    </div>
  );
}

