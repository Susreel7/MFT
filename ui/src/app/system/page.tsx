'use client';

import { useState } from 'react';
import { cn, getRelativeTime } from '@/lib/utils';
import {
  ServiceStatus,
  LatencyChart,
  ResourceMonitor,
  LogViewer,
  AlertsPanel,
  DatabaseStatus,
  DockerStatus,
} from '@/components/system';
import { Activity, Clock, Database, Container, RefreshCw, Bell, Terminal } from 'lucide-react';

type TabType = 'overview' | 'logs' | 'databases' | 'docker';

export default function SystemPage() {
  const [activeTab, setActiveTab] = useState<TabType>('overview');
  const [lastRefresh, setLastRefresh] = useState(new Date());

  const tabs: { id: TabType; label: string; icon: any }[] = [
    { id: 'overview', label: 'Overview', icon: Activity },
    { id: 'logs', label: 'Logs', icon: Terminal },
    { id: 'databases', label: 'Databases', icon: Database },
    { id: 'docker', label: 'Docker', icon: Container },
  ];

  const handleRefresh = () => {
    setLastRefresh(new Date());
    // Trigger data refresh
  };

  // Data Freshness Component
  const DataFreshness = () => (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold flex items-center gap-2">
          <Clock className="w-5 h-5 text-muted-foreground" />
          Data Freshness
        </h3>
      </div>
      <div className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">Last Tick</span>
          <span className="text-sm font-mono text-green-500">2ms ago</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">Last Feature</span>
          <span className="text-sm font-mono text-green-500">150ms ago</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">Last Signal</span>
          <span className="text-sm font-mono text-yellow-500">5min ago</span>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-sm text-muted-foreground">DB Sync</span>
          <span className="text-sm font-mono text-green-500">OK (lag: 0.5s)</span>
        </div>
      </div>
    </div>
  );

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">System Health Monitor</h1>
          <p className="text-muted-foreground">
            Monitor service health, performance, and resources
          </p>
        </div>
        <div className="flex items-center gap-4">
          <span className="text-xs text-muted-foreground">
            Last refresh: {getRelativeTime(lastRefresh.toISOString())}
          </span>
          <button
            onClick={handleRefresh}
            className="px-3 py-2 bg-primary text-primary-foreground rounded-lg flex items-center gap-2 hover:bg-primary/90"
          >
            <RefreshCw className="w-4 h-4" />
            Refresh
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="border-b border-border">
        <div className="flex gap-1">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                'px-4 py-2 text-sm font-medium border-b-2 transition-colors flex items-center gap-2',
                activeTab === tab.id
                  ? 'border-primary text-primary'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              )}
            >
              <tab.icon className="w-4 h-4" />
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab Content */}
      {activeTab === 'overview' && (
        <div className="space-y-6">
          {/* Service Status */}
          <ServiceStatus />

          {/* Metrics Row */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <LatencyChart />
            <ResourceMonitor />
          </div>

          {/* Data Freshness + Alerts Row */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <DataFreshness />
            <div className="lg:col-span-2">
              <AlertsPanel />
            </div>
          </div>
        </div>
      )}

      {activeTab === 'logs' && (
        <div className="space-y-6">
          <LogViewer />
        </div>
      )}

      {activeTab === 'databases' && (
        <div className="space-y-6">
          <DatabaseStatus />
        </div>
      )}

      {activeTab === 'docker' && (
        <div className="space-y-6">
          <DockerStatus />
        </div>
      )}
    </div>
  );
}
