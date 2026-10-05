'use client';

import { useState, useEffect } from 'react';
import { cn, formatTime } from '@/lib/utils';
import { AlertTriangle, Info, AlertCircle, Filter, Download, Search, X } from 'lucide-react';

interface RiskEvent {
  id: string;
  timestamp: string;
  level: 'INFO' | 'WARNING' | 'CRITICAL';
  category: 'limit' | 'greek' | 'api' | 'trade' | 'system';
  message: string;
  details?: string;
}

interface RiskEventsLogProps {
  events?: RiskEvent[];
  onExport?: () => void;
  maxHeight?: number;
}

const SAMPLE_EVENTS: RiskEvent[] = [
  { id: '1', timestamp: new Date().toISOString(), level: 'WARNING', category: 'greek', message: 'Greek limit approaching', details: 'Delta at 80% of limit' },
  { id: '2', timestamp: new Date(Date.now() - 5000).toISOString(), level: 'INFO', category: 'trade', message: 'Trade validated successfully', details: 'Order #12345' },
  { id: '3', timestamp: new Date(Date.now() - 15000).toISOString(), level: 'WARNING', category: 'system', message: 'VIX spike detected', details: 'VIX: 18.5 (+15%)' },
  { id: '4', timestamp: new Date(Date.now() - 30000).toISOString(), level: 'INFO', category: 'trade', message: 'Position closed', details: 'NIFTY 24500 CE' },
  { id: '5', timestamp: new Date(Date.now() - 60000).toISOString(), level: 'CRITICAL', category: 'api', message: 'Broker connection latency high', details: '250ms (limit: 100ms)' },
  { id: '6', timestamp: new Date(Date.now() - 90000).toISOString(), level: 'INFO', category: 'limit', message: 'Daily P&L updated', details: '-₹1,200' },
  { id: '7', timestamp: new Date(Date.now() - 120000).toISOString(), level: 'WARNING', category: 'limit', message: 'Trade count limit warning', details: '2/3 trades used' },
];

const LEVEL_CONFIG = {
  INFO: { icon: Info, color: 'text-blue-500', bg: 'bg-blue-500/10' },
  WARNING: { icon: AlertTriangle, color: 'text-yellow-500', bg: 'bg-yellow-500/10' },
  CRITICAL: { icon: AlertCircle, color: 'text-red-500', bg: 'bg-red-500/10' },
};

export function RiskEventsLog({ events = SAMPLE_EVENTS, onExport, maxHeight = 400 }: RiskEventsLogProps) {
  const [filterLevel, setFilterLevel] = useState<string>('all');
  const [filterCategory, setFilterCategory] = useState<string>('all');
  const [searchTerm, setSearchTerm] = useState('');
  const [liveEvents, setLiveEvents] = useState(events);

  // Simulate live updates
  useEffect(() => {
    const interval = setInterval(() => {
      // Occasionally add new events
      if (Math.random() > 0.7) {
        const newEvent: RiskEvent = {
          id: Date.now().toString(),
          timestamp: new Date().toISOString(),
          level: (['INFO', 'WARNING'] as const)[Math.floor(Math.random() * 2)],
          category: (['limit', 'greek', 'trade'] as const)[Math.floor(Math.random() * 3)],
          message: 'System check completed',
          details: 'All systems operational',
        };
        setLiveEvents((prev) => [newEvent, ...prev.slice(0, 49)]);
      }
    }, 5000);

    return () => clearInterval(interval);
  }, []);

  const filteredEvents = liveEvents
    .filter((e) => filterLevel === 'all' || e.level === filterLevel)
    .filter((e) => filterCategory === 'all' || e.category === filterCategory)
    .filter((e) => !searchTerm || e.message.toLowerCase().includes(searchTerm.toLowerCase()));

  const categories = Array.from(new Set(events.map((e) => e.category)));

  const exportCSV = () => {
    const headers = ['Time', 'Level', 'Category', 'Message', 'Details'];
    const rows = filteredEvents.map((e) => [
      e.timestamp, e.level, e.category, e.message, e.details || '',
    ]);
    const csv = [headers, ...rows].map((row) => row.join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'risk_events.csv';
    a.click();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Risk Events Log</h3>
          <span className="text-xs px-2 py-0.5 bg-muted rounded-full">
            {filteredEvents.length} events
          </span>
        </div>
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
            placeholder="Search events..."
            className="flex-1 bg-transparent text-sm outline-none"
          />
          {searchTerm && (
            <button onClick={() => setSearchTerm('')} className="p-1 hover:bg-muted rounded">
              <X className="w-3 h-3" />
            </button>
          )}
        </div>
        <select
          value={filterLevel}
          onChange={(e) => setFilterLevel(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="all">All Levels</option>
          <option value="INFO">Info</option>
          <option value="WARNING">Warning</option>
          <option value="CRITICAL">Critical</option>
        </select>
        <select
          value={filterCategory}
          onChange={(e) => setFilterCategory(e.target.value)}
          className="px-2 py-1 bg-muted border border-border rounded text-sm"
        >
          <option value="all">All Categories</option>
          {categories.map((cat) => (
            <option key={cat} value={cat}>{cat}</option>
          ))}
        </select>
      </div>

      {/* Events List */}
      <div className="overflow-y-auto" style={{ maxHeight }}>
        {filteredEvents.length > 0 ? (
          <div className="divide-y divide-border/50">
            {filteredEvents.map((event) => {
              const config = LEVEL_CONFIG[event.level];
              const Icon = config.icon;
              return (
                <div
                  key={event.id}
                  className={cn('px-4 py-3 hover:bg-muted/30 transition-colors', config.bg)}
                >
                  <div className="flex items-start gap-3">
                    <Icon className={cn('w-4 h-4 mt-0.5', config.color)} />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2 mb-1">
                        <span className="text-xs text-muted-foreground font-mono">
                          {formatTime(event.timestamp)}
                        </span>
                        <span className={cn(
                          'text-xs px-1.5 py-0.5 rounded font-medium',
                          config.bg, config.color
                        )}>
                          {event.level}
                        </span>
                        <span className="text-xs px-1.5 py-0.5 bg-muted rounded capitalize">
                          {event.category}
                        </span>
                      </div>
                      <p className="text-sm">{event.message}</p>
                      {event.details && (
                        <p className="text-xs text-muted-foreground mt-1">{event.details}</p>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="p-8 text-center text-muted-foreground">
            No events match the current filters
          </div>
        )}
      </div>
    </div>
  );
}

