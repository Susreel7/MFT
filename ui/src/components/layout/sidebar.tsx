'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { cn } from '@/lib/utils';
import { useTradingStore } from '@/store/trading-store';
import {
  LayoutDashboard,
  TrendingUp,
  Zap,
  FlaskConical,
  Brain,
  Shield,
  FileText,
  Settings,
  Activity,
  ChevronLeft,
  ChevronRight,
  Moon,
  Sun,
} from 'lucide-react';
import { useState, useEffect } from 'react';

const navigation = [
  { name: 'Dashboard', href: '/', icon: LayoutDashboard },
  { name: 'Live Trading', href: '/trading', icon: TrendingUp },
  { name: 'Strategies', href: '/strategies', icon: Zap },
  { name: 'Backtesting', href: '/backtest', icon: FlaskConical },
  { name: 'ML Models', href: '/ml', icon: Brain },
  { name: 'Risk Monitor', href: '/risk', icon: Shield },
  { name: 'Orders', href: '/orders', icon: FileText },
  { name: 'Configuration', href: '/config', icon: Settings },
  { name: 'System Health', href: '/system', icon: Activity },
];

export function Sidebar() {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [darkMode, setDarkMode] = useState(true);
  const { systemStatus } = useTradingStore();

  // Apply theme
  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
  }, [darkMode]);

  // System status indicator color
  const getStatusColor = () => {
    switch (systemStatus) {
      case 'healthy':
        return 'bg-green-500';
      case 'degraded':
        return 'bg-yellow-500';
      case 'unhealthy':
        return 'bg-red-500';
      default:
        return 'bg-muted';
    }
  };

  return (
    <aside
      className={cn(
        'flex flex-col border-r border-border bg-card transition-all duration-300',
        collapsed ? 'w-16' : 'w-64'
      )}
    >
      {/* Logo & Status */}
      <div className="flex h-16 items-center justify-between px-4 border-b border-border">
        {!collapsed && (
          <div className="flex items-center gap-2">
            <div className="relative w-8 h-8 rounded-lg bg-primary flex items-center justify-center">
              <TrendingUp className="w-5 h-5 text-primary-foreground" />
              {/* System Status Indicator */}
              <span className={cn('absolute -top-1 -right-1 w-3 h-3 rounded-full border-2 border-card', getStatusColor())} />
            </div>
            <div>
              <span className="font-bold text-lg">MFT</span>
              <span className="text-xs text-muted-foreground block -mt-1">Trading System</span>
            </div>
          </div>
        )}
        {collapsed && (
          <div className="relative mx-auto">
            <div className="w-8 h-8 rounded-lg bg-primary flex items-center justify-center">
              <TrendingUp className="w-5 h-5 text-primary-foreground" />
            </div>
            <span className={cn('absolute -top-1 -right-1 w-3 h-3 rounded-full border-2 border-card', getStatusColor())} />
          </div>
        )}
        {!collapsed && (
          <button
            onClick={() => setCollapsed(!collapsed)}
            className="p-1.5 rounded-md hover:bg-muted transition-colors"
          >
            <ChevronLeft className="w-5 h-5" />
          </button>
        )}
      </div>

      {/* Expand button when collapsed */}
      {collapsed && (
        <button
          onClick={() => setCollapsed(false)}
          className="p-2 mx-auto mt-2 rounded-md hover:bg-muted transition-colors"
        >
          <ChevronRight className="w-5 h-5" />
        </button>
      )}

      {/* Navigation */}
      <nav className="flex-1 p-2 space-y-1 overflow-y-auto">
        {navigation.map((item) => {
          const isActive = pathname === item.href;
          return (
            <Link
              key={item.name}
              href={item.href}
              className={cn(
                'flex items-center gap-3 px-3 py-2.5 rounded-lg transition-all duration-200 group',
                isActive
                  ? 'bg-primary text-primary-foreground shadow-lg shadow-primary/25'
                  : 'text-muted-foreground hover:bg-muted hover:text-foreground'
              )}
              title={collapsed ? item.name : undefined}
            >
              <item.icon className={cn('w-5 h-5 flex-shrink-0', isActive && 'drop-shadow-sm')} />
              {!collapsed && (
                <span className="text-sm font-medium">{item.name}</span>
              )}
            </Link>
          );
        })}
      </nav>

      {/* Footer - Theme Toggle & Version */}
      <div className="p-2 border-t border-border">
        {/* Theme Toggle */}
        <button
          onClick={() => setDarkMode(!darkMode)}
          className={cn(
            'flex items-center gap-3 w-full px-3 py-2.5 rounded-lg transition-colors',
            'text-muted-foreground hover:bg-muted hover:text-foreground'
          )}
        >
          {darkMode ? (
            <>
              <Sun className="w-5 h-5 flex-shrink-0" />
              {!collapsed && <span className="text-sm font-medium">Light Mode</span>}
            </>
          ) : (
            <>
              <Moon className="w-5 h-5 flex-shrink-0" />
              {!collapsed && <span className="text-sm font-medium">Dark Mode</span>}
            </>
          )}
        </button>

        {/* Version Info */}
        {!collapsed && (
          <div className="px-3 py-2 mt-2">
            <div className="text-xs text-muted-foreground">
              <p className="font-medium">MFT Trading System</p>
              <div className="flex items-center gap-2 mt-1">
                <span>v1.0.0</span>
                <span className={cn('w-2 h-2 rounded-full', getStatusColor())} />
                <span className="capitalize">{systemStatus}</span>
              </div>
            </div>
          </div>
        )}
      </div>
    </aside>
  );
}
