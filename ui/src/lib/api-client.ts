// =============================================================================
// MFT Trading Dashboard - API Client
// =============================================================================

import axios, { AxiosInstance } from 'axios';
import type {
  Tick,
  Features,
  IVData,
  Greeks,
  Prediction,
  Strategy,
  TradeSignal,
  Position,
  Order,
  RiskMetrics,
  KillSwitchStatus,
  BacktestConfig,
  BacktestResult,
  DailyStats,
  ServiceHealth,
  OptionChain,
  Alert,
} from '@/types';

// API Endpoints
const API_ENDPOINTS = {
  GATEWAY: process.env.NEXT_PUBLIC_GATEWAY_URL || 'http://localhost:8001',
  ORDERBOOK: process.env.NEXT_PUBLIC_ORDERBOOK_URL || 'http://localhost:8002',
  FEATURES: process.env.NEXT_PUBLIC_FEATURES_URL || 'http://localhost:8003',
  PREDICTION: process.env.NEXT_PUBLIC_PREDICTION_URL || 'http://localhost:8004',
  STRATEGY: process.env.NEXT_PUBLIC_STRATEGY_URL || 'http://localhost:8015',
  SIMULATOR: process.env.NEXT_PUBLIC_SIMULATOR_URL || 'http://localhost:8006',
  RISK: process.env.NEXT_PUBLIC_RISK_URL || 'http://localhost:8007',
  OMS: process.env.NEXT_PUBLIC_OMS_URL || 'http://localhost:8008',
  BROKER: process.env.NEXT_PUBLIC_BROKER_URL || 'http://localhost:8010',
  MONITORING: process.env.NEXT_PUBLIC_MONITORING_URL || 'http://localhost:8011',
  EXTERNAL: process.env.NEXT_PUBLIC_EXTERNAL_URL || 'http://localhost:8012',
  BACKTEST: process.env.NEXT_PUBLIC_BACKTEST_URL || 'http://localhost:8013',
  ML_ENGINE: process.env.NEXT_PUBLIC_ML_URL || 'http://localhost:8014',
};

// Create axios instance with defaults
// Using short timeout (2s) for fast-fail when services are down
const createClient = (baseURL: string): AxiosInstance => {
  return axios.create({
    baseURL,
    timeout: 2000, // 2 second timeout for fast-fail
    headers: {
      'Content-Type': 'application/json',
    },
  });
};

// API Clients for each service
const clients = {
  gateway: createClient(API_ENDPOINTS.GATEWAY),
  orderbook: createClient(API_ENDPOINTS.ORDERBOOK),
  features: createClient(API_ENDPOINTS.FEATURES),
  prediction: createClient(API_ENDPOINTS.PREDICTION),
  strategy: createClient(API_ENDPOINTS.STRATEGY),
  simulator: createClient(API_ENDPOINTS.SIMULATOR),
  risk: createClient(API_ENDPOINTS.RISK),
  oms: createClient(API_ENDPOINTS.OMS),
  broker: createClient(API_ENDPOINTS.BROKER),
  monitoring: createClient(API_ENDPOINTS.MONITORING),
  external: createClient(API_ENDPOINTS.EXTERNAL),
  backtest: createClient(API_ENDPOINTS.BACKTEST),
  mlEngine: createClient(API_ENDPOINTS.ML_ENGINE),
};

// =============================================================================
// MFT API Client Class
// =============================================================================

export class MFTApiClient {
  // ---------------------------------------------------------------------------
  // Health Check APIs
  // ---------------------------------------------------------------------------

