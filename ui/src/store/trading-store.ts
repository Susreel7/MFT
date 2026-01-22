// =============================================================================
// MFT Trading Dashboard - Zustand Store
// =============================================================================

import { create } from 'zustand';
import { subscribeWithSelector } from 'zustand/middleware';
import type {
  Tick,
  Features,
  Prediction,
  Strategy,
  TradeSignal,
  Position,
  Order,
  RiskMetrics,
  KillSwitchStatus,
  DailyStats,
  ServiceHealth,
  Alert,
  IVData,
  Greeks,
} from '@/types';

// -----------------------------------------------------------------------------
// Store State Interface
// -----------------------------------------------------------------------------

interface TradingState {
  // Market Data
  currentTick: Tick | null;
  tickHistory: Tick[];
  maxTickHistory: number;

  // Features
  currentFeatures: Record<string, Features>;
  featureHistory: Features[];

  // IV Data
  ivData: Record<string, IVData>;
  greeksData: Record<string, Greeks>;

  // Predictions
  prediction: Prediction | null;
  predictionHistory: Prediction[];

  // Strategies
  strategies: Strategy[];
  enabledStrategies: Set<string>;

  // Signals
  signals: TradeSignal[];
  recentSignals: TradeSignal[];

  // Positions & Orders
  currentPosition: Position | null;
  positions: Position[];
  orders: Order[];

  // Risk
  riskMetrics: RiskMetrics | null;
  killSwitchStatus: KillSwitchStatus | null;

  // Daily Stats
  dailyStats: DailyStats | null;

  // System Health
  services: ServiceHealth[];
  systemStatus: 'healthy' | 'degraded' | 'unhealthy';

  // Alerts
  alerts: Alert[];
  unreadAlerts: number;

  // UI State
  selectedSymbol: string;
  selectedTimeframe: string;
  isLoading: boolean;
  error: string | null;

  // Connection State
  wsConnected: boolean;
  lastUpdate: number;
}

// -----------------------------------------------------------------------------
// Store Actions Interface
// -----------------------------------------------------------------------------

interface TradingActions {
  // Market Data Actions
  updateTick: (tick: Tick) => void;
  clearTickHistory: () => void;

  // Features Actions
  updateFeatures: (features: Record<string, Features>) => void;
  updateSingleFeature: (token: string, features: Features) => void;

  // IV & Greeks Actions
  updateIVData: (symbol: string, data: IVData) => void;
  updateGreeks: (symbol: string, data: Greeks) => void;

  // Prediction Actions
  updatePrediction: (symbolOrPrediction: string | Prediction, data?: any) => void;
  
  // Position Actions (for real-time updates)
  updatePosition: (position: Position | null) => void;
  
  // Daily Stats Actions (for real-time updates)
  updateDailyStats: (stats: DailyStats) => void;

  // Strategy Actions
  setStrategies: (strategies: Strategy[]) => void;
  toggleStrategy: (id: string, enabled: boolean) => void;

  // Signal Actions
  addSignal: (signal: TradeSignal) => void;
  setSignals: (signals: TradeSignal[]) => void;
  setRecentSignals: (signals: TradeSignal[]) => void;

  // Position & Order Actions
  setCurrentPosition: (position: Position | null) => void;
  setPositions: (positions: Position[]) => void;
  setOrders: (orders: Order[]) => void;
  addOrder: (order: Order) => void;
  updateOrder: (orderId: string, updates: Partial<Order>) => void;

  // Risk Actions
  setRiskMetrics: (metrics: RiskMetrics) => void;
  setKillSwitchStatus: (status: KillSwitchStatus) => void;

  // Stats Actions
  setDailyStats: (stats: DailyStats) => void;

  // System Actions
  setServices: (services: ServiceHealth[]) => void;
  updateSystemStatus: () => void;

  // Alert Actions
  addAlert: (alert: Alert) => void;
  setAlerts: (alerts: Alert[]) => void;
  acknowledgeAlert: (id: string) => void;
  clearAlerts: () => void;

  // UI Actions
  setSelectedSymbol: (symbol: string) => void;
  setSelectedTimeframe: (timeframe: string) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;

  // Connection Actions
  setWsConnected: (connected: boolean) => void;

