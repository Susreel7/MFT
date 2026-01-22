'use client';

import { useState } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { ShoppingCart, Loader2, AlertCircle, ChevronDown } from 'lucide-react';

interface OrderEntryProps {
  onSubmit?: (order: OrderDetails) => void;
  isSubmitting?: boolean;
}

interface OrderDetails {
  instrument: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  price: number;
  orderType: 'LIMIT' | 'MARKET' | 'SL' | 'SLM';
  algo: 'PASSIVE' | 'AGGRESSIVE' | 'SMART';
}

const INSTRUMENTS = [
  { label: 'NIFTY 25800 CE', value: 'NIFTY25800CE', ltp: 149.5, lotSize: 25 },
  { label: 'NIFTY 25850 CE', value: 'NIFTY25850CE', ltp: 125.0, lotSize: 25 },
  { label: 'NIFTY 25750 PE', value: 'NIFTY25750PE', ltp: 165.0, lotSize: 25 },
  { label: 'NIFTY 25700 PE', value: 'NIFTY25700PE', ltp: 185.5, lotSize: 25 },
  { label: 'BANKNIFTY 54000 CE', value: 'BN54000CE', ltp: 320.0, lotSize: 15 },
  { label: 'BANKNIFTY 54000 PE', value: 'BN54000PE', ltp: 280.0, lotSize: 15 },
];

