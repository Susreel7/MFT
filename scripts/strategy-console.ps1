# MFT Strategy Console - Real-time monitoring
# Usage: .\scripts\strategy-console.ps1

$host.UI.RawUI.WindowTitle = "MFT Strategy Console - Live Trading"

function Clear-Screen {
    Clear-Host
}

function Get-ColorForValue {
    param($value, $threshold = 0)
    if ($value -gt $threshold) { return "Green" }
    elseif ($value -lt $threshold) { return "Red" }
    else { return "Yellow" }
}

function Format-Currency {
    param($value)
    if ($value -ge 0) { return "+₹$([math]::Abs([math]::Round($value, 0)))" }
    else { return "-₹$([math]::Abs([math]::Round($value, 0)))" }
}

function Write-Header {
    $time = Get-Date -Format "HH:mm:ss"
    $date = Get-Date -Format "yyyy-MM-dd"
    
    Write-Host ""
    Write-Host "╔══════════════════════════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
    Write-Host "║                    MFT SCALPING STRATEGY CONSOLE                             ║" -ForegroundColor Cyan
    Write-Host "║                        Real-time Kite Data                                   ║" -ForegroundColor Cyan
    Write-Host "╠══════════════════════════════════════════════════════════════════════════════╣" -ForegroundColor Cyan
    Write-Host "║  Date: $date   Time: $time IST                                      ║" -ForegroundColor White
    Write-Host "╚══════════════════════════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
    Write-Host ""
}

function Write-IndexData {
    param($stats)
    
    if (-not $stats.technical) { return }
    
    Write-Host "┌─────────────────────────────────────┬─────────────────────────────────────┐" -ForegroundColor DarkGray
    Write-Host "│             NIFTY 50                │            BANKNIFTY                │" -ForegroundColor Yellow
    Write-Host "├─────────────────────────────────────┼─────────────────────────────────────┤" -ForegroundColor DarkGray
    
    $nifty = $stats.technical.NIFTY
    $bank = $stats.technical.BANKNIFTY
    
    # Spot Price Row
    $niftySpot = if ($nifty.spot) { $nifty.spot.ToString("N2") } else { "--" }
    $bankSpot = if ($bank.spot) { $bank.spot.ToString("N2") } else { "--" }
    Write-Host "│  Spot: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftySpot) -NoNewline -ForegroundColor White
    Write-Host "                │  Spot: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankSpot) -NoNewline -ForegroundColor White
    Write-Host "                │" -ForegroundColor DarkGray
    
    # ATM Row
    $niftyATM = if ($nifty.atm) { $nifty.atm.ToString() } else { "--" }
    $bankATM = if ($bank.atm) { $bank.atm.ToString() } else { "--" }
    Write-Host "│  ATM:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftyATM) -NoNewline -ForegroundColor Cyan
    Write-Host "                │  ATM:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankATM) -NoNewline -ForegroundColor Cyan
    Write-Host "                │" -ForegroundColor DarkGray
    
    # VWAP Row
    $niftyVWAP = if ($nifty.vwap) { $nifty.vwap.ToString("N2") } else { "--" }
    $bankVWAP = if ($bank.vwap) { $bank.vwap.ToString("N2") } else { "--" }
    Write-Host "│  VWAP: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftyVWAP) -NoNewline -ForegroundColor White
    Write-Host "                │  VWAP: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankVWAP) -NoNewline -ForegroundColor White
    Write-Host "                │" -ForegroundColor DarkGray
    
    # RSI Row
    $niftyRSI = if ($nifty.rsi) { $nifty.rsi.ToString("N1") } else { "--" }
    $bankRSI = if ($bank.rsi) { $bank.rsi.ToString("N1") } else { "--" }
    $niftyRSIColor = if ($nifty.rsi -lt 30) { "Green" } elseif ($nifty.rsi -gt 70) { "Red" } else { "White" }
    $bankRSIColor = if ($bank.rsi -lt 30) { "Green" } elseif ($bank.rsi -gt 70) { "Red" } else { "White" }
    Write-Host "│  RSI:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftyRSI) -NoNewline -ForegroundColor $niftyRSIColor
    Write-Host "                │  RSI:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankRSI) -NoNewline -ForegroundColor $bankRSIColor
    Write-Host "                │" -ForegroundColor DarkGray
    
    # Momentum Row
    $niftyMom = if ($nifty.momentum) { $nifty.momentum.ToString("N2") } else { "--" }
    $bankMom = if ($bank.momentum) { $bank.momentum.ToString("N2") } else { "--" }
    $niftyMomColor = Get-ColorForValue $nifty.momentum
    $bankMomColor = Get-ColorForValue $bank.momentum
    Write-Host "│  Mom:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftyMom) -NoNewline -ForegroundColor $niftyMomColor
    Write-Host "                │  Mom:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankMom) -NoNewline -ForegroundColor $bankMomColor
    Write-Host "                │" -ForegroundColor DarkGray
    
    # Trend Row
    $niftyTrend = if ($nifty.trend) { $nifty.trend } else { "--" }
    $bankTrend = if ($bank.trend) { $bank.trend } else { "--" }
    $niftyTrendColor = if ($niftyTrend -eq "BULLISH") { "Green" } elseif ($niftyTrend -eq "BEARISH") { "Red" } else { "Yellow" }
    $bankTrendColor = if ($bankTrend -eq "BULLISH") { "Green" } elseif ($bankTrend -eq "BEARISH") { "Red" } else { "Yellow" }
    Write-Host "│  Trend:" -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftyTrend) -NoNewline -ForegroundColor $niftyTrendColor
    Write-Host "                │  Trend:" -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankTrend) -NoNewline -ForegroundColor $bankTrendColor
    Write-Host "                │" -ForegroundColor DarkGray
    
    # Support/Resistance Row
    $niftySupport = if ($nifty.support) { $nifty.support.ToString("N2") } else { "--" }
    $bankSupport = if ($bank.support) { $bank.support.ToString("N2") } else { "--" }
    Write-Host "│  Sup:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftySupport) -NoNewline -ForegroundColor Green
    Write-Host "                │  Sup:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankSupport) -NoNewline -ForegroundColor Green
    Write-Host "                │" -ForegroundColor DarkGray
    
    $niftyRes = if ($nifty.resistance) { $nifty.resistance.ToString("N2") } else { "--" }
    $bankRes = if ($bank.resistance) { $bank.resistance.ToString("N2") } else { "--" }
    Write-Host "│  Res:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $niftyRes) -NoNewline -ForegroundColor Red
    Write-Host "                │  Res:  " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $bankRes) -NoNewline -ForegroundColor Red
    Write-Host "                │" -ForegroundColor DarkGray
    
    Write-Host "└─────────────────────────────────────┴─────────────────────────────────────┘" -ForegroundColor DarkGray
}

