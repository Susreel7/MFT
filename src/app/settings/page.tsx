'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { ThemeSelector } from '@/components/settings/theme-selector';
import { LayoutCustomizer } from '@/components/settings/layout-customizer';
import { ChartSettingsPanel } from '@/components/settings/chart-settings';
import { AlertSettings } from '@/components/notifications/alert-settings';
import { Settings, Palette, Layout, LineChart, Bell, User } from 'lucide-react';

type TabType = 'appearance' | 'layout' | 'charts' | 'notifications' | 'account';

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<TabType>('appearance');

  const tabs: { id: TabType; label: string; icon: any }[] = [
    { id: 'appearance', label: 'Appearance', icon: Palette },
    { id: 'layout', label: 'Layout', icon: Layout },
    { id: 'charts', label: 'Charts', icon: LineChart },
    { id: 'notifications', label: 'Notifications', icon: Bell },
    { id: 'account', label: 'Account', icon: User },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div>
        <h1 className="text-2xl font-bold flex items-center gap-2">
          <Settings className="w-7 h-7" />
          Settings
        </h1>
        <p className="text-muted-foreground">
          Customize your trading dashboard experience
        </p>
      </div>

      {/* Tabs */}
      <div className="border-b border-border">
        <div className="flex gap-1 overflow-x-auto">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                'px-4 py-2 text-sm font-medium border-b-2 transition-colors flex items-center gap-2 whitespace-nowrap',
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
      <div className="max-w-4xl">
        {activeTab === 'appearance' && (
          <div className="space-y-6">
            <ThemeSelector />
          </div>
        )}

        {activeTab === 'layout' && (
          <div className="space-y-6">
            <LayoutCustomizer />
          </div>
        )}

        {activeTab === 'charts' && (
          <div className="space-y-6">
            <ChartSettingsPanel />
          </div>
        )}

        {activeTab === 'notifications' && (
          <div className="space-y-6">
            <AlertSettings />
          </div>
        )}

        {activeTab === 'account' && (
          <div className="bg-card rounded-lg border border-border p-6">
            <h3 className="font-semibold mb-4">Account Settings</h3>
            <div className="space-y-4">
              <div>
                <label className="text-sm text-muted-foreground block mb-1">Display Name</label>
                <input
                  type="text"
                  defaultValue="Trader"
                  className="w-full max-w-xs px-3 py-2 bg-muted border border-border rounded"
                />
              </div>
              <div>
                <label className="text-sm text-muted-foreground block mb-1">Email</label>
                <input
                  type="email"
                  defaultValue="trader@example.com"
                  className="w-full max-w-xs px-3 py-2 bg-muted border border-border rounded"
                />
              </div>
              <div>
                <label className="text-sm text-muted-foreground block mb-1">Timezone</label>
                <select className="w-full max-w-xs px-3 py-2 bg-muted border border-border rounded">
                  <option value="Asia/Kolkata">Asia/Kolkata (IST)</option>
                  <option value="UTC">UTC</option>
                  <option value="America/New_York">America/New York (EST)</option>
                </select>
              </div>
              <button className="px-4 py-2 bg-primary text-primary-foreground rounded hover:bg-primary/90">
                Save Changes
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

