// =============================================================================
// MFT Trading Dashboard - Direct Kite API Client
// =============================================================================
// This client connects directly to Zerodha Kite API for real-time data
// Used as a fallback when backend microservices are not running
// =============================================================================

import axios, { AxiosInstance } from 'axios';

// Kite API Configuration
const KITE_API_BASE = 'https://api.kite.trade';

// Instrument Tokens for major indices
export const INSTRUMENT_TOKENS = {
  NIFTY: 256265,
  BANKNIFTY: 260105,
  FINNIFTY: 257801,
  NIFTYBANK: 260105,
  INDIAVIX: 264969,
} as const;

// Types for Kite API responses
export interface KiteQuote {
  instrument_token: number;
  timestamp: string;
  last_trade_time: string;
  last_price: number;
  last_quantity: number;
  buy_quantity: number;
  sell_quantity: number;
  volume: number;
  average_price: number;
  oi: number;
  oi_day_high: number;
  oi_day_low: number;
  net_change: number;
  lower_circuit_limit: number;
  upper_circuit_limit: number;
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

export interface KitePosition {
  tradingsymbol: string;
  exchange: string;
  instrument_token: number;
  product: string;
  quantity: number;
  overnight_quantity: number;
  multiplier: number;
  average_price: number;
  close_price: number;
  last_price: number;
  value: number;
  pnl: number;
  m2m: number;
  unrealised: number;
  realised: number;
  buy_quantity: number;
  buy_price: number;
  buy_value: number;
  buy_m2m: number;
  sell_quantity: number;
  sell_price: number;
  sell_value: number;
  sell_m2m: number;
  day_buy_quantity: number;
  day_buy_price: number;
  day_buy_value: number;
  day_sell_quantity: number;
  day_sell_price: number;
  day_sell_value: number;
}

export interface KiteMargins {
  equity: {
    enabled: boolean;
    net: number;
    available: {
      adhoc_margin: number;
      cash: number;
      opening_balance: number;
      live_balance: number;
      collateral: number;
      intraday_payin: number;
    };
    utilised: {
      debits: number;
      exposure: number;
      m2m_realised: number;
      m2m_unrealised: number;
      option_premium: number;
      payout: number;
      span: number;
      holding_sales: number;
      turnover: number;
      liquid_collateral: number;
      stock_collateral: number;
    };
  };
}

export interface KiteOrder {
  order_id: string;
  parent_order_id: string | null;
  exchange_order_id: string | null;
  placed_by: string;
  variety: string;
  status: string;
  tradingsymbol: string;
  exchange: string;
  instrument_token: number;
  transaction_type: string;
  order_type: string;
  product: string;
  validity: string;
  price: number;
  quantity: number;
  trigger_price: number;
  average_price: number;
  pending_quantity: number;
  filled_quantity: number;
  disclosed_quantity: number;
  market_protection: number;
  order_timestamp: string;
  exchange_timestamp: string | null;
  status_message: string | null;
  tag: string | null;
}

export interface KiteInstrument {
  instrument_token: number;
  exchange_token: number;
  tradingsymbol: string;
  name: string;
  last_price: number;
  expiry: string;
  strike: number;
  tick_size: number;
  lot_size: number;
  instrument_type: string;
  segment: string;
  exchange: string;
}

export interface KiteOHLC {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  oi?: number;
}

// =============================================================================
// Kite API Client Class
// =============================================================================

export class KiteAPIClient {
  private client: AxiosInstance;
  private apiKey: string;
  private accessToken: string;

  constructor(apiKey: string, accessToken: string) {
    this.apiKey = apiKey;
    this.accessToken = accessToken;
    
    this.client = axios.create({
      baseURL: KITE_API_BASE,
      timeout: 10000,
      headers: {
        'X-Kite-Version': '3',
        'Authorization': `token ${apiKey}:${accessToken}`,
        'Content-Type': 'application/x-www-form-urlencoded',
      },
    });
  }

  // Update access token (for daily refresh)
  setAccessToken(accessToken: string): void {
    this.accessToken = accessToken;
    this.client.defaults.headers['Authorization'] = `token ${this.apiKey}:${accessToken}`;
  }

  // ---------------------------------------------------------------------------
  // Market Data APIs
  // ---------------------------------------------------------------------------

  /**
   * Get quote for instruments
   */
  async getQuote(instruments: string[]): Promise<Record<string, KiteQuote>> {
    const params = instruments.map(i => `i=${i}`).join('&');
    const response = await this.client.get(`/quote?${params}`);
    return response.data.data;
  }

  /**
   * Get LTP for instruments
   */
  async getLTP(instruments: string[]): Promise<Record<string, { instrument_token: number; last_price: number }>> {
    const params = instruments.map(i => `i=${i}`).join('&');
    const response = await this.client.get(`/quote/ltp?${params}`);
    return response.data.data;
  }

  /**
   * Get OHLC for instruments
   */
  async getOHLC(instruments: string[]): Promise<Record<string, any>> {
    const params = instruments.map(i => `i=${i}`).join('&');
    const response = await this.client.get(`/quote/ohlc?${params}`);
    return response.data.data;
  }