  // Reset
  reset: () => void;
}

// -----------------------------------------------------------------------------
// Initial State
// -----------------------------------------------------------------------------

const initialState: TradingState = {
  currentTick: null,
  tickHistory: [],
  maxTickHistory: 1000,
  currentFeatures: {},
  featureHistory: [],
  ivData: {},
  greeksData: {},
  prediction: null,
  predictionHistory: [],
  strategies: [],
  enabledStrategies: new Set(),
  signals: [],
  recentSignals: [],
  currentPosition: null,
  positions: [],
  orders: [],
  riskMetrics: null,
  killSwitchStatus: null,
  dailyStats: null,
  services: [],
  systemStatus: 'healthy',
  alerts: [],
  unreadAlerts: 0,
  selectedSymbol: 'NIFTY',
  selectedTimeframe: '5m',
  isLoading: false,
  error: null,
  wsConnected: false,
  lastUpdate: Date.now(),
};

// -----------------------------------------------------------------------------
// Store Implementation
// -----------------------------------------------------------------------------

export const useTradingStore = create<TradingState & TradingActions>()(
  subscribeWithSelector((set, get) => ({
    ...initialState,

    // Market Data Actions
    updateTick: (tick) =>
      set((state) => ({
        currentTick: tick,
        tickHistory: [...state.tickHistory.slice(-(state.maxTickHistory - 1)), tick],
        lastUpdate: Date.now(),
      })),

    clearTickHistory: () => set({ tickHistory: [] }),

    // Features Actions
    updateFeatures: (features) =>
      set({ currentFeatures: features, lastUpdate: Date.now() }),

    updateSingleFeature: (token, features) =>
      set((state) => ({
        currentFeatures: { ...state.currentFeatures, [token]: features },
        lastUpdate: Date.now(),
      })),

    // IV & Greeks Actions
    updateIVData: (symbol, data) =>
      set((state) => ({
        ivData: { ...state.ivData, [symbol]: data },
      })),

    updateGreeks: (symbol, data) =>
      set((state) => ({
        greeksData: { ...state.greeksData, [symbol]: data },
      })),

    // Prediction Actions - handles both (symbol, data) and (prediction) formats
    updatePrediction: (symbolOrPrediction, data) => {
      if (typeof symbolOrPrediction === 'string' && data) {
        // Called as updatePrediction(symbol, data)
        const prediction: Prediction = {
          regime: data.regime || 'unknown',
          regimeConfidence: data.regimeConfidence || data.confidence || 0,
          direction: data.direction || 'neutral',
          directionConfidence: data.directionConfidence || data.confidence || 0,
          timestamp: data.timestamp ? String(data.timestamp) : new Date().toISOString(),
          tradeable: data.tradeable ?? false,
        };
        set((state) => ({
          prediction,
          predictionHistory: [...state.predictionHistory.slice(-99), prediction],
          lastUpdate: Date.now(),
        }));
      } else if (typeof symbolOrPrediction === 'object') {
        // Called as updatePrediction(prediction)
        set((state) => ({
          prediction: symbolOrPrediction as Prediction,
          predictionHistory: [...state.predictionHistory.slice(-99), symbolOrPrediction as Prediction],
          lastUpdate: Date.now(),
        }));
      }
    },
    
    // Position Actions (for real-time updates from WebSocket)
    updatePosition: (position) => set({ currentPosition: position, lastUpdate: Date.now() }),
    
    // Daily Stats Actions (for real-time updates from WebSocket)
    updateDailyStats: (stats) => set({ dailyStats: stats, lastUpdate: Date.now() }),

    // Strategy Actions
    setStrategies: (strategies) =>
      set({
        strategies,
        enabledStrategies: new Set(strategies.filter((s) => s.enabled).map((s) => s.id)),
      }),

    toggleStrategy: (id, enabled) =>
      set((state) => {
        const newEnabled = new Set(state.enabledStrategies);
        if (enabled) {
          newEnabled.add(id);
        } else {
          newEnabled.delete(id);
        }
        return {
          enabledStrategies: newEnabled,
          strategies: state.strategies.map((s) =>
            s.id === id ? { ...s, enabled } : s
          ),
        };
      }),

    // Signal Actions
    addSignal: (signal) =>
      set((state) => ({
        signals: [signal, ...state.signals.slice(0, 99)],
        recentSignals: [signal, ...state.recentSignals.slice(0, 9)],
      })),

    setSignals: (signals) => set({ signals }),

    setRecentSignals: (signals) => set({ recentSignals: signals }),

    // Position & Order Actions
    setCurrentPosition: (position) => set({ currentPosition: position }),

    setPositions: (positions) => set({ positions }),

    setOrders: (orders) => set({ orders }),

    addOrder: (order) =>
      set((state) => ({ orders: [order, ...state.orders] })),

    updateOrder: (orderId, updates) =>
      set((state) => ({
        orders: state.orders.map((o) =>
          o.orderId === orderId ? { ...o, ...updates } : o
        ),
      })),

    // Risk Actions
    setRiskMetrics: (metrics) => set({ riskMetrics: metrics }),

    setKillSwitchStatus: (status) => set({ killSwitchStatus: status }),

    // Stats Actions
    setDailyStats: (stats) => set({ dailyStats: stats }),

    // System Actions
    setServices: (services) => {
      set({ services });
      get().updateSystemStatus();
    },

    updateSystemStatus: () =>
      set((state) => {
        const unhealthyCount = state.services.filter(
          (s) => s.status === 'unhealthy'
        ).length;
        const degradedCount = state.services.filter(
          (s) => s.status === 'degraded'
        ).length;

        let status: 'healthy' | 'degraded' | 'unhealthy' = 'healthy';
        if (unhealthyCount > 0) status = 'unhealthy';
        else if (degradedCount > 0) status = 'degraded';

        return { systemStatus: status };
      }),

    // Alert Actions
    addAlert: (alert) =>
      set((state) => ({
        alerts: [alert, ...state.alerts.slice(0, 99)],
        unreadAlerts: state.unreadAlerts + 1,
      })),

    setAlerts: (alerts) =>
      set({
        alerts,
        unreadAlerts: alerts.filter((a) => !a.acknowledged).length,
      }),

    acknowledgeAlert: (id) =>
      set((state) => ({
        alerts: state.alerts.map((a) =>
          a.id === id ? { ...a, acknowledged: true } : a
        ),
        unreadAlerts: Math.max(0, state.unreadAlerts - 1),
      })),

    clearAlerts: () => set({ alerts: [], unreadAlerts: 0 }),

    // UI Actions
    setSelectedSymbol: (symbol) => set({ selectedSymbol: symbol }),

    setSelectedTimeframe: (timeframe) => set({ selectedTimeframe: timeframe }),

    setLoading: (loading) => set({ isLoading: loading }),

    setError: (error) => set({ error }),

    // Connection Actions
    setWsConnected: (connected) => set({ wsConnected: connected }),

    // Reset
    reset: () => set(initialState),
  }))
);