export function OrderEntry({ onSubmit, isSubmitting = false }: OrderEntryProps) {
  const [order, setOrder] = useState<OrderDetails>({
    instrument: 'NIFTY25800CE',
    side: 'BUY',
    quantity: 25,
    price: 150,
    orderType: 'LIMIT',
    algo: 'PASSIVE',
  });
  const [showDropdown, setShowDropdown] = useState(false);

  const selectedInstrument = INSTRUMENTS.find((i) => i.value === order.instrument);
  const lotSize = selectedInstrument?.lotSize || 25;
  const ltp = selectedInstrument?.ltp || 0;
  const marginRequired = order.quantity * order.price * 0.1; // Simplified margin calc

  const handleSubmit = () => {
    onSubmit?.(order);
  };

  const isValid = order.quantity > 0 && order.quantity % lotSize === 0 && order.price > 0;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Order Entry</h3>
      </div>

      <div className="p-4 space-y-4">
        {/* Instrument Selector */}
        <div>
          <label className="block text-sm font-medium mb-1">Instrument</label>
          <div className="relative">
            <button
              onClick={() => setShowDropdown(!showDropdown)}
              className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-left flex items-center justify-between"
            >
              <span>{selectedInstrument?.label || 'Select instrument'}</span>
              <ChevronDown className="w-4 h-4 text-muted-foreground" />
            </button>
            {showDropdown && (
              <div className="absolute z-10 mt-1 w-full bg-card border border-border rounded-lg shadow-lg max-h-48 overflow-y-auto">
                {INSTRUMENTS.map((inst) => (
                  <button
                    key={inst.value}
                    onClick={() => {
                      setOrder({ ...order, instrument: inst.value, quantity: inst.lotSize });
                      setShowDropdown(false);
                    }}
                    className="w-full px-3 py-2 text-left hover:bg-muted transition-colors flex items-center justify-between"
                  >
                    <span>{inst.label}</span>
                    <span className="text-xs text-muted-foreground">LTP: {formatCurrency(inst.ltp)}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Side Toggle */}
        <div>
          <label className="block text-sm font-medium mb-1">Side</label>
          <div className="grid grid-cols-2 gap-2">
            <button
              onClick={() => setOrder({ ...order, side: 'BUY' })}
              className={cn(
                'py-2 rounded-lg font-bold transition-colors',
                order.side === 'BUY'
                  ? 'bg-green-500 text-white'
                  : 'bg-muted text-muted-foreground hover:bg-green-500/20'
              )}
            >
              BUY
            </button>
            <button
              onClick={() => setOrder({ ...order, side: 'SELL' })}
              className={cn(
                'py-2 rounded-lg font-bold transition-colors',
                order.side === 'SELL'
                  ? 'bg-red-500 text-white'
                  : 'bg-muted text-muted-foreground hover:bg-red-500/20'
              )}
            >
              SELL
            </button>
          </div>
        </div>

        {/* Quantity */}
        <div>
          <label className="block text-sm font-medium mb-1">Quantity</label>
          <input
            type="number"
            value={order.quantity}
            onChange={(e) => setOrder({ ...order, quantity: parseInt(e.target.value) || 0 })}
            step={lotSize}
            min={lotSize}
            className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
          />
          <p className="text-xs text-muted-foreground mt-1">Lot size: {lotSize}</p>
          {order.quantity % lotSize !== 0 && (
            <p className="text-xs text-red-500 mt-1 flex items-center gap-1">
              <AlertCircle className="w-3 h-3" />
              Quantity must be a multiple of {lotSize}
            </p>
          )}
        </div>

        {/* Price */}
        <div>
          <label className="block text-sm font-medium mb-1">Price</label>
          <div className="relative">
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground">₹</span>
            <input
              type="number"
              value={order.price}
              onChange={(e) => setOrder({ ...order, price: parseFloat(e.target.value) || 0 })}
              step={0.05}
              className="w-full pl-8 pr-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
            />
          </div>
          <p className="text-xs text-muted-foreground mt-1">LTP: {formatCurrency(ltp)}</p>
        </div>

        {/* Order Type */}
        <div>
          <label className="block text-sm font-medium mb-1">Order Type</label>
          <select
            value={order.orderType}
            onChange={(e) => setOrder({ ...order, orderType: e.target.value as any })}
            className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
          >
            <option value="LIMIT">LIMIT</option>
            <option value="MARKET">MARKET</option>
            <option value="SL">STOP LOSS</option>
            <option value="SLM">SL MARKET</option>
          </select>
        </div>

        {/* Execution Algo */}
        <div>
          <label className="block text-sm font-medium mb-1">Execution Algo</label>
          <select
            value={order.algo}
            onChange={(e) => setOrder({ ...order, algo: e.target.value as any })}
            className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
          >
            <option value="PASSIVE">PASSIVE - Wait at best bid/ask</option>
            <option value="AGGRESSIVE">AGGRESSIVE - Cross spread</option>
            <option value="SMART">SMART - Auto-adapt</option>
          </select>
        </div>

        {/* Margin Preview */}
        <div className="p-3 bg-muted/30 rounded-lg">
          <div className="flex items-center justify-between text-sm">
            <span className="text-muted-foreground">Margin Required</span>
            <span className="font-mono font-bold">{formatCurrency(marginRequired)}</span>
          </div>
          <div className="flex items-center justify-between text-sm mt-1">
            <span className="text-muted-foreground">Order Value</span>
            <span className="font-mono">{formatCurrency(order.quantity * order.price)}</span>
          </div>
        </div>

        {/* Submit Button */}
        <button
          onClick={handleSubmit}
          disabled={isSubmitting || !isValid}
          className={cn(
            'w-full py-3 rounded-lg font-bold flex items-center justify-center gap-2 transition-all',
            isSubmitting || !isValid
              ? 'bg-muted text-muted-foreground cursor-not-allowed'
              : order.side === 'BUY'
              ? 'bg-green-500 text-white hover:bg-green-600'
              : 'bg-red-500 text-white hover:bg-red-600'
          )}
        >
          {isSubmitting ? (
            <>
              <Loader2 className="w-5 h-5 animate-spin" />
              Placing Order...
            </>
          ) : (
            <>
              <ShoppingCart className="w-5 h-5" />
              {order.side} {order.quantity} @ {formatCurrency(order.price)}
            </>
          )}
        </button>
      </div>
    </div>
  );
}

