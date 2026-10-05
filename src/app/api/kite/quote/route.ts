// =============================================================================
// Kite Quote API Route
// =============================================================================
// Fetches real-time quotes from LOCAL backend services (not external API)
// For HFT: Data flows via WebSocket -> Redis -> Feature Engine
// =============================================================================

import { NextRequest, NextResponse } from 'next/server';

// Local backend service URLs
const FEATURE_ENGINE_URL = process.env.FEATURE_ENGINE_URL || 'http://localhost:8003';
const GATEWAY_URL = process.env.GATEWAY_URL || 'http://localhost:8001';

// Token to symbol mapping
const TOKEN_MAP: Record<number, string> = {
  256265: 'NSE:NIFTY 50',
  260105: 'NSE:NIFTY BANK',
  257801: 'NSE:NIFTY FIN SERVICE',
  264969: 'NSE:INDIA VIX',
};

const SYMBOL_TO_TOKEN: Record<string, number> = {
  'NSE:NIFTY 50': 256265,
  'NSE:NIFTY BANK': 260105,
  'NSE:NIFTY FIN SERVICE': 257801,
  'NSE:INDIA VIX': 264969,
  'NIFTY': 256265,
  'BANKNIFTY': 260105,
  'FINNIFTY': 257801,
  'INDIAVIX': 264969,
};

export async function GET(request: NextRequest) {
  const searchParams = request.nextUrl.searchParams;
  const instruments = searchParams.getAll('i');
  
  if (instruments.length === 0) {
    instruments.push('NSE:NIFTY 50');
  }
  
  try {
    // Fetch from local Feature Engine (has real-time data from WebSocket)
    const response = await fetch(`${FEATURE_ENGINE_URL}/features/current`, {
      signal: AbortSignal.timeout(500), // 500ms timeout for local service
    });
    
    if (response.ok) {
      const featuresData = await response.json();
      const data: Record<string, any> = {};
      
      // Map features to quote format
      instruments.forEach(instrument => {
        const token = SYMBOL_TO_TOKEN[instrument] || SYMBOL_TO_TOKEN[instrument.replace('NSE:', '')];
        // Features can be keyed by string token
        const features = featuresData.data?.[String(token)] || featuresData.data?.[token] || featuresData[token];
        
        if (features && features.is_valid !== false) {
          // Feature engine uses spot_price, vwap, etc.
          const spotPrice = features.spot_price || features.last_price || features.close || 0;
          const previousClose = features.close || spotPrice;
          const change = spotPrice - previousClose;
          
          data[instrument] = {
            instrument_token: features.instrument_token || token,
            timestamp: features.timestamp_ns 
              ? new Date(features.timestamp_ns / 1000000).toISOString() 
              : (features.timestamp || new Date().toISOString()),
            last_price: spotPrice,
            last_quantity: features.last_quantity || 0,
            volume: features.volume || 0,
            oi: features.open_interest || features.oi || 0,
            net_change: change,
            ohlc: {
              open: features.open || spotPrice,
              high: features.high || spotPrice * (1 + (features.day_range_pct || 0.01)),
              low: features.low || spotPrice * (1 - (features.day_range_pct || 0.01)),
              close: previousClose,
            },
            depth: features.depth || { buy: [], sell: [] },
            // Extra feature data for display
            vwap: features.vwap,
            atm_iv: features.atm_iv,
            pcr_oi: features.pcr_oi,
          };
        }
      });
      
      if (Object.keys(data).length > 0) {
        return NextResponse.json({
          status: 'success',
          source: 'feature-engine',
          mock: false,
          data,
        });
      }
    }
    
    // Fallback: Try Gateway stats
    const gwResponse = await fetch(`${GATEWAY_URL}/stats`, {
      signal: AbortSignal.timeout(500),
    });
    
    if (gwResponse.ok) {
      return NextResponse.json({
        status: 'success',
        source: 'gateway',
        mock: false,
        message: 'Use WebSocket for real-time data',
        data: {},
      });
    }
    
    // Services not available - return realistic demo data
    const mockData = generateMockQuotes(instruments);
    return NextResponse.json({
      status: 'success',
      message: 'Demo mode active. Using simulated market data.',
      mock: true,
      data: mockData,
    });
    
  } catch (error) {
    const mockData = generateMockQuotes(instruments);
    return NextResponse.json({
      status: 'success',
      message: `Demo mode active (simulated): ${error}`,
      mock: true,
      data: mockData,
    });
  }
}

