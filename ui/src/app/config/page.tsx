'use client';

import { useState } from 'react';
import { TradingConfigForm } from '@/components/config/trading-config-form';
import { RiskConfigForm } from '@/components/config/risk-config-form';
import { StrategyConfigList } from '@/components/config/strategy-config-list';
import { ApiCredentials } from '@/components/config/api-credentials';
import { ConfigHistory } from '@/components/config/config-history';
import { ConfigExport } from '@/components/config/config-export';
import { cn } from '@/lib/utils';
import { Settings, ShieldAlert, Zap, Key, History, Download } from 'lucide-react';

type ConfigTab = 'trading' | 'risk' | 'strategy' | 'api' | 'history' | 'export';

export default function ConfigPage() {
  const [activeTab, setActiveTab] = useState<ConfigTab>('trading');

  const tabs = [
    { id: 'trading', label: 'Trading Config', icon: Settings },
    { id: 'risk', label: 'Risk Config', icon: ShieldAlert },
    { id: 'strategy', label: 'Strategy Config', icon: Zap },
    { id: 'api', label: 'API Credentials', icon: Key },
    { id: 'history', label: 'History', icon: History },
    { id: 'export', label: 'Export/Import', icon: Download },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div>
        <h1 className="text-2xl font-bold">Configuration Management</h1>
        <p className="text-muted-foreground">Manage system settings and preferences</p>
      </div>

      {/* Tab Navigation */}
      <div className="flex items-center gap-1 border-b border-border overflow-x-auto">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id as ConfigTab)}
            className={cn(
              'flex items-center gap-2 px-4 py-2 border-b-2 transition-colors whitespace-nowrap',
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

      {/* Tab Content */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {activeTab === 'trading' && (
          <>
            <div className="lg:col-span-2">
              <TradingConfigForm
                onSave={(config) => console.log('Saving trading config:', config)}
              />
            </div>
            <div>
              <ConfigHistory />
            </div>
          </>
        )}

        {activeTab === 'risk' && (
          <>
            <div className="lg:col-span-2">
              <RiskConfigForm
                onSave={(config) => console.log('Saving risk config:', config)}
              />
            </div>
            <div>
              <ConfigHistory />
            </div>
          </>
        )}

        {activeTab === 'strategy' && (
          <div className="lg:col-span-3">
            <StrategyConfigList
              onToggle={(id, enabled) => console.log('Toggle:', id, enabled)}
              onEdit={(id) => console.log('Edit:', id)}
              onClone={(id) => console.log('Clone:', id)}
              onExport={(id) => console.log('Export:', id)}
              onImport={() => console.log('Import')}
            />
          </div>
        )}

        {activeTab === 'api' && (
          <div className="lg:col-span-2">
            <ApiCredentials
              onRefreshToken={() => console.log('Refresh token')}
              onTestConnection={() => console.log('Test connection')}
            />
          </div>
        )}

        {activeTab === 'history' && (
          <div className="lg:col-span-3">
            <ConfigHistory
              onRollback={(version) => console.log('Rollback to:', version)}
              onViewDiff={(version) => console.log('View diff:', version)}
            />
          </div>
        )}

        {activeTab === 'export' && (
          <div className="lg:col-span-3">
            <ConfigExport
              onExport={(format, sections) => console.log('Export:', format, sections)}
              onImport={async (file) => {
                console.log('Import:', file.name);
                return { success: true };
              }}
            />
          </div>
        )}
      </div>
    </div>
  );
}
