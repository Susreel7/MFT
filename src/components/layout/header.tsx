'use client';

import { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '@/lib/api-client';
import { useTradingStore } from '@/store/trading-store';
import { formatCurrency, formatPercent, isMarketOpen } from '@/lib/utils';
import {
  Bell,
  Wifi,
  WifiOff,
  AlertTriangle,
  Clock,
  TrendingUp,
  TrendingDown,
  Power,
  X,
} from 'lucide-react';
import { cn } from '@/lib/utils';

export function Header() {
  const queryClient = useQueryClient();
  const { wsConnected, dailyStats, unreadAlerts, alerts, acknowledgeAlert } = useTradingStore();
  const [showAlerts, setShowAlerts] = useState(false);
  const [currentTime, setCurrentTime] = useState<Date | null>(null);
  const [mounted, setMounted] = useState(false);

  // Set mounted state and initialize time on client only
  useEffect(() => {
    setMounted(true);
    setCurrentTime(new Date());
    const interval = setInterval(() => setCurrentTime(new Date()), 1000);
    return () => clearInterval(interval);
  }, []);

  // Fetch daily stats
  const { data: stats } = useQuery({
    queryKey: ['dailyStats'],
    queryFn: () => apiClient.getDailyStats(),
    refetchInterval: 30000,
  });

  // Fetch kill switch status
  const { data: killSwitch } = useQuery({
    queryKey: ['killSwitch'],
    queryFn: () => apiClient.getKillSwitchStatus(),
    refetchInterval: 5000,
  });

  // Activate kill switch mutation
  const activateKillSwitch = useMutation({
    mutationFn: () => apiClient.activateKillSwitch('Manual emergency stop from dashboard'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['killSwitch'] });
    },
  });

  const marketOpen = isMarketOpen();
  const canTrade = killSwitch?.canTrade ?? true;
  const pnl = stats?.pnl ?? 0;
  const pnlPercent = stats?.pnlPercent ?? 0;

  // Market status badge
  const getMarketStatus = () => {
    if (!currentTime) return { text: 'LOADING', color: 'bg-muted text-muted-foreground' };
    
    const now = currentTime;
    const hours = now.getHours();
    const minutes = now.getMinutes();
    const time = hours * 60 + minutes;

    // IST times
    const preOpen = 9 * 60 + 0;    // 9:00 AM
    const open = 9 * 60 + 15;      // 9:15 AM
    const close = 15 * 60 + 30;    // 3:30 PM

    if (time < preOpen) return { text: 'PRE-MARKET', color: 'bg-blue-500/10 text-blue-500' };
    if (time < open) return { text: 'PRE-OPEN', color: 'bg-yellow-500/10 text-yellow-500' };
    if (time <= close) return { text: 'MARKET OPEN', color: 'bg-green-500/10 text-green-500' };
    return { text: 'CLOSED', color: 'bg-muted text-muted-foreground' };
  };

  const marketStatus = getMarketStatus();

  return (
    <header className="h-16 border-b border-border bg-card px-6 flex items-center justify-between">
      {/* Left side - Market Status & P&L */}
      <div className="flex items-center gap-6">
        {/* Market Status Badge */}
        <div className={cn('px-3 py-1 rounded-full text-xs font-bold', marketStatus.color)}>
          {marketStatus.text}
        </div>

        {/* Current Time (IST) */}
        <div className="flex items-center gap-2 text-muted-foreground">
          <Clock className="w-4 h-4" />
          <span className="text-sm font-mono" suppressHydrationWarning>
            {mounted && currentTime ? currentTime.toLocaleTimeString('en-IN', {
              hour: '2-digit',
              minute: '2-digit',
              second: '2-digit',
              hour12: false,
              timeZone: 'Asia/Kolkata',
            }) : '--:--:--'}
            <span className="text-xs ml-1">IST</span>
          </span>
        </div>

        {/* Separator */}
        <div className="h-6 w-px bg-border" />

        {/* Daily P&L */}
        <div className="flex items-center gap-3">
          <span className="text-sm text-muted-foreground">Today:</span>
          <div className={cn('flex items-center gap-1', pnl >= 0 ? 'text-green-500' : 'text-red-500')}>
            {pnl >= 0 ? (
              <TrendingUp className="w-4 h-4" />
            ) : (
              <TrendingDown className="w-4 h-4" />
            )}
            <span className="font-bold font-mono">
              {formatCurrency(pnl, { showSign: true })}
            </span>
            <span className="text-sm">
              ({formatPercent(pnlPercent)})
            </span>
          </div>
        </div>

        {/* Trades Today */}
        <div className="flex items-center gap-2 text-muted-foreground">
          <span className="text-sm">Trades:</span>
          <span className="font-mono font-medium text-foreground">
            {stats?.trades ?? 0}
          </span>
        </div>
      </div>

      {/* Right side - Status Indicators & Kill Switch */}
      <div className="flex items-center gap-4">
        {/* Kill Switch Warning */}
        {!canTrade && (
          <div className="flex items-center gap-2 px-3 py-1.5 bg-red-500/10 border border-red-500/50 rounded-lg">
            <AlertTriangle className="w-4 h-4 text-red-500" />
            <span className="text-sm font-medium text-red-500">Trading Disabled</span>
          </div>
        )}

        {/* Connection Status */}
        <div
          className={cn(
            'flex items-center gap-2 px-3 py-1.5 rounded-lg',
            wsConnected ? 'bg-green-500/10' : 'bg-red-500/10'
          )}
        >
          {wsConnected ? (
            <>
              <Wifi className="w-4 h-4 text-green-500" />
              <span className="text-sm text-green-500">Live</span>
            </>
          ) : (
            <>
              <WifiOff className="w-4 h-4 text-red-500" />
              <span className="text-sm text-red-500">Disconnected</span>
            </>
          )}
        </div>

        {/* Emergency Kill Switch Button */}
        <button
          onClick={() => {
            if (canTrade && confirm('⚠️ EMERGENCY STOP\n\nThis will immediately:\n- Disable all trading\n- Cancel pending orders\n- Close all positions\n\nAre you sure?')) {
              activateKillSwitch.mutate();
            }
          }}
          disabled={!canTrade || activateKillSwitch.isPending}
          className={cn(
            'flex items-center gap-2 px-4 py-2 rounded-lg font-bold text-sm transition-all',
            canTrade
              ? 'bg-red-600 hover:bg-red-700 text-white shadow-lg hover:shadow-red-500/25 active:scale-95'
              : 'bg-muted text-muted-foreground cursor-not-allowed'
          )}
        >
          <Power className="w-4 h-4" />
          KILL SWITCH
        </button>

        {/* Separator */}
        <div className="h-6 w-px bg-border" />

        {/* Alerts Bell */}
        <div className="relative">
          <button
            onClick={() => setShowAlerts(!showAlerts)}
            className="relative p-2 rounded-lg hover:bg-muted transition-colors"
          >
            <Bell className="w-5 h-5" />
            {unreadAlerts > 0 && (
              <span className="absolute -top-1 -right-1 w-5 h-5 bg-red-500 text-white text-xs font-bold rounded-full flex items-center justify-center">
                {unreadAlerts > 9 ? '9+' : unreadAlerts}
              </span>
            )}
          </button>

          {/* Alerts Dropdown */}
          {showAlerts && (
            <div className="absolute right-0 top-12 w-80 bg-card border border-border rounded-lg shadow-xl z-50">
              <div className="flex items-center justify-between p-3 border-b border-border">
                <h4 className="font-semibold">Notifications</h4>
                <button
                  onClick={() => setShowAlerts(false)}
                  className="p-1 hover:bg-muted rounded"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="max-h-80 overflow-y-auto">
                {alerts.length === 0 ? (
                  <div className="p-6 text-center text-muted-foreground">
                    <Bell className="w-8 h-8 mx-auto mb-2 opacity-50" />
                    <p className="text-sm">No notifications</p>
                  </div>
                ) : (
                  alerts.slice(0, 10).map((alert) => (
                    <div
                      key={alert.id}
                      className={cn(
                        'p-3 border-b border-border last:border-0 hover:bg-muted/50 cursor-pointer',
                        !alert.acknowledged && 'bg-primary/5'
                      )}
                      onClick={() => acknowledgeAlert(alert.id)}
                    >
                      <div className="flex items-start gap-2">
                        <AlertTriangle
                          className={cn(
                            'w-4 h-4 mt-0.5 flex-shrink-0',
                            alert.level === 'CRITICAL' && 'text-red-500',
                            alert.level === 'HIGH' && 'text-orange-500',
                            alert.level === 'MEDIUM' && 'text-yellow-500',
                            alert.level === 'LOW' && 'text-blue-500'
                          )}
                        />
                        <div className="flex-1 min-w-0">
                          <p className="text-sm font-medium truncate">{alert.title}</p>
                          <p className="text-xs text-muted-foreground truncate">{alert.message}</p>
                          <p className="text-xs text-muted-foreground mt-1">
                            {new Date(alert.timestamp).toLocaleTimeString()}
                          </p>
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
