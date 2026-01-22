'use client';

import { useState } from 'react';
import { cn, formatCurrency, formatTime, formatDate } from '@/lib/utils';
import { Download, Search, Filter, ChevronDown, ChevronUp, X } from 'lucide-react';

interface HistoricalOrder {
  id: string;
  timestamp: string;
  instrument: string;
  side: 'BUY' | 'SELL';
  quantity: number;
  price: number;
  avgPrice?: number;
  status: 'FILLED' | 'CANCELLED' | 'REJECTED' | 'EXPIRED';
  orderType: string;
  algo?: string;
  filledQty?: number;
}

interface OrderHistoryProps {
  orders?: HistoricalOrder[];
  onExport?: () => void;
}

const SAMPLE_ORDERS: HistoricalOrder[] = [
  { id: 'ORD001', timestamp: '2026-01-16T12:30:00', instrument: 'NIFTY 25800 CE', side: 'BUY', quantity: 25, price: 148, avgPrice: 148.5, status: 'FILLED', orderType: 'LIMIT', algo: 'PASSIVE', filledQty: 25 },
  { id: 'ORD002', timestamp: '2026-01-16T12:35:00', instrument: 'NIFTY 25850 CE', side: 'SELL', quantity: 25, price: 124, avgPrice: 124.0, status: 'FILLED', orderType: 'LIMIT', algo: 'AGGRESSIVE', filledQty: 25 },
  { id: 'ORD003', timestamp: '2026-01-16T11:15:00', instrument: 'NIFTY 25700 PE', side: 'BUY', quantity: 25, price: 165, status: 'CANCELLED', orderType: 'LIMIT', filledQty: 0 },
  { id: 'ORD004', timestamp: '2026-01-16T10:45:00', instrument: 'NIFTY 25750 CE', side: 'SELL', quantity: 50, price: 180, avgPrice: 179.5, status: 'FILLED', orderType: 'MARKET', algo: 'SMART', filledQty: 50 },
  { id: 'ORD005', timestamp: '2026-01-15T14:20:00', instrument: 'NIFTY 25500 PE', side: 'BUY', quantity: 25, price: 200, status: 'REJECTED', orderType: 'LIMIT' },
  { id: 'ORD006', timestamp: '2026-01-15T11:30:00', instrument: 'BANKNIFTY 54000 CE', side: 'BUY', quantity: 15, price: 320, avgPrice: 321.5, status: 'FILLED', orderType: 'LIMIT', filledQty: 15 },
];

const STATUS_COLORS = {
  FILLED: 'text-green-500 bg-green-500/10',
  CANCELLED: 'text-muted-foreground bg-muted',
  REJECTED: 'text-red-500 bg-red-500/10',
  EXPIRED: 'text-yellow-500 bg-yellow-500/10',
};

