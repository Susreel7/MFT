'use client';

import { useState } from 'react';
import { cn, formatDateTime, getRelativeTime } from '@/lib/utils';
import { History, Search, Filter, Download, X, TrendingUp, TrendingDown, AlertTriangle, Zap, Shield } from 'lucide-react';
import type { Notification } from './notification-center';

interface AlertHistoryProps {
  alerts?: Notification[];
  onExport?: () => void;
}

const TYPE_CONFIG = {
  trade_entry: { icon: TrendingUp, color: 'text-green-500', bg: 'bg-green-500/10', label: 'Trade Entry' },
  trade_exit: { icon: TrendingDown, color: 'text-blue-500', bg: 'bg-blue-500/10', label: 'Trade Exit' },
  risk_warning: { icon: AlertTriangle, color: 'text-yellow-500', bg: 'bg-yellow-500/10', label: 'Risk Warning' },
  system: { icon: Zap, color: 'text-purple-500', bg: 'bg-purple-500/10', label: 'System' },
  price_alert: { icon: Shield, color: 'text-orange-500', bg: 'bg-orange-500/10', label: 'Price Alert' },
};

const SAMPLE_ALERTS: Notification[] = Array.from({ length: 50 }, (_, i) => {
  const types: Notification['type'][] = ['trade_entry', 'trade_exit', 'risk_warning', 'system', 'price_alert'];
  const type = types[Math.floor(Math.random() * types.length)];
  const titles: Record<string, string[]> = {
    trade_entry: ['Bull Call Spread entered', 'Iron Condor opened', 'Long Straddle initiated'],
    trade_exit: ['Target hit!', 'Stop loss triggered', 'Position closed manually'],
    risk_warning: ['Greek limit approaching', 'Daily loss limit warning', 'Position size warning'],
    system: ['Service degraded', 'Reconnecting to gateway', 'ML model retrained'],
    price_alert: ['NIFTY crossed level', 'BANKNIFTY breakout', 'Volatility spike detected'],
  };

  return {
    id: `alert-${i}`,
    type,
    title: titles[type][Math.floor(Math.random() * titles[type].length)],
    message: `Sample alert message ${i + 1}`,
    timestamp: new Date(Date.now() - i * 3600000 * Math.random() * 24).toISOString(),
    read: Math.random() > 0.3,
  };
}).sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());

