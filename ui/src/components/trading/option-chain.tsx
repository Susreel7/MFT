'use client';

import { useState, useEffect, useMemo } from 'react';
import { cn, formatCurrency } from '@/lib/utils';
import { Loader2, Wifi, WifiOff } from 'lucide-react';

interface OptionStrike {
  strike: number;
  ceOi: number;
  ceVolume: number;
  ceLtp: number;
  ceChange: number;
  ceIv: number;
  ceDelta?: number;
  peLtp: number;
  peChange: number;
  peOi: number;
  peVolume: number;
  peIv: number;
  peDelta?: number;
}

interface OptionChainData {
  underlying: string;
  spotPrice: number;
  expiry: string;
  expiries: string[];
  atmStrike: number;
  chain: Array<{
    strike: number;
    ce?: {
      token: number;
      tradingsymbol: string;
      ltp: number;
      oi: number;
      volume: number;
      change: number;
      iv: number;
      delta?: number;
    };
    pe?: {
      token: number;
      tradingsymbol: string;
      ltp: number;
      oi: number;
      volume: number;
      change: number;
      iv: number;
      delta?: number;
    };
  }>;
}

interface OptionChainProps {
  symbol?: string;
  spotPrice?: number;
  expiry?: string;
  data?: OptionChainData;
  isLoading?: boolean;
  isMock?: boolean;
  onStrikeSelect?: (strike: number, type: 'CE' | 'PE') => void;
}

// Generate sample option chain data for fallback
function generateSampleData(spotPrice: number): OptionStrike[] {
  const strikes: OptionStrike[] = [];
  const baseStrike = Math.round(spotPrice / 50) * 50;

  for (let i = -10; i <= 10; i++) {
    const strike = baseStrike + i * 50;
    const moneyness = (spotPrice - strike) / spotPrice;
    const baseIv = 14 + Math.abs(moneyness) * 50 + Math.random() * 2;

    strikes.push({
      strike,
      ceOi: Math.floor(Math.random() * 500000) + 100000,
      ceVolume: Math.floor(Math.random() * 50000) + 5000,
      ceLtp: Math.max(5, spotPrice - strike + Math.random() * 50),
      ceChange: (Math.random() - 0.5) * 20,
      ceIv: baseIv + Math.random() * 2,
      peLtp: Math.max(5, strike - spotPrice + Math.random() * 50),
      peChange: (Math.random() - 0.5) * 20,
      peOi: Math.floor(Math.random() * 500000) + 100000,
      peVolume: Math.floor(Math.random() * 50000) + 5000,
      peIv: baseIv + Math.random() * 2,
    });
  }

  return strikes;
}

