// =============================================================================
// Kite Historical Data API Route
// =============================================================================
// Fetches historical OHLC data from Zerodha Kite API
// =============================================================================

import { NextRequest, NextResponse } from 'next/server';

const KITE_API_KEY = process.env.KITE_API_KEY || 'qjjleu76hhq1nfqg';
const KITE_ACCESS_TOKEN = process.env.KITE_ACCESS_TOKEN || '';

export async function GET(request: NextRequest) {
  const searchParams = request.nextUrl.searchParams;
  const instrumentToken = searchParams.get('token') || '256265';
  const interval = searchParams.get('interval') || '5minute';
  const days = parseInt(searchParams.get('days') || '5');
  
  try {
    const to = new Date();
    const from = new Date();
    from.setDate(from.getDate() - days);
    
    // Format dates for Kite API
    const fromStr = formatDateForKite(from);
    const toStr = formatDateForKite(to);
    
    // Check if we have valid credentials
    if (!KITE_ACCESS_TOKEN) {
      return NextResponse.json({
        error: 'No access token configured',
        mock: true,
        data: {
          candles: generateMockCandles(interval, days),
        },
      });
    }
    
    // Fetch from Kite API
    const url = `https://api.kite.trade/instruments/historical/${instrumentToken}/${interval}?from=${fromStr}&to=${toStr}&oi=1`;
    
    const response = await fetch(url, {
      headers: {
        'X-Kite-Version': '3',
        'Authorization': `token ${KITE_API_KEY}:${KITE_ACCESS_TOKEN}`,
      },
    });
    
    if (!response.ok) {
      const errorText = await response.text();
      console.error('Kite Historical API error:', errorText);
      
      return NextResponse.json({
        error: 'Kite API error',
        status: response.status,
        mock: true,
        data: {
          candles: generateMockCandles(interval, days),
        },
      });
    }
    
    const data = await response.json();
    
    // Transform candles to our format
    const candles = (data.data?.candles || []).map((c: any[]) => ({
      timestamp: c[0],
      open: c[1],
      high: c[2],
      low: c[3],
      close: c[4],
      volume: c[5],
      oi: c[6] || 0,
    }));
    
    return NextResponse.json({
      status: 'success',
      mock: false,
      data: {
        candles,
        instrument_token: instrumentToken,
        interval,
        from: fromStr,
        to: toStr,
      },
    });
    
  } catch (error) {
    console.error('Historical fetch error:', error);
    return NextResponse.json({
      error: 'Failed to fetch historical data',
      message: String(error),
      mock: true,
      data: {
        candles: generateMockCandles(interval, days),
      },
    });
  }
}

function formatDateForKite(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  const hours = String(date.getHours()).padStart(2, '0');
  const minutes = String(date.getMinutes()).padStart(2, '0');
  const seconds = String(date.getSeconds()).padStart(2, '0');
  return `${year}-${month}-${day}+${hours}:${minutes}:${seconds}`;
}

function generateMockCandles(interval: string, days: number): any[] {
  const candles: any[] = [];
  const now = new Date();
  
  // Calculate number of candles based on interval
  let intervalMinutes = 5;
  if (interval === '1minute' || interval === 'minute') intervalMinutes = 1;
  if (interval === '3minute') intervalMinutes = 3;
  if (interval === '5minute') intervalMinutes = 5;
  if (interval === '15minute') intervalMinutes = 15;
  if (interval === '30minute') intervalMinutes = 30;
  if (interval === '60minute' || interval === 'hour') intervalMinutes = 60;
  if (interval === 'day') intervalMinutes = 60 * 24;
  
  const tradingMinutesPerDay = 375; // 9:15 AM to 3:30 PM
  const totalCandles = Math.floor((tradingMinutesPerDay * days) / intervalMinutes);
  
  let basePrice = 24500;
  const volatility = 0.002; // 0.2% volatility per candle
  
  for (let i = totalCandles; i >= 0; i--) {
    const candleTime = new Date(now);
    candleTime.setMinutes(candleTime.getMinutes() - (i * intervalMinutes));
    
    // Skip non-trading hours
    const hour = candleTime.getHours();
    const minute = candleTime.getMinutes();
    const timeInMinutes = hour * 60 + minute;
    
    // Trading hours: 9:15 AM (555) to 3:30 PM (930)
    if (timeInMinutes < 555 || timeInMinutes > 930) continue;
    
    // Generate OHLC
    const change = (Math.random() - 0.5) * 2 * volatility * basePrice;
    const open = basePrice;
    const close = basePrice + change;
    const high = Math.max(open, close) + Math.random() * Math.abs(change) * 0.5;
    const low = Math.min(open, close) - Math.random() * Math.abs(change) * 0.5;
    
    candles.push({
      timestamp: candleTime.toISOString(),
      open,
      high,
      low,
      close,
      volume: Math.floor(Math.random() * 500000) + 100000,
      oi: Math.floor(Math.random() * 1000000) + 5000000,
    });
    
    basePrice = close;
  }
  
  return candles;
}

