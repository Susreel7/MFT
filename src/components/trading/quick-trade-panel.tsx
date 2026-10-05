'use client';

import { useState } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { Plus, Minus, Calculator, AlertTriangle, TrendingUp, TrendingDown } from 'lucide-react';

interface Leg {
  strike: number;
  type: 'CE' | 'PE';
  side: 'BUY' | 'SELL';
  quantity: number;
  price?: number;
}

interface SpreadPreset {
  name: string;
  description: string;
  legs: Omit<Leg, 'strike' | 'price'>[];
  direction: 'bullish' | 'bearish' | 'neutral';
}

const SPREAD_PRESETS: SpreadPreset[] = [
  {
    name: 'Bull Call Spread',
    description: 'Buy ATM Call, Sell OTM Call',
    direction: 'bullish',
    legs: [
      { type: 'CE', side: 'BUY', quantity: 1 },
      { type: 'CE', side: 'SELL', quantity: 1 },
    ],
  },
  {
    name: 'Bear Put Spread',
    description: 'Buy ATM Put, Sell OTM Put',
    direction: 'bearish',
    legs: [
      { type: 'PE', side: 'BUY', quantity: 1 },
      { type: 'PE', side: 'SELL', quantity: 1 },
    ],
  },
  {
    name: 'Iron Condor',
    description: 'Sell ATM Strangle, Buy OTM Strangle',
    direction: 'neutral',
    legs: [
      { type: 'PE', side: 'BUY', quantity: 1 },
      { type: 'PE', side: 'SELL', quantity: 1 },
      { type: 'CE', side: 'SELL', quantity: 1 },
      { type: 'CE', side: 'BUY', quantity: 1 },
    ],
  },
  {
    name: 'Straddle',
    description: 'Buy ATM Call + Put',
    direction: 'neutral',
    legs: [
      { type: 'CE', side: 'BUY', quantity: 1 },
      { type: 'PE', side: 'BUY', quantity: 1 },
    ],
  },
];

interface QuickTradePanelProps {
  spotPrice?: number;
  selectedLegs?: Leg[];
  onPlaceOrder?: (legs: Leg[]) => void;
}