export function OptionChain({
  symbol = 'NIFTY',
  spotPrice = 24500,
  expiry = '30-Jan-2026',
  data,
  isLoading = false,
  isMock = true,
  onStrikeSelect,
}: OptionChainProps) {
  const [selectedStrike, setSelectedStrike] = useState<{ strike: number; type: 'CE' | 'PE' } | null>(null);
  const [flashCells, setFlashCells] = useState<Set<string>>(new Set());

  // Convert API data to display format
  const strikes = useMemo<OptionStrike[]>(() => {
    if (data?.chain) {
      return data.chain.map(row => ({
        strike: row.strike,
        ceOi: row.ce?.oi || 0,
        ceVolume: row.ce?.volume || 0,
        ceLtp: row.ce?.ltp || 0,
        ceChange: row.ce?.change || 0,
        ceIv: row.ce?.iv || 0,
        ceDelta: row.ce?.delta,
        peLtp: row.pe?.ltp || 0,
        peChange: row.pe?.change || 0,
        peOi: row.pe?.oi || 0,
        peVolume: row.pe?.volume || 0,
        peIv: row.pe?.iv || 0,
        peDelta: row.pe?.delta,
      }));
    }
    return generateSampleData(spotPrice);
  }, [data, spotPrice]);

  // Flash cells on data update (only for live data)
  useEffect(() => {
    if (!isMock && strikes.length > 0) {
      const flashSet = new Set<string>();
      const randomStrike = strikes[Math.floor(Math.random() * strikes.length)];
      if (randomStrike) {
        if (Math.random() > 0.5) flashSet.add(`${randomStrike.strike}-ce`);
        else flashSet.add(`${randomStrike.strike}-pe`);
      }
      setFlashCells(flashSet);
      setTimeout(() => setFlashCells(new Set()), 300);
    }
  }, [strikes, isMock]);

  const handleStrikeClick = (strike: number, type: 'CE' | 'PE') => {
    setSelectedStrike({ strike, type });
    onStrikeSelect?.(strike, type);
  };

  const atmStrike = data?.atmStrike || Math.round(spotPrice / 50) * 50;
  const displayExpiry = data?.expiry || expiry;

  const formatOI = (oi: number) => {
    if (oi >= 100000) return `${(oi / 100000).toFixed(1)}L`;
    if (oi >= 1000) return `${(oi / 1000).toFixed(1)}K`;
    return oi.toString();
  };

  // Calculate max OI for highlighting
  const maxCEOI = Math.max(...strikes.map(s => s.ceOi));
  const maxPEOI = Math.max(...strikes.map(s => s.peOi));

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-border flex items-center justify-between bg-muted/30">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="font-semibold">{symbol} Option Chain</h3>
            {isMock ? (
              <span className="flex items-center gap-1 text-xs bg-yellow-500/10 text-yellow-500 px-2 py-0.5 rounded">
                <WifiOff className="w-3 h-3" />
                DEMO
              </span>
            ) : (
              <span className="flex items-center gap-1 text-xs bg-green-500/10 text-green-500 px-2 py-0.5 rounded">
                <Wifi className="w-3 h-3" />
                LIVE
              </span>
            )}
          </div>
          <p className="text-xs text-muted-foreground">Expiry: {displayExpiry}</p>
        </div>
        <div className="text-right">
          <p className="text-sm text-muted-foreground">Spot</p>
          <p className="font-bold font-mono">{formatCurrency(data?.spotPrice || spotPrice)}</p>
        </div>
      </div>

      {/* Loading State */}
      {isLoading && (
        <div className="flex items-center justify-center py-8">
          <Loader2 className="w-6 h-6 animate-spin text-muted-foreground" />
          <span className="ml-2 text-muted-foreground">Loading option chain...</span>
        </div>
      )}

      {/* Table */}
      {!isLoading && (
        <div className="overflow-x-auto max-h-[400px] overflow-y-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-card z-10">
              <tr className="border-b border-border">
                {/* Call Side Headers */}
                <th className="px-2 py-2 text-left text-xs text-green-500 font-medium">OI</th>
                <th className="px-2 py-2 text-left text-xs text-green-500 font-medium">Vol</th>
                <th className="px-2 py-2 text-left text-xs text-green-500 font-medium">IV</th>
                <th className="px-2 py-2 text-right text-xs text-green-500 font-medium">Chg</th>
                <th className="px-2 py-2 text-right text-xs text-green-500 font-medium">CE LTP</th>
                {/* Strike */}
                <th className="px-3 py-2 text-center text-xs font-bold bg-muted">STRIKE</th>
                {/* Put Side Headers */}
                <th className="px-2 py-2 text-left text-xs text-red-500 font-medium">PE LTP</th>
                <th className="px-2 py-2 text-left text-xs text-red-500 font-medium">Chg</th>
                <th className="px-2 py-2 text-right text-xs text-red-500 font-medium">IV</th>
                <th className="px-2 py-2 text-right text-xs text-red-500 font-medium">Vol</th>
                <th className="px-2 py-2 text-right text-xs text-red-500 font-medium">OI</th>
              </tr>
            </thead>
            <tbody>
              {strikes.map((row) => {
                const isATM = row.strike === atmStrike;
                const isITMCall = row.strike < spotPrice;
                const isITMPut = row.strike > spotPrice;
                const isCESelected = selectedStrike?.strike === row.strike && selectedStrike?.type === 'CE';
                const isPESelected = selectedStrike?.strike === row.strike && selectedStrike?.type === 'PE';
                const ceFlash = flashCells.has(`${row.strike}-ce`);
                const peFlash = flashCells.has(`${row.strike}-pe`);
                const isMaxCEOI = row.ceOi === maxCEOI && maxCEOI > 0;
                const isMaxPEOI = row.peOi === maxPEOI && maxPEOI > 0;

                return (
                  <tr
                    key={row.strike}
                    className={cn(
                      'border-b border-border/50 hover:bg-muted/30 transition-colors',
                      isATM && 'bg-primary/10 border-primary/30'
                    )}
                  >
                    {/* Call Side */}
                    <td
                      className={cn(
                        'px-2 py-1.5 font-mono text-xs cursor-pointer transition-all',
                        isITMCall && 'bg-green-500/10',
                        isCESelected && 'ring-1 ring-primary',
                        ceFlash && 'bg-green-500/30',
                        isMaxCEOI && 'font-bold text-blue-500'
                      )}
                      onClick={() => handleStrikeClick(row.strike, 'CE')}
                    >
                      {formatOI(row.ceOi)}
                    </td>
                    <td className={cn('px-2 py-1.5 font-mono text-xs', isITMCall && 'bg-green-500/10')}>
                      {formatOI(row.ceVolume)}
                    </td>
                    <td className={cn('px-2 py-1.5 font-mono text-xs', isITMCall && 'bg-green-500/10')}>
                      {row.ceIv.toFixed(1)}
                    </td>
                    <td
                      className={cn(
                        'px-2 py-1.5 font-mono text-xs text-right',
                        isITMCall && 'bg-green-500/10',
                        row.ceChange >= 0 ? 'text-green-500' : 'text-red-500'
                      )}
                    >
                      {row.ceChange >= 0 ? '+' : ''}{row.ceChange.toFixed(1)}
                    </td>
                    <td
                      className={cn(
                        'px-2 py-1.5 font-mono text-xs text-right font-bold cursor-pointer',
                        isITMCall && 'bg-green-500/10',
                        isCESelected && 'text-primary',
                        ceFlash && 'bg-green-500/30'
                      )}
                      onClick={() => handleStrikeClick(row.strike, 'CE')}
                    >
                      {row.ceLtp.toFixed(2)}
                    </td>

                    {/* Strike */}
                    <td
                      className={cn(
                        'px-3 py-1.5 text-center font-bold bg-muted/50',
                        isATM && 'bg-primary text-primary-foreground'
                      )}
                    >
                      {row.strike}
                    </td>

                    {/* Put Side */}
                    <td
                      className={cn(
                        'px-2 py-1.5 font-mono text-xs font-bold cursor-pointer',
                        isITMPut && 'bg-red-500/10',
                        isPESelected && 'text-primary',
                        peFlash && 'bg-red-500/30'
                      )}
                      onClick={() => handleStrikeClick(row.strike, 'PE')}
                    >
                      {row.peLtp.toFixed(2)}
                    </td>
                    <td
                      className={cn(
                        'px-2 py-1.5 font-mono text-xs',
                        isITMPut && 'bg-red-500/10',
                        row.peChange >= 0 ? 'text-green-500' : 'text-red-500'
                      )}
                    >
                      {row.peChange >= 0 ? '+' : ''}{row.peChange.toFixed(1)}
                    </td>
                    <td className={cn('px-2 py-1.5 font-mono text-xs text-right', isITMPut && 'bg-red-500/10')}>
                      {row.peIv.toFixed(1)}
                    </td>
                    <td className={cn('px-2 py-1.5 font-mono text-xs text-right', isITMPut && 'bg-red-500/10')}>
                      {formatOI(row.peVolume)}
                    </td>
                    <td
                      className={cn(
                        'px-2 py-1.5 font-mono text-xs text-right cursor-pointer',
                        isITMPut && 'bg-red-500/10',
                        isPESelected && 'ring-1 ring-primary',
                        peFlash && 'bg-red-500/30',
                        isMaxPEOI && 'font-bold text-blue-500'
                      )}
                      onClick={() => handleStrikeClick(row.strike, 'PE')}
                    >
                      {formatOI(row.peOi)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* Footer */}
      {selectedStrike && (
        <div className="px-4 py-2 border-t border-border bg-muted/30 flex items-center justify-between">
          <span className="text-sm text-muted-foreground">
            Selected: <span className="font-bold text-foreground">{selectedStrike.strike} {selectedStrike.type}</span>
          </span>
          <button className="px-3 py-1 bg-primary text-primary-foreground text-sm rounded hover:bg-primary/90">
            Add to Trade
          </button>
        </div>
      )}
    </div>
  );
}
