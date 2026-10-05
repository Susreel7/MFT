'use client';

import { useState, useEffect, useRef } from 'react';
import { cn, formatTime } from '@/lib/utils';
import { Terminal, Search, Download, Filter, Pause, Play, X } from 'lucide-react';

interface LogEntry {
  timestamp: string;
  service: string;
  level: 'DEBUG' | 'INFO' | 'WARN' | 'ERROR';
  message: string;
}

interface LogViewerProps {
  logs?: LogEntry[];
  onDownload?: () => void;
}

const LEVEL_COLORS = {
  DEBUG: 'text-gray-400',
  INFO: 'text-blue-400',
  WARN: 'text-yellow-400',
  ERROR: 'text-red-400',
};

const SAMPLE_LOGS: LogEntry[] = [
  { timestamp: new Date(Date.now() - 1000).toISOString(), service: 'gateway', level: 'INFO', message: 'Tick received: NIFTY50 @ 21542.50' },
  { timestamp: new Date(Date.now() - 2000).toISOString(), service: 'feature-engine', level: 'INFO', message: 'Features calculated in 12.5ms' },
  { timestamp: new Date(Date.now() - 3000).toISOString(), service: 'prediction', level: 'INFO', message: 'Prediction: BULLISH (0.72)' },
  { timestamp: new Date(Date.now() - 4000).toISOString(), service: 'strategy', level: 'WARN', message: 'Strategy momentum near entry threshold' },
  { timestamp: new Date(Date.now() - 5000).toISOString(), service: 'risk', level: 'INFO', message: 'Pre-trade check passed' },
  { timestamp: new Date(Date.now() - 6000).toISOString(), service: 'orderbook', level: 'INFO', message: 'Order queued: BUY NIFTY50 CE' },
  { timestamp: new Date(Date.now() - 7000).toISOString(), service: 'gateway', level: 'DEBUG', message: 'WebSocket heartbeat OK' },
  { timestamp: new Date(Date.now() - 8000).toISOString(), service: 'ml-engine', level: 'INFO', message: 'Model inference: 45ms' },
  { timestamp: new Date(Date.now() - 9000).toISOString(), service: 'timescaledb', level: 'DEBUG', message: 'Query executed in 2.1ms' },
  { timestamp: new Date(Date.now() - 10000).toISOString(), service: 'redis', level: 'DEBUG', message: 'Cache hit: features:NIFTY50' },
  { timestamp: new Date(Date.now() - 11000).toISOString(), service: 'strategy', level: 'ERROR', message: 'Failed to load strategy config: file not found' },
];

const SERVICES = ['all', 'gateway', 'orderbook', 'feature-engine', 'prediction', 'strategy', 'ml-engine', 'risk', 'timescaledb', 'redis'];
const LEVELS = ['all', 'DEBUG', 'INFO', 'WARN', 'ERROR'];