export function AlertHistory({ alerts = SAMPLE_ALERTS, onExport }: AlertHistoryProps) {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedTypes, setSelectedTypes] = useState<Notification['type'][]>([]);
  const [showFilters, setShowFilters] = useState(false);
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 10;

  const allTypes: Notification['type'][] = ['trade_entry', 'trade_exit', 'risk_warning', 'system', 'price_alert'];

  const filteredAlerts = alerts.filter((alert) => {
    if (searchTerm && !alert.title.toLowerCase().includes(searchTerm.toLowerCase()) &&
        !alert.message.toLowerCase().includes(searchTerm.toLowerCase())) {
      return false;
    }
    if (selectedTypes.length > 0 && !selectedTypes.includes(alert.type)) {
      return false;
    }
    return true;
  });

  const totalPages = Math.ceil(filteredAlerts.length / itemsPerPage);
  const paginatedAlerts = filteredAlerts.slice(
    (currentPage - 1) * itemsPerPage,
    currentPage * itemsPerPage
  );

  const toggleTypeFilter = (type: Notification['type']) => {
    setSelectedTypes((prev) =>
      prev.includes(type) ? prev.filter((t) => t !== type) : [...prev, type]
    );
    setCurrentPage(1);
  };

  const handleExport = () => {
    const csv = [
      ['Timestamp', 'Type', 'Title', 'Message'].join(','),
      ...filteredAlerts.map((alert) =>
        [
          formatDateTime(alert.timestamp),
          TYPE_CONFIG[alert.type].label,
          `"${alert.title}"`,
          `"${alert.message}"`,
        ].join(',')
      ),
    ].join('\n');

    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `alert-history-${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    onExport?.();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold flex items-center gap-2">
          <History className="w-5 h-5 text-muted-foreground" />
          Alert History
        </h3>
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">
            {filteredAlerts.length} alerts
          </span>
          <button
            onClick={handleExport}
            className="p-2 hover:bg-muted rounded transition-colors"
            title="Export to CSV"
          >
            <Download className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Search & Filter */}
      <div className="p-4 border-b border-border space-y-3">
        <div className="flex gap-2">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => {
                setSearchTerm(e.target.value);
                setCurrentPage(1);
              }}
              placeholder="Search alerts..."
              className="w-full pl-10 pr-4 py-2 bg-muted/50 border border-border rounded text-sm"
            />
            {searchTerm && (
              <button
                onClick={() => setSearchTerm('')}
                className="absolute right-3 top-1/2 -translate-y-1/2"
              >
                <X className="w-4 h-4 text-muted-foreground" />
              </button>
            )}
          </div>
          <button
            onClick={() => setShowFilters(!showFilters)}
            className={cn(
              'px-3 py-2 border rounded flex items-center gap-2 text-sm',
              showFilters ? 'border-primary bg-primary/10' : 'border-border hover:bg-muted'
            )}
          >
            <Filter className="w-4 h-4" />
            Filter
            {selectedTypes.length > 0 && (
              <span className="px-1.5 py-0.5 bg-primary text-primary-foreground text-xs rounded">
                {selectedTypes.length}
              </span>
            )}
          </button>
        </div>

        {showFilters && (
          <div className="flex flex-wrap gap-2">
            {allTypes.map((type) => {
              const config = TYPE_CONFIG[type];
              const isSelected = selectedTypes.includes(type);
              return (
                <button
                  key={type}
                  onClick={() => toggleTypeFilter(type)}
                  className={cn(
                    'px-3 py-1.5 text-xs rounded-full flex items-center gap-1.5 transition-colors',
                    isSelected ? config.bg + ' ' + config.color : 'bg-muted text-muted-foreground'
                  )}
                >
                  <config.icon className="w-3 h-3" />
                  {config.label}
                </button>
              );
            })}
            {selectedTypes.length > 0 && (
              <button
                onClick={() => setSelectedTypes([])}
                className="px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
              >
                Clear all
              </button>
            )}
          </div>
        )}
      </div>

      {/* Alerts List */}
      <div className="divide-y divide-border/50">
        {paginatedAlerts.length === 0 ? (
          <div className="px-4 py-8 text-center text-muted-foreground">
            <History className="w-8 h-8 mx-auto mb-2 opacity-50" />
            <p>No alerts found</p>
          </div>
        ) : (
          paginatedAlerts.map((alert) => {
            const config = TYPE_CONFIG[alert.type];
            const Icon = config.icon;

            return (
              <div key={alert.id} className="px-4 py-3 hover:bg-muted/30 transition-colors">
                <div className="flex gap-3">
                  <div className={cn('p-2 rounded-lg shrink-0', config.bg)}>
                    <Icon className={cn('w-4 h-4', config.color)} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center justify-between mb-1">
                      <span className={cn('text-xs font-medium', config.color)}>
                        {config.label}
                      </span>
                      <span className="text-xs text-muted-foreground" title={formatDateTime(alert.timestamp)}>
                        {getRelativeTime(alert.timestamp)}
                      </span>
                    </div>
                    <p className="text-sm font-medium">{alert.title}</p>
                    <p className="text-xs text-muted-foreground mt-0.5">{alert.message}</p>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="px-4 py-3 border-t border-border bg-muted/30 flex items-center justify-between">
          <span className="text-xs text-muted-foreground">
            Page {currentPage} of {totalPages}
          </span>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setCurrentPage(1)}
              disabled={currentPage === 1}
              className="px-2 py-1 text-xs border border-border rounded hover:bg-muted disabled:opacity-50"
            >
              First
            </button>
            <button
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={currentPage === 1}
              className="px-2 py-1 text-xs border border-border rounded hover:bg-muted disabled:opacity-50"
            >
              Prev
            </button>
            <button
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              disabled={currentPage === totalPages}
              className="px-2 py-1 text-xs border border-border rounded hover:bg-muted disabled:opacity-50"
            >
              Next
            </button>
            <button
              onClick={() => setCurrentPage(totalPages)}
              disabled={currentPage === totalPages}
              className="px-2 py-1 text-xs border border-border rounded hover:bg-muted disabled:opacity-50"
            >
              Last
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

