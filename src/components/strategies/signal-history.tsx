'use client';

import { useState } from 'react';
import { cn, formatCurrency, formatDateTime } from '@/lib/utils';
import { Download, Filter, ChevronDown, ChevronUp, ExternalLink } from 'lucide-react';

interface Signal {
  id: string;
  timestamp: string;
  strategy: string;
  direction: 'bullish' | 'bearish' | 'neutral';
  symbol: string;
  entryPrice: number;
  exitPrice?: number;
  pnl?: number;
  status: 'executed' | 'rejected' | 'pending' | 'cancelled';
  reason?: string;
  holdTime?: string;
}

interface SignalHistoryProps {
  signals?: Signal[];
  strategies?: string[];
  onExport?: () => void;
}

// Sample data
const SAMPLE_SIGNALS: Signal[] = [
  {
    id: '1',
    timestamp: '2026-01-16T12:45:00',
    strategy: 'momentum_breakout',
    direction: 'bullish',
    symbol: 'NIFTY',
    entryPrice: 24480,
    exitPrice: 24520,
    pnl: 2500,
    status: 'executed',
    holdTime: '15m',
  },
  {
    id: '2',
    timestamp: '2026-01-16T11:30:00',
    strategy: 'range_trading',
    direction: 'bearish',
    symbol: 'NIFTY',
    entryPrice: 24550,
    exitPrice: 24510,
    pnl: 1800,
    status: 'executed',
    holdTime: '22m',
  },
  {
    id: '3',
    timestamp: '2026-01-16T10:15:00',
    strategy: 'momentum_breakout',
    direction: 'bullish',
    symbol: 'BANKNIFTY',
    entryPrice: 52150,
    exitPrice: 52050,
    pnl: -1200,
    status: 'executed',
    holdTime: '8m',
  },
  {
    id: '4',
    timestamp: '2026-01-15T14:20:00',
    strategy: 'iron_condor',
    direction: 'neutral',
    symbol: 'NIFTY',
    entryPrice: 24400,
    status: 'rejected',
    reason: 'IV below threshold',
  },
  {
    id: '5',
    timestamp: '2026-01-15T11:45:00',
    strategy: 'range_trading',
    direction: 'bullish',
    symbol: 'NIFTY',
    entryPrice: 24320,
    exitPrice: 24380,
    pnl: 3200,
    status: 'executed',
    holdTime: '45m',
  },
];

