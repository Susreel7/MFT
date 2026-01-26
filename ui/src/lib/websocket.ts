// =============================================================================
// MFT Trading Dashboard - WebSocket Client
// =============================================================================
// Connects to the WebSocket Bridge service for real-time data updates
// =============================================================================

import type { Tick, Features, Alert, Position, DailyStats } from '@/types';

// WebSocket Bridge URL
const WS_BRIDGE_URL = process.env.NEXT_PUBLIC_WS_BRIDGE_URL || 'ws://localhost:8020/ws';
const WS_BRIDGE_HTTP_URL = process.env.NEXT_PUBLIC_WS_BRIDGE_HTTP_URL || 'http://localhost:8020';

// Message types from the bridge
type MessageType = 
  | 'tick' 
  | 'features' 
  | 'signal' 
  | 'position' 
  | 'stats' 
  | 'prediction'
  | 'snapshot'
  | 'pong';

interface BridgeMessage {
  type: MessageType;
  timestamp: number;
  data?: any;
  token?: string;
  symbol?: string;
  signal_type?: string;
  [key: string]: any;
}

type MessageCallback<T> = (data: T) => void;
type ConnectionCallback = (connected: boolean) => void;

// =============================================================================
// Trade Signal Type
// =============================================================================

export interface TradeSignal {
  type: 'signal';
  timestamp: number;
  signal_type: 'ENTRY' | 'EXIT';
  strategy: string;
  strategy_name: string;
  instrument: string;
  direction?: string;
  reason?: string;
  pnl?: number;
}

// =============================================================================
// MFT WebSocket Manager
// =============================================================================

export class MFTWebSocket {
  private ws: WebSocket | null = null;
  private reconnectAttempts: number = 0;
  private maxReconnectAttempts: number = 5; // Reduced from 15 for faster fail
  private reconnectDelay: number = 500; // Reduced from 1000ms
  private isEnabled: boolean = true;
  private pingInterval: ReturnType<typeof setInterval> | null = null;
  
  // Callbacks organized by message type
  private callbacks: Map<string, Set<MessageCallback<any>>> = new Map();
  private connectionCallbacks: Set<ConnectionCallback> = new Set();
  
  // Latest data cache
  private latestData: {
    features: Record<string, Features>;
    prediction: Record<string, any>;
    stats: DailyStats | null;
    position: Position | null;
    signals: TradeSignal[];
    tps: number;
  } = {
    features: {},
    prediction: {},
    stats: null,
    position: null,
    signals: [],
    tps: 0,
  };

  constructor() {
    // Auto-connect in browser environment
    if (typeof window !== 'undefined') {
      this.connect();
    }
  }

  // ---------------------------------------------------------------------------
  // Connection Management
  // ---------------------------------------------------------------------------

  connect(): void {
    if (!this.isEnabled || typeof window === 'undefined') return;
    
    if (this.ws?.readyState === WebSocket.OPEN) {
      return;
    }

    try {
      console.log(`[WS] Connecting to ${WS_BRIDGE_URL}...`);
      this.ws = new WebSocket(WS_BRIDGE_URL);

      this.ws.onopen = () => {
        console.log('[WS] Connected to WebSocket Bridge');
        this.reconnectAttempts = 0;
        this.notifyConnectionStatus(true);
        this.startPing();
      };

      this.ws.onmessage = (event) => {
        try {
          const message: BridgeMessage = JSON.parse(event.data);
          this.handleMessage(message);
        } catch (error) {
          console.error('[WS] Parse error:', error);
        }
      };

      this.ws.onerror = (error) => {
        console.error('[WS] Error:', error);
      };

      this.ws.onclose = () => {
        console.log('[WS] Disconnected');
        this.notifyConnectionStatus(false);
        this.stopPing();
        this.handleReconnect();
      };

    } catch (error) {
      console.error('[WS] Connection failed:', error);
      this.handleReconnect();
    }
  }

