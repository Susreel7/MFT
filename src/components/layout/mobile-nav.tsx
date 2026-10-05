'use client';

import { useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { cn } from '@/lib/utils';
import {
  LayoutDashboard,
  LineChart,
  Brain,
  Shield,
  Settings,
  Menu,
  X,
  TrendingUp,
  History,
  FlaskConical,
  Server,
  TestTube,
  Bell,
  ClipboardList,
} from 'lucide-react';

const NAV_ITEMS = [
  { href: '/', icon: LayoutDashboard, label: 'Dashboard' },
  { href: '/trading', icon: LineChart, label: 'Trading' },
  { href: '/strategies', icon: TrendingUp, label: 'Strategies' },
  { href: '/backtest', icon: History, label: 'Backtest' },
  { href: '/ml', icon: Brain, label: 'ML' },
  { href: '/risk', icon: Shield, label: 'Risk' },
  { href: '/orders', icon: ClipboardList, label: 'Orders' },
  { href: '/system', icon: Server, label: 'System' },
  { href: '/tests', icon: TestTube, label: 'Tests' },
  { href: '/config', icon: Settings, label: 'Config' },
];

const BOTTOM_NAV_ITEMS = [
  { href: '/', icon: LayoutDashboard, label: 'Home' },
  { href: '/trading', icon: LineChart, label: 'Trade' },
  { href: '/strategies', icon: TrendingUp, label: 'Strategy' },
  { href: '/risk', icon: Shield, label: 'Risk' },
];

export function MobileNav() {
  const pathname = usePathname();
  const [isMenuOpen, setIsMenuOpen] = useState(false);

  return (
    <>
      {/* Bottom Navigation - Fixed on Mobile */}
      <nav className="fixed bottom-0 left-0 right-0 bg-card border-t border-border md:hidden z-50">
        <div className="flex items-center justify-around py-2">
          {BOTTOM_NAV_ITEMS.map((item) => {
            const isActive = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  'flex flex-col items-center py-1 px-3 rounded-lg transition-colors',
                  isActive ? 'text-primary' : 'text-muted-foreground'
                )}
              >
                <item.icon className="w-5 h-5" />
                <span className="text-[10px] mt-0.5">{item.label}</span>
              </Link>
            );
          })}
          <button
            onClick={() => setIsMenuOpen(true)}
            className="flex flex-col items-center py-1 px-3 text-muted-foreground"
          >
            <Menu className="w-5 h-5" />
            <span className="text-[10px] mt-0.5">More</span>
          </button>
        </div>
      </nav>

      {/* Full Screen Menu */}
      {isMenuOpen && (
        <div className="fixed inset-0 bg-background z-[100] md:hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b border-border">
            <h2 className="font-semibold">Menu</h2>
            <button
              onClick={() => setIsMenuOpen(false)}
              className="p-2 hover:bg-muted rounded-lg"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <div className="p-4 space-y-2 overflow-y-auto max-h-[calc(100vh-60px)]">
            {NAV_ITEMS.map((item) => {
              const isActive = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setIsMenuOpen(false)}
                  className={cn(
                    'flex items-center gap-3 px-4 py-3 rounded-lg transition-colors',
                    isActive
                      ? 'bg-primary/10 text-primary'
                      : 'hover:bg-muted text-muted-foreground'
                  )}
                >
                  <item.icon className="w-5 h-5" />
                  <span className="font-medium">{item.label}</span>
                </Link>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}

// Mobile Header Component
export function MobileHeader({ title }: { title?: string }) {
  const [showNotifications, setShowNotifications] = useState(false);

  return (
    <header className="sticky top-0 bg-card border-b border-border px-4 py-3 md:hidden z-40">
      <div className="flex items-center justify-between">
        <h1 className="font-bold text-lg">{title || 'MFT Trading'}</h1>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowNotifications(!showNotifications)}
            className="relative p-2 hover:bg-muted rounded-lg"
          >
            <Bell className="w-5 h-5" />
            <span className="absolute top-1 right-1 w-2 h-2 bg-red-500 rounded-full" />
          </button>
        </div>
      </div>
    </header>
  );
}

// Quick Action Floating Button
export function QuickActionButton({ onClick }: { onClick?: () => void }) {
  return (
    <button
      onClick={onClick}
      className="fixed right-4 bottom-20 w-14 h-14 bg-primary text-primary-foreground rounded-full shadow-lg flex items-center justify-center md:hidden z-40"
    >
      <TrendingUp className="w-6 h-6" />
    </button>
  );
}