  async getAllServicesHealth(): Promise<ServiceHealth[]> {
    const services = [
      { name: 'gateway', client: clients.gateway },
      { name: 'orderbook', client: clients.orderbook },
      { name: 'features', client: clients.features },
      { name: 'prediction', client: clients.prediction },
      { name: 'strategy', client: clients.strategy },
      { name: 'risk', client: clients.risk },
      { name: 'oms', client: clients.oms },
      { name: 'broker', client: clients.broker },
      { name: 'monitoring', client: clients.monitoring },
    ];

    const results = await Promise.allSettled(
      services.map(async ({ name, client }) => {
        try {
          const response = await client.get('/health');
          return {
            service: name,
            status: response.data.status === 'healthy' ? 'healthy' : 'degraded',
            uptime: response.data.uptime_seconds || 0,
            lastCheck: new Date().toISOString(),
            details: response.data,
          } as ServiceHealth;
        } catch {
          return {
            service: name,
            status: 'unhealthy',
            uptime: 0,
            lastCheck: new Date().toISOString(),
          } as ServiceHealth;
        }
      })
    );

    return results.map((r) =>
      r.status === 'fulfilled'
        ? r.value
        : { service: 'unknown', status: 'unhealthy', uptime: 0, lastCheck: new Date().toISOString() }
    );
  }

  // ---------------------------------------------------------------------------
  // Market Data Gateway APIs
  // ---------------------------------------------------------------------------

  async getGatewayHealth() {
    const response = await clients.gateway.get('/health');
    return response.data;
  }

  async getSubscriptions(): Promise<number[]> {
    const response = await clients.gateway.get('/instruments');
    return response.data.instruments || [];
  }

  async subscribe(tokens: number[]): Promise<void> {
    await clients.gateway.post('/subscribe', { tokens, mode: 'full' });
  }

  async unsubscribe(tokens: number[]): Promise<void> {
    await clients.gateway.post('/unsubscribe', { tokens });
  }

  // ---------------------------------------------------------------------------
  // Order Book APIs
  // ---------------------------------------------------------------------------

  async getOrderBook(instrument: number) {
    const response = await clients.orderbook.get(`/book/${instrument}`);
    return response.data;
  }

  async getSpread(instrument: number) {
    const response = await clients.orderbook.get(`/spread/${instrument}`);
    return response.data;
  }

  async getVWAP(instrument: number) {
    const response = await clients.orderbook.get(`/vwap/${instrument}`);
    return response.data;
  }

  async getImbalance(instrument: number) {
    const response = await clients.orderbook.get(`/imbalance/${instrument}`);
    return response.data;
  }

  // ---------------------------------------------------------------------------
  // Feature Engine APIs
  // ---------------------------------------------------------------------------

  async getCurrentFeatures(): Promise<Record<string, Features>> {
    const response = await clients.features.get('/features/current');
    return response.data.data || {};
  }

  async getFeatures(token: number): Promise<Features> {
    const response = await clients.features.get(`/features/${token}`);
    return response.data.features;
  }

  async getIV(symbol: string): Promise<IVData> {
    const response = await clients.features.get(`/iv/${symbol}`);
    return response.data;
  }

  async getGreeks(symbol: string): Promise<Greeks> {
    const response = await clients.features.get(`/greeks/${symbol}`);
    return response.data;
  }

  async getFeatureStats() {
    const response = await clients.features.get('/stats');
    return response.data;
  }

  // ---------------------------------------------------------------------------
  // Prediction Engine APIs
  // ---------------------------------------------------------------------------

  async getPrediction(): Promise<Prediction> {
    const response = await clients.prediction.get('/predict');
    const data = response.data;
    // Handle direct format from prediction engine: {regime, direction, confidence, ...}
    return {
      regime: data.market_regime || data.regime?.prediction || data.regime || 'unknown',
      regimeConfidence: data.regime_confidence || data.regime?.confidence || data.confidence || 0,
      direction: data.direction_bias || data.direction?.prediction || data.direction || 'neutral',
      directionConfidence: data.direction_confidence || data.direction?.confidence || 0,
      tradeable: data.tradeable ?? false,
      timestamp: data.timestamp ? new Date(data.timestamp / 1000000).toISOString() : new Date().toISOString(),
    };
  }