  private handleMessage(message: BridgeMessage): void {
    const { type } = message;
    
    // Update cache based on message type
    switch (type) {
      case 'tick':
        // Dispatch tick to listeners
        this.dispatch('tick', message);
        break;
        
      case 'features':
        if (message.token) {
          this.latestData.features[message.token] = message.data;
        }
        this.dispatch('features', message);
        break;
        
      case 'prediction':
        if (message.symbol) {
          this.latestData.prediction[message.symbol] = message.data;
        }
        this.dispatch('prediction', message);
        break;
        
      case 'signal':
        const signal: TradeSignal = {
          type: 'signal',
          timestamp: message.timestamp,
          signal_type: message.signal_type as 'ENTRY' | 'EXIT',
          strategy: message.strategy || '',
          strategy_name: message.strategy_name || '',
          instrument: message.instrument || '',
          direction: message.direction,
          reason: message.reason,
          pnl: message.pnl,
        };
        this.latestData.signals.push(signal);
        if (this.latestData.signals.length > 50) {
          this.latestData.signals.shift();
        }
        this.dispatch('signal', signal);
        break;
        
      case 'position':
        this.latestData.position = message.data;
        this.dispatch('position', message.data);
        break;
        
      case 'stats':
        this.latestData.stats = message.data;
        this.dispatch('stats', message.data);
        break;
        
      case 'snapshot':
        // Initial snapshot with all data
        if (message.data) {
          this.latestData.features = message.data.features || {};
          this.latestData.prediction = message.data.prediction || {};
          this.latestData.stats = message.data.stats || null;
          this.latestData.position = message.data.position || null;
          this.latestData.signals = message.data.signals || [];
          this.latestData.tps = message.data.tps || 0;
          
          // Dispatch snapshot to all listeners
          this.dispatch('snapshot', message.data);
        }
        break;
        
      case 'pong':
        // Heartbeat response - connection is alive
        break;
    }
    
    // Also dispatch to wildcard listeners
    this.dispatch('*', message);
  }

  private dispatch(type: string, data: any): void {
    this.callbacks.get(type)?.forEach((cb) => {
      try {
        cb(data);
      } catch (error) {
        console.error(`[WS] Callback error for ${type}:`, error);
      }
    });
  }

  private handleReconnect(): void {
    if (!this.isEnabled) return;
    
    if (this.reconnectAttempts >= this.maxReconnectAttempts) {
      console.error('[WS] Max reconnect attempts reached');
      return;
    }

    this.reconnectAttempts++;
    const delay = Math.min(
      this.reconnectDelay * Math.pow(1.5, this.reconnectAttempts - 1),
      30000 // Max 30 seconds
    );
    
    console.log(`[WS] Reconnecting in ${delay}ms (attempt ${this.reconnectAttempts})`);
    
    setTimeout(() => {
      this.connect();
    }, delay);
  }

