// =============================================================================
// MFT Trading Dashboard - Kite Data Hook
// =============================================================================
// Custom hook for fetching real-time data from Zerodha Kite API
// =============================================================================

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTradingStore } from '@/store/trading-store';
import { useEffect, useCallback, useRef } from 'react';

// Types
export interface KiteQuoteData {
  instrument_token: number;
  timestamp: string;
  last_price: number;
  last_quantity: number;
  volume: number;
  oi: number;
  net_change: number;
  ohlc: {
    open: number;
    high: number;
    low: number;
    close: number;
  };
  depth: {
    buy: Array<{ price: number; quantity: number; orders: number }>;
    sell: Array<{ price: number; quantity: number; orders: number }>;
  };
}

export interface SystemStatus {
  kite: {
    connected: boolean;
    accessTokenValid: boolean;
    userId?: string;
    userName?: string;
    error?: string;
  };
  services: Array<{
    name: string;
    id: string;
    port: number;
    status: 'healthy' | 'degraded' | 'unhealthy';
    latency: number;
    error?: string;
  }>;
  summary: {
    servicesHealthy: number;
    servicesTotal: number;
    kiteConnected: boolean;
    systemReady: boolean;
  };
}

// Instrument mapping
const INSTRUMENT_MAP: Record<string, string> = {
  NIFTY: 'NSE:NIFTY 50',
  BANKNIFTY: 'NSE:NIFTY BANK',
  FINNIFTY: 'NSE:NIFTY FIN SERVICE',
  INDIAVIX: 'NSE:INDIA VIX',
};

const INSTRUMENT_TOKENS: Record<string, number> = {
  NIFTY: 256265,
  BANKNIFTY: 260105,
  FINNIFTY: 257801,
  INDIAVIX: 264969,
};

// =============================================================================
// Quote Hook - Fetches real-time quotes
// =============================================================================

export function useKiteQuote(symbol: string = 'NIFTY', refetchInterval = 5000) {
  const instrument = INSTRUMENT_MAP[symbol] || INSTRUMENT_MAP.NIFTY;
  
  return useQuery({
    queryKey: ['kite-quote', symbol],
    queryFn: async (): Promise<{ data: Record<string, KiteQuoteData>; mock: boolean }> => {
      // Fast timeout for API calls
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 2000);
      
      try {
        const response = await fetch(`/api/kite/quote?i=${encodeURIComponent(instrument)}`, {
          signal: controller.signal,
        });
        clearTimeout(timeoutId);
        if (!response.ok) throw new Error('Failed to fetch quote');
        return response.json();
      } catch (error) {
        clearTimeout(timeoutId);
        throw error;
      }
    },
    refetchInterval,
    staleTime: 2000,
    retry: 0, // Don't retry on failure - fail fast
    refetchOnWindowFocus: false,
  });
}

// =============================================================================
// Multiple Quotes Hook - Fetches quotes for all indices
// =============================================================================

export function useKiteQuotes(symbols: string[] = ['NIFTY', 'BANKNIFTY', 'FINNIFTY'], refetchInterval = 5000) {
  const instruments = symbols.map(s => INSTRUMENT_MAP[s] || s);
  const params = instruments.map(i => `i=${encodeURIComponent(i)}`).join('&');
  
  return useQuery({
    queryKey: ['kite-quotes', symbols.join(',')],
    queryFn: async (): Promise<{ data: Record<string, KiteQuoteData>; mock: boolean }> => {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 2000);
      
      try {
        const response = await fetch(`/api/kite/quote?${params}`, {
          signal: controller.signal,
        });
        clearTimeout(timeoutId);
        if (!response.ok) throw new Error('Failed to fetch quotes');
        return response.json();
      } catch (error) {
        clearTimeout(timeoutId);
        throw error;
      }
    },
    refetchInterval,
    staleTime: 2000,
    retry: 0,
    refetchOnWindowFocus: false,
  });
}

// =============================================================================
// Historical Data Hook
// =============================================================================

export function useKiteHistorical(
  symbol: string = 'NIFTY',
  interval: string = '5minute',
  days: number = 5
) {
  const token = INSTRUMENT_TOKENS[symbol] || INSTRUMENT_TOKENS.NIFTY;
  
  return useQuery({
    queryKey: ['kite-historical', symbol, interval, days],
    queryFn: async () => {
      const response = await fetch(
        `/api/kite/historical?token=${token}&interval=${interval}&days=${days}`
      );
      if (!response.ok) throw new Error('Failed to fetch historical data');
      return response.json();
    },
    staleTime: 60000, // 1 minute
    retry: 1,
  });
}

// =============================================================================
// Option Chain Hook
// =============================================================================

export function useKiteOptionChain(
  underlying: string = 'NIFTY',
  spotPrice: number = 24500,
  strikes: number = 10,
  expiry?: string
) {
  const params = new URLSearchParams({
    underlying,
    spot: String(spotPrice),
    strikes: String(strikes),
    ...(expiry && { expiry }),
  });
  
  return useQuery({
    queryKey: ['kite-options', underlying, spotPrice, strikes, expiry],
    queryFn: async () => {
      const response = await fetch(`/api/kite/instruments?${params}`);
      if (!response.ok) throw new Error('Failed to fetch option chain');
      return response.json();
    },
    refetchInterval: 30000, // 30 seconds
    staleTime: 15000,
    retry: 1,
  });
}

// =============================================================================
// Positions Hook
// =============================================================================

export function useKitePositions(refetchInterval = 10000) {
  return useQuery({
    queryKey: ['kite-positions'],
    queryFn: async () => {
      const response = await fetch('/api/kite/positions');
      if (!response.ok) throw new Error('Failed to fetch positions');
      return response.json();
    },
    refetchInterval,
    staleTime: 5000,
    retry: 1,
  });
}

