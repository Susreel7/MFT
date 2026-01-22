'use client';

import { cn } from '@/lib/utils';
import { Database, Server, Clock, HardDrive, AlertTriangle } from 'lucide-react';

interface DatabaseInfo {
  name: string;
  type: 'postgresql' | 'timescaledb' | 'redis';
  status: 'connected' | 'disconnected';
  connections: { active: number; max: number };
  queryStats?: { avgTime: number; p95Time: number; p99Time: number };
  tables?: { name: string; size: string; rows: number }[];
  replicationLag?: number;
  slowQueries?: { query: string; time: number; timestamp: string }[];
}

interface DatabaseStatusProps {
  databases?: DatabaseInfo[];
}

const DEFAULT_DATABASES: DatabaseInfo[] = [
  {
    name: 'PostgreSQL',
    type: 'postgresql',
    status: 'connected',
    connections: { active: 12, max: 100 },
    queryStats: { avgTime: 1.2, p95Time: 4.5, p99Time: 8.2 },
    tables: [
      { name: 'trades', size: '256 MB', rows: 125000 },
      { name: 'orders', size: '128 MB', rows: 85000 },
      { name: 'signals', size: '64 MB', rows: 45000 },
      { name: 'strategies', size: '2 MB', rows: 15 },
    ],
    slowQueries: [
      { query: 'SELECT * FROM trades WHERE symbol = $1 ORDER BY timestamp DESC LIMIT 1000', time: 125, timestamp: new Date(Date.now() - 300000).toISOString() },
    ],
  },
  {
    name: 'TimescaleDB',
    type: 'timescaledb',
    status: 'connected',
    connections: { active: 8, max: 50 },
    queryStats: { avgTime: 2.1, p95Time: 6.8, p99Time: 12.5 },
    tables: [
      { name: 'ticks', size: '2.5 GB', rows: 15000000 },
      { name: 'features', size: '1.2 GB', rows: 8000000 },
      { name: 'predictions', size: '512 MB', rows: 3000000 },
    ],
    replicationLag: 0.5,
  },
  {
    name: 'Redis',
    type: 'redis',
    status: 'connected',
    connections: { active: 25, max: 1000 },
    queryStats: { avgTime: 0.1, p95Time: 0.5, p99Time: 0.8 },
  },
];

const DB_ICONS = {
  postgresql: Database,
  timescaledb: Server,
  redis: Database,
};

export function DatabaseStatus({ databases = DEFAULT_DATABASES }: DatabaseStatusProps) {
  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold flex items-center gap-2">
          <Database className="w-5 h-5 text-muted-foreground" />
          Database Status
        </h3>
      </div>

      <div className="divide-y divide-border">
        {databases.map((db) => {
          const Icon = DB_ICONS[db.type];
          const connectionPercent = (db.connections.active / db.connections.max) * 100;

          return (
            <div key={db.name} className="p-4">
              {/* Header */}
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center gap-2">
                  <Icon className="w-5 h-5 text-muted-foreground" />
                  <span className="font-medium">{db.name}</span>
                  <span className={cn(
                    'text-xs px-2 py-0.5 rounded',
                    db.status === 'connected' ? 'bg-green-500/10 text-green-500' : 'bg-red-500/10 text-red-500'
                  )}>
                    {db.status}
                  </span>
                </div>
                {db.replicationLag !== undefined && (
                  <span className="text-xs text-muted-foreground">
                    Replication lag: {db.replicationLag}s
                  </span>
                )}
              </div>

              {/* Connection Pool */}
              <div className="mb-4">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-muted-foreground">Connections</span>
                  <span className="text-xs font-mono">
                    {db.connections.active} / {db.connections.max}
                  </span>
                </div>
                <div className="h-2 bg-muted rounded-full overflow-hidden">
                  <div
                    className={cn(
                      'h-full rounded-full',
                      connectionPercent > 80 ? 'bg-red-500' : connectionPercent > 50 ? 'bg-yellow-500' : 'bg-green-500'
                    )}
                    style={{ width: `${connectionPercent}%` }}
                  />
                </div>
              </div>

              {/* Query Stats */}
              {db.queryStats && (
                <div className="mb-4 grid grid-cols-3 gap-4">
                  <div className="text-center p-2 bg-muted/30 rounded">
                    <p className="text-xs text-muted-foreground">Avg</p>
                    <p className="font-mono text-sm">{db.queryStats.avgTime}ms</p>
                  </div>
                  <div className="text-center p-2 bg-muted/30 rounded">
                    <p className="text-xs text-muted-foreground">P95</p>
                    <p className="font-mono text-sm">{db.queryStats.p95Time}ms</p>
                  </div>
                  <div className="text-center p-2 bg-muted/30 rounded">
                    <p className="text-xs text-muted-foreground">P99</p>
                    <p className="font-mono text-sm">{db.queryStats.p99Time}ms</p>
                  </div>
                </div>
              )}

              {/* Tables */}
              {db.tables && db.tables.length > 0 && (
                <div className="mb-4">
                  <h5 className="text-xs font-medium text-muted-foreground mb-2 flex items-center gap-1">
                    <HardDrive className="w-3 h-3" />
                    Table Sizes
                  </h5>
                  <div className="space-y-1">
                    {db.tables.map((table) => (
                      <div key={table.name} className="flex items-center justify-between text-xs">
                        <span className="font-mono">{table.name}</span>
                        <div className="flex items-center gap-4">
                          <span className="text-muted-foreground">{table.rows.toLocaleString()} rows</span>
                          <span className="font-medium">{table.size}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Slow Queries */}
              {db.slowQueries && db.slowQueries.length > 0 && (
                <div>
                  <h5 className="text-xs font-medium text-muted-foreground mb-2 flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    Recent Slow Queries
                  </h5>
                  <div className="space-y-2">
                    {db.slowQueries.map((sq, i) => (
                      <div key={i} className="p-2 bg-yellow-500/10 border border-yellow-500/30 rounded text-xs">
                        <div className="flex items-center gap-2 mb-1">
                          <AlertTriangle className="w-3 h-3 text-yellow-500" />
                          <span className="text-yellow-500 font-medium">{sq.time}ms</span>
                        </div>
                        <code className="text-muted-foreground break-all">{sq.query}</code>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

