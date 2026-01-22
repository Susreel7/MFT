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
    
    // Services not available
    return NextResponse.json({
      status: 'error',
      message: 'Backend services not available. Ensure Docker services are running.',
      mock: true,
      data: {},
    });
    
  } catch (error) {
    return NextResponse.json({
      status: 'error',
      message: `Service error: ${error}`,
      mock: true,
      data: {},
    });
  }
}