export function OrderHistory({ orders = SAMPLE_ORDERS, onExport }: OrderHistoryProps) {
  const [searchTerm, setSearchTerm] = useState('');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [filterDate, setFilterDate] = useState<string>('today');
  const [sortField, setSortField] = useState<string>('timestamp');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const getDateRange = () => {
    const now = new Date();
    switch (filterDate) {
      case 'today':
        return new Date(now.setHours(0, 0, 0, 0));
      case 'week':
        return new Date(now.setDate(now.getDate() - 7));
      case 'month':
        return new Date(now.setMonth(now.getMonth() - 1));
      default:
        return new Date(0);
    }
  };

  const filteredOrders = orders
    .filter((o) => {
      if (filterStatus !== 'all' && o.status !== filterStatus) return false;
      if (new Date(o.timestamp) < getDateRange()) return false;
      if (searchTerm && !o.instrument.toLowerCase().includes(searchTerm.toLowerCase())) return false;
      return true;
    })
    .sort((a, b) => {
      const aVal = a[sortField as keyof HistoricalOrder];
      const bVal = b[sortField as keyof HistoricalOrder];
      if (!aVal || !bVal) return 0;
      const cmp = aVal < bVal ? -1 : aVal > bVal ? 1 : 0;
      return sortDir === 'asc' ? cmp : -cmp;
    });

  const toggleSort = (field: string) => {
    if (sortField === field) {
      setSortDir(sortDir === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortDir('desc');
    }
  };

  const exportCSV = () => {
    const headers = ['Time', 'Instrument', 'Side', 'Qty', 'Price', 'Avg Price', 'Status', 'Type'];
    const rows = filteredOrders.map((o) => [
      o.timestamp, o.instrument, o.side, o.quantity, o.price, o.avgPrice || '', o.status, o.orderType,
    ]);
    const csv = [headers, ...rows].map((row) => row.join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'order_history.csv';
    a.click();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold">Order History</h3>
        <button
          onClick={exportCSV}
          className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
        >
          <Download className="w-4 h-4" />
          Export
        </button>
      </div>

      {/* Filters */}
      <div className="px-4 py-2 border-b border-border flex items-center gap-3 bg-muted/10">
        <div className="flex items-center gap-2 flex-1">
          <Search className="w-4 h-4 text-muted-foreground" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search instruments..."
            className="flex-1 bg-transparent text-sm outline-none"
          />
          {searchTerm && (
            <button onClick={() => setSearchTerm('')} className="p-1 hover:bg-muted rounded">
              <X className="w-3 h-3" />
            </button>
          )}
        </div>
        <select
          value={filterDate}
          onChange={(e) => setFilterDate(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="today">Today</option>
          <option value="week">This Week</option>
          <option value="month">This Month</option>
          <option value="all">All Time</option>
        </select>
        <select
          value={filterStatus}
          onChange={(e) => setFilterStatus(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="all">All Status</option>
          <option value="FILLED">Filled</option>
          <option value="CANCELLED">Cancelled</option>
          <option value="REJECTED">Rejected</option>
        </select>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/30">
            <tr>
              <th
                className="px-4 py-2 text-left cursor-pointer hover:bg-muted/50"
                onClick={() => toggleSort('timestamp')}
              >
                <div className="flex items-center gap-1">
                  Time
                  {sortField === 'timestamp' && (sortDir === 'asc' ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />)}
                </div>
              </th>
              <th className="px-4 py-2 text-left">Instrument</th>
              <th className="px-4 py-2 text-left">Side</th>
              <th className="px-4 py-2 text-right">Qty</th>
              <th className="px-4 py-2 text-right">Price</th>
              <th className="px-4 py-2 text-right">Avg Price</th>
              <th className="px-4 py-2 text-left">Status</th>
            </tr>
          </thead>
          <tbody>
            {filteredOrders.map((order) => (
              <>
                <tr
                  key={order.id}
                  onClick={() => setExpandedId(expandedId === order.id ? null : order.id)}
                  className="border-b border-border/50 hover:bg-muted/30 cursor-pointer"
                >
                  <td className="px-4 py-2 font-mono text-xs">{formatTime(order.timestamp)}</td>
                  <td className="px-4 py-2 font-medium">{order.instrument}</td>
                  <td className="px-4 py-2">
                    <span
                      className={cn(
                        'px-2 py-0.5 rounded text-xs font-bold',
                        order.side === 'BUY' ? 'bg-green-500/10 text-green-500' : 'bg-red-500/10 text-red-500'
                      )}
                    >
                      {order.side}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right font-mono">{order.quantity}</td>
                  <td className="px-4 py-2 text-right font-mono">{formatCurrency(order.price)}</td>
                  <td className="px-4 py-2 text-right font-mono">
                    {order.avgPrice ? formatCurrency(order.avgPrice) : '—'}
                  </td>
                  <td className="px-4 py-2">
                    <span className={cn('px-2 py-0.5 rounded text-xs', STATUS_COLORS[order.status])}>
                      {order.status}
                    </span>
                  </td>
                </tr>
                {expandedId === order.id && (
                  <tr className="bg-muted/20">
                    <td colSpan={7} className="px-4 py-3">
                      <div className="grid grid-cols-4 gap-4 text-sm">
                        <div>
                          <span className="text-muted-foreground">Order ID:</span> #{order.id}
                        </div>
                        <div>
                          <span className="text-muted-foreground">Type:</span> {order.orderType}
                        </div>
                        <div>
                          <span className="text-muted-foreground">Algo:</span> {order.algo || 'N/A'}
                        </div>
                        <div>
                          <span className="text-muted-foreground">Filled:</span> {order.filledQty || 0}/{order.quantity}
                        </div>
                      </div>
                    </td>
                  </tr>
                )}
              </>
            ))}
          </tbody>
        </table>
      </div>

      {filteredOrders.length === 0 && (
        <div className="p-8 text-center text-muted-foreground">
          No orders match the current filters
        </div>
      )}
    </div>
  );
}