export function QuickTradePanel({
  spotPrice = 24500,
  selectedLegs = [],
  onPlaceOrder,
}: QuickTradePanelProps) {
  const [legs, setLegs] = useState<Leg[]>(selectedLegs);
  const [lotSize, setLotSize] = useState(50);
  const [selectedPreset, setSelectedPreset] = useState<string | null>(null);

  const atmStrike = Math.round(spotPrice / 50) * 50;

  const addLeg = () => {
    setLegs([
      ...legs,
      { strike: atmStrike, type: 'CE', side: 'BUY', quantity: lotSize },
    ]);
  };

  const removeLeg = (index: number) => {
    setLegs(legs.filter((_, i) => i !== index));
  };

  const updateLeg = (index: number, updates: Partial<Leg>) => {
    setLegs(legs.map((leg, i) => (i === index ? { ...leg, ...updates } : leg)));
  };

  const applyPreset = (preset: SpreadPreset) => {
    const strikes = generateStrikes(atmStrike, preset.legs.length);
    const newLegs = preset.legs.map((leg, i) => ({
      ...leg,
      strike: strikes[i],
      quantity: lotSize,
    }));
    setLegs(newLegs);
    setSelectedPreset(preset.name);
  };

  const generateStrikes = (atm: number, count: number): number[] => {
    const strikes: number[] = [];
    const offset = Math.floor(count / 2);
    for (let i = 0; i < count; i++) {
      strikes.push(atm + (i - offset) * 50);
    }
    return strikes;
  };

  // Calculate estimated values
  const estimatedPremium = legs.reduce((sum, leg) => {
    const basePrice = 100 + Math.random() * 100;
    return sum + (leg.side === 'BUY' ? -basePrice : basePrice) * leg.quantity;
  }, 0);

  const estimatedMargin = Math.abs(estimatedPremium) * 2 + 15000;

  const handlePlaceOrder = () => {
    if (legs.length > 0) {
      onPlaceOrder?.(legs);
    }
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Quick Trade</h3>
      </div>

      {/* Preset Strategies */}
      <div className="p-4 border-b border-border">
        <p className="text-xs text-muted-foreground mb-2">Pre-configured Spreads</p>
        <div className="grid grid-cols-2 gap-2">
          {SPREAD_PRESETS.map((preset) => (
            <button
              key={preset.name}
              onClick={() => applyPreset(preset)}
              className={cn(
                'p-2 rounded-lg border text-left transition-all text-sm',
                selectedPreset === preset.name
                  ? 'border-primary bg-primary/10'
                  : 'border-border hover:border-primary/50'
              )}
            >
              <div className="flex items-center gap-2">
                {preset.direction === 'bullish' && <TrendingUp className="w-4 h-4 text-green-500" />}
                {preset.direction === 'bearish' && <TrendingDown className="w-4 h-4 text-red-500" />}
                {preset.direction === 'neutral' && <Minus className="w-4 h-4 text-yellow-500" />}
                <span className="font-medium">{preset.name}</span>
              </div>
              <p className="text-xs text-muted-foreground mt-1">{preset.description}</p>
            </button>
          ))}
        </div>
      </div>

      {/* Custom Leg Builder */}
      <div className="p-4 border-b border-border">
        <div className="flex items-center justify-between mb-3">
          <p className="text-sm font-medium">Position Legs</p>
          <button
            onClick={addLeg}
            className="flex items-center gap-1 px-2 py-1 bg-primary text-primary-foreground rounded text-xs hover:bg-primary/90"
          >
            <Plus className="w-3 h-3" />
            Add Leg
          </button>
        </div>

        {legs.length === 0 ? (
          <div className="text-center py-6 text-muted-foreground">
            <p className="text-sm">No legs added</p>
            <p className="text-xs mt-1">Select a preset or add custom legs</p>
          </div>
        ) : (
          <div className="space-y-2">
            {legs.map((leg, index) => (
              <div
                key={index}
                className={cn(
                  'p-2 rounded-lg border flex items-center gap-2',
                  leg.side === 'BUY' ? 'border-green-500/30 bg-green-500/5' : 'border-red-500/30 bg-red-500/5'
                )}
              >
                {/* Side */}
                <select
                  value={leg.side}
                  onChange={(e) => updateLeg(index, { side: e.target.value as 'BUY' | 'SELL' })}
                  className={cn(
                    'px-2 py-1 rounded text-xs font-bold',
                    leg.side === 'BUY' ? 'bg-green-500 text-white' : 'bg-red-500 text-white'
                  )}
                >
                  <option value="BUY">BUY</option>
                  <option value="SELL">SELL</option>
                </select>

                {/* Strike */}
                <input
                  type="number"
                  value={leg.strike}
                  onChange={(e) => updateLeg(index, { strike: Number(e.target.value) })}
                  step={50}
                  className="w-20 px-2 py-1 bg-muted border border-border rounded text-sm font-mono"
                />

                {/* Type */}
                <select
                  value={leg.type}
                  onChange={(e) => updateLeg(index, { type: e.target.value as 'CE' | 'PE' })}
                  className="px-2 py-1 bg-muted border border-border rounded text-sm"
                >
                  <option value="CE">CE</option>
                  <option value="PE">PE</option>
                </select>

                {/* Quantity */}
                <input
                  type="number"
                  value={leg.quantity}
                  onChange={(e) => updateLeg(index, { quantity: Number(e.target.value) })}
                  step={lotSize}
                  className="w-16 px-2 py-1 bg-muted border border-border rounded text-sm font-mono"
                />

                {/* Remove */}
                <button
                  onClick={() => removeLeg(index)}
                  className="p-1 hover:bg-muted rounded"
                >
                  <Minus className="w-4 h-4 text-muted-foreground" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Position Size & Margin */}
      <div className="p-4 border-b border-border space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Calculator className="w-4 h-4 text-muted-foreground" />
            <span className="text-sm text-muted-foreground">Lot Size</span>
          </div>
          <input
            type="number"
            value={lotSize}
            onChange={(e) => setLotSize(Number(e.target.value))}
            step={25}
            className="w-20 px-2 py-1 bg-muted border border-border rounded text-sm font-mono text-right"
          />
        </div>

        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">Est. Premium</span>
          <span className={cn('font-mono font-bold', estimatedPremium >= 0 ? 'text-green-500' : 'text-red-500')}>
            {formatCurrency(Math.abs(estimatedPremium))} {estimatedPremium >= 0 ? 'Credit' : 'Debit'}
          </span>
        </div>

        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">Est. Margin</span>
          <span className="font-mono font-bold">{formatCurrency(estimatedMargin)}</span>
        </div>
      </div>

      {/* Warning */}
      {legs.length > 0 && (
        <div className="px-4 py-2 bg-yellow-500/10 border-b border-yellow-500/30 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 text-yellow-500" />
          <span className="text-xs text-yellow-500">
            Review all legs before placing order
          </span>
        </div>
      )}

      {/* Place Order Button */}
      <div className="p-4">
        <button
          onClick={handlePlaceOrder}
          disabled={legs.length === 0}
          className={cn(
            'w-full py-3 rounded-lg font-bold text-sm transition-all',
            legs.length > 0
              ? 'bg-primary text-primary-foreground hover:bg-primary/90 active:scale-[0.98]'
              : 'bg-muted text-muted-foreground cursor-not-allowed'
          )}
        >
          {legs.length > 0 ? `Place Order (${legs.length} legs)` : 'Add Legs to Trade'}
        </button>
      </div>
    </div>
  );
}

