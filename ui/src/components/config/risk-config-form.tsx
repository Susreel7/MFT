'use client';

import { useState } from 'react';
import { cn, formatCurrency, formatPercent } from '@/lib/utils';
import { ShieldAlert, Save, RotateCcw, AlertTriangle } from 'lucide-react';

interface RiskConfig {
  dailyLossLimit: { percent: number; absolute: number };
  perTradeRisk: { percent: number; maxLoss: number };
  greekLimits: { delta: number; gamma: number; vega: number; theta: number };
  slippageLimit: number;
  marginUtilLimit: number;
  killSwitchThresholds: {
    consecutiveLosses: number;
    dailyLossPercent: number;
    vixSpike: number;
  };
}

interface RiskConfigFormProps {
  config?: RiskConfig;
  onSave?: (config: RiskConfig) => void;
}

const DEFAULT_CONFIG: RiskConfig = {
  dailyLossLimit: { percent: 1.5, absolute: 3000 },
  perTradeRisk: { percent: 0.3, maxLoss: 1000 },
  greekLimits: { delta: 50, gamma: 10, vega: 100, theta: 500 },
  slippageLimit: 0.5,
  marginUtilLimit: 40,
  killSwitchThresholds: {
    consecutiveLosses: 3,
    dailyLossPercent: 2,
    vixSpike: 25,
  },
};

export function RiskConfigForm({ config = DEFAULT_CONFIG, onSave }: RiskConfigFormProps) {
  const [formData, setFormData] = useState<RiskConfig>(config);
  const [hasChanges, setHasChanges] = useState(false);

  const updateConfig = (path: string, value: number) => {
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

  const handleSave = () => {
    onSave?.(formData);
    setHasChanges(false);
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ShieldAlert className="w-5 h-5 text-yellow-500" />
          <h3 className="font-semibold">Risk Configuration</h3>
        </div>
        {hasChanges && (
          <span className="text-xs px-2 py-0.5 bg-yellow-500/10 text-yellow-500 rounded">Unsaved Changes</span>
        )}
      </div>

      <div className="p-4 space-y-6">
        {/* Daily Loss Limit */}
        <div>
          <h4 className="font-medium mb-3">Daily Loss Limit</h4>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Percentage of Capital</label>
              <div className="relative">
                <input
                  type="number"
                  value={formData.dailyLossLimit.percent}
                  onChange={(e) => updateConfig('dailyLossLimit.percent', parseFloat(e.target.value))}
                  step={0.1}
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-8"
                />
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground">%</span>
              </div>
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Absolute Limit</label>
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">₹</span>
                <input
                  type="number"
                  value={formData.dailyLossLimit.absolute}
                  onChange={(e) => updateConfig('dailyLossLimit.absolute', parseInt(e.target.value))}
                  className="w-full pl-8 pr-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Per Trade Risk */}
        <div>
          <h4 className="font-medium mb-3">Per Trade Risk</h4>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Risk % of Capital</label>
              <div className="relative">
                <input
                  type="number"
                  value={formData.perTradeRisk.percent}
                  onChange={(e) => updateConfig('perTradeRisk.percent', parseFloat(e.target.value))}
                  step={0.1}
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-8"
                />
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground">%</span>
              </div>
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Max Loss Per Trade</label>
              <div className="relative">
                <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">₹</span>
                <input
                  type="number"
                  value={formData.perTradeRisk.maxLoss}
                  onChange={(e) => updateConfig('perTradeRisk.maxLoss', parseInt(e.target.value))}
                  className="w-full pl-8 pr-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Greek Limits */}
        <div>
          <h4 className="font-medium mb-3">Greek Limits</h4>
          <div className="grid grid-cols-4 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Delta (±)</label>
              <input
                type="number"
                value={formData.greekLimits.delta}
                onChange={(e) => updateConfig('greekLimits.delta', parseInt(e.target.value))}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Gamma (±)</label>
              <input
                type="number"
                value={formData.greekLimits.gamma}
                onChange={(e) => updateConfig('greekLimits.gamma', parseInt(e.target.value))}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Vega (±)</label>
              <input
                type="number"
                value={formData.greekLimits.vega}
                onChange={(e) => updateConfig('greekLimits.vega', parseInt(e.target.value))}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Theta (max)</label>
              <input
                type="number"
                value={formData.greekLimits.theta}
                onChange={(e) => updateConfig('greekLimits.theta', parseInt(e.target.value))}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
          </div>
        </div>

        {/* Other Limits */}
        <div>
          <h4 className="font-medium mb-3">Other Limits</h4>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Max Slippage %</label>
              <div className="relative">
                <input
                  type="number"
                  value={formData.slippageLimit}
                  onChange={(e) => updateConfig('slippageLimit', parseFloat(e.target.value))}
                  step={0.1}
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-8"
                />
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground">%</span>
              </div>
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Max Margin Utilization %</label>
              <div className="relative">
                <input
                  type="number"
                  value={formData.marginUtilLimit}
                  onChange={(e) => updateConfig('marginUtilLimit', parseInt(e.target.value))}
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-8"
                />
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground">%</span>
              </div>
            </div>
          </div>
        </div>

        {/* Kill Switch Thresholds */}
        <div className="p-4 bg-red-500/5 border border-red-500/30 rounded-lg">
          <div className="flex items-center gap-2 mb-3">
            <AlertTriangle className="w-4 h-4 text-red-500" />
            <h4 className="font-medium text-red-500">Kill Switch Thresholds</h4>
          </div>
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Consecutive Losses</label>
              <input
                type="number"
                value={formData.killSwitchThresholds.consecutiveLosses}
                onChange={(e) => updateConfig('killSwitchThresholds.consecutiveLosses', parseInt(e.target.value))}
                min={1}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">Daily Loss % Trigger</label>
              <div className="relative">
                <input
                  type="number"
                  value={formData.killSwitchThresholds.dailyLossPercent}
                  onChange={(e) => updateConfig('killSwitchThresholds.dailyLossPercent', parseFloat(e.target.value))}
                  step={0.1}
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-8"
                />
                <span className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground">%</span>
              </div>
            </div>
            <div>
              <label className="block text-xs text-muted-foreground mb-1">VIX Spike Threshold</label>
              <input
                type="number"
                value={formData.killSwitchThresholds.vixSpike}
                onChange={(e) => updateConfig('killSwitchThresholds.vixSpike', parseInt(e.target.value))}
                className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
              />
            </div>
          </div>
        </div>
      </div>

      {/* Actions */}
      <div className="px-4 py-3 border-t border-border flex items-center justify-end gap-2 bg-muted/30">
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

