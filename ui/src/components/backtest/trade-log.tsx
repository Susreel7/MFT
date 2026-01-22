'use client';

import { useState } from 'react';
import { cn, formatCurrency, formatDateTime } from '@/lib/utils';
import { ChevronDown, ChevronUp, Download, Filter } from 'lucide-react';

interface Trade {
  id: number;
  date: string;
  strategy: string;
  direction: 'bullish' | 'bearish' | 'neutral';
  entryPrice: number;
  exitPrice: number;
  pnl: number;
  holdTime: string;
  legs?: { strike: number; type: string; side: string; qty: number }[];
  costs?: { slippage: number; commission: number };
}

interface TradeLogProps {
  trades?: Trade[];
  onExport?: () => void;
}

// Sample trades
const SAMPLE_TRADES: Trade[] = Array.from({ length: 25 }, (_, i) => ({
  id: i + 1,
  date: new Date(Date.now() - i * 2 * 24 * 60 * 60 * 1000).toISOString(),
  strategy: ['momentum_breakout', 'range_trading', 'iron_condor'][i % 3],
  direction: (['bullish', 'bearish', 'neutral'] as const)[i % 3],
  entryPrice: 24000 + Math.random() * 1000,
  exitPrice: 24000 + Math.random() * 1000,
  pnl: Math.random() > 0.3 ? Math.random() * 5000 : -Math.random() * 2000,
  holdTime: `${Math.floor(Math.random() * 45 + 5)}m`,
  legs: [
    { strike: 24500, type: 'CE', side: 'BUY', qty: 50 },
    { strike: 24600, type: 'CE', side: 'SELL', qty: 50 },
  ],
  costs: { slippage: 25, commission: 40 },
}));