// -----------------------------------------------------------------------------
// Selectors
// -----------------------------------------------------------------------------

export const selectCurrentTick = (state: TradingState) => state.currentTick;
export const selectTickHistory = (state: TradingState) => state.tickHistory;
export const selectCurrentFeatures = (state: TradingState) => state.currentFeatures;
export const selectPrediction = (state: TradingState) => state.prediction;
export const selectStrategies = (state: TradingState) => state.strategies;
export const selectCurrentPosition = (state: TradingState) => state.currentPosition;
export const selectRiskMetrics = (state: TradingState) => state.riskMetrics;
export const selectKillSwitchStatus = (state: TradingState) => state.killSwitchStatus;
export const selectDailyStats = (state: TradingState) => state.dailyStats;
export const selectSystemStatus = (state: TradingState) => state.systemStatus;
export const selectServices = (state: TradingState) => state.services;
export const selectAlerts = (state: TradingState) => state.alerts;
export const selectUnreadAlerts = (state: TradingState) => state.unreadAlerts;

// Computed selectors
export const selectCanTrade = (state: TradingState) =>
  state.killSwitchStatus?.canTrade ?? false;

export const selectDailyPnL = (state: TradingState) =>
  state.dailyStats?.pnl ?? 0;

export const selectActiveStrategies = (state: TradingState) =>
  state.strategies.filter((s) => s.enabled);

export default useTradingStore;

