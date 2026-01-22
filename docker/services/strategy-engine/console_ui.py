"""
MFT Scalping Console UI
========================
Beautiful, professional trading console with:
- Light theme (Groww-style)
- Fixed-width metrics
- Option chain display
- Real-time updates
"""

def get_console_html() -> str:
    """Return the HTML for the trading console"""
    return """
<!DOCTYPE html>
<html>
<head>
    <title>MFT Scalping Console</title>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            background: linear-gradient(135deg, #f8f9fc 0%, #e9ecf5 100%);
            color: #1a1a2e;
            padding: 12px;
            min-height: 100vh;
        }
        
        /* Header Bar - Fixed Widths */
        .header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 12px 20px;
            background: linear-gradient(135deg, #1e3a5f 0%, #2d5a87 100%);
            border-radius: 12px;
            margin-bottom: 16px;
            box-shadow: 0 4px 20px rgba(30, 58, 95, 0.3);
        }
        .header h1 { 
            font-size: 1.4rem; 
            font-weight: 700;
            color: white;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .header h1::before {
            content: "⚡";
        }
        
        /* Status Bar - Fixed Width Items */
        .status-bar {
            display: flex;
            gap: 8px;
        }
        .status-item {
            min-width: 100px;
            padding: 8px 12px;
            background: rgba(255,255,255,0.15);
            border-radius: 8px;
            text-align: center;
            backdrop-filter: blur(10px);
        }
        .status-item .label {
            font-size: 0.65rem;
            color: rgba(255,255,255,0.7);
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        .status-item .value {
            font-size: 0.95rem;
            font-weight: 600;
            color: white;
            min-width: 60px;
            display: inline-block;
        }
        .status-item.live .value { color: #00ff88; }
        .status-item.profit .value { color: #00ff88; }
        .status-item.loss .value { color: #ff6b6b; }
        
        /* Main Grid Layout */
        .main-grid {
            display: grid;
            grid-template-columns: 1fr 1fr 380px;
            gap: 16px;
        }
        
        /* Panel Styling */
        .panel {
            background: white;
            border-radius: 12px;
            padding: 16px;
            box-shadow: 0 2px 12px rgba(0,0,0,0.08);
        }
        .panel-title {
            font-size: 0.85rem;
            font-weight: 600;
            color: #1e3a5f;
            margin-bottom: 12px;
            padding-bottom: 8px;
            border-bottom: 2px solid #f0f0f0;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        
        /* Index Card - Metrics Grid */
        .index-metrics {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 8px;
            margin-bottom: 12px;
        }
        .metric-box {
            background: #f8f9fc;
            border-radius: 8px;
            padding: 8px 10px;
            text-align: center;
        }
        .metric-box .metric-label {
            font-size: 0.65rem;
            color: #666;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        .metric-box .metric-value {
            font-size: 0.95rem;
            font-weight: 600;
            color: #1a1a2e;
            min-width: 70px;
            display: inline-block;
        }
        .metric-box.bullish .metric-value { color: #00c853; }
        .metric-box.bearish .metric-value { color: #ff5252; }
        
        /* Entry Conditions Box */
        .conditions-box {
            background: linear-gradient(135deg, #f0f4ff 0%, #e8ecf8 100%);
            border: 1px solid #d0d8f0;
            border-radius: 10px;
            padding: 12px;
            margin-bottom: 12px;
        }
        .conditions-title {
            font-size: 0.75rem;
            font-weight: 600;
            color: #1e3a5f;
            margin-bottom: 10px;
        }
        .conditions-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 6px;
        }
        .cond-item {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 6px 10px;
            background: white;
            border-radius: 6px;
            font-size: 0.75rem;
        }
        .cond-item.pass {
            background: linear-gradient(135deg, #e8f5e9 0%, #c8e6c9 100%);
            border-left: 3px solid #00c853;
        }
        .cond-item.fail {
            background: linear-gradient(135deg, #ffebee 0%, #ffcdd2 100%);
            border-left: 3px solid #ff5252;
        }
        .cond-icon { font-size: 0.85rem; }
        .cond-name { color: #666; flex: 1; }
        .cond-value { 
            font-weight: 600;
            min-width: 50px;
            text-align: right;
        }
        .cond-item.pass .cond-value { color: #00c853; }
        .cond-item.fail .cond-value { color: #ff5252; }
        
        .conditions-summary {
            display: flex;
            gap: 10px;
            margin-top: 10px;
            padding-top: 10px;
            border-top: 1px solid #d0d8f0;
        }
        .score-badge {
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 0.75rem;
            font-weight: 600;
        }
        .score-badge.ce { background: #e3f2fd; color: #1976d2; }
        .score-badge.pe { background: #fce4ec; color: #c2185b; }
        .score-badge.ready { background: #00c853; color: white; }
        
        /* Option Chain - Groww Style */
        .option-chain {
            margin-top: 12px;
        }
        .chain-header {
            display: grid;
            grid-template-columns: 1fr 80px 1fr;
            gap: 4px;
            padding: 8px;
            background: #f0f4ff;
            border-radius: 8px 8px 0 0;
            font-size: 0.7rem;
            font-weight: 600;
            text-transform: uppercase;
            color: #666;
        }
        .chain-header .ce-header { color: #1976d2; text-align: right; }
        .chain-header .strike-header { text-align: center; }
        .chain-header .pe-header { color: #c2185b; text-align: left; }
        
        .chain-row {
            display: grid;
            grid-template-columns: 1fr 80px 1fr;
            gap: 4px;
            padding: 6px 8px;
            border-bottom: 1px solid #f0f0f0;
            font-size: 0.8rem;
            align-items: center;
        }
        .chain-row:hover { background: #f8f9fc; }
        
        .ce-cell {
            display: flex;
            justify-content: flex-end;
            align-items: center;
            gap: 12px;
            padding-right: 8px;
        }
        .pe-cell {
            display: flex;
            justify-content: flex-start;
            align-items: center;
            gap: 12px;
            padding-left: 8px;
        }
        .strike-cell {
            text-align: center;
            font-weight: 600;
            color: #1e3a5f;
            background: #f0f4ff;
            padding: 4px 8px;
            border-radius: 4px;
        }
        .strike-cell.atm {
            background: #1e3a5f;
            color: white;
        }
        
        .opt-price {
            font-weight: 600;
            min-width: 70px;
            text-align: right;
        }
        .opt-price.ce { color: #1976d2; }
        .opt-price.pe { color: #c2185b; }
        
        .opt-change {
            font-size: 0.7rem;
            min-width: 50px;
        }
        .opt-change.up { color: #00c853; }
        .opt-change.down { color: #ff5252; }
        
        .opt-meta {
            font-size: 0.65rem;
            color: #999;
            min-width: 80px;
        }
        
        /* Positions Table */
        .positions-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.8rem;
        }
        .positions-table th {
            text-align: left;
            padding: 10px 8px;
            background: #f8f9fc;
            color: #666;
            font-weight: 600;
            font-size: 0.7rem;
            text-transform: uppercase;
        }
        .positions-table td {
            padding: 10px 8px;
            border-bottom: 1px solid #f0f0f0;
        }
        .positions-table tr:hover { background: #f8f9fc; }
        
        /* Stats Grid */
        .stats-grid {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 10px;
            margin-bottom: 16px;
        }
        .stat-card {
            background: linear-gradient(135deg, #f8f9fc 0%, #f0f2f8 100%);
            border-radius: 10px;
            padding: 12px;
            text-align: center;
        }
        .stat-card .stat-value {
            font-size: 1.3rem;
            font-weight: 700;
            color: #1e3a5f;
        }
        .stat-card .stat-label {
            font-size: 0.7rem;
            color: #666;
            text-transform: uppercase;
        }
        .stat-card.profit .stat-value { color: #00c853; }
        .stat-card.loss .stat-value { color: #ff5252; }
        
        /* Health Status */
        .health-bar {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 10px 12px;
            background: linear-gradient(135deg, #e8f5e9 0%, #c8e6c9 100%);
            border-radius: 8px;
            margin-bottom: 12px;
        }
        .health-bar.warning { background: linear-gradient(135deg, #fff3e0 0%, #ffe0b2 100%); }
        .health-bar.critical { background: linear-gradient(135deg, #ffebee 0%, #ffcdd2 100%); }
        .health-score {
            font-size: 1.5rem;
            font-weight: 700;
        }
        .health-bar .health-status {
            font-size: 0.8rem;
            font-weight: 600;
        }
        
        /* Trade Log */
        .trade-log {
            max-height: 250px;
            overflow-y: auto;
        }
        .trade-entry {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 8px 10px;
            border-radius: 6px;
            margin-bottom: 4px;
            font-size: 0.8rem;
        }
        .trade-entry.win { background: linear-gradient(135deg, #e8f5e9 0%, #c8e6c9 100%); }
        .trade-entry.loss { background: linear-gradient(135deg, #ffebee 0%, #ffcdd2 100%); }
        .trade-icon { font-size: 1rem; }
        .trade-symbol { font-weight: 600; min-width: 140px; }
        .trade-details { flex: 1; color: #666; }
        .trade-pnl { font-weight: 700; min-width: 80px; text-align: right; }
        .trade-entry.win .trade-pnl { color: #00c853; }
        .trade-entry.loss .trade-pnl { color: #ff5252; }
        
        /* Scrollbar */
        ::-webkit-scrollbar { width: 6px; }
        ::-webkit-scrollbar-track { background: #f0f0f0; border-radius: 3px; }
        ::-webkit-scrollbar-thumb { background: #ccc; border-radius: 3px; }
        ::-webkit-scrollbar-thumb:hover { background: #bbb; }
        
        /* Connection Status */
        .connected { color: #00c853; }
        .disconnected { color: #ff5252; }
        
        /* Clock */
        .clock {
            font-family: 'SF Mono', 'Consolas', monospace;
            font-size: 0.9rem;
            min-width: 100px;
        }
    </style>
</head>
<body>
    <!-- Header Bar -->
    <div class="header">
        <h1>MFT EVENT-DRIVEN SCALPING</h1>
        <div class="status-bar">
            <div class="status-item live">
                <div class="label">Status</div>
                <div class="value" id="connection-status">● CONNECTING</div>
            </div>
            <div class="status-item">
                <div class="label">Latency</div>
                <div class="value" id="latency">--</div>
            </div>
            <div class="status-item">
                <div class="label">Updates/s</div>
                <div class="value" id="update-rate">0</div>
            </div>
            <div class="status-item profit" id="pnl-box">
                <div class="label">P&L</div>
                <div class="value" id="total-pnl">₹0</div>
            </div>
            <div class="status-item">
                <div class="label">Positions</div>
                <div class="value" id="open-positions">0</div>
            </div>
            <div class="status-item">
                <div class="label">Time</div>
                <div class="value clock" id="current-time">--:--:--</div>
            </div>
        </div>
    </div>
    
    <!-- Main Grid -->
    <div class="main-grid">
        <!-- NIFTY Panel -->
        <div class="panel">
            <div class="panel-title">📈 NIFTY</div>
            <div class="index-metrics" id="nifty-metrics">
                <div class="metric-box">
                    <div class="metric-label">Spot</div>
                    <div class="metric-value" id="nifty-spot">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">ATM</div>
                    <div class="metric-value" id="nifty-atm">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">RSI</div>
                    <div class="metric-value" id="nifty-rsi">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">VWAP</div>
                    <div class="metric-value" id="nifty-vwap">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Support</div>
                    <div class="metric-value" id="nifty-support">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Resistance</div>
                    <div class="metric-value" id="nifty-resistance">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Momentum</div>
                    <div class="metric-value" id="nifty-momentum">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Trend</div>
                    <div class="metric-value" id="nifty-trend">--</div>
                </div>
            </div>
            
            <!-- Entry Conditions -->
            <div class="conditions-box" id="nifty-conditions">
                <div class="conditions-title">📋 ENTRY CONDITIONS</div>
                <div class="conditions-grid">
                    <div class="cond-item" id="nifty-cond-time">
                        <span class="cond-icon">⏰</span>
                        <span class="cond-name">Time Window</span>
                        <span class="cond-value" id="nifty-time-val">--</span>
                    </div>
                    <div class="cond-item" id="nifty-cond-range">
                        <span class="cond-icon">📊</span>
                        <span class="cond-name">Range Exp</span>
                        <span class="cond-value" id="nifty-range-val">--</span>
                    </div>
                    <div class="cond-item" id="nifty-cond-volume">
                        <span class="cond-icon">📈</span>
                        <span class="cond-name">Vol Spike</span>
                        <span class="cond-value" id="nifty-vol-val">--</span>
                    </div>
                    <div class="cond-item" id="nifty-cond-regime">
                        <span class="cond-icon">🎯</span>
                        <span class="cond-name">Regime</span>
                        <span class="cond-value" id="nifty-regime-val">--</span>
                    </div>
                </div>
                <div class="conditions-summary">
                    <span class="score-badge ce" id="nifty-ce-status">CE: 0/4</span>
                    <span class="score-badge pe" id="nifty-pe-status">PE: 0/4</span>
                </div>
            </div>
            
            <!-- Option Chain -->
            <div class="option-chain" id="nifty-chain">
                <div class="chain-header">
                    <div class="ce-header">CALLS (CE)</div>
                    <div class="strike-header">STRIKE</div>
                    <div class="pe-header">PUTS (PE)</div>
                </div>
                <div id="nifty-options"></div>
            </div>
        </div>
        
        <!-- BANKNIFTY Panel -->
        <div class="panel">
            <div class="panel-title">📈 BANKNIFTY</div>
            <div class="index-metrics" id="banknifty-metrics">
                <div class="metric-box">
                    <div class="metric-label">Spot</div>
                    <div class="metric-value" id="banknifty-spot">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">ATM</div>
                    <div class="metric-value" id="banknifty-atm">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">RSI</div>
                    <div class="metric-value" id="banknifty-rsi">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">VWAP</div>
                    <div class="metric-value" id="banknifty-vwap">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Support</div>
                    <div class="metric-value" id="banknifty-support">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Resistance</div>
                    <div class="metric-value" id="banknifty-resistance">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Momentum</div>
                    <div class="metric-value" id="banknifty-momentum">--</div>
                </div>
                <div class="metric-box">
                    <div class="metric-label">Trend</div>
                    <div class="metric-value" id="banknifty-trend">--</div>
                </div>
            </div>
            
            <!-- Entry Conditions -->
            <div class="conditions-box" id="banknifty-conditions">
                <div class="conditions-title">📋 ENTRY CONDITIONS</div>
                <div class="conditions-grid">
                    <div class="cond-item" id="banknifty-cond-time">
                        <span class="cond-icon">⏰</span>
                        <span class="cond-name">Time Window</span>
                        <span class="cond-value" id="banknifty-time-val">--</span>
                    </div>
                    <div class="cond-item" id="banknifty-cond-range">
                        <span class="cond-icon">📊</span>
                        <span class="cond-name">Range Exp</span>
                        <span class="cond-value" id="banknifty-range-val">--</span>
                    </div>
                    <div class="cond-item" id="banknifty-cond-volume">
                        <span class="cond-icon">📈</span>
                        <span class="cond-name">Vol Spike</span>
                        <span class="cond-value" id="banknifty-vol-val">--</span>
                    </div>
                    <div class="cond-item" id="banknifty-cond-regime">
                        <span class="cond-icon">🎯</span>
                        <span class="cond-name">Regime</span>
                        <span class="cond-value" id="banknifty-regime-val">--</span>
                    </div>
                </div>
                <div class="conditions-summary">
                    <span class="score-badge ce" id="banknifty-ce-status">CE: 0/4</span>
                    <span class="score-badge pe" id="banknifty-pe-status">PE: 0/4</span>
                </div>
            </div>
            
            <!-- Option Chain -->
            <div class="option-chain" id="banknifty-chain">
                <div class="chain-header">
                    <div class="ce-header">CALLS (CE)</div>
                    <div class="strike-header">STRIKE</div>
                    <div class="pe-header">PUTS (PE)</div>
                </div>
                <div id="banknifty-options"></div>
            </div>
        </div>
        
        <!-- Right Panel - Positions, Stats, Trades -->
        <div class="panel">
            <!-- Health Status -->
            <div class="health-bar" id="health-bar">
                <div class="health-score" id="health-score">100</div>
                <div>
                    <div class="health-status" id="health-status">HEALTHY</div>
                    <div style="font-size:0.7rem;color:#666;">Strategy Health</div>
                </div>
            </div>
            
            <!-- Stats -->
            <div class="panel-title">📊 STATISTICS</div>
            <div class="stats-grid">
                <div class="stat-card">
                    <div class="stat-value" id="total-trades">0</div>
                    <div class="stat-label">Trades</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value" id="win-rate">0%</div>
                    <div class="stat-label">Win Rate</div>
                </div>
                <div class="stat-card loss">
                    <div class="stat-value" id="daily-loss">₹0</div>
                    <div class="stat-label">Daily Loss</div>
                </div>
            </div>
            
            <!-- Open Positions -->
            <div class="panel-title">💼 OPEN POSITIONS</div>
            <table class="positions-table">
                <thead>
                    <tr>
                        <th>Symbol</th>
                        <th>Qty</th>
                        <th>Entry</th>
                        <th>LTP</th>
                        <th>P&L</th>
                    </tr>
                </thead>
                <tbody id="positions-body">
                    <tr><td colspan="5" style="text-align:center;color:#999;padding:20px;">No open positions</td></tr>
                </tbody>
            </table>
            
            <!-- Trade Log -->
            <div class="panel-title" style="margin-top:16px;">📜 TRADE LOG</div>
            <div class="trade-log" id="trade-log">
                <div style="text-align:center;color:#999;padding:20px;">No trades yet</div>
            </div>
        </div>
    </div>
    
    <!-- P&L Dashboard (Full Width) -->
    <div class="panel" style="margin-top:16px;">
        <div class="panel-title">📊 P&L DASHBOARD - Daily Performance</div>
        <div class="pnl-dashboard">
            <div class="pnl-summary">
                <div class="pnl-summary-card">
                    <div class="pnl-label">Today</div>
                    <div class="pnl-value" id="today-pnl">₹0</div>
                    <div class="pnl-trades" id="today-trades">0 trades</div>
                </div>
                <div class="pnl-summary-card">
                    <div class="pnl-label">This Week</div>
                    <div class="pnl-value" id="week-pnl">₹0</div>
                    <div class="pnl-trades" id="week-trades">0 trades</div>
                </div>
                <div class="pnl-summary-card">
                    <div class="pnl-label">This Month</div>
                    <div class="pnl-value" id="month-pnl">₹0</div>
                    <div class="pnl-trades" id="month-trades">0 trades</div>
                </div>
                <div class="pnl-summary-card">
                    <div class="pnl-label">Best Day</div>
                    <div class="pnl-value profit" id="best-day">₹0</div>
                    <div class="pnl-trades" id="best-date">--</div>
                </div>
                <div class="pnl-summary-card">
                    <div class="pnl-label">Worst Day</div>
                    <div class="pnl-value loss" id="worst-day">₹0</div>
                    <div class="pnl-trades" id="worst-date">--</div>
                </div>
            </div>
            
            <div class="pnl-chart-container">
                <div class="pnl-bars" id="pnl-bars">
                    <div class="pnl-loading">Loading P&L history...</div>
                </div>
            </div>
            
            <div class="pnl-history-table">
                <table class="history-table">
                    <thead>
                        <tr>
                            <th>Date</th>
                            <th>Trades</th>
                            <th>Wins</th>
                            <th>Win Rate</th>
                            <th>Gross P&L</th>
                            <th>Charges</th>
                            <th>Net P&L</th>
                        </tr>
                    </thead>
                    <tbody id="pnl-history-body">
                        <tr><td colspan="7" style="text-align:center;color:#999;">Loading...</td></tr>
                    </tbody>
                </table>
            </div>
        </div>
    </div>
    
    <style>
        /* P&L Dashboard Styles */
        .pnl-dashboard {
            display: flex;
            flex-direction: column;
            gap: 16px;
        }
        .pnl-summary {
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 12px;
        }
        .pnl-summary-card {
            background: linear-gradient(135deg, #f8f9fc 0%, #f0f2f8 100%);
            border-radius: 10px;
            padding: 16px;
            text-align: center;
        }
        .pnl-label {
            font-size: 0.75rem;
            color: #666;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }
        .pnl-value {
            font-size: 1.5rem;
            font-weight: 700;
            color: #1e3a5f;
            margin: 4px 0;
        }
        .pnl-value.profit { color: #00c853; }
        .pnl-value.loss { color: #ff5252; }
        .pnl-trades {
            font-size: 0.75rem;
            color: #999;
        }
        
        .pnl-chart-container {
            background: #f8f9fc;
            border-radius: 10px;
            padding: 16px;
            min-height: 120px;
        }
        .pnl-bars {
            display: flex;
            align-items: flex-end;
            justify-content: center;
            gap: 4px;
            height: 100px;
        }
        .pnl-bar {
            width: 30px;
            min-height: 2px;
            border-radius: 3px 3px 0 0;
            position: relative;
            transition: all 0.3s ease;
        }
        .pnl-bar.profit { background: linear-gradient(180deg, #00c853 0%, #00a844 100%); }
        .pnl-bar.loss { background: linear-gradient(180deg, #ff5252 0%, #d32f2f 100%); }
        .pnl-bar:hover {
            transform: scaleY(1.1);
            filter: brightness(1.1);
        }
        .pnl-bar-tooltip {
            position: absolute;
            bottom: 100%;
            left: 50%;
            transform: translateX(-50%);
            background: #1a1a2e;
            color: white;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 0.7rem;
            white-space: nowrap;
            opacity: 0;
            pointer-events: none;
            transition: opacity 0.2s;
        }
        .pnl-bar:hover .pnl-bar-tooltip {
            opacity: 1;
        }
        .pnl-loading {
            text-align: center;
            color: #999;
            padding: 40px;
        }
        
        .history-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.8rem;
        }
        .history-table th {
            text-align: left;
            padding: 10px 12px;
            background: #f8f9fc;
            color: #666;
            font-weight: 600;
            font-size: 0.7rem;
            text-transform: uppercase;
        }
        .history-table td {
            padding: 10px 12px;
            border-bottom: 1px solid #f0f0f0;
        }
        .history-table tr:hover { background: #f8f9fc; }
        .history-table .profit { color: #00c853; font-weight: 600; }
        .history-table .loss { color: #ff5252; font-weight: 600; }
    </style>
    
    <script>
        const wsUrl = `ws://${window.location.host}/ws/console`;
        let ws = null;
        let reconnectInterval = null;
        
        // Metrics tracking
        let updateCount = 0;
        let lastSecondCount = 0;
        let latencySum = 0;
        let latencyCount = 0;
        
        // Update rate display every 500ms
        setInterval(() => {
            document.getElementById('update-rate').textContent = lastSecondCount * 2;
            lastSecondCount = updateCount;
            updateCount = 0;
            
            if (latencyCount > 0) {
                const avgLatency = Math.round(latencySum / latencyCount);
                document.getElementById('latency').textContent = avgLatency + 'ms';
                latencySum = 0;
                latencyCount = 0;
            }
        }, 500);
        
        // Clock
        setInterval(() => {
            const now = new Date();
            document.getElementById('current-time').textContent = 
                now.toLocaleTimeString('en-IN', {hour12: false});
        }, 100);
        
        function connect() {
            ws = new WebSocket(wsUrl);
            
            ws.onopen = () => {
                document.getElementById('connection-status').innerHTML = '● LIVE';
                if (reconnectInterval) {
                    clearInterval(reconnectInterval);
                    reconnectInterval = null;
                }
            };
            
            ws.onclose = () => {
                document.getElementById('connection-status').innerHTML = '● OFFLINE';
                document.getElementById('latency').textContent = '--';
                if (!reconnectInterval) {
                    reconnectInterval = setInterval(connect, 2000);
                }
            };
            
            ws.onmessage = (event) => {
                const receiveTime = Date.now();
                const data = JSON.parse(event.data);
                
                // Calculate latency
                if (data.server_time_ms) {
                    const latency = Math.abs(receiveTime - data.server_time_ms);
                    if (latency < 10000) {
                        latencySum += latency;
                        latencyCount++;
                    }
                }
                
                updateCount++;
                updateUI(data);
            };
        }
        
        function updateUI(data) {
            // Update P&L
            const pnl = data.stats?.total_pnl || 0;
            document.getElementById('total-pnl').textContent = '₹' + Math.round(pnl);
            const pnlBox = document.getElementById('pnl-box');
            pnlBox.className = 'status-item ' + (pnl >= 0 ? 'profit' : 'loss');
            
            // Update positions count
            document.getElementById('open-positions').textContent = data.positions?.length || 0;
            
            // Update stats
            document.getElementById('total-trades').textContent = data.stats?.total_trades || 0;
            document.getElementById('win-rate').textContent = (data.stats?.win_rate || 0) + '%';
            document.getElementById('daily-loss').textContent = '₹' + Math.round(data.stats?.daily_loss || 0);
            
            // Update health status
            if (data.stats?.pro_status) {
                const hs = data.stats.pro_status.health_score || 100;
                document.getElementById('health-score').textContent = hs;
                document.getElementById('health-status').textContent = data.stats.pro_status.health_status || 'HEALTHY';
                const hb = document.getElementById('health-bar');
                hb.className = 'health-bar' + (hs < 50 ? ' critical' : hs < 70 ? ' warning' : '');
            }
            
            // Update indices
            for (const [name, idx] of Object.entries(data.indices || {})) {
                const prefix = name.toLowerCase();
                document.getElementById(`${prefix}-spot`).textContent = idx.spot?.toFixed(2) || '--';
                document.getElementById(`${prefix}-atm`).textContent = idx.atm || '--';
                document.getElementById(`${prefix}-rsi`).textContent = idx.rsi?.toFixed(1) || '--';
                document.getElementById(`${prefix}-vwap`).textContent = idx.vwap?.toFixed(2) || '--';
                document.getElementById(`${prefix}-support`).textContent = idx.support?.toFixed(2) || '--';
                document.getElementById(`${prefix}-resistance`).textContent = idx.resistance?.toFixed(2) || '--';
                document.getElementById(`${prefix}-momentum`).textContent = idx.momentum?.toFixed(2) || '--';
                document.getElementById(`${prefix}-trend`).textContent = idx.trend || '--';
                
                // Update conditions
                if (idx.entry_conditions) {
                    const cond = idx.entry_conditions;
                    
                    // Time
                    const timeEl = document.getElementById(`${prefix}-cond-time`);
                    const timeVal = document.getElementById(`${prefix}-time-val`);
                    if (timeEl && timeVal) {
                        timeEl.className = 'cond-item ' + (cond.trading_window?.pass ? 'pass' : 'fail');
                        timeVal.textContent = cond.trading_window?.value || '--';
                    }
                    
                    // Range
                    const rangeEl = document.getElementById(`${prefix}-cond-range`);
                    const rangeVal = document.getElementById(`${prefix}-range-val`);
                    if (rangeEl && rangeVal) {
                        rangeEl.className = 'cond-item ' + (cond.range_expansion?.pass ? 'pass' : 'fail');
                        rangeVal.textContent = cond.range_expansion?.value || '--';
                    }
                    
                    // Volume
                    const volEl = document.getElementById(`${prefix}-cond-volume`);
                    const volVal = document.getElementById(`${prefix}-vol-val`);
                    if (volEl && volVal) {
                        volEl.className = 'cond-item ' + (cond.volume_spike?.pass ? 'pass' : 'fail');
                        volVal.textContent = cond.volume_spike?.value || '--';
                    }
                    
                    // Regime
                    const regEl = document.getElementById(`${prefix}-cond-regime`);
                    const regVal = document.getElementById(`${prefix}-regime-val`);
                    if (regEl && regVal) {
                        regEl.className = 'cond-item ' + (cond.market_regime?.pass ? 'pass' : 'fail');
                        regVal.textContent = cond.market_regime?.value || '--';
                    }
                    
                    // Scores
                    const ceStatus = document.getElementById(`${prefix}-ce-status`);
                    const peStatus = document.getElementById(`${prefix}-pe-status`);
                    if (ceStatus) {
                        ceStatus.textContent = 'CE: ' + (cond.ce_score || '0/4');
                        ceStatus.className = 'score-badge ce' + (cond.ready_ce ? ' ready' : '');
                    }
                    if (peStatus) {
                        peStatus.textContent = 'PE: ' + (cond.pe_score || '0/4');
                        peStatus.className = 'score-badge pe' + (cond.ready_pe ? ' ready' : '');
                    }
                }
            }
            
            // Update option chains (Groww style)
            for (const [index, options] of Object.entries(data.options || {})) {
                const container = document.getElementById(`${index.toLowerCase()}-options`);
                if (!container || !options) continue;
                
                // Organize by strike
                const strikes = {};
                const atm = data.indices?.[index]?.atm || 0;
                
                for (const [symbol, opt] of Object.entries(options)) {
                    const match = symbol.match(/(\d+)(CE|PE)/);
                    if (match) {
                        const strike = parseInt(match[1]);
                        const type = match[2];
                        if (!strikes[strike]) strikes[strike] = {};
                        strikes[strike][type] = opt;
                    }
                }
                
                // Build rows
                let html = '';
                const sortedStrikes = Object.keys(strikes).map(Number).sort((a,b) => a-b);
                
                for (const strike of sortedStrikes) {
                    const ce = strikes[strike].CE;
                    const pe = strikes[strike].PE;
                    const isAtm = strike === atm;
                    
                    html += `<div class="chain-row">`;
                    
                    // CE Cell
                    html += `<div class="ce-cell">`;
                    if (ce) {
                        const mom = ce.momentum || 0;
                        html += `<span class="opt-meta">RSI:${ce.rsi?.toFixed(0)||'--'}</span>`;
                        html += `<span class="opt-change ${mom >= 0 ? 'up' : 'down'}">${mom >= 0 ? '+' : ''}${mom.toFixed(1)}</span>`;
                        html += `<span class="opt-price ce">₹${ce.price?.toFixed(2)||'--'}</span>`;
                    } else {
                        html += `<span class="opt-price ce">--</span>`;
                    }
                    html += `</div>`;
                    
                    // Strike
                    html += `<div class="strike-cell ${isAtm ? 'atm' : ''}">${strike}</div>`;
                    
                    // PE Cell
                    html += `<div class="pe-cell">`;
                    if (pe) {
                        const mom = pe.momentum || 0;
                        html += `<span class="opt-price pe">₹${pe.price?.toFixed(2)||'--'}</span>`;
                        html += `<span class="opt-change ${mom >= 0 ? 'up' : 'down'}">${mom >= 0 ? '+' : ''}${mom.toFixed(1)}</span>`;
                        html += `<span class="opt-meta">RSI:${pe.rsi?.toFixed(0)||'--'}</span>`;
                    } else {
                        html += `<span class="opt-price pe">--</span>`;
                    }
                    html += `</div>`;
                    
                    html += `</div>`;
                }
                
                container.innerHTML = html;
            }
            
            // Update positions
            const posBody = document.getElementById('positions-body');
            if (data.positions?.length > 0) {
                posBody.innerHTML = data.positions.map(p => `
                    <tr>
                        <td><strong>${p.symbol}</strong></td>
                        <td>${p.quantity}</td>
                        <td>₹${p.entry_price?.toFixed(2)}</td>
                        <td>₹${p.current_price?.toFixed(2)}</td>
                        <td style="color:${p.unrealized_pnl >= 0 ? '#00c853' : '#ff5252'};font-weight:600;">
                            ${p.unrealized_pnl >= 0 ? '+' : ''}₹${p.unrealized_pnl?.toFixed(0)}
                        </td>
                    </tr>
                `).join('');
            } else {
                posBody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#999;padding:20px;">No open positions</td></tr>';
            }
            
            // Update trade log
            const tradeLog = document.getElementById('trade-log');
            if (data.trades?.length > 0) {
                tradeLog.innerHTML = data.trades.map(t => {
                    const isWin = t.net_pnl >= 0;
                    return `
                        <div class="trade-entry ${isWin ? 'win' : 'loss'}">
                            <span class="trade-icon">${isWin ? '✅' : '❌'}</span>
                            <span class="trade-symbol">${t.symbol}</span>
                            <span class="trade-details">
                                ${t.quantity} @ ₹${t.entry_price?.toFixed(2)} → ₹${t.exit_price?.toFixed(2)}
                            </span>
                            <span class="trade-pnl">${isWin ? '+' : ''}₹${t.net_pnl?.toFixed(0)}</span>
                        </div>
                    `;
                }).join('');
            } else {
                tradeLog.innerHTML = '<div style="text-align:center;color:#999;padding:20px;">No trades yet</div>';
            }
        }
        
        // Start connection
        connect();
        
        // Load P&L history on page load
        loadPnLHistory();
        
        // Refresh P&L history every 30 seconds
        setInterval(loadPnLHistory, 30000);
        
        async function loadPnLHistory() {
            try {
                const response = await fetch('/history/stats?days=30');
                const data = await response.json();
                
                if (data.daily_stats && data.daily_stats.length > 0) {
                    renderPnLDashboard(data.daily_stats);
                } else {
                    document.getElementById('pnl-bars').innerHTML = '<div class="pnl-loading">No historical data yet. Start trading to see your P&L!</div>';
                    document.getElementById('pnl-history-body').innerHTML = '<tr><td colspan="7" style="text-align:center;color:#999;">No historical data</td></tr>';
                }
            } catch (e) {
                console.error('Error loading P&L history:', e);
                document.getElementById('pnl-bars').innerHTML = '<div class="pnl-loading">Database not connected. P&L history will be available once database is ready.</div>';
            }
        }
        
        function renderPnLDashboard(stats) {
            // Calculate summaries
            const today = new Date().toISOString().split('T')[0];
            const weekAgo = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000).toISOString().split('T')[0];
            const monthStart = new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString().split('T')[0];
            
            let todayData = stats.find(s => s.session_date === today) || {};
            let weekPnl = 0, weekTrades = 0;
            let monthPnl = 0, monthTrades = 0;
            let bestDay = { pnl: -Infinity, date: '--' };
            let worstDay = { pnl: Infinity, date: '--' };
            
            stats.forEach(s => {
                const pnl = parseFloat(s.net_pnl) || 0;
                const trades = parseInt(s.total_trades) || 0;
                const date = s.session_date;
                
                if (date >= weekAgo) {
                    weekPnl += pnl;
                    weekTrades += trades;
                }
                if (date >= monthStart) {
                    monthPnl += pnl;
                    monthTrades += trades;
                }
                if (pnl > bestDay.pnl) {
                    bestDay = { pnl, date };
                }
                if (pnl < worstDay.pnl) {
                    worstDay = { pnl, date };
                }
            });
            
            // Update summary cards
            const todayPnl = parseFloat(todayData.net_pnl) || 0;
            document.getElementById('today-pnl').textContent = '₹' + Math.round(todayPnl);
            document.getElementById('today-pnl').className = 'pnl-value ' + (todayPnl >= 0 ? 'profit' : 'loss');
            document.getElementById('today-trades').textContent = (todayData.total_trades || 0) + ' trades';
            
            document.getElementById('week-pnl').textContent = '₹' + Math.round(weekPnl);
            document.getElementById('week-pnl').className = 'pnl-value ' + (weekPnl >= 0 ? 'profit' : 'loss');
            document.getElementById('week-trades').textContent = weekTrades + ' trades';
            
            document.getElementById('month-pnl').textContent = '₹' + Math.round(monthPnl);
            document.getElementById('month-pnl').className = 'pnl-value ' + (monthPnl >= 0 ? 'profit' : 'loss');
            document.getElementById('month-trades').textContent = monthTrades + ' trades';
            
            document.getElementById('best-day').textContent = '₹' + Math.round(bestDay.pnl);
            document.getElementById('best-date').textContent = bestDay.date !== '--' ? formatDate(bestDay.date) : '--';
            
            document.getElementById('worst-day').textContent = '₹' + Math.round(worstDay.pnl);
            document.getElementById('worst-date').textContent = worstDay.date !== '--' ? formatDate(worstDay.date) : '--';
            
            // Render P&L bars (last 20 days)
            const recentStats = stats.slice(0, 20).reverse();
            const maxPnl = Math.max(...recentStats.map(s => Math.abs(parseFloat(s.net_pnl) || 0)), 1000);
            
            let barsHtml = '';
            recentStats.forEach(s => {
                const pnl = parseFloat(s.net_pnl) || 0;
                const height = Math.abs(pnl) / maxPnl * 80 + 5;
                const cls = pnl >= 0 ? 'profit' : 'loss';
                const date = formatDate(s.session_date);
                barsHtml += `
                    <div class="pnl-bar ${cls}" style="height:${height}px">
                        <div class="pnl-bar-tooltip">${date}: ₹${Math.round(pnl)}</div>
                    </div>
                `;
            });
            document.getElementById('pnl-bars').innerHTML = barsHtml || '<div class="pnl-loading">No data</div>';
            
            // Render history table
            let tableHtml = '';
            stats.slice(0, 10).forEach(s => {
                const winRate = s.total_trades > 0 ? ((s.winning_trades / s.total_trades) * 100).toFixed(1) : '0.0';
                const netPnl = parseFloat(s.net_pnl) || 0;
                const grossPnl = parseFloat(s.gross_pnl) || 0;
                const charges = parseFloat(s.total_charges) || 0;
                
                tableHtml += `
                    <tr>
                        <td><strong>${formatDate(s.session_date)}</strong></td>
                        <td>${s.total_trades || 0}</td>
                        <td>${s.winning_trades || 0}</td>
                        <td>${winRate}%</td>
                        <td class="${grossPnl >= 0 ? 'profit' : 'loss'}">₹${Math.round(grossPnl)}</td>
                        <td style="color:#ff9800;">₹${Math.round(charges)}</td>
                        <td class="${netPnl >= 0 ? 'profit' : 'loss'}">₹${Math.round(netPnl)}</td>
                    </tr>
                `;
            });
            document.getElementById('pnl-history-body').innerHTML = tableHtml || '<tr><td colspan="7" style="text-align:center;color:#999;">No data</td></tr>';
        }
        
        function formatDate(dateStr) {
            const date = new Date(dateStr);
            return date.toLocaleDateString('en-IN', { day: '2-digit', month: 'short' });
        }
    </script>
</body>
</html>
"""
