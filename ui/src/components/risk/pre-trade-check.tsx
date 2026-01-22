'use client';

import { useState } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { Shield, Check, X, AlertTriangle, Loader2, Play } from 'lucide-react';

interface TradeDetails {
  symbol: string;
  action: 'BUY' | 'SELL';
  quantity: number;
  price: number;
  orderType: 'MARKET' | 'LIMIT';
}

interface ValidationCheck {
  name: string;
  status: 'pass' | 'fail' | 'warning' | 'pending';
  message: string;
  details?: string;
}

interface PreTradeCheckProps {
  trade?: TradeDetails;
  onValidate?: (trade: TradeDetails) => void;
  isValidating?: boolean;
}

const SAMPLE_CHECKS: ValidationCheck[] = [
  { name: 'Daily Trade Limit', status: 'pass', message: '2/3 trades used', details: '1 trade remaining' },
  { name: 'Position Size', status: 'pass', message: 'Within limit', details: '50 lots (max: 100)' },
  { name: 'Daily Loss Limit', status: 'pass', message: '-₹1,200 of -₹3,000', details: '60% used' },
  { name: 'Greek Limits', status: 'warning', message: 'Delta will be at 85%', details: 'Delta: 42.5 (limit: 50)' },
  { name: 'Margin Requirement', status: 'pass', message: '₹25,000 required', details: 'Available: ₹80,000' },
  { name: 'Time Window', status: 'pass', message: 'Within trading hours', details: '2h 15m remaining' },
  { name: 'VIX Check', status: 'pass', message: 'VIX normal (14.5)', details: 'Threshold: 25' },
  { name: 'API Connectivity', status: 'pass', message: 'Connected (12ms)', details: 'Broker online' },
];