  /**
   * Get historical candles
   */
  async getHistoricalData(
    instrumentToken: number,
    interval: string,
    from: Date,
    to: Date,
    continuous: boolean = false,
    oi: boolean = true
  ): Promise<KiteOHLC[]> {
    const fromStr = from.toISOString().split('T')[0] + '+' + from.toTimeString().split(' ')[0];
    const toStr = to.toISOString().split('T')[0] + '+' + to.toTimeString().split(' ')[0];
    
    const response = await this.client.get(
      `/instruments/historical/${instrumentToken}/${interval}`,
      {
        params: {
          from: fromStr,
          to: toStr,
          continuous,
          oi,
        },
      }
    );
    
    const candles = response.data.data.candles || [];
    return candles.map((c: any[]) => ({
      date: c[0],
      open: c[1],
      high: c[2],
      low: c[3],
      close: c[4],
      volume: c[5],
      oi: c[6],
    }));
  }

  // ---------------------------------------------------------------------------
  // Position & Order APIs
  // ---------------------------------------------------------------------------

  /**
   * Get positions
   */
  async getPositions(): Promise<{ net: KitePosition[]; day: KitePosition[] }> {
    const response = await this.client.get('/portfolio/positions');
    return response.data.data;
  }

  /**
   * Get holdings
   */
  async getHoldings(): Promise<any[]> {
    const response = await this.client.get('/portfolio/holdings');
    return response.data.data;
  }

  /**
   * Get orders
   */
  async getOrders(): Promise<KiteOrder[]> {
    const response = await this.client.get('/orders');
    return response.data.data;
  }

  /**
   * Get margins
   */
  async getMargins(): Promise<KiteMargins> {
    const response = await this.client.get('/user/margins');
    return response.data.data;
  }

  /**
   * Get profile
   */
  async getProfile(): Promise<any> {
    const response = await this.client.get('/user/profile');
    return response.data.data;
  }

  // ---------------------------------------------------------------------------
  // Instrument APIs
  // ---------------------------------------------------------------------------

  /**
   * Get all instruments
   */
  async getInstruments(exchange?: string): Promise<KiteInstrument[]> {
    const url = exchange ? `/instruments/${exchange}` : '/instruments';
    const response = await this.client.get(url);
    // Parse CSV response
    const lines = response.data.split('\n');
    const headers = lines[0].split(',');
    
    return lines.slice(1).filter((line: string) => line.trim()).map((line: string) => {
      const values = line.split(',');
      const instrument: any = {};
      headers.forEach((header: string, index: number) => {
        const value = values[index];
        if (['instrument_token', 'exchange_token', 'strike', 'lot_size'].includes(header)) {
          instrument[header] = parseInt(value) || 0;
        } else if (['last_price', 'tick_size'].includes(header)) {
          instrument[header] = parseFloat(value) || 0;
        } else {
          instrument[header] = value;
        }
      });
      return instrument as KiteInstrument;
    });
  }

  /**
   * Get NFO instruments (options)
   */
  async getNFOInstruments(): Promise<KiteInstrument[]> {
    return this.getInstruments('NFO');
  }

  /**
   * Get option chain for an underlying
   */
  async getOptionChain(
    underlying: string,
    expiry?: string
  ): Promise<{ calls: KiteInstrument[]; puts: KiteInstrument[] }> {
    const instruments = await this.getNFOInstruments();
    
    // Filter for the underlying
    const options = instruments.filter(i => 
      i.name === underlying && 
      (i.instrument_type === 'CE' || i.instrument_type === 'PE') &&
      (!expiry || i.expiry === expiry)
    );
    
    return {
      calls: options.filter(i => i.instrument_type === 'CE').sort((a, b) => a.strike - b.strike),
      puts: options.filter(i => i.instrument_type === 'PE').sort((a, b) => a.strike - b.strike),
    };
  }

  // ---------------------------------------------------------------------------
  // WebSocket URL Generator
  // ---------------------------------------------------------------------------

  /**
   * Get WebSocket URL for streaming data
   */
  getWebSocketURL(): string {
    return `wss://ws.kite.trade?api_key=${this.apiKey}&access_token=${this.accessToken}`;
  }
}

// =============================================================================
// Singleton Instance (initialized from environment or config)
// =============================================================================

let kiteClient: KiteAPIClient | null = null;

export function getKiteClient(): KiteAPIClient | null {
  return kiteClient;
}

export function initializeKiteClient(apiKey: string, accessToken: string): KiteAPIClient {
  kiteClient = new KiteAPIClient(apiKey, accessToken);
  return kiteClient;
}

// =============================================================================
// API Route Helpers (for Next.js API routes)
// =============================================================================

export async function fetchQuoteFromKite(
  apiKey: string,
  accessToken: string,
  instruments: string[]
): Promise<Record<string, KiteQuote>> {
  const client = new KiteAPIClient(apiKey, accessToken);
  return client.getQuote(instruments);
}

export async function fetchHistoricalFromKite(
  apiKey: string,
  accessToken: string,
  instrumentToken: number,
  interval: string,
  from: Date,
  to: Date
): Promise<KiteOHLC[]> {
  const client = new KiteAPIClient(apiKey, accessToken);
  return client.getHistoricalData(instrumentToken, interval, from, to);
}

export default KiteAPIClient;

