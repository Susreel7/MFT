// =============================================================================
// Kite Positions API Route
// =============================================================================
// Fetches positions from Zerodha Kite API
// =============================================================================

import { NextRequest, NextResponse } from 'next/server';

const KITE_API_KEY = process.env.KITE_API_KEY || 'qjjleu76hhq1nfqg';
const KITE_ACCESS_TOKEN = process.env.KITE_ACCESS_TOKEN || '';

export async function GET(request: NextRequest) {
  try {
    // Check if we have valid credentials
    if (!KITE_ACCESS_TOKEN) {
      return NextResponse.json({
        message: 'Demo mode active. Showing simulated positions.',
        mock: true,
        data: {
          net: [
            {
              tradingsymbol: 'NIFTY26OCT24500CE',
              exchange: 'NFO',
              instrument_token: 1024500,
              product: 'MIS',
              quantity: 50,
              overnight_quantity: 0,
              multiplier: 1,
              average_price: 132.5,
              close_price: 125.0,
              last_price: 148.2,
              value: 7410,
              pnl: 785.0,
              m2m: 1160.0,
              unrealised: 785.0,
              realised: 0,
              buy_quantity: 50,
              buy_price: 132.5,
              buy_value: 6625,
              sell_quantity: 0,
              sell_price: 0,
              sell_value: 0,
            },
            {
              tradingsymbol: 'NIFTY26OCT24400PE',
              exchange: 'NFO',
              instrument_token: 2024400,
              product: 'MIS',
              quantity: -50,
              overnight_quantity: 0,
              multiplier: 1,
              average_price: 94.0,
              close_price: 98.0,
              last_price: 81.5,
              value: -4075,
              pnl: 625.0,
              m2m: 825.0,
              unrealised: 625.0,
              realised: 0,
              buy_quantity: 0,
              buy_price: 0,
              buy_value: 0,
              sell_quantity: 50,
              sell_price: 94.0,
              sell_value: 4700,
            },
          ],
          day: [],
        },
      });
    }
    
    // Fetch positions from Kite API
    const response = await fetch('https://api.kite.trade/portfolio/positions', {
      headers: {
        'X-Kite-Version': '3',
        'Authorization': `token ${KITE_API_KEY}:${KITE_ACCESS_TOKEN}`,
      },
    });
    
    if (!response.ok) {
      const errorText = await response.text();
      console.error('Kite Positions API error:', errorText);
      
      return NextResponse.json({
        error: 'Kite API error',
        status: response.status,
        mock: true,
        data: {
          net: [],
          day: [],
        },
      });
    }
    
    const data = await response.json();
    
    return NextResponse.json({
      status: 'success',
      mock: false,
      data: data.data,
    });
    
  } catch (error) {
    console.error('Positions fetch error:', error);
    return NextResponse.json({
      error: 'Failed to fetch positions',
      message: String(error),
      mock: true,
      data: {
        net: [],
        day: [],
      },
    });
  }
}

