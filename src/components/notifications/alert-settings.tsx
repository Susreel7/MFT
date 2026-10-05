'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { Bell, Mail, MessageCircle, Smartphone, Volume2, Save, RotateCcw } from 'lucide-react';

interface AlertChannel {
  id: string;
  name: string;
  icon: any;
  enabled: boolean;
  configured: boolean;
}

interface AlertCategory {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  channels: string[];
}

interface AlertSettingsProps {
  onSave?: (settings: any) => void;
  onReset?: () => void;
}

const DEFAULT_CHANNELS: AlertChannel[] = [
  { id: 'in_app', name: 'In-App', icon: Bell, enabled: true, configured: true },
  { id: 'browser', name: 'Browser Push', icon: Smartphone, enabled: true, configured: true },
  { id: 'email', name: 'Email', icon: Mail, enabled: false, configured: true },
  { id: 'telegram', name: 'Telegram', icon: MessageCircle, enabled: false, configured: false },
];

const DEFAULT_CATEGORIES: AlertCategory[] = [
  { id: 'trade', name: 'Trade Alerts', description: 'Entry, exit, and position updates', enabled: true, channels: ['in_app', 'browser'] },
  { id: 'risk', name: 'Risk Alerts', description: 'Limits, kill switch, and margin warnings', enabled: true, channels: ['in_app', 'browser', 'email'] },
  { id: 'system', name: 'System Alerts', description: 'Service health and performance issues', enabled: true, channels: ['in_app'] },
  { id: 'price', name: 'Price Alerts', description: 'Custom price level notifications', enabled: false, channels: ['in_app', 'browser'] },
  { id: 'ml', name: 'ML Model Alerts', description: 'Training complete, accuracy changes', enabled: false, channels: ['in_app'] },
];