function Write-Stats {
    param($stats)
    
    $s = $stats.stats
    
    Write-Host ""
    Write-Host "┌──────────────────────────── TRADING STATS ────────────────────────────────┐" -ForegroundColor Magenta
    
    $pnlColor = Get-ColorForValue $s.total_pnl
    $pnlStr = Format-Currency $s.total_pnl
    $winRate = if ($s.total_trades -gt 0) { ($s.winning_trades / $s.total_trades * 100).ToString("N1") + "%" } else { "0.0%" }
    
    Write-Host "│  Mode: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,-10}" -f $s.mode) -NoNewline -ForegroundColor Yellow
    Write-Host " │ Total P&L: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,10}" -f $pnlStr) -NoNewline -ForegroundColor $pnlColor
    Write-Host " │ Daily Loss: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,8}" -f (Format-Currency $s.daily_loss)) -NoNewline -ForegroundColor Red
    Write-Host "     │" -ForegroundColor Magenta
    
    Write-Host "│  Trades: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,-8}" -f $s.total_trades) -NoNewline -ForegroundColor White
    Write-Host " │ Win Rate: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,11}" -f $winRate) -NoNewline -ForegroundColor $(if ([double]$winRate.Replace("%","") -ge 50) { "Green" } else { "Red" })
    Write-Host " │ Open Pos: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,10}" -f $s.open_positions) -NoNewline -ForegroundColor Cyan
    Write-Host "     │" -ForegroundColor Magenta
    
    Write-Host "│  Wins: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,-10}" -f $s.winning_trades) -NoNewline -ForegroundColor Green
    Write-Host " │ Losses: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,12}" -f $s.losing_trades) -NoNewline -ForegroundColor Red
    Write-Host " │ Cycle: " -NoNewline -ForegroundColor Gray
    Write-Host ("{0,7}ms" -f $s.avg_cycle_time_ms.ToString("N2")) -NoNewline -ForegroundColor Cyan
    Write-Host "      │" -ForegroundColor Magenta
    
    Write-Host "└───────────────────────────────────────────────────────────────────────────┘" -ForegroundColor Magenta
}

