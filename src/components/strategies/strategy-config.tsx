'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { X, RotateCcw, Save, ChevronDown, ChevronUp } from 'lucide-react';

interface StrategyConfigProps {
  strategyName: string;
  isOpen: boolean;
  onClose: () => void;
  onSave?: (config: any) => void;
}

interface ConfigSection {
  title: string;
  expanded: boolean;
}

export function StrategyConfig({ strategyName, isOpen, onClose, onSave }: StrategyConfigProps) {
  const [sections, setSections] = useState<Record<string, boolean>>({
    entry: true,
    exit: true,
    sizing: false,
    hours: false,
  });

  const [config, setConfig] = useState({
    // Entry Conditions
    atrCompressionThreshold: 0.7,
    minConfidence: 0.65,
    vixMin: 11,
    vixMax: 20,
    momentumThreshold: 0.1,
    orderFlowConfirmation: true,
    // Exit Conditions
    targetPercent: 50,
    stopLossPercent: 50,
    timeStopMinutes: 15,
    momentumReversalExit: true,
    // Position Sizing
    maxRiskPercent: 0.3,
    maxLots: 2,
    maxDailyTrades: 3,
    // Trading Hours
    startAfter: '09:25',
    stopBefore: '14:45',
  });

  const toggleSection = (section: string) => {
    setSections((prev) => ({ ...prev, [section]: !prev[section] }));
  };

  const updateConfig = (key: string, value: any) => {
    setConfig((prev) => ({ ...prev, [key]: value }));
  };

  const resetToDefault = () => {
    setConfig({
      atrCompressionThreshold: 0.7,
      minConfidence: 0.65,
      vixMin: 11,
      vixMax: 20,
      momentumThreshold: 0.1,
      orderFlowConfirmation: true,
      targetPercent: 50,
      stopLossPercent: 50,
      timeStopMinutes: 15,
      momentumReversalExit: true,
      maxRiskPercent: 0.3,
      maxLots: 2,
      maxDailyTrades: 3,
      startAfter: '09:25',
      stopBefore: '14:45',
    });
  };

  const handleSave = () => {
    onSave?.(config);
    onClose();
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" onClick={onClose} />

      {/* Modal */}
      <div className="relative bg-card border border-border rounded-lg shadow-xl w-full max-w-2xl max-h-[90vh] overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-border flex items-center justify-between bg-muted/30">
          <div>
            <h2 className="text-lg font-bold">Configure Strategy</h2>
            <p className="text-sm text-muted-foreground capitalize">{strategyName.replace(/_/g, ' ')}</p>
          </div>
          <button onClick={onClose} className="p-2 hover:bg-muted rounded-lg transition-colors">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="overflow-y-auto max-h-[calc(90vh-140px)]">
          {/* Entry Conditions */}
          <div className="border-b border-border">
            <button
              onClick={() => toggleSection('entry')}
              className="w-full px-6 py-3 flex items-center justify-between hover:bg-muted/30"
            >
              <span className="font-semibold">Entry Conditions</span>
              {sections.entry ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
            </button>
            {sections.entry && (
              <div className="px-6 pb-4 space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm text-muted-foreground mb-1">
                      ATR Compression Threshold
                    </label>
                    <input
                      type="number"
                      step="0.1"
                      min="0.5"
                      max="1.0"
                      value={config.atrCompressionThreshold}
                      onChange={(e) => updateConfig('atrCompressionThreshold', parseFloat(e.target.value))}
                      className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                    />
                    <span className="text-xs text-muted-foreground">Range: 0.5 - 1.0</span>
                  </div>
                  <div>
                    <label className="block text-sm text-muted-foreground mb-1">Min Confidence</label>
                    <input
                      type="number"
                      step="0.05"
                      min="0.5"
                      max="0.9"
                      value={config.minConfidence}
                      onChange={(e) => updateConfig('minConfidence', parseFloat(e.target.value))}
                      className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                    />
                    <span className="text-xs text-muted-foreground">Range: 0.5 - 0.9</span>
                  </div>
                </div>

                <div>
                  <label className="block text-sm text-muted-foreground mb-1">VIX Range</label>
                  <div className="flex items-center gap-2">
                    <input
                      type="number"
                      value={config.vixMin}
                      onChange={(e) => updateConfig('vixMin', parseInt(e.target.value))}
                      className="w-24 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                      placeholder="Min"
                    />
                    <span className="text-muted-foreground">to</span>
                    <input
                      type="number"
                      value={config.vixMax}
                      onChange={(e) => updateConfig('vixMax', parseInt(e.target.value))}
                      className="w-24 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                      placeholder="Max"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm text-muted-foreground mb-1">Momentum Threshold (%)</label>
                  <input
                    type="number"
                    step="0.05"
                    value={config.momentumThreshold}
                    onChange={(e) => updateConfig('momentumThreshold', parseFloat(e.target.value))}
                    className="w-32 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>

                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={config.orderFlowConfirmation}
                    onChange={(e) => updateConfig('orderFlowConfirmation', e.target.checked)}
                    className="w-4 h-4 rounded border-border"
                  />
                  <span className="text-sm">Order Flow Confirmation Required</span>
                </label>
              </div>
            )}
          </div>

          {/* Exit Conditions */}
          <div className="border-b border-border">
            <button
              onClick={() => toggleSection('exit')}
              className="w-full px-6 py-3 flex items-center justify-between hover:bg-muted/30"
            >
              <span className="font-semibold">Exit Conditions</span>
              {sections.exit ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
            </button>
            {sections.exit && (
              <div className="px-6 pb-4 space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm text-muted-foreground mb-1">Target (% of max profit)</label>
                    <input
                      type="number"
                      value={config.targetPercent}
                      onChange={(e) => updateConfig('targetPercent', parseInt(e.target.value))}
                      className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-sm text-muted-foreground mb-1">Stop Loss (% of entry)</label>
                    <input
                      type="number"
                      value={config.stopLossPercent}
                      onChange={(e) => updateConfig('stopLossPercent', parseInt(e.target.value))}
                      className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-sm text-muted-foreground mb-1">Time Stop (minutes)</label>
                  <input
                    type="number"
                    value={config.timeStopMinutes}
                    onChange={(e) => updateConfig('timeStopMinutes', parseInt(e.target.value))}
                    className="w-32 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>

                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={config.momentumReversalExit}
                    onChange={(e) => updateConfig('momentumReversalExit', e.target.checked)}
                    className="w-4 h-4 rounded border-border"
                  />
                  <span className="text-sm">Momentum Reversal Exit Enabled</span>
                </label>
              </div>
            )}
          </div>

          {/* Position Sizing */}
          <div className="border-b border-border">
            <button
              onClick={() => toggleSection('sizing')}
              className="w-full px-6 py-3 flex items-center justify-between hover:bg-muted/30"
            >
              <span className="font-semibold">Position Sizing</span>
              {sections.sizing ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
            </button>
            {sections.sizing && (
              <div className="px-6 pb-4 space-y-4">
                <div>
                  <label className="block text-sm text-muted-foreground mb-1">Max Risk Per Trade (% of capital)</label>
                  <input
                    type="number"
                    step="0.1"
                    value={config.maxRiskPercent}
                    onChange={(e) => updateConfig('maxRiskPercent', parseFloat(e.target.value))}
                    className="w-32 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-sm text-muted-foreground mb-1">Max Lots</label>
                  <input
                    type="number"
                    value={config.maxLots}
                    onChange={(e) => updateConfig('maxLots', parseInt(e.target.value))}
                    className="w-32 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-sm text-muted-foreground mb-1">Max Daily Trades</label>
                  <input
                    type="number"
                    value={config.maxDailyTrades}
                    onChange={(e) => updateConfig('maxDailyTrades', parseInt(e.target.value))}
                    className="w-32 px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
              </div>
            )}
          </div>

          {/* Trading Hours */}
          <div className="border-b border-border">
            <button
              onClick={() => toggleSection('hours')}
              className="w-full px-6 py-3 flex items-center justify-between hover:bg-muted/30"
            >
              <span className="font-semibold">Trading Hours</span>
              {sections.hours ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
            </button>
            {sections.hours && (
              <div className="px-6 pb-4 space-y-4">
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm text-muted-foreground mb-1">Start After (IST)</label>
                    <input
                      type="time"
                      value={config.startAfter}
                      onChange={(e) => updateConfig('startAfter', e.target.value)}
                      className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                    />
                  </div>
                  <div>
                    <label className="block text-sm text-muted-foreground mb-1">Stop Before (IST)</label>
                    <input
                      type="time"
                      value={config.stopBefore}
                      onChange={(e) => updateConfig('stopBefore', e.target.value)}
                      className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                    />
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-border flex items-center justify-between bg-muted/30">
          <button
            onClick={resetToDefault}
            className="flex items-center gap-2 px-4 py-2 text-sm rounded-lg hover:bg-muted transition-colors"
          >
            <RotateCcw className="w-4 h-4" />
            Reset to Default
          </button>
          <button
            onClick={handleSave}
            className="flex items-center gap-2 px-6 py-2 bg-primary text-primary-foreground rounded-lg font-medium hover:bg-primary/90"
          >
            <Save className="w-4 h-4" />
            Save Configuration
          </button>
        </div>
      </div>
    </div>
  );
}

