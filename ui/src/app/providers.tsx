'use client';

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ReactQueryDevtools } from '@tanstack/react-query-devtools';
import { useEffect, useCallback, useRef } from 'react';
import { wsClient, MFTWebSocket } from '@/lib/websocket';
import { useTradingStore } from '@/store/trading-store';

// Create a client with optimized settings for fast loading
function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 5000,
        refetchInterval: 15000, // Slower refetch for less server load
        retry: 0, // Don't retry - fail fast
        refetchOnWindowFocus: false, // Don't refetch on focus
        networkMode: 'offlineFirst', // Use cached data first
      },
    },
  });
}

let browserQueryClient: QueryClient | undefined = undefined;

function getQueryClient() {
  if (typeof window === 'undefined') {
    return makeQueryClient();
  }
  if (!browserQueryClient) {
    browserQueryClient = makeQueryClient();
  }
  return browserQueryClient;
}

// WebSocket Provider Component - handles all real-time data
function WebSocketProvider({ children }: { children: React.ReactNode }) {
  const { 
    updateTick, 
    updateFeatures, 
    updatePrediction,
    updateDailyStats,
    updatePosition,
    addSignal, 
    addAlert, 
    setWsConnected 
  } = useTradingStore();
  
  const mountedRef = useRef(true);

  // Handle connection status changes
  const handleConnectionChange = useCallback((connected: boolean) => {
    if (mountedRef.current) {
      setWsConnected(connected);
    }
  }, [setWsConnected]);

  useEffect(() => {
    mountedRef.current = true;

    // Subscribe to connection status
    const unsubConnection = wsClient.onConnectionChange(handleConnectionChange);

    // Subscribe to ticks
    const unsubTicks = wsClient.subscribeToTicks((tick) => {
      if (mountedRef.current) {
        updateTick(tick);
      }
    });

    // Subscribe to features - message format: { type: 'features', token: '256265', data: {...} }
    const unsubFeatures = wsClient.subscribeToFeatures((features) => {
      if (mountedRef.current && features) {
        // Features come with token from the message wrapper
        updateFeatures({ [features.instrument_token || features.token || '0']: features });
      }
    });

    // Subscribe to signals
    const unsubSignals = wsClient.subscribeToSignals((signal) => {
      if (mountedRef.current) {
        addSignal(signal as any);
      }
    });

    // Subscribe to positions
    const unsubPositions = wsClient.subscribeToPositions((position) => {
      if (mountedRef.current) {
        updatePosition(position);
      }
    });

    // Subscribe to daily stats
    const unsubStats = wsClient.subscribeToStats((stats) => {
      if (mountedRef.current) {
        updateDailyStats(stats);
      }
    });

    // Subscribe to predictions
    const unsubPredictions = wsClient.subscribeToPredictions((prediction) => {
      if (mountedRef.current && prediction.symbol && prediction.data) {
        updatePrediction(prediction.symbol, prediction.data);
      }
    });

    // Subscribe to alerts
    const unsubAlerts = wsClient.subscribeToAlerts((alert) => {
      if (mountedRef.current) {
        addAlert(alert);
      }
    });

    // Fetch initial data via HTTP
    const fetchInitialData = async () => {
      try {
        // Fetch snapshot
        const snapshot = await MFTWebSocket.fetchSnapshot();
        if (snapshot && mountedRef.current) {
          // Update features
          if (snapshot.features) {
            Object.entries(snapshot.features).forEach(([token, features]) => {
              updateFeatures({ [token]: features as any });
            });
          }
          
          // Update stats
          if (snapshot.stats) {
            updateDailyStats(snapshot.stats);
          }
          
          // Update position
          if (snapshot.position) {
            updatePosition(snapshot.position);
          }
          
          // Update predictions
          if (snapshot.prediction) {
            Object.entries(snapshot.prediction).forEach(([symbol, pred]) => {
              updatePrediction(symbol, pred as any);
            });
          }
        }
      } catch (error) {
        console.error('Failed to fetch initial data:', error);
      }
    };

    fetchInitialData();

    return () => {
      mountedRef.current = false;
      unsubConnection();
      unsubTicks();
      unsubFeatures();
      unsubSignals();
      unsubPositions();
      unsubStats();
      unsubPredictions();
      unsubAlerts();
    };
  }, [
    handleConnectionChange,
    updateTick, 
    updateFeatures, 
    updatePrediction,
    updateDailyStats,
    updatePosition,
    addSignal, 
    addAlert, 
    setWsConnected
  ]);

  return <>{children}</>;
}

export function Providers({ children }: { children: React.ReactNode }) {
  const queryClient = getQueryClient();

  return (
    <QueryClientProvider client={queryClient}>
      <WebSocketProvider>
        {children}
      </WebSocketProvider>
      <ReactQueryDevtools initialIsOpen={false} />
    </QueryClientProvider>
  );
}