function generateMockQuotes(instruments: string[]): Record<string, any> {
  const baseQuotes: Record<string, any> = {
    'NSE:NIFTY 50': {
      instrument_token: 256265,
      last_price: 24532.5,
      volume: 18542100,
      oi: 12543000,
      net_change: 145.2,
      ohlc: { open: 24420.0, high: 24580.0, low: 24395.0, close: 24387.3 },
      vwap: 24510.2,
      atm_iv: 14.2,
      pcr_oi: 1.15,
    },
    'NSE:NIFTY BANK': {
      instrument_token: 260105,
      last_price: 51820.75,
      volume: 12340500,
      oi: 8920000,
      net_change: 340.5,
      ohlc: { open: 51520.0, high: 51950.0, low: 51480.0, close: 51480.25 },
      vwap: 51780.0,
      atm_iv: 16.8,
      pcr_oi: 0.95,
    },
    'NSE:NIFTY FIN SERVICE': {
      instrument_token: 257801,
      last_price: 23410.2,
      volume: 5420000,
      oi: 4210000,
      net_change: 85.6,
      ohlc: { open: 23350.0, high: 23460.0, low: 23320.0, close: 23324.6 },
      vwap: 23395.0,
      atm_iv: 15.1,
      pcr_oi: 1.02,
    },
    'NSE:INDIA VIX': {
      instrument_token: 264969,
      last_price: 13.85,
      volume: 0,
      oi: 0,
      net_change: -0.42,
      ohlc: { open: 14.2, high: 14.5, low: 13.6, close: 14.27 },
      vwap: 13.9,
      atm_iv: 13.85,
      pcr_oi: 1.0,
    },
  };

  const result: Record<string, any> = {};
  instruments.forEach((inst) => {
    const key = inst.startsWith('NSE:') ? inst : `NSE:${inst}`;
    const mapped = baseQuotes[key] || baseQuotes[inst] || {
      instrument_token: 256265,
      last_price: 24500,
      volume: 1000000,
      oi: 5000000,
      net_change: 25.0,
      ohlc: { open: 24480, high: 24550, low: 24450, close: 24475 },
    };

    // Small random jitter for live tick sensation
    const jitter = (Math.random() - 0.5) * 2;
    const finalPrice = Math.round((mapped.last_price + jitter) * 20) / 20;

    result[inst] = {
      ...mapped,
      last_price: finalPrice,
      last_quantity: 50,
      timestamp: new Date().toISOString(),
      depth: {
        buy: [
          { price: finalPrice - 0.05, quantity: 1500, orders: 12 },
          { price: finalPrice - 0.1, quantity: 2400, orders: 18 },
          { price: finalPrice - 0.15, quantity: 3800, orders: 25 },
          { price: finalPrice - 0.2, quantity: 5100, orders: 34 },
          { price: finalPrice - 0.25, quantity: 7200, orders: 48 },
        ],
        sell: [
          { price: finalPrice + 0.05, quantity: 1200, orders: 9 },
          { price: finalPrice + 0.1, quantity: 2100, orders: 15 },
          { price: finalPrice + 0.15, quantity: 3500, orders: 22 },
          { price: finalPrice + 0.2, quantity: 4900, orders: 31 },
          { price: finalPrice + 0.25, quantity: 6800, orders: 42 },
        ],
      },
    };
  });

  return result;
}
