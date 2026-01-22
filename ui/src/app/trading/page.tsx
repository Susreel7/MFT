'use client';

import { useState, useEffect, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { apiClient } from '@/lib/api-client';
import { useTradingStore } from '@/store/trading-store';
import { useKiteQuote, useKiteOptionChain, useKiteHistorical, useKitePositions, useKiteOrders } from '@/hooks/use-kite-data';
import { TradingPriceChart } from '@/components/trading/price-chart';
import { OptionChain } from '@/components/trading/option-chain';
import { GreeksDashboard } from '@/components/trading/greeks-dashboard';
import { OrderBook } from '@/components/trading/order-book';
import { QuickTradePanel } from '@/components/trading/quick-trade-panel';
import { cn, formatCurrency } from '@/lib/utils';
import { TrendingUp, TrendingDown, BarChart3, Activity, Gauge, Wifi, WifiOff, RefreshCw } from 'lucide-react';

const INSTRUMENTS = [
  { symbol: 'NIFTY', token: 256265 },
  { symbol: 'BANKNIFTY', token: 260105 },
  { symbol: 'FINNIFTY', token: 257801 },
];

const INSTRUMENT_MAP: Record<string, string> = {
  NIFTY: 'NSE:NIFTY 50',
  BANKNIFTY: 'NSE:NIFTY BANK',
  FINNIFTY: 'NSE:NIFTY FIN SERVICE',
};

export default function TradingPage() {
  const { selectedSymbol, setSelectedSymbol } = useTradingStore();
  const [selectedExpiry, setSelectedExpiry] = useState('');
  const [selectedTimeframe, setSelectedTimeframe] = useState('5m');
  const [isRefreshing, setIsRefreshing] = useState(false);

  // Get current instrument
  const currentInstrument = INSTRUMENTS.find((i) => i.symbol === selectedSymbol) || INSTRUMENTS[0];

  // Fetch real-time quote from Kite API
  const { data: quoteData, isLoading: quoteLoading, refetch: refetchQuote } = useKiteQuote(selectedSymbol, 1000);
  
  // Fetch historical data
  const { data: historicalData } = useKiteHistorical(selectedSymbol, '5minute', 5);
  
  // Fetch option chain
  const spotPrice = quoteData?.data?.[INSTRUMENT_MAP[selectedSymbol]]?.last_price || 24500;
  const { data: optionChainData, isLoading: optionsLoading, refetch: refetchOptions } = useKiteOptionChain(
    selectedSymbol,
    spotPrice,
    12,
    selectedExpiry
  );
  
  // Fetch positions
  const { data: positionsData } = useKitePositions();
  
  // Fetch orders
  const { data: ordersData } = useKiteOrders();
  
  // Fetch spread data from backend
  const { data: spread } = useQuery({
    queryKey: ['spread', currentInstrument.token],
    queryFn: () => apiClient.getSpread(currentInstrument.token),
    refetchInterval: 2000,
  });

  // Get quote data
  const quote = quoteData?.data?.[INSTRUMENT_MAP[selectedSymbol]];
  const isMock = quoteData?.mock ?? true;
  
  // Get real values from quote
  const currentPrice = quote?.last_price || spotPrice;
  const dayChange = quote?.net_change || 0;
  const dayChangePercent = quote ? (dayChange / (currentPrice - dayChange)) * 100 : 0;
  const dayHigh = quote?.ohlc?.high || currentPrice + 50;
  const dayLow = quote?.ohlc?.low || currentPrice - 50;
  const volume = quote?.volume || 0;
  const oi = quote?.oi || 0;
  
  // Get option chain data
  const optionChain = optionChainData?.data;
  const expiries = useMemo(() => optionChain?.expiries || [], [optionChain?.expiries]);
  
  // Set default expiry when data loads
  useEffect(() => {
    if (expiries.length > 0 && !selectedExpiry) {
      setSelectedExpiry(expiries[0]);
    }
  }, [expiries, selectedExpiry]);
  
  // Calculate portfolio greeks from option chain
  const portfolioGreeks = {
    delta: 0,
    gamma: 0,
    theta: 0,
    vega: 0,
  };
  
  // Calculate PCR from option chain
  let pcr = 0.85;
  let maxPain = Math.round(currentPrice / 50) * 50;
  let maxOICE = maxPain + 200;
  let maxOIPE = maxPain - 200;
  
  if (optionChain?.chain) {
    let totalCEOI = 0;
    let totalPEOI = 0;
    let maxCEOI = 0;
    let maxPEOI = 0;
    let maxCEStrike = 0;
    let maxPEStrike = 0;
    
    optionChain.chain.forEach((row: any) => {
      if (row.ce?.oi) {
        totalCEOI += row.ce.oi;
        if (row.ce.oi > maxCEOI) {
          maxCEOI = row.ce.oi;
          maxCEStrike = row.strike;
        }
      }
      if (row.pe?.oi) {
        totalPEOI += row.pe.oi;
        if (row.pe.oi > maxPEOI) {
          maxPEOI = row.pe.oi;
          maxPEStrike = row.strike;
        }
      }
    });
    
    pcr = totalCEOI > 0 ? totalPEOI / totalCEOI : 0.85;
    maxOICE = maxCEStrike || maxOICE;
    maxOIPE = maxPEStrike || maxOIPE;
    // Simple max pain calculation
    maxPain = Math.round((maxOICE + maxOIPE) / 2 / 50) * 50;
  }
  
  // Handle refresh
  const handleRefresh = async () => {
    setIsRefreshing(true);
    await Promise.all([refetchQuote(), refetchOptions()]);
    setIsRefreshing(false);
  };

  return (
    <div className="space-y-4">
      {/* Top Bar - Instrument Selector & Market Data */}
      <div className="bg-card rounded-lg border border-border p-4">
        <div className="flex items-center justify-between">
          {/* Instrument Selector */}
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-1 bg-muted rounded-lg p-1">
              {INSTRUMENTS.map((instrument) => (
                <button
                  key={instrument.symbol}
                  onClick={() => setSelectedSymbol(instrument.symbol)}
                  className={cn(
                    'px-4 py-2 rounded-md font-medium transition-all',
                    selectedSymbol === instrument.symbol
                      ? 'bg-primary text-primary-foreground shadow-md'
                      : 'text-muted-foreground hover:text-foreground hover:bg-muted'
                  )}
                >
                  {instrument.symbol}
                </button>
              ))}
            </div>

            {/* Expiry Selector */}
            <select
              value={selectedExpiry}
              onChange={(e) => setSelectedExpiry(e.target.value)}
              className="px-3 py-2 bg-muted border border-border rounded-lg text-sm"
            >
              {expiries.map((exp: string) => (
                <option key={exp} value={exp}>
                  {exp}
                </option>
              ))}
            </select>
            
            {/* Refresh Button */}
            <button
              onClick={handleRefresh}
              disabled={isRefreshing}
              className="p-2 rounded-lg bg-muted hover:bg-muted/80 transition-colors"
            >
              <RefreshCw className={cn("w-4 h-4", isRefreshing && "animate-spin")} />
            </button>
            
            {/* Connection Status */}
            <div className={cn(
              "flex items-center gap-2 px-3 py-1.5 rounded-lg text-sm",
              !isMock ? "bg-green-500/10 text-green-500" : "bg-yellow-500/10 text-yellow-500"
            )}>
              {!isMock ? (
                <>
                  <Wifi className="w-4 h-4" />
                  <span>LIVE</span>
                </>
              ) : (
                <>
                  <WifiOff className="w-4 h-4" />
                  <span>DEMO</span>
                </>
              )}
            </div>
          </div>

          {/* Market Data Summary */}
          <div className="flex items-center gap-6">
            {/* Spot Price */}
            <div className="text-right">
              <p className="text-xs text-muted-foreground">Spot</p>
              <p className="text-2xl font-bold font-mono">{formatCurrency(currentPrice)}</p>
            </div>

            {/* Day Change */}
            <div className="text-right">
              <p className="text-xs text-muted-foreground">Day Change</p>
              <div className={cn('flex items-center gap-1', dayChange >= 0 ? 'text-green-500' : 'text-red-500')}>
                {dayChange >= 0 ? <TrendingUp className="w-4 h-4" /> : <TrendingDown className="w-4 h-4" />}
                <span className="font-bold font-mono">
                  {dayChange >= 0 ? '+' : ''}{formatCurrency(dayChange)} ({dayChangePercent.toFixed(2)}%)
                </span>
              </div>
            </div>

            {/* Day Range */}
            <div className="text-right">
              <p className="text-xs text-muted-foreground">Day Range</p>
              <p className="text-sm font-mono">{formatCurrency(dayLow)} - {formatCurrency(dayHigh)}</p>
            </div>

            {/* PCR */}
            <div className="text-right">
              <p className="text-xs text-muted-foreground">PCR (OI)</p>
              <p className="text-xl font-bold font-mono">{pcr.toFixed(2)}</p>
            </div>

            {/* Max Pain */}
            <div className="text-right">
              <p className="text-xs text-muted-foreground">Max Pain</p>
              <p className="text-xl font-bold font-mono">{formatCurrency(maxPain)}</p>
            </div>
          </div>
        </div>
      </div>

      {/* Main Chart */}
      <div className="bg-card rounded-lg border border-border overflow-hidden">
        <div className="h-[450px]">
          <TradingPriceChart
            timeframe={selectedTimeframe}
            onTimeframeChange={setSelectedTimeframe}
            showVolume={true}
            showVWAP={true}
          />
        </div>
      </div>

      {/* Middle Row - Option Chain & Greeks */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Option Chain - 2 columns */}
        <div className="lg:col-span-2">
          <OptionChain
            symbol={selectedSymbol}
            spotPrice={currentPrice}
            expiry={selectedExpiry}
            data={optionChain}
            isLoading={optionsLoading}
            isMock={isMock}
          />
        </div>

        {/* Greeks Dashboard */}
        <div>
          <GreeksDashboard
            greeks={{
              delta: portfolioGreeks.delta,
              gamma: portfolioGreeks.gamma,
              theta: portfolioGreeks.theta,
              vega: portfolioGreeks.vega,
            }}
          />
        </div>
      </div>

      {/* Bottom Row - Order Book & Trade Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Order Book */}
        <div>
          <OrderBook
            ltp={currentPrice}
            spread={(spread?.spread ?? ((quote?.depth?.sell?.[0]?.price ?? 0) - (quote?.depth?.buy?.[0]?.price ?? 0))) || 0.5}
            spreadBps={spread?.spread_bps ?? 2.0}
            imbalance={spread?.imbalance ?? 0}
            depth={quote?.depth}
          />
        </div>

        {/* Quick Trade Panel - 2 columns */}
        <div className="lg:col-span-2">
          <QuickTradePanel
            spotPrice={currentPrice}
            onPlaceOrder={(legs) => {
              console.log('Placing order:', legs);
              // TODO: Integrate with OMS
            }}
          />
        </div>
      </div>

      {/* Quick Stats Bar */}
      <div className="bg-card rounded-lg border border-border p-4">
        <div className="grid grid-cols-2 md:grid-cols-6 gap-4">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-muted-foreground" />
            <div>
              <p className="text-xs text-muted-foreground">Volume</p>
              <p className="font-mono text-sm font-bold">
                {(volume / 1000000).toFixed(2)}M
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-muted-foreground" />
            <div>
              <p className="text-xs text-muted-foreground">Open Interest</p>
              <p className="font-mono text-sm">
                {(oi / 100000).toFixed(2)}L
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Gauge className="w-4 h-4 text-muted-foreground" />
            <div>
              <p className="text-xs text-muted-foreground">PCR</p>
              <p className="font-mono text-sm font-bold">{pcr.toFixed(2)}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-4 h-4 rounded-full bg-green-500/20 flex items-center justify-center">
              <span className="text-xs text-green-500">▲</span>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Max Pain</p>
              <p className="font-mono text-sm font-bold">{formatCurrency(maxPain)}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-4 h-4 rounded-full bg-blue-500/20 flex items-center justify-center">
              <span className="text-xs text-blue-500">⬤</span>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Max OI CE</p>
              <p className="font-mono text-sm font-bold">{formatCurrency(maxOICE)}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <div className="w-4 h-4 rounded-full bg-red-500/20 flex items-center justify-center">
              <span className="text-xs text-red-500">⬤</span>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Max OI PE</p>
              <p className="font-mono text-sm font-bold">{formatCurrency(maxOIPE)}</p>
            </div>
          </div>
        </div>
      </div>
      
      {/* Positions & Orders Summary */}
      {(positionsData?.data?.net?.length > 0 || ordersData?.data?.length > 0) && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {/* Active Positions */}
          {positionsData?.data?.net?.length > 0 && (
            <div className="bg-card rounded-lg border border-border p-4">
              <h3 className="font-semibold mb-3">Active Positions</h3>
              <div className="space-y-2">
                {positionsData.data.net.slice(0, 5).map((pos: any, idx: number) => (
                  <div key={idx} className="flex items-center justify-between text-sm">
                    <div>
                      <span className="font-medium">{pos.tradingsymbol}</span>
                      <span className="text-muted-foreground ml-2">({pos.quantity})</span>
                    </div>
                    <span className={cn(
                      "font-mono",
                      pos.pnl >= 0 ? 'text-green-500' : 'text-red-500'
                    )}>
                      {formatCurrency(pos.pnl, { showSign: true })}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
          
          {/* Recent Orders */}
          {ordersData?.data?.length > 0 && (
            <div className="bg-card rounded-lg border border-border p-4">
              <h3 className="font-semibold mb-3">Recent Orders</h3>
              <div className="space-y-2">
                {ordersData.data.slice(0, 5).map((order: any, idx: number) => (
                  <div key={idx} className="flex items-center justify-between text-sm">
                    <div>
                      <span className={cn(
                        "font-medium",
                        order.transaction_type === 'BUY' ? 'text-green-500' : 'text-red-500'
                      )}>
                        {order.transaction_type}
                      </span>
                      <span className="ml-2">{order.tradingsymbol}</span>
                      <span className="text-muted-foreground ml-2">({order.quantity})</span>
                    </div>
                    <span className={cn(
                      "text-xs px-2 py-0.5 rounded",
                      order.status === 'COMPLETE' ? 'bg-green-500/10 text-green-500' :
                      order.status === 'REJECTED' ? 'bg-red-500/10 text-red-500' :
                      'bg-yellow-500/10 text-yellow-500'
                    )}>
                      {order.status}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