export function PreTradeCheck({ trade, onValidate, isValidating = false }: PreTradeCheckProps) {
  const [tradeDetails, setTradeDetails] = useState<TradeDetails>(trade || {
    symbol: 'NIFTY 24500 CE',
    action: 'BUY',
    quantity: 50,
    price: 150,
    orderType: 'LIMIT',
  });
  const [checks, setChecks] = useState<ValidationCheck[]>([]);
  const [hasValidated, setHasValidated] = useState(false);

  const handleValidate = () => {
    setHasValidated(true);
    // Simulate validation
    setChecks(SAMPLE_CHECKS);
    onValidate?.(tradeDetails);
  };

  const passCount = checks.filter(c => c.status === 'pass').length;
  const failCount = checks.filter(c => c.status === 'fail').length;
  const warnCount = checks.filter(c => c.status === 'warning').length;
  const allPassed = failCount === 0 && checks.length > 0;

  const estimatedSlippage = (tradeDetails.quantity * tradeDetails.price * 0.0002).toFixed(2);
  const estimatedCost = (tradeDetails.quantity * tradeDetails.price * 50).toFixed(0);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center gap-2">
        <Shield className="w-5 h-5 text-primary" />
        <h3 className="font-semibold">Pre-Trade Validation</h3>
      </div>

      {/* Trade Input */}
      <div className="p-4 border-b border-border">
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Symbol</label>
            <input
              type="text"
              value={tradeDetails.symbol}
              onChange={(e) => setTradeDetails({ ...tradeDetails, symbol: e.target.value })}
              className="w-full px-2 py-1.5 bg-muted border border-border rounded text-sm"
            />
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Action</label>
            <select
              value={tradeDetails.action}
              onChange={(e) => setTradeDetails({ ...tradeDetails, action: e.target.value as 'BUY' | 'SELL' })}
              className="w-full px-2 py-1.5 bg-muted border border-border rounded text-sm"
            >
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Quantity</label>
            <input
              type="number"
              value={tradeDetails.quantity}
              onChange={(e) => setTradeDetails({ ...tradeDetails, quantity: parseInt(e.target.value) })}
              className="w-full px-2 py-1.5 bg-muted border border-border rounded text-sm font-mono"
            />
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Price</label>
            <input
              type="number"
              value={tradeDetails.price}
              onChange={(e) => setTradeDetails({ ...tradeDetails, price: parseFloat(e.target.value) })}
              className="w-full px-2 py-1.5 bg-muted border border-border rounded text-sm font-mono"
            />
          </div>
          <div>
            <label className="block text-xs text-muted-foreground mb-1">Type</label>
            <select
              value={tradeDetails.orderType}
              onChange={(e) => setTradeDetails({ ...tradeDetails, orderType: e.target.value as 'MARKET' | 'LIMIT' })}
              className="w-full px-2 py-1.5 bg-muted border border-border rounded text-sm"
            >
              <option value="LIMIT">LIMIT</option>
              <option value="MARKET">MARKET</option>
            </select>
          </div>
        </div>

        <button
          onClick={handleValidate}
          disabled={isValidating}
          className="mt-4 w-full py-2 bg-primary text-primary-foreground rounded-lg font-medium flex items-center justify-center gap-2 hover:bg-primary/90 disabled:opacity-50"
        >
          {isValidating ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Validating...
            </>
          ) : (
            <>
              <Play className="w-4 h-4" />
              Run Validation
            </>
          )}
        </button>
      </div>

      {/* Validation Results */}
      {hasValidated && (
        <>
          {/* Summary */}
          <div className={cn(
            'px-4 py-3 border-b border-border',
            allPassed ? 'bg-green-500/10' : failCount > 0 ? 'bg-red-500/10' : 'bg-yellow-500/10'
          )}>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                {allPassed ? (
                  <Check className="w-5 h-5 text-green-500" />
                ) : failCount > 0 ? (
                  <X className="w-5 h-5 text-red-500" />
                ) : (
                  <AlertTriangle className="w-5 h-5 text-yellow-500" />
                )}
                <span className={cn(
                  'font-bold',
                  allPassed ? 'text-green-500' : failCount > 0 ? 'text-red-500' : 'text-yellow-500'
                )}>
                  {allPassed ? 'All Checks Passed' : failCount > 0 ? 'Validation Failed' : 'Warnings Present'}
                </span>
              </div>
              <div className="flex items-center gap-3 text-sm">
                <span className="text-green-500">{passCount} pass</span>
                {warnCount > 0 && <span className="text-yellow-500">{warnCount} warn</span>}
                {failCount > 0 && <span className="text-red-500">{failCount} fail</span>}
              </div>
            </div>
          </div>

          {/* Individual Checks */}
          <div className="p-4 space-y-2">
            {checks.map((check) => (
              <div
                key={check.name}
                className={cn(
                  'flex items-center justify-between p-2 rounded-lg',
                  check.status === 'pass' && 'bg-green-500/5',
                  check.status === 'fail' && 'bg-red-500/10',
                  check.status === 'warning' && 'bg-yellow-500/10'
                )}
              >
                <div className="flex items-center gap-2">
                  {check.status === 'pass' && <Check className="w-4 h-4 text-green-500" />}
                  {check.status === 'fail' && <X className="w-4 h-4 text-red-500" />}
                  {check.status === 'warning' && <AlertTriangle className="w-4 h-4 text-yellow-500" />}
                  <span className="text-sm">{check.name}</span>
                </div>
                <div className="text-right">
                  <p className={cn(
                    'text-sm',
                    check.status === 'pass' && 'text-green-500',
                    check.status === 'fail' && 'text-red-500',
                    check.status === 'warning' && 'text-yellow-500'
                  )}>
                    {check.message}
                  </p>
                  {check.details && (
                    <p className="text-xs text-muted-foreground">{check.details}</p>
                  )}
                </div>
              </div>
            ))}
          </div>

          {/* Cost Estimates */}
          <div className="px-4 pb-4">
            <div className="p-3 bg-muted/30 rounded-lg grid grid-cols-3 gap-4">
              <div>
                <p className="text-xs text-muted-foreground">Margin Required</p>
                <p className="font-mono font-bold">₹25,000</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Est. Slippage</p>
                <p className="font-mono font-bold">₹{estimatedSlippage}</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Total Value</p>
                <p className="font-mono font-bold">₹{parseInt(estimatedCost).toLocaleString()}</p>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