  async predictWithFeatures(features: Record<string, number>): Promise<Prediction> {
    const response = await clients.prediction.post('/predict', { features });
    return response.data;
  }

  // ---------------------------------------------------------------------------
  // Strategy Engine APIs
  // ---------------------------------------------------------------------------

  async getStrategies(): Promise<Strategy[]> {
    const response = await clients.strategy.get('/strategies');
    // Strategy engine returns {id: {name, enabled, ...}, ...}
    // Transform to array format: [{id, name, enabled, ...}, ...]
    const data = response.data;
    if (data && typeof data === 'object' && !Array.isArray(data)) {
      // Handle object format from strategy engine
      if (data.strategies && Array.isArray(data.strategies)) {
        return data.strategies;
      }
      // Convert object to array
      return Object.entries(data).map(([id, strategy]: [string, any]) => ({
        id,
        name: strategy.name || id,
        enabled: strategy.enabled ?? false,
        pnlToday: strategy.daily_pnl || 0,
        trades: strategy.daily_trades || 0,
        inPosition: strategy.in_position || false,
        ...strategy
      }));
    }
    return data?.strategies || [];
  }

  async enableStrategy(name: string): Promise<void> {
    await clients.strategy.post(`/strategy/${name}/enable`);
  }

  async disableStrategy(name: string): Promise<void> {
    await clients.strategy.post(`/strategy/${name}/disable`);
  }

  async getPosition(): Promise<Position | null> {
    const response = await clients.strategy.get('/position');
    return response.data.has_position ? response.data.position : null;
  }

  async getSignalHistory(limit: number = 50): Promise<TradeSignal[]> {
    const response = await clients.strategy.get(`/signals/history?limit=${limit}`);
    return response.data.signals || [];
  }

  async getRecentSignals(limit: number = 10): Promise<TradeSignal[]> {
    const response = await clients.strategy.get(`/signals?limit=${limit}`);
    return response.data.signals || [];
  }

  async getDailyStats(): Promise<DailyStats> {
    const response = await clients.strategy.get('/stats');
    return {
      date: new Date().toISOString().split('T')[0],
      pnl: response.data.daily_pnl || 0,
      pnlPercent: (response.data.daily_pnl || 0) / 200000,
      trades: response.data.trades_today || 0,
      wins: response.data.wins || 0,
      losses: response.data.losses || 0,
      winRate: response.data.win_rate || 0,
      maxDrawdown: response.data.max_drawdown || 0,
      avgWin: 0,
      avgLoss: 0,
      profitFactor: 0,
    };
  }

  // ---------------------------------------------------------------------------
  // Risk Engine APIs
  // ---------------------------------------------------------------------------

  async getRiskMetrics(): Promise<RiskMetrics> {
    const response = await clients.risk.get('/metrics');
    return response.data;
  }

  async getKillSwitchStatus(): Promise<KillSwitchStatus> {
    const response = await clients.risk.get('/killswitch/status');
    return {
      canTrade: response.data.can_trade,
      switches: response.data.switches || {},
    };
  }

  async activateKillSwitch(reason: string): Promise<void> {
    await clients.risk.post('/killswitch/activate', { reason });
  }

  async resetKillSwitch(switchType: string, force: boolean = false): Promise<void> {
    await clients.risk.post('/killswitch/reset', { switch_type: switchType, force });
  }

  async validateTrade(signal: Partial<TradeSignal>) {
    const response = await clients.risk.post('/validate', signal);
    return response.data;
  }

  async getPositions(): Promise<Position[]> {
    const response = await clients.risk.get('/positions');
    return response.data.positions || [];
  }

  // ---------------------------------------------------------------------------
  // OMS APIs
  // ---------------------------------------------------------------------------

  async getOrders(): Promise<Order[]> {
    const response = await clients.oms.get('/api/v1/orders');
    return response.data.orders || [];
  }