  private startPing(): void {
    this.stopPing();
    this.pingInterval = setInterval(() => {
      if (this.ws?.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: 'ping', timestamp: Date.now() }));
      }
    }, 30000); // Ping every 30 seconds
  }

  private stopPing(): void {
    if (this.pingInterval) {
      clearInterval(this.pingInterval);
      this.pingInterval = null;
    }
  }

  private notifyConnectionStatus(connected: boolean): void {
    this.connectionCallbacks.forEach((cb) => {
      try {
        cb(connected);
      } catch (error) {
        console.error('[WS] Connection callback error:', error);
      }
    });
  }

  disconnect(): void {
    this.isEnabled = false;
    this.stopPing();
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  disconnectAll(): void {
    this.disconnect();
  }

  reconnect(): void {
    this.isEnabled = true;
    this.reconnectAttempts = 0;
    this.connect();
  }

  // ---------------------------------------------------------------------------
  // Subscription Management
  // ---------------------------------------------------------------------------

  subscribe<T>(
    messageType: string,
    callback: MessageCallback<T>
  ): () => void {
    if (!this.callbacks.has(messageType)) {
      this.callbacks.set(messageType, new Set());
    }
    this.callbacks.get(messageType)!.add(callback);

    // Return unsubscribe function
    return () => {
      this.callbacks.get(messageType)?.delete(callback);
    };
  }

  onConnectionChange(callback: ConnectionCallback): () => void {
    this.connectionCallbacks.add(callback);
    
    // Immediately notify current state
    callback(this.isConnected());
    
    return () => {
      this.connectionCallbacks.delete(callback);
    };
  }

  // ---------------------------------------------------------------------------
  // Convenience Subscription Methods
  // ---------------------------------------------------------------------------

  subscribeToTicks(callback: MessageCallback<Tick>): () => void {
    return this.subscribe('tick', (msg: any) => {
      callback({
        token: msg.instrument_token || msg.token,
        symbol: msg.symbol || `INS_${msg.instrument_token}`,
        ltp: msg.last_price || msg.ltp,
        open: msg.open || msg.last_price || 0,
        high: msg.high || msg.last_price || 0,
        low: msg.low || msg.last_price || 0,
        close: msg.close || msg.last_price || 0,
        volume: msg.volume || 0,
        change: msg.change || 0,
        changePercent: msg.change_percent || msg.changePercent || 0,
        timestamp: msg.timestamp || Date.now(),
      } as Tick);
    });
  }

  subscribeToFeatures(callback: MessageCallback<Features>): () => void {
    return this.subscribe('features', (msg: any) => {
      if (msg.data) {
        callback(msg.data as Features);
      }
    });
  }

  subscribeToSignals(callback: MessageCallback<TradeSignal>): () => void {
    return this.subscribe('signal', callback);
  }

  subscribeToPositions(callback: MessageCallback<Position | null>): () => void {
    return this.subscribe('position', callback);
  }

  subscribeToStats(callback: MessageCallback<DailyStats>): () => void {
    return this.subscribe('stats', callback);
  }

  subscribeToPredictions(callback: MessageCallback<any>): () => void {
    return this.subscribe('prediction', callback);
  }

  subscribeToAlerts(callback: MessageCallback<Alert>): () => void {
    return this.subscribe('alert', callback);
  }

  subscribeToAll(callback: MessageCallback<BridgeMessage>): () => void {
    return this.subscribe('*', callback);
  }

  // ---------------------------------------------------------------------------
  // Status & Cache Access
  // ---------------------------------------------------------------------------

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN;
  }

  getConnectionStatus(): 'connected' | 'connecting' | 'disconnected' {
    if (this.ws?.readyState === WebSocket.OPEN) return 'connected';
    if (this.ws?.readyState === WebSocket.CONNECTING) return 'connecting';
    return 'disconnected';
  }

  getLatestFeatures(token?: string): Features | Record<string, Features> {
    if (token) {
      return this.latestData.features[token];
    }
    return this.latestData.features;
  }

  getLatestPrediction(symbol?: string): any {
    if (symbol) {
      return this.latestData.prediction[symbol];
    }
    return this.latestData.prediction;
  }

  getLatestStats(): DailyStats | null {
    return this.latestData.stats;
  }

  getLatestPosition(): Position | null {
    return this.latestData.position;
  }

  getRecentSignals(): TradeSignal[] {
    return this.latestData.signals;
  }

  getTPS(): number {
    return this.latestData.tps;
  }

  // ---------------------------------------------------------------------------
  // HTTP API Helpers (for initial data fetch)
  // ---------------------------------------------------------------------------

  static async fetchSnapshot(): Promise<any> {
    try {
      // Use AbortController for timeout (2 seconds)
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 2000);
      
      const response = await fetch(`${WS_BRIDGE_HTTP_URL}/snapshot`, {
        signal: controller.signal,
      });
      clearTimeout(timeoutId);
      
      if (response.ok) {
        return await response.json();
      }
    } catch (error) {
      // Silently fail - don't spam console on connection issues
      if (error instanceof Error && error.name !== 'AbortError') {
        console.warn('[WS] Failed to fetch snapshot');
      }
    }
    return null;
  }

  static async fetchServices(): Promise<any> {
    try {
      // Use AbortController for timeout (2 seconds)
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 2000);
      
      const response = await fetch(`${WS_BRIDGE_HTTP_URL}/services`, {
        signal: controller.signal,
      });
      clearTimeout(timeoutId);
      
      if (response.ok) {
        return await response.json();
      }
    } catch (error) {
      // Silently fail
      if (error instanceof Error && error.name !== 'AbortError') {
        console.warn('[WS] Failed to fetch services');
      }
    }
    return null;
  }

  static async fetchStats(): Promise<DailyStats | null> {
    try {
      const response = await fetch(`${WS_BRIDGE_HTTP_URL}/stats`);
      if (response.ok) {
        return await response.json();
      }
    } catch (error) {
      console.error('[WS] Failed to fetch stats:', error);
    }
    return null;
  }

  static async fetchPosition(): Promise<Position | null> {
    try {
      const response = await fetch(`${WS_BRIDGE_HTTP_URL}/position`);
      if (response.ok) {
        const data = await response.json();
        return data.status === 'NO_POSITION' ? null : data;
      }
    } catch (error) {
      console.error('[WS] Failed to fetch position:', error);
    }
    return null;
  }
}

// Export singleton instance
export const wsClient = new MFTWebSocket();
export default wsClient;
