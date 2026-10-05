'use client';

import { useState } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { Plus, Minus, X, Calculator, Zap } from 'lucide-react';

interface Leg {
  id: string;
  strike: number;
  type: 'CE' | 'PE';
  side: 'BUY' | 'SELL';
  qty: number;
  price: number;
}

interface SpreadBuilderProps {
  spotPrice?: number;
  onSubmit?: (legs: Leg[]) => void;
}

const SPREAD_TEMPLATES = [
  { name: 'Bull Call Spread', legs: [
    { strike: 0, type: 'CE', side: 'BUY', offset: 0 },
    { strike: 0, type: 'CE', side: 'SELL', offset: 100 },
  ]},
  { name: 'Bear Put Spread', legs: [
    { strike: 0, type: 'PE', side: 'BUY', offset: 0 },
    { strike: 0, type: 'PE', side: 'SELL', offset: -100 },
  ]},
  { name: 'Long Straddle', legs: [
    { strike: 0, type: 'CE', side: 'BUY', offset: 0 },
    { strike: 0, type: 'PE', side: 'BUY', offset: 0 },
  ]},
  { name: 'Short Strangle', legs: [
    { strike: 0, type: 'CE', side: 'SELL', offset: 100 },
    { strike: 0, type: 'PE', side: 'SELL', offset: -100 },
  ]},
  { name: 'Iron Condor', legs: [
    { strike: 0, type: 'PE', side: 'BUY', offset: -200 },
    { strike: 0, type: 'PE', side: 'SELL', offset: -100 },
    { strike: 0, type: 'CE', side: 'SELL', offset: 100 },
    { strike: 0, type: 'CE', side: 'BUY', offset: 200 },
  ]},
];