export function SignalHistory({ signals = SAMPLE_SIGNALS, strategies = [], onExport }: SignalHistoryProps) {
  const [filterStrategy, setFilterStrategy] = useState<string>('all');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [sortField, setSortField] = useState<string>('timestamp');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const uniqueStrategies = Array.from(new Set(signals.map((s) => s.strategy)));

  const filteredSignals = signals
    .filter((s) => filterStrategy === 'all' || s.strategy === filterStrategy)
    .filter((s) => filterStatus === 'all' || s.status === filterStatus)
    .sort((a, b) => {
      const aVal = a[sortField as keyof Signal];
      const bVal = b[sortField as keyof Signal];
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

  const exportToCSV = () => {
    const headers = ['Time', 'Strategy', 'Direction', 'Symbol', 'Entry', 'Exit', 'P&L', 'Status', 'Hold Time'];
    const rows = filteredSignals.map((s) => [
      s.timestamp,
      s.strategy,
      s.direction,
      s.symbol,
      s.entryPrice,
      s.exitPrice || '',
      s.pnl || '',
      s.status,
      s.holdTime || '',
    ]);

    const csv = [headers, ...rows].map((row) => row.join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `signals_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border flex items-center justify-between bg-muted/30">
        <h3 className="font-semibold">Signal History</h3>
        <div className="flex items-center gap-2">
          <button
            onClick={exportToCSV}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border border-border hover:bg-muted"
          >
            <Download className="w-4 h-4" />
            Export CSV
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="px-4 py-2 border-b border-border flex items-center gap-4 bg-muted/10">
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-muted-foreground" />
          <span className="text-sm text-muted-foreground">Filters:</span>
        </div>
        <select
          value={filterStrategy}
          onChange={(e) => setFilterStrategy(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="all">All Strategies</option>
          {uniqueStrategies.map((s) => (
            <option key={s} value={s}>
              {s.replace(/_/g, ' ')}
            </option>
          ))}
        </select>
        <select
          value={filterStatus}
          onChange={(e) => setFilterStatus(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="all">All Status</option>
          <option value="executed">Executed</option>
          <option value="rejected">Rejected</option>
          <option value="pending">Pending</option>
          <option value="cancelled">Cancelled</option>
        </select>
        <span className="text-sm text-muted-foreground ml-auto">
          {filteredSignals.length} signals
        </span>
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
              <th className="px-4 py-2 text-left">Strategy</th>
              <th className="px-4 py-2 text-left">Direction</th>
              <th className="px-4 py-2 text-right">Entry</th>
              <th className="px-4 py-2 text-right">Exit</th>
              <th
                className="px-4 py-2 text-right cursor-pointer hover:bg-muted/50"
                onClick={() => toggleSort('pnl')}
              >
                <div className="flex items-center justify-end gap-1">
                  P&L
                  {sortField === 'pnl' && (sortDir === 'asc' ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />)}
                </div>
              </th>
              <th className="px-4 py-2 text-left">Status</th>
              <th className="px-4 py-2 text-center">Details</th>
            </tr>
          </thead>
          <tbody>
            {filteredSignals.map((signal) => (
              <>
                <tr
                  key={signal.id}
                  className="border-b border-border/50 hover:bg-muted/30 cursor-pointer"
                  onClick={() => setExpandedId(expandedId === signal.id ? null : signal.id)}
                >
                  <td className="px-4 py-2 font-mono text-xs">{formatDateTime(signal.timestamp)}</td>
                  <td className="px-4 py-2 capitalize">{signal.strategy.replace(/_/g, ' ')}</td>
                  <td className="px-4 py-2">
                    <span
                      className={cn(
                        'px-2 py-0.5 rounded text-xs font-medium',
                        signal.direction === 'bullish' && 'bg-green-500/10 text-green-500',
                        signal.direction === 'bearish' && 'bg-red-500/10 text-red-500',
                        signal.direction === 'neutral' && 'bg-yellow-500/10 text-yellow-500'
                      )}
                    >
                      {signal.direction}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right font-mono">{formatCurrency(signal.entryPrice)}</td>
                  <td className="px-4 py-2 text-right font-mono">
                    {signal.exitPrice ? formatCurrency(signal.exitPrice) : '—'}
                  </td>
                  <td
                    className={cn(
                      'px-4 py-2 text-right font-mono font-bold',
                      signal.pnl && signal.pnl > 0 && 'text-green-500',
                      signal.pnl && signal.pnl < 0 && 'text-red-500'
                    )}
                  >
                    {signal.pnl ? formatCurrency(signal.pnl, { showSign: true }) : '—'}
                  </td>
                  <td className="px-4 py-2">
                    <span
                      className={cn(
                        'px-2 py-0.5 rounded text-xs',
                        signal.status === 'executed' && 'bg-green-500/10 text-green-500',
                        signal.status === 'rejected' && 'bg-red-500/10 text-red-500',
                        signal.status === 'pending' && 'bg-yellow-500/10 text-yellow-500',
                        signal.status === 'cancelled' && 'bg-muted text-muted-foreground'
                      )}
                    >
                      {signal.status}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-center">
                    <ExternalLink className="w-4 h-4 text-muted-foreground inline" />
                  </td>
                </tr>
                {expandedId === signal.id && (
                  <tr className="bg-muted/20">
                    <td colSpan={8} className="px-4 py-3">
                      <div className="grid grid-cols-4 gap-4 text-sm">
                        <div>
                          <span className="text-muted-foreground">Symbol:</span> {signal.symbol}
                        </div>
                        <div>
                          <span className="text-muted-foreground">Hold Time:</span> {signal.holdTime || 'N/A'}
                        </div>
                        {signal.reason && (
                          <div className="col-span-2">
                            <span className="text-muted-foreground">Reason:</span> {signal.reason}
                          </div>
                        )}
                      </div>
                    </td>
                  </tr>
                )}
              </>
            ))}
          </tbody>
        </table>
      </div>

      {filteredSignals.length === 0 && (
        <div className="p-8 text-center text-muted-foreground">
          No signals match the current filters
        </div>
      )}
    </div>
  );
}

