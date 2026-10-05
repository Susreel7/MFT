'use client';

import { useState } from 'react';
import { cn, formatCurrency, formatTime, getRelativeTime } from '@/lib/utils';
import { X, Edit3, Clock, CheckCircle, AlertCircle, Loader2 } from 'lucide-react';

interface Order {
  id: string;
  instrument: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  filledQty: number;
  price: number;
  avgFillPrice?: number;
  status: 'PENDING' | 'PARTIAL' | 'OPEN' | 'TRIGGERED';
  sentAt: string;
  orderType: 'LIMIT' | 'MARKET' | 'SL' | 'SLM';
}

interface ActiveOrdersProps {
  orders?: Order[];
  onModify?: (orderId: string) => void;
  onCancel?: (orderId: string) => void;
  onCancelRemaining?: (orderId: string) => void;
}

const SAMPLE_ORDERS: Order[] = [
  {
    id: 'ORD001',
    instrument: 'NIFTY 25800 CE',
    side: 'BUY',
    quantity: 25,
    filledQty: 0,
    price: 150,
    status: 'PENDING',
    sentAt: new Date(Date.now() - 5 * 60 * 1000).toISOString(),
    orderType: 'LIMIT',
  },
  {
    id: 'ORD002',
    instrument: 'NIFTY 25850 CE',
    side: 'SELL',
    quantity: 25,
    filledQty: 15,
    price: 125,
    avgFillPrice: 124.5,
    status: 'PARTIAL',
    sentAt: new Date(Date.now() - 3 * 60 * 1000).toISOString(),
    orderType: 'LIMIT',
  },
];

const STATUS_CONFIG = {
  PENDING: { color: 'text-yellow-500', bg: 'bg-yellow-500/10', icon: Clock },
  PARTIAL: { color: 'text-blue-500', bg: 'bg-blue-500/10', icon: Loader2 },
  OPEN: { color: 'text-green-500', bg: 'bg-green-500/10', icon: CheckCircle },
  TRIGGERED: { color: 'text-orange-500', bg: 'bg-orange-500/10', icon: AlertCircle },
};

export function ActiveOrders({ orders = SAMPLE_ORDERS, onModify, onCancel, onCancelRemaining }: ActiveOrdersProps) {
  const [cancelingId, setCancelingId] = useState<string | null>(null);

  const handleCancel = (orderId: string) => {
    setCancelingId(orderId);
    setTimeout(() => {
      onCancel?.(orderId);
      setCancelingId(null);
    }, 1000);
  };

  if (orders.length === 0) {
    return (
      <div className="bg-card rounded-lg border border-border p-6 text-center text-muted-foreground">
        No active orders
      </div>
    );
  }

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold">Active Orders ({orders.length})</h3>
      </div>

      <div className="divide-y divide-border">
        {orders.map((order) => {
          const config = STATUS_CONFIG[order.status];
          const Icon = config.icon;
          const fillPercent = (order.filledQty / order.quantity) * 100;

          return (
            <div key={order.id} className="p-4 hover:bg-muted/30 transition-colors">
              {/* Header Row */}
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-3">
                  <span className="text-xs text-muted-foreground font-mono">#{order.id}</span>
                  <span className="font-medium">{order.instrument}</span>
                  <span
                    className={cn(
                      'px-2 py-0.5 rounded text-xs font-bold',
                      order.side === 'BUY' ? 'bg-green-500/10 text-green-500' : 'bg-red-500/10 text-red-500'
                    )}
                  >
                    {order.side}
                  </span>
                </div>
                <div className={cn('flex items-center gap-1 text-xs', config.color)}>
                  <Icon className={cn('w-3 h-3', order.status === 'PARTIAL' && 'animate-spin')} />
                  <span className="font-medium">{order.status}</span>
                </div>
              </div>

              {/* Details Row */}
              <div className="flex items-center justify-between text-sm mb-3">
                <div className="flex items-center gap-4">
                  <span>
                    Qty: <span className="font-mono font-bold">{order.quantity}</span>
                  </span>
                  <span>
                    Price: <span className="font-mono font-bold">{formatCurrency(order.price)}</span>
                  </span>
                  <span className="text-xs text-muted-foreground px-1.5 py-0.5 bg-muted rounded">
                    {order.orderType}
                  </span>
                </div>
                <span className="text-xs text-muted-foreground">
                  Sent: {formatTime(order.sentAt)} ({getRelativeTime(order.sentAt)})
                </span>
              </div>

              {/* Fill Progress (for partial orders) */}
              {order.status === 'PARTIAL' && (
                <div className="mb-3">
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="text-muted-foreground">
                      Filled: {order.filledQty}/{order.quantity}
                    </span>
                    {order.avgFillPrice && (
                      <span className="text-muted-foreground">
                        Avg: {formatCurrency(order.avgFillPrice)}
                      </span>
                    )}
                  </div>
                  <div className="h-1.5 bg-muted rounded-full overflow-hidden">
                    <div
                      className="h-full bg-blue-500 rounded-full transition-all"
                      style={{ width: `${fillPercent}%` }}
                    />
                  </div>
                </div>
              )}

              {/* Action Buttons */}
              <div className="flex items-center gap-2">
                <button
                  onClick={() => onModify?.(order.id)}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted transition-colors"
                >
                  <Edit3 className="w-4 h-4" />
                  Modify
                </button>
                {order.status === 'PARTIAL' ? (
                  <button
                    onClick={() => onCancelRemaining?.(order.id)}
                    disabled={cancelingId === order.id}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-red-500/50 text-red-500 rounded-lg hover:bg-red-500/10 transition-colors disabled:opacity-50"
                  >
                    {cancelingId === order.id ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <X className="w-4 h-4" />
                    )}
                    Cancel Rest
                  </button>
                ) : (
                  <button
                    onClick={() => handleCancel(order.id)}
                    disabled={cancelingId === order.id}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-red-500/50 text-red-500 rounded-lg hover:bg-red-500/10 transition-colors disabled:opacity-50"
                  >
                    {cancelingId === order.id ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <X className="w-4 h-4" />
                    )}
                    Cancel
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