export function SpreadBuilder({ spotPrice = 24500, onSubmit }: SpreadBuilderProps) {
  const [legs, setLegs] = useState<Leg[]>([
    { id: '1', strike: 24500, type: 'CE', side: 'BUY', qty: 25, price: 150 },
    { id: '2', strike: 24600, type: 'CE', side: 'SELL', qty: 25, price: 100 },
  ]);

  const addLeg = () => {
    const newLeg: Leg = {
      id: Date.now().toString(),
      strike: Math.round(spotPrice / 100) * 100,
      type: 'CE',
      side: 'BUY',
      qty: 25,
      price: 100,
    };
    setLegs([...legs, newLeg]);
  };

  const removeLeg = (id: string) => {
    if (legs.length > 1) {
      setLegs(legs.filter((l) => l.id !== id));
    }
  };

  const updateLeg = (id: string, updates: Partial<Leg>) => {
    setLegs(legs.map((l) => (l.id === id ? { ...l, ...updates } : l)));
  };

  const applyTemplate = (template: typeof SPREAD_TEMPLATES[0]) => {
    const atmStrike = Math.round(spotPrice / 100) * 100;
    const newLegs: Leg[] = template.legs.map((t, i) => ({
      id: `${Date.now()}-${i}`,
      strike: atmStrike + t.offset,
      type: t.type as 'CE' | 'PE',
      side: t.side as 'BUY' | 'SELL',
      qty: 25,
      price: 100 + Math.abs(t.offset) * 0.2,
    }));
    setLegs(newLegs);
  };

  // Calculate net debit/credit
  const netPremium = legs.reduce((sum, leg) => {
    const value = leg.qty * leg.price;
    return leg.side === 'BUY' ? sum - value : sum + value;
  }, 0);

  const isDebit = netPremium < 0;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold">Spread Builder</h3>
        <span className="text-xs text-muted-foreground">Spot: {formatCurrency(spotPrice)}</span>
      </div>

      {/* Template Buttons */}
      <div className="px-4 py-2 border-b border-border flex items-center gap-2 overflow-x-auto">
        <Zap className="w-4 h-4 text-muted-foreground flex-shrink-0" />
        {SPREAD_TEMPLATES.map((template) => (
          <button
            key={template.name}
            onClick={() => applyTemplate(template)}
            className="px-2 py-1 text-xs bg-muted hover:bg-muted/80 rounded whitespace-nowrap transition-colors"
          >
            {template.name}
          </button>
        ))}
      </div>

      {/* Legs */}
      <div className="p-4 space-y-3">
        {legs.map((leg, i) => (
          <div key={leg.id} className="p-3 bg-muted/30 rounded-lg">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs text-muted-foreground">Leg {i + 1}</span>
              {legs.length > 1 && (
                <button
                  onClick={() => removeLeg(leg.id)}
                  className="p-1 hover:bg-muted rounded text-muted-foreground hover:text-red-500"
                >
                  <X className="w-4 h-4" />
                </button>
              )}
            </div>
            <div className="grid grid-cols-5 gap-2">
              <div>
                <label className="block text-[10px] text-muted-foreground mb-1">Strike</label>
                <input
                  type="number"
                  value={leg.strike}
                  onChange={(e) => updateLeg(leg.id, { strike: parseInt(e.target.value) })}
                  step={50}
                  className="w-full px-2 py-1 bg-muted border border-border rounded text-sm font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-1">Type</label>
                <select
                  value={leg.type}
                  onChange={(e) => updateLeg(leg.id, { type: e.target.value as 'CE' | 'PE' })}
                  className="w-full px-2 py-1 bg-muted border border-border rounded text-sm"
                >
                  <option value="CE">CE</option>
                  <option value="PE">PE</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-1">Side</label>
                <select
                  value={leg.side}
                  onChange={(e) => updateLeg(leg.id, { side: e.target.value as 'BUY' | 'SELL' })}
                  className={cn(
                    'w-full px-2 py-1 border border-border rounded text-sm font-bold',
                    leg.side === 'BUY' ? 'bg-green-500/10 text-green-500' : 'bg-red-500/10 text-red-500'
                  )}
                >
                  <option value="BUY">BUY</option>
                  <option value="SELL">SELL</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-1">Qty</label>
                <input
                  type="number"
                  value={leg.qty}
                  onChange={(e) => updateLeg(leg.id, { qty: parseInt(e.target.value) })}
                  step={25}
                  className="w-full px-2 py-1 bg-muted border border-border rounded text-sm font-mono"
                />
              </div>
              <div>
                <label className="block text-[10px] text-muted-foreground mb-1">Price</label>
                <input
                  type="number"
                  value={leg.price}
                  onChange={(e) => updateLeg(leg.id, { price: parseFloat(e.target.value) })}
                  step={0.5}
                  className="w-full px-2 py-1 bg-muted border border-border rounded text-sm font-mono"
                />
              </div>
            </div>
          </div>
        ))}

        {/* Add Leg Button */}
        <button
          onClick={addLeg}
          className="w-full py-2 border border-dashed border-border rounded-lg text-sm text-muted-foreground hover:text-foreground hover:border-primary/50 transition-colors flex items-center justify-center gap-2"
        >
          <Plus className="w-4 h-4" />
          Add Leg
        </button>
      </div>

      {/* Summary */}
      <div className="px-4 pb-4">
        <div className={cn(
          'p-3 rounded-lg flex items-center justify-between',
          isDebit ? 'bg-red-500/10' : 'bg-green-500/10'
        )}>
          <div className="flex items-center gap-2">
            <Calculator className="w-4 h-4 text-muted-foreground" />
            <span className="text-sm">Net {isDebit ? 'Debit' : 'Credit'}</span>
          </div>
          <span className={cn(
            'font-mono font-bold text-lg',
            isDebit ? 'text-red-500' : 'text-green-500'
          )}>
            {formatCurrency(Math.abs(netPremium))}
          </span>
        </div>

        {/* Simplified Payoff Preview */}
        <div className="mt-4">
          <h4 className="text-xs text-muted-foreground mb-2">Payoff Preview (at expiry)</h4>
          <div className="h-16 bg-muted rounded-lg flex items-center justify-center text-xs text-muted-foreground">
            Max Loss: {formatCurrency(isDebit ? Math.abs(netPremium) : 99999)} | 
            Max Profit: {formatCurrency(isDebit ? 99999 : Math.abs(netPremium))}
          </div>
        </div>

        {/* Submit */}
        <button
          onClick={() => onSubmit?.(legs)}
          className="w-full mt-4 py-3 bg-primary text-primary-foreground rounded-lg font-bold hover:bg-primary/90"
        >
          Place Spread Order ({legs.length} legs)
        </button>
      </div>
    </div>
  );
}