export function AlertSettings({ onSave, onReset }: AlertSettingsProps) {
  const [channels, setChannels] = useState<AlertChannel[]>(DEFAULT_CHANNELS);
  const [categories, setCategories] = useState<AlertCategory[]>(DEFAULT_CATEGORIES);
  const [soundEnabled, setSoundEnabled] = useState(true);
  const [hasChanges, setHasChanges] = useState(false);

  const toggleChannel = (channelId: string) => {
    setChannels((prev) =>
      prev.map((c) => (c.id === channelId ? { ...c, enabled: !c.enabled } : c))
    );
    setHasChanges(true);
  };

  const toggleCategory = (categoryId: string) => {
    setCategories((prev) =>
      prev.map((c) => (c.id === categoryId ? { ...c, enabled: !c.enabled } : c))
    );
    setHasChanges(true);
  };

  const toggleCategoryChannel = (categoryId: string, channelId: string) => {
    setCategories((prev) =>
      prev.map((cat) => {
        if (cat.id !== categoryId) return cat;
        const channels = cat.channels.includes(channelId)
          ? cat.channels.filter((c) => c !== channelId)
          : [...cat.channels, channelId];
        return { ...cat, channels };
      })
    );
    setHasChanges(true);
  };

  const handleSave = () => {
    onSave?.({ channels, categories, soundEnabled });
    setHasChanges(false);
  };

  const handleReset = () => {
    setChannels(DEFAULT_CHANNELS);
    setCategories(DEFAULT_CATEGORIES);
    setSoundEnabled(true);
    setHasChanges(false);
    onReset?.();
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <h3 className="font-semibold">Alert Settings</h3>
        <div className="flex items-center gap-2">
          {hasChanges && (
            <span className="text-xs text-yellow-500">Unsaved changes</span>
          )}
        </div>
      </div>

      {/* Delivery Channels */}
      <div className="p-4 border-b border-border">
        <h4 className="text-sm font-medium mb-3">Delivery Channels</h4>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {channels.map((channel) => (
            <div
              key={channel.id}
              className={cn(
                'p-3 rounded-lg border transition-colors cursor-pointer',
                channel.enabled
                  ? 'border-primary bg-primary/5'
                  : 'border-border hover:border-muted-foreground/50'
              )}
              onClick={() => channel.configured && toggleChannel(channel.id)}
            >
              <div className="flex items-center justify-between mb-2">
                <channel.icon className={cn(
                  'w-5 h-5',
                  channel.enabled ? 'text-primary' : 'text-muted-foreground'
                )} />
                <input
                  type="checkbox"
                  checked={channel.enabled}
                  onChange={() => {}}
                  disabled={!channel.configured}
                  className="rounded border-border"
                />
              </div>
              <p className="text-sm font-medium">{channel.name}</p>
              {!channel.configured && (
                <button className="text-xs text-primary mt-1">Configure →</button>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Sound Settings */}
      <div className="p-4 border-b border-border">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Volume2 className="w-5 h-5 text-muted-foreground" />
            <div>
              <p className="text-sm font-medium">Sound Alerts</p>
              <p className="text-xs text-muted-foreground">Play sound for notifications</p>
            </div>
          </div>
          <button
            onClick={() => {
              setSoundEnabled(!soundEnabled);
              setHasChanges(true);
            }}
            className={cn(
              'w-12 h-6 rounded-full transition-colors relative',
              soundEnabled ? 'bg-primary' : 'bg-muted'
            )}
          >
            <div
              className={cn(
                'w-5 h-5 bg-white rounded-full absolute top-0.5 transition-transform',
                soundEnabled ? 'translate-x-6' : 'translate-x-0.5'
              )}
            />
          </button>
        </div>
      </div>

      {/* Alert Categories */}
      <div className="p-4">
        <h4 className="text-sm font-medium mb-3">Alert Categories</h4>
        <div className="space-y-4">
          {categories.map((category) => (
            <div
              key={category.id}
              className={cn(
                'p-4 rounded-lg border transition-colors',
                category.enabled ? 'border-border' : 'border-border/50 opacity-60'
              )}
            >
              <div className="flex items-center justify-between mb-3">
                <div>
                  <p className="font-medium">{category.name}</p>
                  <p className="text-xs text-muted-foreground">{category.description}</p>
                </div>
                <button
                  onClick={() => toggleCategory(category.id)}
                  className={cn(
                    'w-10 h-5 rounded-full transition-colors relative',
                    category.enabled ? 'bg-primary' : 'bg-muted'
                  )}
                >
                  <div
                    className={cn(
                      'w-4 h-4 bg-white rounded-full absolute top-0.5 transition-transform',
                      category.enabled ? 'translate-x-5' : 'translate-x-0.5'
                    )}
                  />
                </button>
              </div>

              {category.enabled && (
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground">Deliver via:</span>
                  {channels.filter((c) => c.configured).map((channel) => (
                    <button
                      key={channel.id}
                      onClick={() => toggleCategoryChannel(category.id, channel.id)}
                      className={cn(
                        'px-2 py-1 text-xs rounded transition-colors',
                        category.channels.includes(channel.id)
                          ? 'bg-primary/20 text-primary'
                          : 'bg-muted text-muted-foreground'
                      )}
                    >
                      {channel.name}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Actions */}
      <div className="px-4 py-3 border-t border-border bg-muted/30 flex items-center justify-end gap-2">
        <button
          onClick={handleReset}
          className="px-4 py-2 text-sm hover:bg-muted rounded flex items-center gap-2"
        >
          <RotateCcw className="w-4 h-4" />
          Reset to Default
        </button>
        <button
          onClick={handleSave}
          disabled={!hasChanges}
          className={cn(
            'px-4 py-2 text-sm rounded flex items-center gap-2',
            hasChanges
              ? 'bg-primary text-primary-foreground hover:bg-primary/90'
              : 'bg-muted text-muted-foreground cursor-not-allowed'
          )}
        >
          <Save className="w-4 h-4" />
          Save Changes
        </button>
      </div>
    </div>
  );
}

