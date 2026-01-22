// =============================================================================
// Kite Instruments API Route
// =============================================================================
// Fetches option chain and instrument data from Zerodha Kite API
// =============================================================================

import { NextRequest, NextResponse } from 'next/server';

const KITE_API_KEY = process.env.KITE_API_KEY || 'qjjleu76hhq1nfqg';
const KITE_ACCESS_TOKEN = process.env.KITE_ACCESS_TOKEN || '';

// Cache instruments data (refreshed once a day)
let instrumentsCache: {
  data: any[];
  timestamp: number;
} | null = null;

const CACHE_DURATION = 24 * 60 * 60 * 1000; // 24 hours

export async function GET(request: NextRequest) {
  const searchParams = request.nextUrl.searchParams;
  const exchange = searchParams.get('exchange') || 'NFO';
  const underlying = searchParams.get('underlying') || 'NIFTY';
  const expiry = searchParams.get('expiry') || '';
  const spotPrice = parseFloat(searchParams.get('spot') || '24500');
  const strikes = parseInt(searchParams.get('strikes') || '10');
  
  try {
    // Check cache
    const now = Date.now();
    if (instrumentsCache && (now - instrumentsCache.timestamp) < CACHE_DURATION) {
      const optionChain = buildOptionChain(instrumentsCache.data, underlying, expiry, spotPrice, strikes);
      return NextResponse.json({
        status: 'success',
        mock: false,
        cached: true,
        data: optionChain,
      });
    }
    
    // Check if we have valid credentials
    if (!KITE_ACCESS_TOKEN) {
      return NextResponse.json({
        error: 'No access token configured',
        mock: true,
        data: generateMockOptionChain(underlying, spotPrice, strikes, expiry),
      });
    }
    
    // Fetch instruments from Kite API
    const response = await fetch(`https://api.kite.trade/instruments/${exchange}`, {
      headers: {
        'X-Kite-Version': '3',
        'Authorization': `token ${KITE_API_KEY}:${KITE_ACCESS_TOKEN}`,
      },
    });
    
    if (!response.ok) {
      console.error('Kite Instruments API error:', response.status);
      return NextResponse.json({
        error: 'Kite API error',
        mock: true,
        data: generateMockOptionChain(underlying, spotPrice, strikes, expiry),
      });
    }
    
    // Parse CSV response
    const csvData = await response.text();
    const instruments = parseInstrumentsCSV(csvData);
    
    // Update cache
    instrumentsCache = {
      data: instruments,
      timestamp: now,
    };
    
    // Build option chain
    const optionChain = buildOptionChain(instruments, underlying, expiry, spotPrice, strikes);
    
    return NextResponse.json({
      status: 'success',
      mock: false,
      data: optionChain,
    });
    
  } catch (error) {
    console.error('Instruments fetch error:', error);
    return NextResponse.json({
      error: 'Failed to fetch instruments',
      message: String(error),
      mock: true,
      data: generateMockOptionChain(underlying, spotPrice, strikes, expiry),
    });
  }
}

function parseInstrumentsCSV(csv: string): any[] {
  const lines = csv.trim().split('\n');
  const headers = lines[0].split(',');
  
  return lines.slice(1).map(line => {
    const values = line.split(',');
    const instrument: any = {};
    
    headers.forEach((header, index) => {
      const value = values[index];
      if (['instrument_token', 'exchange_token', 'strike', 'lot_size'].includes(header)) {
        instrument[header] = parseInt(value) || 0;
      } else if (['last_price', 'tick_size'].includes(header)) {
        instrument[header] = parseFloat(value) || 0;
      } else {
        instrument[header] = value;
      }
    });
    
    return instrument;
  });
}

