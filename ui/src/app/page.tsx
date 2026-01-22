'use client';

import { useQuery } from '@tanstack/react-query';
import { apiClient } from '@/lib/api-client';
import { useTradingStore } from '@/store/trading-store';
import { useDashboardData, useRealTimeSync, useSystemStatus } from '@/hooks/use-kite-data';
import { PnLCard } from '@/components/dashboard/pnl-card';
import { PositionCard } from '@/components/dashboard/position-card';
import { RegimeCard } from '@/components/dashboard/regime-card';
import { StrategySummary } from '@/components/dashboard/strategy-summary';
import { PriceChart } from '@/components/charts/price-chart';
import { RecentSignals } from '@/components/dashboard/recent-signals';
import { SystemStatus } from '@/components/dashboard/system-status';
import { formatCurrency } from '@/lib/utils';
import { Activity, AlertTriangle, Gauge, TrendingUp, Wifi, WifiOff, Zap, Database, Server } from 'lucide-react';
import { cn } from '@/lib/utils';

export default function DashboardPage() {
  // Get real-time data from the store (updated by WebSocket)
  const { 
    dailyStats: wsStats,
    currentPosition: wsPosition,
    prediction: wsPrediction,
    recentSignals: wsSignals,
    currentFeatures,
    wsConnected,
    lastUpdate,
    services,
    setServices,
    setDailyStats,
    setKillSwitchStatus,
    setCurrentPosition,
    setStrategies
  } = useTradingStore();

  // Use real-time sync hook
  const { isConnected, isMock } = useRealTimeSync('NIFTY');
  
  // Use dashboard data hook
  const dashboardData = useDashboardData();
  
  // Use system status hook
  const { data: systemStatus } = useSystemStatus();

  // Fallback to API calls for initial data - with fast timeout
  const { data: stats } = useQuery({
    queryKey: ['dailyStats'],
    queryFn: async () => {
      try {
        const data = await apiClient.getDailyStats();
        setDailyStats(data);
        return data;
      } catch {
        return null;
      }
    },
    refetchInterval: 30000,
    enabled: !wsStats,
    retry: 0,
    staleTime: 10000,
  });

  // Fetch kill switch status - with fast timeout
  const { data: killSwitch } = useQuery({
    queryKey: ['killSwitch'],
    queryFn: async () => {
      try {
        const data = await apiClient.getKillSwitchStatus();
        setKillSwitchStatus(data);
        return data;
      } catch {
        return { canTrade: false, switches: {} };
      }
    },
    refetchInterval: 10000,
    retry: 0,
    staleTime: 5000,
  });

  // Fetch current position (fallback) - with fast timeout
  const { data: position } = useQuery({
    queryKey: ['currentPosition'],
    queryFn: async () => {
      try {
        const data = await apiClient.getPosition();
        setCurrentPosition(data);
        return data;
      } catch {
        return null;
      }
    },
    refetchInterval: 15000,
    enabled: !wsPosition,
    retry: 0,
    staleTime: 10000,
  });

  // Fetch prediction (fallback)
  const { data: prediction } = useQuery({
    queryKey: ['prediction'],
    queryFn: () => apiClient.getPrediction(),
    refetchInterval: 5000,
    enabled: !wsPrediction,
  });

  // Fetch strategies
  const { data: strategies } = useQuery({
    queryKey: ['strategies'],
    queryFn: async () => {
      const data = await apiClient.getStrategies();
      setStrategies(data);
      return data;
    },
    refetchInterval: 30000,
  });

  // Fetch recent signals (fallback)
  const { data: signals } = useQuery({
    queryKey: ['recentSignals'],
    queryFn: () => apiClient.getRecentSignals(5),
    refetchInterval: 10000,
    enabled: wsSignals.length === 0,
  });

  // Use WebSocket data when available, otherwise use API data
  const activeStats = wsStats || stats;
  const activePosition = wsPosition || position;
  const activePrediction = wsPrediction || prediction;
  const activeSignals = wsSignals.length > 0 ? wsSignals : (signals || []);
  
  // Get features from WebSocket or API
  const activeFeatures = currentFeatures?.['256265'];

  const canTrade = killSwitch?.canTrade ?? true;
  
  // Calculate time since last update
  const timeSinceUpdate = Math.floor((Date.now() - lastUpdate) / 1000);
  const isStale = timeSinceUpdate > 30;

  // Get real market data
  const niftyQuote = dashboardData.quotes?.NIFTY;
  const bankniftyQuote = dashboardData.quotes?.BANKNIFTY;
  const vixQuote = dashboardData.quotes?.INDIAVIX;

  // Build services list from system status
  const servicesList = systemStatus?.services || services || [];

  return (
    <div className="space-y-6">
      {/* Connection Status Banner */}
      <div className={cn(
        "flex items-center justify-between px-4 py-2 rounded-lg border",
        dashboardData.kiteConnected 
          ? "bg-green-500/5 border-green-500/20" 
          : isMock
          ? "bg-yellow-500/10 border-yellow-500/20"
          : "bg-yellow-500/10 border-yellow-500/20"
      )}>
        <div className="flex items-center gap-3">
          {dashboardData.kiteConnected ? (
            <>
              <Wifi className="w-5 h-5 text-green-500" />
              <span className="text-sm text-green-600 dark:text-green-400">
                Live • Connected to Zerodha Kite API
              </span>
            </>
          ) : isMock ? (
            <>
              <WifiOff className="w-5 h-5 text-yellow-500" />
              <span className="text-sm text-yellow-600 dark:text-yellow-400">
                Demo Mode • Using simulated data (update access token)
              </span>
            </>
          ) : (
            <>
              <WifiOff className="w-5 h-5 text-yellow-500" />
              <span className="text-sm text-yellow-600 dark:text-yellow-400">
                Connecting... • Fetching live data
              </span>
            </>
          )}
        </div>
        <div className="flex items-center gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-1">
            <Server className="w-3 h-3" />
            Services: {dashboardData.servicesHealthy}/{dashboardData.servicesTotal}
          </span>
          <span className="flex items-center gap-1">
            <Database className="w-3 h-3" />
            Mode: Paper Trading
          </span>
          {!isStale && (
            <span className="flex items-center gap-1">
              <Zap className="w-3 h-3 text-green-500" />
              Last update: {timeSinceUpdate}s ago
            </span>
          )}
        </div>
      </div>

      {/* Kill Switch Warning Banner */}
      {!canTrade && (
        <div className="bg-red-500/10 border-2 border-red-500 rounded-lg p-4 flex items-center gap-4 animate-pulse">
          <AlertTriangle className="w-8 h-8 text-red-500 flex-shrink-0" />
          <div>
            <h3 className="font-bold text-red-500 text-lg">⚠️ TRADING DISABLED</h3>
            <p className="text-red-400">
              Kill switch has been triggered. All trading activity is halted. Check the Risk page for details.
            </p>
          </div>
        </div>
      )}

      {/* Live Market Data Row */}
      {(niftyQuote || bankniftyQuote || vixQuote) && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {niftyQuote && (
            <div className="bg-card rounded-lg border border-border p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm text-muted-foreground">NIFTY 50</span>
                <span className={cn(
                  "text-xs px-2 py-0.5 rounded",
                  !isMock ? "bg-green-500/10 text-green-500" : "bg-yellow-500/10 text-yellow-500"
                )}>
                  {isMock ? 'DEMO' : 'LIVE'}
                </span>
              </div>
              <p className="text-2xl font-bold font-mono">{formatCurrency(niftyQuote.last_price)}</p>
              <div className={cn(
                "flex items-center gap-2 mt-1",
                niftyQuote.net_change >= 0 ? 'text-green-500' : 'text-red-500'
              )}>
                <span className="font-mono">
                  {niftyQuote.net_change >= 0 ? '+' : ''}{niftyQuote.net_change?.toFixed(2)}
                </span>
                <span className="text-xs">
                  ({((niftyQuote.net_change / (niftyQuote.last_price - niftyQuote.net_change)) * 100).toFixed(2)}%)
                </span>
              </div>
              <div className="mt-2 text-xs text-muted-foreground">
                Vol: {(niftyQuote.volume / 1000000).toFixed(2)}M | OI: {(niftyQuote.oi / 100000).toFixed(2)}L
              </div>
            </div>
          )}
          {bankniftyQuote && (
            <div className="bg-card rounded-lg border border-border p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm text-muted-foreground">BANK NIFTY</span>
                <span className={cn(
                  "text-xs px-2 py-0.5 rounded",
                  !isMock ? "bg-green-500/10 text-green-500" : "bg-yellow-500/10 text-yellow-500"
                )}>
                  {isMock ? 'DEMO' : 'LIVE'}
                </span>
              </div>
              <p className="text-2xl font-bold font-mono">{formatCurrency(bankniftyQuote.last_price)}</p>
              <div className={cn(
                "flex items-center gap-2 mt-1",
                bankniftyQuote.net_change >= 0 ? 'text-green-500' : 'text-red-500'
              )}>
                <span className="font-mono">
                  {bankniftyQuote.net_change >= 0 ? '+' : ''}{bankniftyQuote.net_change?.toFixed(2)}
                </span>
                <span className="text-xs">
                  ({((bankniftyQuote.net_change / (bankniftyQuote.last_price - bankniftyQuote.net_change)) * 100).toFixed(2)}%)
                </span>
              </div>
              <div className="mt-2 text-xs text-muted-foreground">
                Vol: {(bankniftyQuote.volume / 1000000).toFixed(2)}M | OI: {(bankniftyQuote.oi / 100000).toFixed(2)}L
              </div>
            </div>
          )}
          {vixQuote && (
            <div className="bg-card rounded-lg border border-border p-4">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm text-muted-foreground">INDIA VIX</span>
                <span className={cn(
                  "text-xs px-2 py-0.5 rounded",
                  !isMock ? "bg-green-500/10 text-green-500" : "bg-yellow-500/10 text-yellow-500"
                )}>
                  {isMock ? 'DEMO' : 'LIVE'}
                </span>
              </div>
              <p className="text-2xl font-bold font-mono">{vixQuote.last_price?.toFixed(2)}</p>
              <div className={cn(
                "flex items-center gap-2 mt-1",
                vixQuote.net_change >= 0 ? 'text-red-500' : 'text-green-500' // Inverse for VIX
              )}>
                <span className="font-mono">
                  {vixQuote.net_change >= 0 ? '+' : ''}{vixQuote.net_change?.toFixed(2)}
                </span>
                <span className="text-xs">
                  ({((vixQuote.net_change / (vixQuote.last_price - vixQuote.net_change)) * 100).toFixed(2)}%)
                </span>
              </div>
              <div className="mt-2 text-xs text-muted-foreground">
                {vixQuote.last_price < 13 ? '🟢 Low Volatility' : 
                 vixQuote.last_price < 18 ? '🟡 Normal Volatility' : '🔴 High Volatility'}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Top Row - Key Stats */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* P&L Card */}
        <PnLCard
          dailyPnl={dashboardData.dailyPnl || activeStats?.pnl || 0}
          unrealizedPnl={activePosition?.unrealizedPnl ?? 0}
          wins={activeStats?.wins ?? 0}
          losses={activeStats?.losses ?? 0}
          previousDayPnl={0}
        />

        {/* Current Position Card (Compact) */}
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center gap-2 mb-3">
            <TrendingUp className="w-5 h-5 text-muted-foreground" />
            <h3 className="text-sm text-muted-foreground">Current Position</h3>
            {(activePosition || dashboardData.positions.length > 0) && (
              <span className="ml-auto w-2 h-2 rounded-full bg-green-500 animate-pulse" />
            )}
          </div>
          {activePosition ? (
            <div>
              <p className="text-lg font-bold">{activePosition.symbol}</p>
              <p className="text-sm text-muted-foreground capitalize">
                {activePosition.structure?.replace(/_/g, ' ')}
              </p>
              <p className={`text-xl font-mono font-bold mt-2 ${
                (activePosition.unrealizedPnl ?? 0) >= 0 ? 'text-green-500' : 'text-red-500'
              }`}>
                {formatCurrency(activePosition.unrealizedPnl ?? 0, { showSign: true })}
              </p>
              <p className="text-xs text-muted-foreground mt-1">
                Strategy: {activePosition.positionId}
              </p>
            </div>
          ) : dashboardData.positions.length > 0 ? (
            <div>
              <p className="text-lg font-bold">{dashboardData.positions.length} Open Positions</p>
              <p className={`text-xl font-mono font-bold mt-2 ${
                dashboardData.dailyPnl >= 0 ? 'text-green-500' : 'text-red-500'
              }`}>
                {formatCurrency(dashboardData.dailyPnl, { showSign: true })}
              </p>
              <p className="text-xs text-muted-foreground mt-1">
                From Zerodha Kite
              </p>
            </div>
          ) : (
            <div className="text-center py-4">
              <p className="text-muted-foreground">No open position</p>
              <p className="text-xs text-muted-foreground mt-1">Waiting for signal...</p>
            </div>
          )}
        </div>

        {/* Market Regime Card */}
        <RegimeCard
          regime={activePrediction?.regime || 'unknown'}
          confidence={activePrediction?.regimeConfidence || 0}
          direction={activePrediction?.direction || 'neutral'}
          directionConfidence={activePrediction?.directionConfidence || 0}
        />

        {/* Active Strategies (Compact) */}
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <Activity className="w-5 h-5 text-muted-foreground" />
              <h3 className="text-sm text-muted-foreground">Strategies</h3>
            </div>
            <span className="text-xs bg-primary/10 text-primary px-2 py-0.5 rounded">
              {strategies?.filter((s) => s.enabled).length ?? 0}/{strategies?.length ?? 0}
            </span>
          </div>
          <div className="space-y-2">
            {strategies?.slice(0, 3).map((strategy) => (
              <div key={strategy.id} className="flex items-center justify-between text-sm">
                <div className="flex items-center gap-2">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      strategy.enabled ? 'bg-green-500' : 'bg-muted'
                    }`}
                  />
                  <span className="capitalize truncate">{strategy.name.replace(/_/g, ' ')}</span>
                </div>
                <span className={`font-mono text-xs ${
                  strategy.pnlToday > 0 ? 'text-green-500' : strategy.pnlToday < 0 ? 'text-red-500' : 'text-muted-foreground'
                }`}>
                  {strategy.pnlToday !== 0 ? formatCurrency(strategy.pnlToday, { showSign: true, compact: true }) : '—'}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Main Chart Section */}
      <div className="bg-card rounded-lg border border-border p-4">
        <div className="flex items-center justify-between mb-4">
          <h3 className="font-semibold">NIFTY 5-min Chart</h3>
          <div className="flex items-center gap-2">
            <span className={cn(
              "text-xs px-2 py-0.5 rounded",
              !isMock ? "bg-green-500/10 text-green-500" : "bg-yellow-500/10 text-yellow-500"
            )}>
              {isMock ? 'DEMO DATA' : 'LIVE DATA'}
            </span>
            <span className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
          </div>
        </div>
        <div className="h-[400px]">
          <PriceChart />
        </div>
      </div>

      {/* Bottom Row - Features, Predictions, Signals */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Features Panel */}
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center gap-2 mb-4">
            <Gauge className="w-5 h-5 text-muted-foreground" />
            <h3 className="font-semibold">Market Features</h3>
            {vixQuote && (
              <span className="ml-auto text-xs text-green-500">Live</span>
            )}
          </div>
          <div className="space-y-4">
            <div className="flex justify-between items-center py-2 border-b border-border">
              <span className="text-muted-foreground">VIX</span>
              <span className="font-mono font-bold">
                {vixQuote?.last_price?.toFixed(2) || '—'}
              </span>
            </div>
            <div className="flex justify-between items-center py-2 border-b border-border">
              <span className="text-muted-foreground">NIFTY Spot</span>
              <span className="font-mono font-bold">
                {niftyQuote?.last_price?.toFixed(2) || '—'}
              </span>
            </div>
            <div className="flex justify-between items-center py-2 border-b border-border">
              <span className="text-muted-foreground">Day High</span>
              <span className="font-mono font-bold">
                {niftyQuote?.ohlc?.high?.toFixed(2) || '—'}
              </span>
            </div>
            <div className="flex justify-between items-center py-2 border-b border-border">
              <span className="text-muted-foreground">Day Low</span>
              <span className="font-mono font-bold">
                {niftyQuote?.ohlc?.low?.toFixed(2) || '—'}
              </span>
            </div>
            <div className="flex justify-between items-center py-2">
              <span className="text-muted-foreground">Volume</span>
              <span className="font-mono font-bold">
                {niftyQuote ? `${(niftyQuote.volume / 1000000).toFixed(2)}M` : '—'}
              </span>
            </div>
          </div>
        </div>

        {/* ML Predictions Panel */}
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center gap-2 mb-4">
            <Activity className="w-5 h-5 text-muted-foreground" />
            <h3 className="font-semibold">ML Predictions</h3>
            {wsPrediction && (
              <span className="ml-auto text-xs text-green-500">Live</span>
            )}
          </div>
          <div className="space-y-4">
            {/* Regime */}
            <div className="p-3 rounded-lg bg-muted/30">
              <div className="flex justify-between mb-2">
                <span className="text-sm text-muted-foreground">Regime</span>
                <span className="font-bold capitalize">
                  {activePrediction?.regime?.replace(/_/g, ' ') || 'Loading...'}
                </span>
              </div>
              <div className="h-2 bg-muted rounded-full overflow-hidden">
                <div
                  className="h-full bg-primary rounded-full transition-all duration-500"
                  style={{ width: `${(activePrediction?.regimeConfidence ?? 0) * 100}%` }}
                />
              </div>
              <p className="text-xs text-right mt-1 text-muted-foreground">
                {((activePrediction?.regimeConfidence ?? 0) * 100).toFixed(0)}% confidence
              </p>
            </div>

            {/* Direction */}
            <div className="p-3 rounded-lg bg-muted/30">
              <div className="flex justify-between mb-2">
                <span className="text-sm text-muted-foreground">Direction</span>
                <span className={`font-bold capitalize ${
                  activePrediction?.direction === 'bullish' ? 'text-green-500' :
                  activePrediction?.direction === 'bearish' ? 'text-red-500' : 'text-yellow-500'
                }`}>
                  {activePrediction?.direction || 'Loading...'}
                </span>
              </div>
              <div className="h-2 bg-muted rounded-full overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    activePrediction?.direction === 'bullish' ? 'bg-green-500' :
                    activePrediction?.direction === 'bearish' ? 'bg-red-500' : 'bg-yellow-500'
                  }`}
                  style={{ width: `${(activePrediction?.directionConfidence ?? 0) * 100}%` }}
                />
              </div>
              <p className="text-xs text-right mt-1 text-muted-foreground">
                {((activePrediction?.directionConfidence ?? 0) * 100).toFixed(0)}% confidence
              </p>
            </div>

            {/* Tradeable Status */}
            <div className={cn(
              "p-3 rounded-lg text-center",
              activePrediction?.tradeable ? "bg-green-500/10" : "bg-muted/30"
            )}>
              <span className={cn(
                "text-sm font-bold",
                activePrediction?.tradeable ? "text-green-500" : "text-muted-foreground"
              )}>
                {activePrediction?.tradeable ? '✓ TRADEABLE' : 'NO SIGNAL'}
              </span>
            </div>
          </div>
        </div>

        {/* Recent Signals */}
        <RecentSignals signals={activeSignals || []} />
      </div>

      {/* System Status Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <StrategySummary strategies={strategies || []} />
        <SystemStatus services={servicesList as any} />
      </div>

      {/* Kite Connection Info */}
      {systemStatus?.kite && (
        <div className={cn(
          "rounded-lg border p-4",
          systemStatus.kite.connected 
            ? "bg-green-500/5 border-green-500/20" 
            : "bg-red-500/5 border-red-500/20"
        )}>
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <Database className={cn(
                "w-5 h-5",
                systemStatus.kite.connected ? "text-green-500" : "text-red-500"
              )} />
              <div>
                <p className="font-medium">
                  Zerodha Kite API: {systemStatus.kite.connected ? 'Connected' : 'Disconnected'}
                </p>
                {systemStatus.kite.userId && (
                  <p className="text-sm text-muted-foreground">
                    User: {systemStatus.kite.userName} ({systemStatus.kite.userId})
                  </p>
                )}
                {systemStatus.kite.error && (
                  <p className="text-sm text-red-500">{systemStatus.kite.error}</p>
                )}
              </div>
            </div>
            <div className="text-right text-xs text-muted-foreground">
              <p>Data Mode: {isMock ? 'Simulated' : 'Live'}</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