// =============================================================================
// Orders Hook
// =============================================================================

export function useKiteOrders(refetchInterval = 5000) {
  return useQuery({
    queryKey: ['kite-orders'],
    queryFn: async () => {
      const response = await fetch('/api/kite/orders');
      if (!response.ok) throw new Error('Failed to fetch orders');
      return response.json();
    },
    refetchInterval,
    staleTime: 2000,
    retry: 1,
  });
}

// =============================================================================
// System Status Hook
// =============================================================================

export function useSystemStatus(refetchInterval = 30000) {
  const setServices = useTradingStore(state => state.setServices);
  
  const query = useQuery({
    queryKey: ['system-status'],
    queryFn: async (): Promise<SystemStatus> => {
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 2000);
      
      try {
        const response = await fetch('/api/status', { signal: controller.signal });
        clearTimeout(timeoutId);
        if (!response.ok) throw new Error('Failed to fetch system status');
        return response.json();
      } catch (error) {
        clearTimeout(timeoutId);
        // Return default status on error
        return {
          kite: { connected: false, accessTokenValid: false },
          services: [],
          summary: { servicesHealthy: 0, servicesTotal: 0, kiteConnected: false, systemReady: false },
        };
      }
    },
    refetchInterval,
    staleTime: 10000,
    retry: 0,
    refetchOnWindowFocus: false,
  });
  
  // Update store when data changes
  useEffect(() => {
    if (query.data?.services) {
      const serviceHealth = query.data.services.map(s => ({
        service: s.name,
        status: s.status as 'healthy' | 'degraded' | 'unhealthy',
        uptime: 0,
        lastCheck: new Date().toISOString(),
      }));
      setServices(serviceHealth);
    }
  }, [query.data, setServices]);
  
  return query;
}

// =============================================================================
// Real-time Data Sync Hook - Updates store with live data
// =============================================================================

export function useRealTimeSync(symbol: string = 'NIFTY') {
  const { updateTick, setWsConnected } = useTradingStore();
  const queryClient = useQueryClient();
  const lastUpdateRef = useRef<number>(0);
  
  // Fetch quote data
  const { data: quoteData, isSuccess } = useKiteQuote(symbol, 1000);
  
  // Update store when quote data changes
  useEffect(() => {
    if (isSuccess && quoteData?.data) {
      const instrument = INSTRUMENT_MAP[symbol];
      const quote = quoteData.data[instrument];
      
      if (quote && Date.now() - lastUpdateRef.current > 500) {
        lastUpdateRef.current = Date.now();
        
        const changePercent = quote.net_change && quote.last_price 
          ? (quote.net_change / (quote.last_price - quote.net_change)) * 100 
          : 0;
        
        // Update tick in store - use Tick interface fields
        updateTick({
          token: quote.instrument_token,
          symbol: symbol,
          ltp: quote.last_price,
          open: quote.ohlc?.open || 0,
          high: quote.ohlc?.high || 0,
          low: quote.ohlc?.low || 0,
          close: quote.ohlc?.close || 0,
          volume: quote.volume || 0,
          change: quote.net_change || 0,
          changePercent: changePercent,
          timestamp: new Date(quote.timestamp).getTime(),
        });
        
        // Mark as connected if data is fresh and not mock
        setWsConnected(!quoteData.mock);
      }
    }
  }, [quoteData, isSuccess, symbol, updateTick, setWsConnected]);
  
  return {
    isConnected: isSuccess && !quoteData?.mock,
    isMock: quoteData?.mock ?? true,
    lastUpdate: lastUpdateRef.current,
  };
}

// =============================================================================
// Combined Dashboard Data Hook
// =============================================================================

export function useDashboardData() {
  const { selectedSymbol } = useTradingStore();
  
  // Fetch all quotes
  const quotesQuery = useKiteQuotes(['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'INDIAVIX']);
  
  // Fetch system status
  const statusQuery = useSystemStatus();
  
  // Fetch positions
  const positionsQuery = useKitePositions();
  
  // Calculate aggregated data
  const quotes = quotesQuery.data?.data || {};
  const niftyQuote = quotes[INSTRUMENT_MAP.NIFTY];
  const bankniftyQuote = quotes[INSTRUMENT_MAP.BANKNIFTY];
  const vixQuote = quotes[INSTRUMENT_MAP.INDIAVIX];
  
  // Calculate daily P&L from positions
  const positions = positionsQuery.data?.data?.net || [];
  const dailyPnl = positions.reduce((sum: number, p: any) => sum + (p.pnl || 0), 0);
  
  return {
    quotes: {
      NIFTY: niftyQuote,
      BANKNIFTY: bankniftyQuote,
      INDIAVIX: vixQuote,
    },
    systemStatus: statusQuery.data,
    positions,
    dailyPnl,
    isLoading: quotesQuery.isLoading || statusQuery.isLoading,
    isMock: quotesQuery.data?.mock ?? true,
    kiteConnected: statusQuery.data?.kite?.connected ?? false,
    servicesHealthy: statusQuery.data?.summary?.servicesHealthy ?? 0,
    servicesTotal: statusQuery.data?.summary?.servicesTotal ?? 0,
  };
}

const kiteDataHooks = {
  useKiteQuote,
  useKiteQuotes,
  useKiteHistorical,
  useKiteOptionChain,
  useKitePositions,
  useKiteOrders,
  useSystemStatus,
  useRealTimeSync,
  useDashboardData,
};

export default kiteDataHooks;