function Write-Positions {
    param($positions)
    
    Write-Host ""
    Write-Host "┌───────────────────────────── OPEN POSITIONS ──────────────────────────────┐" -ForegroundColor Blue
    
    if ($positions -and $positions.Count -gt 0) {
        Write-Host "│  Symbol               Entry      Current    P&L        Status           │" -ForegroundColor Gray
        Write-Host "├───────────────────────────────────────────────────────────────────────────┤" -ForegroundColor DarkGray
        
        foreach ($pos in $positions) {
            $pnl = $pos.unrealized_pnl
            $pnlColor = Get-ColorForValue $pnl
            $pnlStr = Format-Currency $pnl
            
            Write-Host ("│  {0,-18} {1,8:N2}  {2,8:N2}  {3,10}  {4,-15}│" -f `
                $pos.symbol, $pos.entry_price, $pos.current_price, $pnlStr, $pos.status) -ForegroundColor $pnlColor
        }
    } else {
        Write-Host "│                         No open positions                                │" -ForegroundColor DarkGray
    }
    
    Write-Host "└───────────────────────────────────────────────────────────────────────────┘" -ForegroundColor Blue
}

function Write-Signals {
    param($signals)
    
    Write-Host ""
    Write-Host "┌────────────────────────────── RECENT SIGNALS ─────────────────────────────┐" -ForegroundColor Green
    
    if ($signals -and $signals.Count -gt 0) {
        foreach ($sig in $signals | Select-Object -First 5) {
            $color = if ($sig.action -eq "BUY") { "Green" } elseif ($sig.action -eq "SELL") { "Red" } else { "Yellow" }
            $time = if ($sig.timestamp) { (Get-Date $sig.timestamp).ToString("HH:mm:ss") } else { "--:--:--" }
            Write-Host ("│  [{0}] {1,-6} {2,-20} @ {3,8:N2}  Conf: {4,5:P1}     │" -f `
                $time, $sig.action, $sig.symbol, $sig.price, $sig.confidence) -ForegroundColor $color
        }
    } else {
        Write-Host "│                         No recent signals                                │" -ForegroundColor DarkGray
    }
    
    Write-Host "└───────────────────────────────────────────────────────────────────────────┘" -ForegroundColor Green
}

# Main loop
Write-Host "Starting MFT Strategy Console..." -ForegroundColor Yellow
Write-Host "Press Ctrl+C to exit" -ForegroundColor Gray
Write-Host ""

$strategyUrl = "http://localhost:8015"

while ($true) {
    try {
        # Fetch data
        $scalpingStats = Invoke-RestMethod -Uri "$strategyUrl/scalping/stats" -ErrorAction SilentlyContinue
        $positions = Invoke-RestMethod -Uri "$strategyUrl/scalping/positions" -ErrorAction SilentlyContinue
        $signals = Invoke-RestMethod -Uri "$strategyUrl/signals?limit=5" -ErrorAction SilentlyContinue
        
        Clear-Screen
        Write-Header
        
        if ($scalpingStats) {
            Write-IndexData $scalpingStats
            Write-Stats $scalpingStats
        }
        
        Write-Positions $positions
        Write-Signals $signals
        
        Write-Host ""
        Write-Host " Target: ₹4.0 | Stop Loss: ₹2.5 | Lot: 75 | Breakeven: ₹0.93" -ForegroundColor DarkGray
        Write-Host " Press Ctrl+C to exit | Refreshing every 2 seconds..." -ForegroundColor DarkGray
        
    } catch {
        Write-Host "Error fetching data: $_" -ForegroundColor Red
    }
    
    Start-Sleep -Seconds 2
}

