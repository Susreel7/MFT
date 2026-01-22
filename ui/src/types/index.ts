// =============================================================================
// MFT Trading Dashboard - TypeScript Types
// =============================================================================

// -----------------------------------------------------------------------------
// Market Data Types
// -----------------------------------------------------------------------------

export interface Tick {
  token: number;
  symbol: string;
  ltp: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  change: number;
  changePercent: number;
  timestamp: number;
}

export interface OrderBookLevel {
  price: number;
  quantity: number;
  orders: number;
}

export interface OrderBook {
  instrument: number;
  symbol: string;
  bids: OrderBookLevel[];
  asks: OrderBookLevel[];
  timestamp: string;
}

export interface OHLCV {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

// -----------------------------------------------------------------------------
// Feature Types
// -----------------------------------------------------------------------------

export interface Features {
  token: number;
  instrument_token?: number;
  price: number;
  returns_1m: number;
  returns_5m: number;
  returns_15m: number;
  volatility_5m: number;
  volatility_15m: number;
  rsi_14: number;
  macd: number;
  macd_signal: number;
  macd_histogram: number;
  atr: number;
  bollinger_upper: number;
  bollinger_lower: number;
  bollinger_mid: number;
  volume_ratio: number;
  vwap: number;
  obv: number;
  timestamp: number;
}

export interface IVData {
  symbol: string;
  atm_iv: number;
  iv_rank: number;
  iv_percentile: number;
  call_iv: number;
  put_iv: number;
  timestamp: number;
}

export interface Greeks {
  symbol: string;
  delta: number;
  gamma: number;
  theta: number;
  vega: number;
  timestamp: number;
}

// -----------------------------------------------------------------------------
// Prediction Types
// -----------------------------------------------------------------------------

export type RegimeType = 'trending' | 'ranging' | 'volatile' | 'unknown';
export type DirectionType = 'bullish' | 'bearish' | 'neutral';

export interface Prediction {
  regime: RegimeType;
  regimeConfidence: number;
  direction: DirectionType;
  directionConfidence: number;
  timestamp: string;
  tradeable?: boolean;
}

// -----------------------------------------------------------------------------
// Strategy Types
// -----------------------------------------------------------------------------

export interface Strategy {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  tradesToday: number;
  pnlToday: number;
  winRate: number;
  lastSignal?: string;
}

export interface StrategyConfig {
  minConfidence: number;
  maxPositionTime: number;
  instruments: string[];
}

// -----------------------------------------------------------------------------
// Signal Types
// -----------------------------------------------------------------------------

export interface SpreadLeg {
  strike: number;
  type: 'CE' | 'PE';
  side: 'BUY' | 'SELL';
  quantity: number;
  price?: number;
}

export interface TradeSignal {
  signalId: string;
  strategy: string;
  symbol: string;
  direction: DirectionType;
  structure: string;
  legs: SpreadLeg[];
  confidence: number;
  maxRisk: number;
  status: 'pending' | 'approved' | 'rejected' | 'executed' | 'cancelled';
  timestamp: string;
  rejectionReason?: string;
}

// -----------------------------------------------------------------------------
// Position Types
// -----------------------------------------------------------------------------

export interface Position {
  positionId: string;
  symbol: string;
  structure: string;
  legs: SpreadLeg[];
  entryPrice: number;
  currentPrice: number;
  quantity: number;
  unrealizedPnl: number;
  realizedPnl: number;
  entryTime: string;
  exitTime?: string;
  status: 'open' | 'closed';
}

// -----------------------------------------------------------------------------
// Order Types
// -----------------------------------------------------------------------------

export interface Order {
  orderId: string;
  clientOrderId: string;
  symbol: string;
  quantity: number;
  filledQuantity: number;
  price: number;
  orderType: 'LIMIT' | 'MARKET';
  side: 'BUY' | 'SELL';
  status: 'NEW' | 'PARTIAL' | 'FILLED' | 'CANCELLED' | 'REJECTED';
  createdAt: string;
  updatedAt: string;
}

// -----------------------------------------------------------------------------
// Risk Types
// -----------------------------------------------------------------------------

export interface RiskMetrics {
  dailyPnl: number;
  dailyPnlPercent: number;
  dailyLossLimit: number;
  dailyLossRemaining: number;
  marginUsed: number;
  marginAvailable: number;
  tradesTotal: number;
  consecutiveLosses: number;
  greeks: Greeks;
}

export interface KillSwitchState {
  type: string;
  triggered: boolean;
  value?: number;
  threshold?: number;
  triggeredAt?: string;
  reason?: string;
}

export interface KillSwitchStatus {
  canTrade: boolean;
  switches: Record<string, KillSwitchState>;
}

// -----------------------------------------------------------------------------
// Backtest Types
// -----------------------------------------------------------------------------

export interface BacktestConfig {
  strategy: string;
  startDate: string;
  endDate: string;
  initialCapital: number;
  slippageBps: number;
  commissionPerTrade: number;
}

export interface BacktestMetrics {
  totalReturn: number;
  annualizedReturn: number;
  maxDrawdown: number;
  sharpeRatio: number;
  sortinoRatio: number;
  winRate: number;
  profitFactor: number;
  totalTrades: number;
  avgTradeReturn: number;
}

export interface BacktestResult {
  jobId: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  progress: number;
  config: BacktestConfig;
  metrics?: BacktestMetrics;
  trades?: Position[];
  equityCurve?: { time: number; value: number }[];
}

// -----------------------------------------------------------------------------
// Stats Types
// -----------------------------------------------------------------------------

export interface DailyStats {
  date: string;
  pnl: number;
  pnlPercent: number;
  trades: number;
  wins: number;
  losses: number;
  winRate: number;
  maxDrawdown: number;
  avgWin: number;
  avgLoss: number;
  profitFactor: number;
}

// -----------------------------------------------------------------------------
// Service Health Types
// -----------------------------------------------------------------------------

export interface ServiceHealth {
  service: string;
  status: 'healthy' | 'degraded' | 'unhealthy';
  uptime: number;
  lastCheck: string;
  details?: Record<string, any>;
}

export interface SystemHealth {
  services: ServiceHealth[];
  overallStatus: 'healthy' | 'degraded' | 'unhealthy';
  timestamp: string;
}

// -----------------------------------------------------------------------------
// Option Chain Types
// -----------------------------------------------------------------------------

export interface OptionChainRow {
  strike: number;
  ceOi: number;
  ceVolume: number;
  ceLtp: number;
  ceIv: number;
  peOi: number;
  peVolume: number;
  peLtp: number;
  peIv: number;
}

export interface OptionChain {
  symbol: string;
  expiry: string;
  spotPrice: number;
  data: OptionChainRow[];
  timestamp: string;
}

// -----------------------------------------------------------------------------
// Alert Types
// -----------------------------------------------------------------------------

export type AlertLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';

export interface Alert {
  id: string;
  level: AlertLevel;
  title: string;
  message: string;
  timestamp: string;
  acknowledged: boolean;
}

// -----------------------------------------------------------------------------
// API Response Types
// -----------------------------------------------------------------------------

export interface ApiResponse<T> {
  success: boolean;
  data?: T;
  error?: string;
  timestamp: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  pageSize: number;
  hasMore: boolean;
}