export function LogViewer({ logs: initialLogs, onDownload }: LogViewerProps) {
  const [logs, setLogs] = useState<LogEntry[]>(initialLogs || SAMPLE_LOGS);
  const [isPaused, setIsPaused] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedService, setSelectedService] = useState('all');
  const [selectedLevel, setSelectedLevel] = useState('all');
  const [showFilters, setShowFilters] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to bottom
  useEffect(() => {
    if (!isPaused && containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight;
    }
  }, [logs, isPaused]);

  // Simulate real-time log streaming
  useEffect(() => {
    if (!isPaused && !initialLogs) {
      const interval = setInterval(() => {
        const services = ['gateway', 'orderbook', 'feature-engine', 'prediction', 'strategy', 'ml-engine', 'risk'];
        const levels: LogEntry['level'][] = ['DEBUG', 'INFO', 'INFO', 'INFO', 'WARN'];
        const messages = [
          'Processing tick data',
          'Feature calculation complete',
          'WebSocket heartbeat OK',
          'Cache updated',
          'Query executed',
          'Health check passed',
        ];

        const newLog: LogEntry = {
          timestamp: new Date().toISOString(),
          service: services[Math.floor(Math.random() * services.length)],
          level: levels[Math.floor(Math.random() * levels.length)],
          message: messages[Math.floor(Math.random() * messages.length)],
        };

        setLogs((prev) => [...prev.slice(-100), newLog]);
      }, 1000);

      return () => clearInterval(interval);
    }
  }, [isPaused, initialLogs]);

  const filteredLogs = logs.filter((log) => {
    if (searchTerm && !log.message.toLowerCase().includes(searchTerm.toLowerCase())) return false;
    if (selectedService !== 'all' && log.service !== selectedService) return false;
    if (selectedLevel !== 'all' && log.level !== selectedLevel) return false;
    return true;
  });

  const handleDownload = () => {
    const content = filteredLogs
      .map((log) => `${log.timestamp} [${log.level}] [${log.service}] ${log.message}`)
      .join('\n');
    const blob = new Blob([content], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `logs-${new Date().toISOString()}.txt`;
    a.click();
    URL.revokeObjectURL(url);
    onDownload?.();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden flex flex-col">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Terminal className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Log Viewer</h3>
          <span className="text-xs text-muted-foreground px-2 py-0.5 bg-muted rounded">
            {filteredLogs.length} entries
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setIsPaused(!isPaused)}
            className={cn(
              'p-2 rounded transition-colors',
              isPaused ? 'bg-green-500/10 text-green-500' : 'hover:bg-muted'
            )}
            title={isPaused ? 'Resume' : 'Pause'}
          >
            {isPaused ? <Play className="w-4 h-4" /> : <Pause className="w-4 h-4" />}
          </button>
          <button
            onClick={() => setShowFilters(!showFilters)}
            className={cn(
              'p-2 rounded transition-colors',
              showFilters ? 'bg-primary/10 text-primary' : 'hover:bg-muted'
            )}
          >
            <Filter className="w-4 h-4" />
          </button>
          <button onClick={handleDownload} className="p-2 hover:bg-muted rounded">
            <Download className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Search & Filters */}
      <div className="px-4 py-2 border-b border-border space-y-2">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-muted-foreground" />
          <input
            type="text"
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            placeholder="Search logs..."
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

        {showFilters && (
          <div className="flex gap-4">
            <div className="flex-1">
              <label className="text-xs text-muted-foreground mb-1 block">Service</label>
              <select
                value={selectedService}
                onChange={(e) => setSelectedService(e.target.value)}
                className="w-full px-2 py-1 bg-muted border border-border rounded text-sm"
              >
                {SERVICES.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            </div>
            <div className="flex-1">
              <label className="text-xs text-muted-foreground mb-1 block">Level</label>
              <select
                value={selectedLevel}
                onChange={(e) => setSelectedLevel(e.target.value)}
                className="w-full px-2 py-1 bg-muted border border-border rounded text-sm"
              >
                {LEVELS.map((l) => (
                  <option key={l} value={l}>{l}</option>
                ))}
              </select>
            </div>
          </div>
        )}
      </div>

      {/* Log Content */}
      <div
        ref={containerRef}
        className="flex-1 overflow-auto font-mono text-xs p-4 bg-black/30 max-h-96"
      >
        {filteredLogs.map((log, i) => (
          <div key={i} className="flex gap-2 hover:bg-white/5 py-0.5">
            <span className="text-gray-500 shrink-0">{formatTime(log.timestamp)}</span>
            <span className={cn('shrink-0 w-12', LEVEL_COLORS[log.level])}>[{log.level}]</span>
            <span className="text-cyan-400 shrink-0 w-24">[{log.service}]</span>
            <span className="text-gray-300 break-all">{log.message}</span>
          </div>
        ))}
      </div>

      {isPaused && (
        <div className="px-4 py-2 bg-yellow-500/10 text-yellow-500 text-xs text-center">
          Log streaming paused
        </div>
      )}
    </div>
  );
}