export function TradeLog({ trades = SAMPLE_TRADES, onExport }: TradeLogProps) {
  const [sortField, setSortField] = useState<keyof Trade>('date');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [filterStrategy, setFilterStrategy] = useState<string>('all');
  const pageSize = 10;

  const uniqueStrategies = Array.from(new Set(trades.map((t) => t.strategy)));

  const filteredTrades = trades
    .filter((t) => filterStrategy === 'all' || t.strategy === filterStrategy)
    .sort((a, b) => {
      const aVal = a[sortField];
      const bVal = b[sortField];
      if (aVal === undefined || bVal === undefined) return 0;
      const cmp = aVal < bVal ? -1 : aVal > bVal ? 1 : 0;
      return sortDir === 'asc' ? cmp : -cmp;
    });

  const totalPages = Math.ceil(filteredTrades.length / pageSize);
  const paginatedTrades = filteredTrades.slice((currentPage - 1) * pageSize, currentPage * pageSize);

  const toggleSort = (field: keyof Trade) => {
    if (sortField === field) {
      setSortDir(sortDir === 'asc' ? 'desc' : 'asc');
    } else {
      setSortField(field);
      setSortDir('desc');
    }
  };

  const exportCSV = () => {
    const headers = ['#', 'Date', 'Strategy', 'Direction', 'Entry', 'Exit', 'P&L', 'Hold Time'];
    const rows = filteredTrades.map((t) => [
      t.id, t.date, t.strategy, t.direction, t.entryPrice.toFixed(2),
      t.exitPrice.toFixed(2), t.pnl.toFixed(2), t.holdTime,
    ]);
    const csv = [headers, ...rows].map((row) => row.join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'backtest_trades.csv';
    a.click();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border flex items-center justify-between bg-muted/30">
        <h3 className="font-semibold">Trade Log</h3>
        <div className="flex items-center gap-2">
          <select
            value={filterStrategy}
            onChange={(e) => { setFilterStrategy(e.target.value); setCurrentPage(1); }}
            className="px-2 py-1 bg-muted border border-border rounded text-sm"
          >
            <option value="all">All Strategies</option>
            {uniqueStrategies.map((s) => (
              <option key={s} value={s}>{s.replace(/_/g, ' ')}</option>
            ))}
          </select>
          <button
            onClick={exportCSV}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
          >
            <Download className="w-4 h-4" />
            Export
          </button>
        </div>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-muted/30">
            <tr>
              <th className="px-4 py-2 text-left w-12">#</th>
              <th
                className="px-4 py-2 text-left cursor-pointer hover:bg-muted/50"
                onClick={() => toggleSort('date')}
              >
                <div className="flex items-center gap-1">
                  Date
                  {sortField === 'date' && (sortDir === 'asc' ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />)}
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
              <th className="px-4 py-2 text-right">Hold Time</th>
            </tr>
          </thead>
          <tbody>
            {paginatedTrades.map((trade) => (
              <>
                <tr
                  key={trade.id}
                  onClick={() => setExpandedId(expandedId === trade.id ? null : trade.id)}
                  className={cn(
                    'border-b border-border/50 cursor-pointer transition-colors',
                    trade.pnl >= 0 ? 'hover:bg-green-500/5' : 'hover:bg-red-500/5'
                  )}
                >
                  <td className="px-4 py-2 font-mono text-muted-foreground">{trade.id}</td>
                  <td className="px-4 py-2 font-mono text-xs">{formatDateTime(trade.date)}</td>
                  <td className="px-4 py-2 capitalize">{trade.strategy.replace(/_/g, ' ')}</td>
                  <td className="px-4 py-2">
                    <span
                      className={cn(
                        'px-2 py-0.5 rounded text-xs',
                        trade.direction === 'bullish' && 'bg-green-500/10 text-green-500',
                        trade.direction === 'bearish' && 'bg-red-500/10 text-red-500',
                        trade.direction === 'neutral' && 'bg-yellow-500/10 text-yellow-500'
                      )}
                    >
                      {trade.direction}
                    </span>
                  </td>
                  <td className="px-4 py-2 text-right font-mono">{formatCurrency(trade.entryPrice)}</td>
                  <td className="px-4 py-2 text-right font-mono">{formatCurrency(trade.exitPrice)}</td>
                  <td
                    className={cn(
                      'px-4 py-2 text-right font-mono font-bold',
                      trade.pnl >= 0 ? 'text-green-500' : 'text-red-500'
                    )}
                  >
                    {formatCurrency(trade.pnl, { showSign: true })}
                  </td>
                  <td className="px-4 py-2 text-right font-mono">{trade.holdTime}</td>
                </tr>
                {expandedId === trade.id && (
                  <tr className="bg-muted/20">
                    <td colSpan={8} className="px-4 py-3">
                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <p className="text-xs text-muted-foreground mb-2">Position Legs</p>
                          <div className="space-y-1">
                            {trade.legs?.map((leg, i) => (
                              <div key={i} className="text-sm font-mono">
                                {leg.side} {leg.strike} {leg.type} x{leg.qty}
                              </div>
                            ))}
                          </div>
                        </div>
                        {trade.costs && (
                          <div>
                            <p className="text-xs text-muted-foreground mb-2">Costs</p>
                            <div className="text-sm">
                              <p>Slippage: {formatCurrency(trade.costs.slippage)}</p>
                              <p>Commission: {formatCurrency(trade.costs.commission)}</p>
                            </div>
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

      {/* Pagination */}
      <div className="px-4 py-3 border-t border-border flex items-center justify-between">
        <span className="text-sm text-muted-foreground">
          Showing {(currentPage - 1) * pageSize + 1}-{Math.min(currentPage * pageSize, filteredTrades.length)} of {filteredTrades.length}
        </span>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
            disabled={currentPage === 1}
            className="px-3 py-1 text-sm border border-border rounded hover:bg-muted disabled:opacity-50"
          >
            Previous
          </button>
          <span className="text-sm">
            Page {currentPage} of {totalPages}
          </span>
          <button
            onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
            disabled={currentPage === totalPages}
            className="px-3 py-1 text-sm border border-border rounded hover:bg-muted disabled:opacity-50"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}

