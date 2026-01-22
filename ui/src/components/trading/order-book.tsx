'use client';

import { useState, useEffect, useMemo } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { ArrowUp, ArrowDown, Activity, Wifi, WifiOff } from 'lucide-react';

interface OrderBookLevel {
  price: number;
  quantity: number;
  orders: number;
}

interface DepthData {
  buy: Array<{ price: number; quantity: number; orders: number }>;
  sell: Array<{ price: number; quantity: number; orders: number }>;
}

interface RecentTrade {
  price: number;
  quantity: number;
  side: 'BUY' | 'SELL';
  time: string;
}

interface OrderBookProps {
  bids?: OrderBookLevel[];
  asks?: OrderBookLevel[];
  depth?: DepthData;
  ltp?: number;
  spread?: number;
  spreadBps?: number;
  imbalance?: number;
  recentTrades?: RecentTrade[];
  isMock?: boolean;
}

// Generate sample order book data for fallback
function generateSampleOrderBook(midPrice: number): { bids: OrderBookLevel[]; asks: OrderBookLevel[] } {
  const bids: OrderBookLevel[] = [];
  const asks: OrderBookLevel[] = [];

  for (let i = 0; i < 5; i++) {
    bids.push({
      price: midPrice - (i + 1) * 0.5,
      quantity: Math.floor(Math.random() * 5000) + 500,
      orders: Math.floor(Math.random() * 20) + 1,
    });
    asks.push({
      price: midPrice + (i + 1) * 0.5,
      quantity: Math.floor(Math.random() * 5000) + 500,
      orders: Math.floor(Math.random() * 20) + 1,
    });
  }

  return { bids, asks };
}

function generateRecentTrades(midPrice: number): RecentTrade[] {
  const trades: RecentTrade[] = [];
  const now = new Date();

  for (let i = 0; i < 15; i++) {
    const time = new Date(now.getTime() - i * 3000);
    trades.push({
      price: midPrice + (Math.random() - 0.5) * 2,
      quantity: Math.floor(Math.random() * 100) + 10,
      side: Math.random() > 0.5 ? 'BUY' : 'SELL',
      time: time.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
    });
  }

  return trades;
}

