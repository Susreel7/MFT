'use client';

import { useState, useEffect, useRef } from 'react';
import { cn, getRelativeTime, formatCurrency } from '@/lib/utils';
import { Bell, X, Settings, Check, ExternalLink, TrendingUp, TrendingDown, AlertTriangle, Shield, Zap } from 'lucide-react';

export interface Notification {
  id: string;
  type: 'trade_entry' | 'trade_exit' | 'risk_warning' | 'system' | 'price_alert';
  title: string;
  message: string;
  timestamp: string;
  read: boolean;
  data?: {
    pnl?: number;
    symbol?: string;
    entry?: number;
    maxLoss?: number;
    target?: string;
    currentValue?: number;
    limit?: number;
  };
}

interface NotificationCenterProps {
  notifications?: Notification[];
  onMarkRead?: (id: string) => void;
  onMarkAllRead?: () => void;
  onClear?: (id: string) => void;
  onSettingsClick?: () => void;
  onViewAllClick?: () => void;
}

const TYPE_CONFIG = {
  trade_entry: { icon: TrendingUp, color: 'text-green-500', bg: 'bg-green-500/10', label: 'TRADE ENTRY' },
  trade_exit: { icon: TrendingDown, color: 'text-blue-500', bg: 'bg-blue-500/10', label: 'TRADE EXIT' },
  risk_warning: { icon: AlertTriangle, color: 'text-yellow-500', bg: 'bg-yellow-500/10', label: 'RISK WARNING' },
  system: { icon: Zap, color: 'text-purple-500', bg: 'bg-purple-500/10', label: 'SYSTEM' },
  price_alert: { icon: Shield, color: 'text-orange-500', bg: 'bg-orange-500/10', label: 'PRICE ALERT' },
};

const DEFAULT_NOTIFICATIONS: Notification[] = [
  {
    id: '1',
    type: 'trade_entry',
    title: 'Bull Call Spread entered on NIFTY',
    message: 'Entry: ₹25.50 | Max Loss: ₹600',
    timestamp: new Date(Date.now() - 120000).toISOString(),
    read: false,
    data: { symbol: 'NIFTY', entry: 25.50, maxLoss: 600 },
  },
  {
    id: '2',
    type: 'trade_exit',
    title: 'Target hit!',
    message: 'P&L: +₹1,250',
    timestamp: new Date(Date.now() - 900000).toISOString(),
    read: false,
    data: { pnl: 1250 },
  },
  {
    id: '3',
    type: 'risk_warning',
    title: 'Greek limit approaching',
    message: 'Delta: 45/50',
    timestamp: new Date(Date.now() - 3600000).toISOString(),
    read: true,
    data: { currentValue: 45, limit: 50, target: 'Delta' },
  },
  {
    id: '4',
    type: 'system',
    title: 'Service degraded',
    message: 'ML Engine latency elevated (150ms)',
    timestamp: new Date(Date.now() - 7200000).toISOString(),
    read: true,
  },
  {
    id: '5',
    type: 'price_alert',
    title: 'NIFTY crossed 21500',
    message: 'Current: 21542.50',
    timestamp: new Date(Date.now() - 10800000).toISOString(),
    read: true,
  },
];

export function NotificationCenter({
  notifications = DEFAULT_NOTIFICATIONS,
  onMarkRead,
  onMarkAllRead,
  onClear,
  onSettingsClick,
  onViewAllClick,
}: NotificationCenterProps) {
  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const unreadCount = notifications.filter((n) => !n.read).length;

  // Close dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  return (
    <div className="relative" ref={dropdownRef}>
      {/* Bell Button */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="relative p-2 hover:bg-muted rounded-lg transition-colors"
      >
        <Bell className="w-5 h-5" />
        {unreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 w-5 h-5 bg-red-500 text-white text-xs rounded-full flex items-center justify-center font-medium">
            {unreadCount > 9 ? '9+' : unreadCount}
          </span>
        )}
      </button>

      {/* Dropdown */}
      {isOpen && (
        <div className="absolute right-0 mt-2 w-96 bg-card border border-border rounded-lg shadow-xl z-50 overflow-hidden">
          {/* Header */}
          <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Bell className="w-4 h-4 text-muted-foreground" />
              <span className="font-semibold">Notifications</span>
              {unreadCount > 0 && (
                <span className="px-1.5 py-0.5 bg-red-500 text-white text-xs rounded-full">
                  {unreadCount} unread
                </span>
              )}
            </div>
            <button
              onClick={() => setIsOpen(false)}
              className="p-1 hover:bg-muted rounded"
            >
              <X className="w-4 h-4 text-muted-foreground" />
            </button>
          </div>

          {/* Notifications List */}
          <div className="max-h-96 overflow-y-auto">
            {notifications.length === 0 ? (
              <div className="px-4 py-8 text-center text-muted-foreground">
                <Bell className="w-8 h-8 mx-auto mb-2 opacity-50" />
                <p>No notifications</p>
              </div>
            ) : (
              notifications.map((notification) => {
                const config = TYPE_CONFIG[notification.type];
                const Icon = config.icon;

                return (
                  <div
                    key={notification.id}
                    className={cn(
                      'px-4 py-3 border-b border-border/50 hover:bg-muted/30 transition-colors cursor-pointer',
                      !notification.read && 'bg-primary/5'
                    )}
                    onClick={() => onMarkRead?.(notification.id)}
                  >
                    <div className="flex gap-3">
                      <div className={cn('p-2 rounded-lg shrink-0', config.bg)}>
                        <Icon className={cn('w-4 h-4', config.color)} />
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center justify-between mb-1">
                          <span className={cn('text-xs font-medium', config.color)}>
                            {config.label}
                          </span>
                          <span className="text-xs text-muted-foreground">
                            {getRelativeTime(notification.timestamp)}
                          </span>
                        </div>
                        <p className={cn(
                          'text-sm font-medium truncate',
                          notification.read && 'text-muted-foreground'
                        )}>
                          {notification.title}
                        </p>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          {notification.message}
                        </p>
                      </div>
                      {!notification.read && (
                        <div className="w-2 h-2 bg-primary rounded-full shrink-0 mt-2" />
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>

          {/* Footer Actions */}
          <div className="px-4 py-2 border-t border-border bg-muted/30 flex items-center justify-between">
            <button
              onClick={onMarkAllRead}
              className="text-xs text-muted-foreground hover:text-foreground flex items-center gap-1"
            >
              <Check className="w-3 h-3" />
              Mark All Read
            </button>
            <div className="flex items-center gap-2">
              <button
                onClick={onSettingsClick}
                className="text-xs text-muted-foreground hover:text-foreground flex items-center gap-1"
              >
                <Settings className="w-3 h-3" />
                Settings
              </button>
              <button
                onClick={onViewAllClick}
                className="text-xs text-primary hover:text-primary/80 flex items-center gap-1"
              >
                View All
                <ExternalLink className="w-3 h-3" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

