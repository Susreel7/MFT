#!/usr/bin/env python3
"""
MFT Trading System - Enhanced Report Generator
===============================================

Features:
- Modern UI/UX design
- Strategy filters
- Interactive charts
- Per-strategy breakdown
- Detailed trade log
- Performance heatmaps

Author: MFT Trading System
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any
import numpy as np

PROJECT_ROOT = Path(__file__).parent.parent


class ReportGenerator:
    """Generate enhanced HTML reports"""
    
    def __init__(self, output_dir: str = None):
        self.output_dir = Path(output_dir or PROJECT_ROOT / 'ml' / 'reports')
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def generate(self, trades: List, equity_curve: List[float],
                initial_capital: float, run_id: str,
                strategies: List[str] = None) -> str:
        """Generate comprehensive HTML report"""
        
        metrics = self._calculate_metrics(trades, equity_curve, initial_capital)
        strategy_stats = self._strategy_breakdown(trades)
        exit_stats = self._exit_breakdown(trades)
        
        # Build HTML
        html = self._build_html(
            trades, metrics, strategy_stats, exit_stats,
            equity_curve, initial_capital, run_id, strategies or []
        )
        
        report_path = self.output_dir / f'mft_report_{run_id}.html'
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(html)
        
        return str(report_path)
    
    def _calculate_metrics(self, trades: List, equity_curve: List[float],
                          initial_capital: float) -> Dict:
        """Calculate performance metrics"""
        if not trades:
            return {'total_trades': 0, 'final_capital': initial_capital}
        
        pnls = [t.net_pnl for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        
        total_return = sum(pnls)
        final_capital = initial_capital + total_return
        
        # Drawdown
        if equity_curve:
            equity = np.array(equity_curve)
            running_max = np.maximum.accumulate(equity)
            drawdowns = (running_max - equity) / running_max * 100
            max_drawdown = np.max(drawdowns) if len(drawdowns) > 0 else 0
        else:
            max_drawdown = 0
        
        # Sharpe
        if len(pnls) > 1:
            sharpe = np.mean(pnls) / np.std(pnls) * np.sqrt(252) if np.std(pnls) > 0 else 0
        else:
            sharpe = 0
        
        return {
            'total_trades': len(trades),
            'winning_trades': len(wins),
            'losing_trades': len(losses),
            'win_rate': len(wins) / len(trades) * 100 if trades else 0,
            'total_return': total_return,
            'return_pct': total_return / initial_capital * 100,
            'final_capital': final_capital,
            'gross_profit': sum(wins),
            'gross_loss': sum(losses),
            'profit_factor': abs(sum(wins) / sum(losses)) if losses and sum(losses) != 0 else 999,
            'avg_win': np.mean(wins) if wins else 0,
            'avg_loss': np.mean(losses) if losses else 0,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe,
            'total_costs': sum(t.costs for t in trades),
            'avg_hold_minutes': np.mean([t.hold_minutes for t in trades]) if trades else 0,
        }
    
    def _strategy_breakdown(self, trades: List) -> Dict:
        """Break down by strategy"""
        breakdown = {}
        for trade in trades:
            s = trade.strategy
            if s not in breakdown:
                breakdown[s] = {'trades': 0, 'wins': 0, 'losses': 0, 'pnl': 0, 'costs': 0}
            breakdown[s]['trades'] += 1
            breakdown[s]['pnl'] += trade.net_pnl
            breakdown[s]['costs'] += trade.costs
            if trade.net_pnl > 0:
                breakdown[s]['wins'] += 1
            else:
                breakdown[s]['losses'] += 1
        
        for s, stats in breakdown.items():
            stats['win_rate'] = stats['wins'] / stats['trades'] * 100 if stats['trades'] > 0 else 0
            stats['avg_pnl'] = stats['pnl'] / stats['trades'] if stats['trades'] > 0 else 0
        
        return breakdown
    
    def _exit_breakdown(self, trades: List) -> Dict:
        """Break down by exit reason"""
        breakdown = {}
        for trade in trades:
            r = trade.exit_reason
            if r not in breakdown:
                breakdown[r] = {'count': 0, 'pnl': 0}
            breakdown[r]['count'] += 1
            breakdown[r]['pnl'] += trade.net_pnl
        return breakdown
    
    def _build_html(self, trades: List, metrics: Dict, strategy_stats: Dict,
                   exit_stats: Dict, equity_curve: List[float],
                   initial_capital: float, run_id: str,
                   strategies: List[str]) -> str:
        """Build the HTML report"""
        
        # Strategy options for filter
        strategy_options = ''.join([f'<option value="{s}">{s}</option>' for s in sorted(set(t.strategy for t in trades))])
        
        # Trade rows
        trade_rows = []
        for t in trades:
            pnl_class = "profit" if t.net_pnl > 0 else "loss"
            legs_str = ', '.join([f"{l['side']} {l['qty']}L {l['type']}{l['strike']}" for l in t.legs])
            
            trade_rows.append(f"""
            <tr class="trade-row {pnl_class}" data-strategy="{t.strategy}" data-exit="{t.exit_reason}">
                <td>{t.trade_id}</td>
                <td><span class="strategy-badge">{t.strategy}</span></td>
                <td>{t.structure}</td>
                <td class="{t.direction.lower()}">{t.direction}</td>
                <td class="entry-reason">{t.entry_reason[:80]}...</td>
                <td>{t.entry_time.strftime('%Y-%m-%d %H:%M') if t.entry_time else ''}</td>
                <td>{t.exit_time.strftime('%Y-%m-%d %H:%M') if t.exit_time else ''}</td>
                <td><span class="exit-badge exit-{t.exit_reason.lower().replace('_', '-')}">{t.exit_reason}</span></td>
                <td>{t.spot_at_entry:.2f}</td>
                <td>{t.spot_at_exit:.2f}</td>
                <td>{t.ce_bought}</td>
                <td>{t.ce_sold}</td>
                <td>{t.pe_bought}</td>
                <td>{t.pe_sold}</td>
                <td class="legs-cell">{legs_str}</td>
                <td>{t.hold_minutes:.0f}</td>
                <td class="{pnl_class}">Rs.{t.gross_pnl:,.2f}</td>
                <td>Rs.{t.costs:,.2f}</td>
                <td class="{pnl_class} net-pnl">Rs.{t.net_pnl:,.2f}</td>
            </tr>
            """)
        
        # Strategy stats rows
        strategy_rows = []
        for s, stats in sorted(strategy_stats.items(), key=lambda x: x[1]['pnl'], reverse=True):
            pnl_class = "profit" if stats['pnl'] > 0 else "loss"
            strategy_rows.append(f"""
            <tr>
                <td><span class="strategy-badge">{s}</span></td>
                <td>{stats['trades']}</td>
                <td class="profit">{stats['wins']}</td>
                <td class="loss">{stats['losses']}</td>
                <td>{stats['win_rate']:.1f}%</td>
                <td class="{pnl_class}">Rs.{stats['pnl']:,.2f}</td>
                <td>Rs.{stats['avg_pnl']:,.2f}</td>
                <td>Rs.{stats['costs']:,.2f}</td>
            </tr>
            """)
        
        # Exit reason rows
        exit_rows = []
        for r, stats in sorted(exit_stats.items(), key=lambda x: x[1]['count'], reverse=True):
            pnl_class = "profit" if stats['pnl'] > 0 else "loss"
            exit_rows.append(f"""
            <tr>
                <td><span class="exit-badge exit-{r.lower().replace('_', '-')}">{r}</span></td>
                <td>{stats['count']}</td>
                <td class="{pnl_class}">Rs.{stats['pnl']:,.2f}</td>
            </tr>
            """)
        
        equity_data = json.dumps(equity_curve[-2000:] if len(equity_curve) > 2000 else equity_curve)
        
        return f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MFT Trading Report - {run_id}</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>
        :root {{
            --bg-dark: #0a0a1a;
            --bg-card: #12122a;
            --bg-card-hover: #1a1a3a;
            --accent-green: #00ff88;
            --accent-red: #ff4466;
            --accent-blue: #00d4ff;
            --accent-purple: #a855f7;
            --accent-yellow: #fbbf24;
            --text-primary: #f0f0f0;
            --text-secondary: #8888aa;
            --border-color: rgba(255,255,255,0.08);
        }}
        
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        
        body {{
            font-family: 'Inter', sans-serif;
            background: var(--bg-dark);
            color: var(--text-primary);
            min-height: 100vh;
            line-height: 1.6;
        }}
        
        .container {{ max-width: 1800px; margin: 0 auto; padding: 20px; }}
        
        /* Header */
        .header {{
            text-align: center;
            padding: 40px 0;
            background: linear-gradient(135deg, var(--bg-card) 0%, #1a1a40 100%);
            border-radius: 20px;
            margin-bottom: 30px;
            border: 1px solid var(--border-color);
        }}
        
        .header h1 {{
            font-size: 2.8em;
            font-weight: 700;
            background: linear-gradient(135deg, var(--accent-green), var(--accent-blue));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 10px;
        }}
        
        .header-meta {{
            color: var(--text-secondary);
            font-size: 0.95em;
        }}
        
        /* Section headers */
        .section-header {{
            display: flex;
            align-items: center;
            gap: 15px;
            margin: 35px 0 20px;
            padding-bottom: 10px;
            border-bottom: 2px solid var(--accent-blue);
        }}
        
        .section-header h2 {{
            font-size: 1.4em;
            font-weight: 600;
            color: var(--accent-blue);
        }}
        
        /* Metrics Grid */
        .metrics-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        
        .metric-card {{
            background: var(--bg-card);
            border-radius: 16px;
            padding: 24px;
            text-align: center;
            border: 1px solid var(--border-color);
            transition: all 0.3s ease;
        }}
        
        .metric-card:hover {{
            transform: translateY(-4px);
            border-color: var(--accent-blue);
            box-shadow: 0 10px 30px rgba(0, 212, 255, 0.1);
        }}
        
        .metric-card h3 {{
            font-size: 0.85em;
            color: var(--text-secondary);
            margin-bottom: 10px;
            font-weight: 500;
            text-transform: uppercase;
            letter-spacing: 0.5px;
        }}
        
        .metric-card .value {{
            font-size: 2em;
            font-weight: 700;
        }}
        
        .profit {{ color: var(--accent-green); }}
        .loss {{ color: var(--accent-red); }}
        .bullish {{ color: var(--accent-green); }}
        .bearish {{ color: var(--accent-red); }}
        .neutral {{ color: var(--accent-yellow); }}
        
        /* Charts */
        .chart-container {{
            background: var(--bg-card);
            border-radius: 16px;
            padding: 25px;
            margin-bottom: 30px;
            border: 1px solid var(--border-color);
        }}
        
        /* Filters */
        .filters {{
            display: flex;
            gap: 15px;
            margin-bottom: 20px;
            flex-wrap: wrap;
            align-items: center;
            background: var(--bg-card);
            padding: 20px;
            border-radius: 12px;
            border: 1px solid var(--border-color);
        }}
        
        .filter-group {{
            display: flex;
            align-items: center;
            gap: 8px;
        }}
        
        .filter-group label {{
            color: var(--text-secondary);
            font-size: 0.9em;
            font-weight: 500;
        }}
        
        .filter-group select, .filter-group input {{
            background: var(--bg-dark);
            border: 1px solid var(--border-color);
            color: var(--text-primary);
            padding: 10px 15px;
            border-radius: 8px;
            font-size: 0.9em;
            cursor: pointer;
            min-width: 150px;
        }}
        
        .filter-group select:focus, .filter-group input:focus {{
            outline: none;
            border-color: var(--accent-blue);
        }}
        
        .btn {{
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-purple));
            border: none;
            color: white;
            padding: 10px 20px;
            border-radius: 8px;
            cursor: pointer;
            font-weight: 600;
            transition: all 0.3s ease;
        }}
        
        .btn:hover {{
            transform: scale(1.05);
            box-shadow: 0 5px 20px rgba(0, 212, 255, 0.3);
        }}
        
        /* Tables */
        .table-container {{
            overflow-x: auto;
            background: var(--bg-card);
            border-radius: 16px;
            border: 1px solid var(--border-color);
        }}
        
        table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.88em;
        }}
        
        th {{
            background: linear-gradient(135deg, #1a1a40, #252560);
            color: var(--accent-blue);
            padding: 15px 12px;
            text-align: left;
            font-weight: 600;
            white-space: nowrap;
            position: sticky;
            top: 0;
            z-index: 10;
        }}
        
        td {{
            padding: 12px;
            border-bottom: 1px solid var(--border-color);
        }}
        
        tr:hover {{
            background: var(--bg-card-hover);
        }}
        
        tr.hidden {{ display: none; }}
        
        .entry-reason {{
            max-width: 250px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            color: var(--text-secondary);
            font-size: 0.85em;
        }}
        
        .legs-cell {{
            max-width: 200px;
            font-size: 0.8em;
            color: var(--text-secondary);
        }}
        
        .net-pnl {{
            font-weight: 700;
        }}
        
        /* Badges */
        .strategy-badge {{
            background: linear-gradient(135deg, var(--accent-purple), #6366f1);
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 0.78em;
            font-weight: 600;
            white-space: nowrap;
        }}
        
        .exit-badge {{
            padding: 4px 10px;
            border-radius: 20px;
            font-size: 0.78em;
            font-weight: 600;
        }}
        
        .exit-target-hit {{ background: var(--accent-green); color: #000; }}
        .exit-stop-loss {{ background: var(--accent-red); color: #fff; }}
        .exit-time-stop {{ background: var(--accent-yellow); color: #000; }}
        .exit-eod-exit {{ background: #6366f1; color: #fff; }}
        .exit-breakout-exit {{ background: #f97316; color: #fff; }}
        .exit-momentum-reversal {{ background: #ec4899; color: #fff; }}
        .exit-backtest-end {{ background: #64748b; color: #fff; }}
        
        /* Stats Summary */
        .stats-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }}
        
        .stats-card {{
            background: var(--bg-card);
            border-radius: 16px;
            padding: 20px;
            border: 1px solid var(--border-color);
        }}
        
        .stats-card h3 {{
            color: var(--accent-blue);
            margin-bottom: 15px;
            font-size: 1.1em;
        }}
        
        /* Options Legend */
        .legend {{
            display: flex;
            gap: 25px;
            justify-content: center;
            padding: 15px;
            background: var(--bg-card);
            border-radius: 12px;
            margin-bottom: 20px;
            flex-wrap: wrap;
        }}
        
        .legend-item {{
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 0.9em;
        }}
        
        .legend-color {{
            width: 16px;
            height: 16px;
            border-radius: 4px;
        }}
        
        /* Responsive */
        @media (max-width: 768px) {{
            .header h1 {{ font-size: 2em; }}
            .metrics-grid {{ grid-template-columns: repeat(2, 1fr); }}
            .filters {{ flex-direction: column; }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>MFT NIFTY Options Trading Report</h1>
            <div class="header-meta">
                <p>Run ID: {run_id} | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
                <p>Initial Capital: Rs.{initial_capital:,.0f} | Final Capital: Rs.{metrics.get('final_capital', initial_capital):,.0f}</p>
            </div>
        </div>
        
        <div class="legend">
            <div class="legend-item"><div class="legend-color" style="background:var(--accent-green)"></div>CE Bought</div>
            <div class="legend-item"><div class="legend-color" style="background:#22c55e"></div>CE Sold</div>
            <div class="legend-item"><div class="legend-color" style="background:var(--accent-blue)"></div>PE Bought</div>
            <div class="legend-item"><div class="legend-color" style="background:#0ea5e9"></div>PE Sold</div>
        </div>
        
        <div class="section-header"><h2>Performance Summary</h2></div>
        <div class="metrics-grid">
            <div class="metric-card">
                <h3>Total Return</h3>
                <div class="value {'profit' if metrics.get('total_return', 0) >= 0 else 'loss'}">
                    Rs.{metrics.get('total_return', 0):,.0f}
                </div>
            </div>
            <div class="metric-card">
                <h3>Return %</h3>
                <div class="value {'profit' if metrics.get('return_pct', 0) >= 0 else 'loss'}">
                    {metrics.get('return_pct', 0):.2f}%
                </div>
            </div>
            <div class="metric-card">
                <h3>Win Rate</h3>
                <div class="value" style="color:{'var(--accent-green)' if metrics.get('win_rate', 0) >= 50 else 'var(--accent-red)'}">
                    {metrics.get('win_rate', 0):.1f}%
                </div>
            </div>
            <div class="metric-card">
                <h3>Total Trades</h3>
                <div class="value">{metrics.get('total_trades', 0)}</div>
            </div>
            <div class="metric-card">
                <h3>Profit Factor</h3>
                <div class="value">{min(metrics.get('profit_factor', 0), 99):.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Max Drawdown</h3>
                <div class="value loss">{metrics.get('max_drawdown', 0):.2f}%</div>
            </div>
            <div class="metric-card">
                <h3>Sharpe Ratio</h3>
                <div class="value">{metrics.get('sharpe_ratio', 0):.2f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Hold Time</h3>
                <div class="value">{metrics.get('avg_hold_minutes', 0):.0f}m</div>
            </div>
            <div class="metric-card">
                <h3>Avg Win</h3>
                <div class="value profit">Rs.{metrics.get('avg_win', 0):,.0f}</div>
            </div>
            <div class="metric-card">
                <h3>Avg Loss</h3>
                <div class="value loss">Rs.{abs(metrics.get('avg_loss', 0)):,.0f}</div>
            </div>
            <div class="metric-card">
                <h3>Total Costs</h3>
                <div class="value">Rs.{metrics.get('total_costs', 0):,.0f}</div>
            </div>
            <div class="metric-card">
                <h3>Wins / Losses</h3>
                <div class="value"><span class="profit">{metrics.get('winning_trades', 0)}</span> / <span class="loss">{metrics.get('losing_trades', 0)}</span></div>
            </div>
        </div>
        
        <div class="section-header"><h2>Equity Curve</h2></div>
        <div class="chart-container">
            <canvas id="equityChart" height="80"></canvas>
        </div>
        
        <div class="stats-grid">
            <div class="stats-card">
                <h3>Strategy Performance</h3>
                <div class="table-container" style="max-height:400px;overflow-y:auto;">
                    <table>
                        <thead>
                            <tr>
                                <th>Strategy</th>
                                <th>Trades</th>
                                <th>Wins</th>
                                <th>Losses</th>
                                <th>Win Rate</th>
                                <th>Total P&L</th>
                                <th>Avg P&L</th>
                                <th>Costs</th>
                            </tr>
                        </thead>
                        <tbody>
                            {''.join(strategy_rows)}
                        </tbody>
                    </table>
                </div>
            </div>
            
            <div class="stats-card">
                <h3>Exit Reason Analysis</h3>
                <div class="table-container" style="max-height:400px;overflow-y:auto;">
                    <table>
                        <thead>
                            <tr>
                                <th>Exit Reason</th>
                                <th>Count</th>
                                <th>Total P&L</th>
                            </tr>
                        </thead>
                        <tbody>
                            {''.join(exit_rows)}
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
        
        <div class="section-header"><h2>Trade Log ({len(trades)} trades)</h2></div>
        
        <div class="filters">
            <div class="filter-group">
                <label>Strategy:</label>
                <select id="strategyFilter" onchange="filterTrades()">
                    <option value="all">All Strategies</option>
                    {strategy_options}
                </select>
            </div>
            <div class="filter-group">
                <label>Exit:</label>
                <select id="exitFilter" onchange="filterTrades()">
                    <option value="all">All Exits</option>
                    <option value="TARGET_HIT">Target Hit</option>
                    <option value="STOP_LOSS">Stop Loss</option>
                    <option value="TIME_STOP">Time Stop</option>
                    <option value="EOD_EXIT">EOD Exit</option>
                    <option value="BREAKOUT_EXIT">Breakout Exit</option>
                    <option value="MOMENTUM_REVERSAL">Momentum Reversal</option>
                </select>
            </div>
            <div class="filter-group">
                <label>P&L:</label>
                <select id="pnlFilter" onchange="filterTrades()">
                    <option value="all">All</option>
                    <option value="profit">Profit Only</option>
                    <option value="loss">Loss Only</option>
                </select>
            </div>
            <button class="btn" onclick="resetFilters()">Reset Filters</button>
        </div>
        
        <div class="table-container" style="max-height:600px;overflow-y:auto;">
            <table id="tradesTable">
                <thead>
                    <tr>
                        <th>#</th>
                        <th>Strategy</th>
                        <th>Structure</th>
                        <th>Direction</th>
                        <th>Entry Reason</th>
                        <th>Entry Time</th>
                        <th>Exit Time</th>
                        <th>Exit Reason</th>
                        <th>Entry Spot</th>
                        <th>Exit Spot</th>
                        <th>CE+</th>
                        <th>CE-</th>
                        <th>PE+</th>
                        <th>PE-</th>
                        <th>Legs</th>
                        <th>Hold</th>
                        <th>Gross P&L</th>
                        <th>Costs</th>
                        <th>Net P&L</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(trade_rows)}
                </tbody>
            </table>
        </div>
    </div>
    
    <script>
        // Equity Chart
        const ctx = document.getElementById('equityChart').getContext('2d');
        const equityData = {equity_data};
        
        new Chart(ctx, {{
            type: 'line',
            data: {{
                labels: equityData.map((_, i) => i),
                datasets: [{{
                    label: 'Equity',
                    data: equityData,
                    borderColor: '#00d4ff',
                    backgroundColor: 'rgba(0, 212, 255, 0.1)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    borderWidth: 2
                }}]
            }},
            options: {{
                responsive: true,
                plugins: {{ legend: {{ display: false }} }},
                scales: {{
                    y: {{
                        grid: {{ color: 'rgba(255,255,255,0.05)' }},
                        ticks: {{
                            color: '#888',
                            callback: function(value) {{ return 'Rs.' + value.toLocaleString(); }}
                        }}
                    }},
                    x: {{
                        grid: {{ display: false }},
                        ticks: {{ display: false }}
                    }}
                }},
                interaction: {{
                    intersect: false,
                    mode: 'index'
                }}
            }}
        }});
        
        // Filter functions
        function filterTrades() {{
            const strategyFilter = document.getElementById('strategyFilter').value;
            const exitFilter = document.getElementById('exitFilter').value;
            const pnlFilter = document.getElementById('pnlFilter').value;
            
            document.querySelectorAll('.trade-row').forEach(row => {{
                let show = true;
                
                if (strategyFilter !== 'all' && row.dataset.strategy !== strategyFilter) show = false;
                if (exitFilter !== 'all' && row.dataset.exit !== exitFilter) show = false;
                if (pnlFilter === 'profit' && row.classList.contains('loss')) show = false;
                if (pnlFilter === 'loss' && row.classList.contains('profit')) show = false;
                
                row.classList.toggle('hidden', !show);
            }});
        }}
        
        function resetFilters() {{
            document.getElementById('strategyFilter').value = 'all';
            document.getElementById('exitFilter').value = 'all';
            document.getElementById('pnlFilter').value = 'all';
            filterTrades();
        }}
    </script>
</body>
</html>'''