export function OrderBook({
  bids: initialBids,
  asks: initialAsks,
  depth,
  ltp = 24500.50,
  spread: initialSpread = 1.0,
  spreadBps: initialSpreadBps = 4.08,
  imbalance: initialImbalance = 0.15,
  recentTrades: initialTrades,
  isMock = true,
}: OrderBookProps) {
  const [trades, setTrades] = useState<RecentTrade[]>([]);

  // Convert depth data to bids/asks or use fallback
  const { bids, asks } = useMemo(() => {
    // Use depth data from Kite API if available
    if (depth?.buy && depth?.sell) {
      return {
        bids: depth.buy.map(b => ({
          price: b.price,
          quantity: b.quantity,
          orders: b.orders,
        })),
        asks: depth.sell.map(a => ({
          price: a.price,
          quantity: a.quantity,
          orders: a.orders,
        })),
      };
    }
    // Use direct bids/asks if provided
    if (initialBids && initialAsks) {
      return { bids: initialBids, asks: initialAsks };
    }
    // Generate sample data
    return generateSampleOrderBook(ltp);
  }, [depth, initialBids, initialAsks, ltp]);

  // Calculate spread from actual data
  const spread = useMemo(() => {
    if (asks.length > 0 && bids.length > 0) {
      return asks[0].price - bids[0].price;
    }
    return initialSpread;
  }, [asks, bids, initialSpread]);

  const spreadBps = useMemo(() => {
    if (ltp > 0) {
      return (spread / ltp) * 10000;
    }
    return initialSpreadBps;
  }, [spread, ltp, initialSpreadBps]);

  // Calculate imbalance
  const imbalance = useMemo(() => {
    const totalBid = bids.reduce((sum, b) => sum + b.quantity, 0);
    const totalAsk = asks.reduce((sum, a) => sum + a.quantity, 0);
    const total = totalBid + totalAsk;
    if (total === 0) return initialImbalance;
    return (totalBid - totalAsk) / total;
  }, [bids, asks, initialImbalance]);

  useEffect(() => {
    setTrades(initialTrades || generateRecentTrades(ltp));
  }, [initialTrades, ltp]);

  const maxQuantity = Math.max(
    ...bids.map((b) => b.quantity),
    ...asks.map((a) => a.quantity),
    1 // Prevent division by zero
  );

  const totalBidQuantity = bids.reduce((sum, b) => sum + b.quantity, 0);
  const totalAskQuantity = asks.reduce((sum, a) => sum + a.quantity, 0);

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border flex items-center justify-between bg-muted/30">
        <div className="flex items-center gap-2">
          <h3 className="font-semibold">Order Book</h3>
          {!isMock && depth ? (
            <span className="flex items-center gap-1 text-xs bg-green-500/10 text-green-500 px-2 py-0.5 rounded">
              <Wifi className="w-3 h-3" />
              LIVE
            </span>
          ) : (
            <span className="flex items-center gap-1 text-xs bg-yellow-500/10 text-yellow-500 px-2 py-0.5 rounded">
              <WifiOff className="w-3 h-3" />
              DEMO
            </span>
          )}
        </div>
        <div className="text-right">
          <p className="text-xs text-muted-foreground">LTP</p>
          <p className="font-bold font-mono">{formatCurrency(ltp)}</p>
        </div>
      </div>

      <div className="grid grid-cols-2 divide-x divide-border">
        {/* Bid Side */}
        <div className="p-2">
          <div className="text-xs text-muted-foreground mb-2 flex justify-between px-1">
            <span>Qty</span>
            <span>Bid</span>
          </div>
          {bids.slice(0, 5).map((level, i) => (
            <div
              key={i}
              className="relative flex justify-between items-center py-0.5 px-1 text-sm hover:bg-muted/30"
            >
              {/* Depth bar */}
              <div
                className="absolute right-0 top-0 h-full bg-green-500/20"
                style={{ width: `${(level.quantity / maxQuantity) * 100}%` }}
              />
              <span className="font-mono text-xs relative z-10">{level.quantity.toLocaleString()}</span>
              <span className="font-mono text-xs font-medium text-green-500 relative z-10">
                {level.price.toFixed(2)}
              </span>
            </div>
          ))}
          <div className="mt-2 pt-2 border-t border-border text-xs text-muted-foreground flex justify-between px-1">
            <span>Total</span>
            <span className="font-mono text-green-500">{totalBidQuantity.toLocaleString()}</span>
          </div>
        </div>

        {/* Ask Side */}
        <div className="p-2">
          <div className="text-xs text-muted-foreground mb-2 flex justify-between px-1">
            <span>Ask</span>
            <span>Qty</span>
          </div>
          {asks.slice(0, 5).map((level, i) => (
            <div
              key={i}
              className="relative flex justify-between items-center py-0.5 px-1 text-sm hover:bg-muted/30"
            >
              {/* Depth bar */}
              <div
                className="absolute left-0 top-0 h-full bg-red-500/20"
                style={{ width: `${(level.quantity / maxQuantity) * 100}%` }}
              />
              <span className="font-mono text-xs font-medium text-red-500 relative z-10">
                {level.price.toFixed(2)}
              </span>
              <span className="font-mono text-xs relative z-10">{level.quantity.toLocaleString()}</span>
            </div>
          ))}
          <div className="mt-2 pt-2 border-t border-border text-xs text-muted-foreground flex justify-between px-1">
            <span className="font-mono text-red-500">{totalAskQuantity.toLocaleString()}</span>
            <span>Total</span>
          </div>
        </div>
      </div>

      {/* Spread & Imbalance */}
      <div className="px-4 py-3 border-t border-border grid grid-cols-2 gap-4">
        <div>
          <p className="text-xs text-muted-foreground">Spread</p>
          <p className="font-mono">
            {formatCurrency(spread)} <span className="text-muted-foreground text-xs">({spreadBps.toFixed(2)} bps)</span>
          </p>
        </div>
        <div>
          <p className="text-xs text-muted-foreground">Imbalance</p>
          <div className="flex items-center gap-2">
            {imbalance > 0 ? (
              <ArrowUp className="w-4 h-4 text-green-500" />
            ) : (
              <ArrowDown className="w-4 h-4 text-red-500" />
            )}
            <span className={cn('font-mono', imbalance > 0 ? 'text-green-500' : 'text-red-500')}>
              {imbalance > 0 ? '+' : ''}{(imbalance * 100).toFixed(1)}%
            </span>
          </div>
        </div>
      </div>

      {/* Recent Trades */}
      <div className="border-t border-border">
        <div className="px-4 py-2 bg-muted/30 flex items-center gap-2">
          <Activity className="w-4 h-4 text-muted-foreground" />
          <span className="text-sm font-medium">Recent Trades</span>
        </div>
        <div className="max-h-32 overflow-y-auto">
          {trades.slice(0, 10).map((trade, i) => (
            <div
              key={i}
              className="flex items-center justify-between px-4 py-1 text-xs border-b border-border/50 last:border-0"
            >
              <span className="text-muted-foreground">{trade.time}</span>
              <span className="font-mono">{trade.quantity}</span>
              <span className={cn('font-mono', trade.side === 'BUY' ? 'text-green-500' : 'text-red-500')}>
                {trade.price.toFixed(2)}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
