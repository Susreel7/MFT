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
        error: 'No access token configured',
        mock: true,
        data: {
          net: [],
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