function buildOptionChain(
  instruments: any[],
  underlying: string,
  expiry: string,
  spotPrice: number,
  strikes: number
): any {
  // Filter for the underlying
  const options = instruments.filter(i => 
    i.name === underlying && 
    (i.instrument_type === 'CE' || i.instrument_type === 'PE')
  );
  
  // Get unique expiries
  const expiries = Array.from(new Set(options.map(o => o.expiry))).sort();
  
  // Use provided expiry or nearest one
  const targetExpiry = expiry || expiries[0];
  
  // Filter by expiry
  const expiryOptions = options.filter(o => o.expiry === targetExpiry);
  
  // Get strikes around spot price
  const allStrikes = Array.from(new Set(expiryOptions.map(o => o.strike))).sort((a, b) => a - b);
  const atmStrike = allStrikes.reduce((prev, curr) => 
    Math.abs(curr - spotPrice) < Math.abs(prev - spotPrice) ? curr : prev
  );
  const atmIndex = allStrikes.indexOf(atmStrike);
  
  const startIndex = Math.max(0, atmIndex - strikes);
  const endIndex = Math.min(allStrikes.length - 1, atmIndex + strikes);
  const selectedStrikes = allStrikes.slice(startIndex, endIndex + 1);
  
  // Build option chain
  const chain = selectedStrikes.map(strike => {
    const ce = expiryOptions.find(o => o.strike === strike && o.instrument_type === 'CE');
    const pe = expiryOptions.find(o => o.strike === strike && o.instrument_type === 'PE');
    
    return {
      strike,
      ce: ce ? {
        token: ce.instrument_token,
        tradingsymbol: ce.tradingsymbol,
        ltp: ce.last_price || calculateOptionPrice(spotPrice, strike, 'CE'),
        oi: 0, // Will be fetched separately
        volume: 0,
        change: 0,
        iv: calculateIV(spotPrice, strike, 'CE'),
        delta: calculateDelta(spotPrice, strike, 'CE'),
        gamma: 0.001,
        theta: -5,
        vega: 0.1,
      } : null,
      pe: pe ? {
        token: pe.instrument_token,
        tradingsymbol: pe.tradingsymbol,
        ltp: pe.last_price || calculateOptionPrice(spotPrice, strike, 'PE'),
        oi: 0,
        volume: 0,
        change: 0,
        iv: calculateIV(spotPrice, strike, 'PE'),
        delta: calculateDelta(spotPrice, strike, 'PE'),
        gamma: 0.001,
        theta: -5,
        vega: 0.1,
      } : null,
    };
  });
  
  return {
    underlying,
    spotPrice,
    expiry: targetExpiry,
    expiries,
    atmStrike,
    chain,
  };
}

function generateMockOptionChain(underlying: string, spotPrice: number, strikes: number, expiry: string): any {
  // Generate mock expiries
  const now = new Date();
  const expiries: string[] = [];
  for (let i = 0; i < 8; i++) {
    const d = new Date(now);
    d.setDate(d.getDate() + (i * 7)); // Weekly expiries
    // Find next Thursday
    while (d.getDay() !== 4) d.setDate(d.getDate() + 1);
    expiries.push(d.toISOString().split('T')[0]);
  }
  
  const targetExpiry = expiry || expiries[0];
  const atmStrike = Math.round(spotPrice / 50) * 50;
  
  const chain = [];
  for (let i = -strikes; i <= strikes; i++) {
    const strike = atmStrike + (i * 50);
    const isATM = strike === atmStrike;
    const isITM_CE = strike < spotPrice;
    const isITM_PE = strike > spotPrice;
    
    chain.push({
      strike,
      ce: {
        token: 1000000 + strike,
        tradingsymbol: `${underlying}${targetExpiry.replace(/-/g, '')}${strike}CE`,
        ltp: calculateOptionPrice(spotPrice, strike, 'CE'),
        oi: Math.floor(Math.random() * 5000000) + 100000,
        volume: Math.floor(Math.random() * 500000) + 10000,
        change: (Math.random() - 0.5) * 20,
        iv: calculateIV(spotPrice, strike, 'CE'),
        delta: calculateDelta(spotPrice, strike, 'CE'),
        gamma: 0.001 + Math.random() * 0.002,
        theta: -5 - Math.random() * 10,
        vega: 0.1 + Math.random() * 0.1,
      },
      pe: {
        token: 2000000 + strike,
        tradingsymbol: `${underlying}${targetExpiry.replace(/-/g, '')}${strike}PE`,
        ltp: calculateOptionPrice(spotPrice, strike, 'PE'),
        oi: Math.floor(Math.random() * 5000000) + 100000,
        volume: Math.floor(Math.random() * 500000) + 10000,
        change: (Math.random() - 0.5) * 20,
        iv: calculateIV(spotPrice, strike, 'PE'),
        delta: calculateDelta(spotPrice, strike, 'PE'),
        gamma: 0.001 + Math.random() * 0.002,
        theta: -5 - Math.random() * 10,
        vega: 0.1 + Math.random() * 0.1,
      },
    });
  }
  
  return {
    underlying,
    spotPrice,
    expiry: targetExpiry,
    expiries,
    atmStrike,
    chain,
  };
}

function calculateOptionPrice(spot: number, strike: number, type: string): number {
  const diff = type === 'CE' ? spot - strike : strike - spot;
  const intrinsic = Math.max(0, diff);
  const extrinsic = Math.max(20, 200 - Math.abs(diff) * 0.5) + Math.random() * 10;
  return Math.round((intrinsic + extrinsic) * 20) / 20;
}

function calculateIV(spot: number, strike: number, type: string): number {
  const moneyness = Math.abs(spot - strike) / spot;
  const baseIV = 15 + moneyness * 50;
  return Math.round((baseIV + Math.random() * 3) * 10) / 10;
}

function calculateDelta(spot: number, strike: number, type: string): number {
  const diff = (spot - strike) / spot;
  if (type === 'CE') {
    return Math.max(0.05, Math.min(0.95, 0.5 + diff * 2));
  } else {
    return Math.max(-0.95, Math.min(-0.05, -0.5 + diff * 2));
  }
}