  async getOrder(orderId: string): Promise<Order> {
    const response = await clients.oms.get(`/api/v1/orders/${orderId}`);
    return response.data;
  }

  async placeOrder(order: Partial<Order>): Promise<Order> {
    const response = await clients.oms.post('/api/v1/orders', order);
    return response.data;
  }

  async cancelOrder(orderId: string): Promise<void> {
    await clients.oms.post(`/api/v1/orders/${orderId}/cancel`);
  }

  async getExecutions() {
    const response = await clients.oms.get('/api/v1/executions');
    return response.data.executions || [];
  }

  // ---------------------------------------------------------------------------
  // Broker Adapter APIs
  // ---------------------------------------------------------------------------

  async getBrokerStatus() {
    const response = await clients.broker.get('/api/v1/status');
    return response.data;
  }

  async connectBroker(): Promise<void> {
    await clients.broker.post('/api/v1/connect');
  }

  async disconnectBroker(): Promise<void> {
    await clients.broker.post('/api/v1/disconnect');
  }

  async getBrokerPositions() {
    const response = await clients.broker.get('/api/v1/positions');
    return response.data.positions || [];
  }

  async getBrokerMargins() {
    const response = await clients.broker.get('/api/v1/margins');
    return response.data;
  }

  // ---------------------------------------------------------------------------
  // External Data APIs
  // ---------------------------------------------------------------------------

  async getOptionChain(symbol: string): Promise<OptionChain> {
    const response = await clients.external.get(`/option-chain/${symbol}`);
    return response.data;
  }

  async getFiiDii() {
    const response = await clients.external.get('/fii-dii');
    return response.data;
  }

  async getMarketStatus() {
    const response = await clients.external.get('/market-status');
    return response.data;
  }

  async getPCR(symbol: string) {
    const response = await clients.external.get(`/pcr/${symbol}`);
    return response.data;
  }

  async getMaxPain(symbol: string) {
    const response = await clients.external.get(`/max-pain/${symbol}`);
    return response.data;
  }

  // ---------------------------------------------------------------------------
  // Backtest APIs
  // ---------------------------------------------------------------------------

  async runBacktest(config: BacktestConfig): Promise<{ jobId: string }> {
    const response = await clients.backtest.post('/backtest/run', config);
    return response.data;
  }

  async getBacktestStatus(jobId: string): Promise<BacktestResult> {
    const response = await clients.backtest.get(`/backtest/${jobId}/status`);
    return response.data;
  }

  async getBacktestResults(jobId: string): Promise<BacktestResult> {
    const response = await clients.backtest.get(`/backtest/${jobId}/results`);
    return response.data;
  }

  async listBacktests(): Promise<BacktestResult[]> {
    const response = await clients.backtest.get('/backtest/list');
    return response.data.jobs || [];
  }

  async deleteBacktest(jobId: string): Promise<void> {
    await clients.backtest.delete(`/backtest/${jobId}`);
  }

  // ---------------------------------------------------------------------------
  // Monitoring APIs
  // ---------------------------------------------------------------------------

  async getAlerts(limit: number = 50): Promise<Alert[]> {
    const response = await clients.monitoring.get(`/alerts?limit=${limit}`);
    return response.data.alerts || [];
  }

  async sendAlert(level: string, title: string, message: string): Promise<void> {
    await clients.monitoring.post('/alert', { level, title, message });
  }

  // ---------------------------------------------------------------------------
  // Simulator APIs
  // ---------------------------------------------------------------------------

  async runSimulation(config: { scenario: string; days: number }) {
    const response = await clients.simulator.post('/simulate', config);
    return response.data;
  }

  async getSimulationRuns() {
    const response = await clients.simulator.get('/runs');
    return response.data.runs || [];
  }
}

// Export singleton instance
export const apiClient = new MFTApiClient();
export default apiClient;

