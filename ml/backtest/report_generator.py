"""
MFT Trading System - Backtest Report Generator
===============================================

Generate comprehensive HTML reports for backtest results:
- Equity curve chart
- Monthly returns heatmap
- Trade distribution
- Drawdown chart
- Key metrics summary

Reports saved to: ml/reports/backtest_{strategy}_{date}.html
"""

import json
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ReportGenerator:
    """Generate HTML reports for backtest results"""
    
    def __init__(self, output_dir: str = None):
        """
        Initialize report generator.
        
        Args:
            output_dir: Directory for reports (default: ml/reports/)
        """
        self.output_dir = Path(output_dir) if output_dir else Path("ml/reports")
        self.output_dir.mkdir(parents=True, exist_ok=True)
    
    def generate(
        self,
        result: Dict,
        output_path: str = None
    ) -> str:
        """
        Generate HTML report from backtest result.
        
        Args:
            result: Backtest result dictionary
            output_path: Custom output path (optional)
        
        Returns:
            Path to generated report
        """
        strategy = result.get('strategy', 'unknown')
        # Sanitize strategy name for filename
        strategy = strategy.replace('/', '_').replace('\\', '_').replace(' ', '_')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        if output_path is None:
            filename = f"backtest_{strategy}_{timestamp}.html"
            output_path = self.output_dir / filename
        else:
            output_path = Path(output_path)
        
        # Ensure parent directory exists
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        html = self._generate_html(result)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(html)
        
        logger.info(f"Report generated: {output_path}")
        return str(output_path)
    
    def _generate_html(self, result: Dict) -> str:
        """Generate complete HTML report"""
        metrics = result.get('metrics', {})
        
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Backtest Report - {result.get('strategy', 'Unknown')}</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        {self._get_css()}
    </style>
</head>
<body>
    <div class="container">
        <header class="header">
            <h1>📊 Backtest Report</h1>
            <div class="subtitle">{result.get('strategy', 'Unknown')} | {result.get('symbol', 'N/A')}</div>
            <div class="date-range">{result.get('start_date', '')[:10]} → {result.get('end_date', '')[:10]}</div>
        </header>
        
        <!-- Summary Cards -->
        <section class="summary-cards">
            <div class="card {self._get_pnl_class(metrics.get('net_profit', 0))}">
                <div class="card-label">Net Profit</div>
                <div class="card-value">₹{metrics.get('net_profit', 0):,.0f}</div>
                <div class="card-subtext">{metrics.get('total_return_pct', 0):.2f}% return</div>
            </div>
            <div class="card">
                <div class="card-label">CAGR</div>
                <div class="card-value">{metrics.get('cagr', 0):.2f}%</div>
            </div>
            <div class="card negative">
                <div class="card-label">Max Drawdown</div>
                <div class="card-value">{metrics.get('max_drawdown_pct', 0):.2f}%</div>
                <div class="card-subtext">₹{metrics.get('max_drawdown_amount', 0):,.0f}</div>
            </div>
            <div class="card">
                <div class="card-label">Sharpe Ratio</div>
                <div class="card-value">{metrics.get('sharpe_ratio', 0):.2f}</div>
            </div>
        </section>
        
        <!-- Equity Curve -->
        <section class="chart-section">
            <h2>📈 Equity Curve</h2>
            <div class="chart-container">
                <canvas id="equityChart"></canvas>
            </div>
        </section>
        
        <!-- Drawdown Chart -->
        <section class="chart-section">
            <h2>📉 Drawdown</h2>
            <div class="chart-container">
                <canvas id="drawdownChart"></canvas>
            </div>
        </section>
        
        <!-- Monthly Returns Heatmap -->
        <section class="chart-section">
            <h2>📅 Monthly Returns</h2>
            {self._generate_monthly_heatmap(result.get('monthly_returns', {}))}
        </section>
        
        <!-- Trade Metrics -->
        <section class="metrics-section">
            <h2>📊 Trade Statistics</h2>
            <div class="metrics-grid">
                <div class="metric-card">
                    <div class="metric-label">Total Trades</div>
                    <div class="metric-value">{metrics.get('total_trades', 0)}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Win Rate</div>
                    <div class="metric-value">{metrics.get('win_rate', 0):.1f}%</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Profit Factor</div>
                    <div class="metric-value">{self._format_ratio(metrics.get('profit_factor', 0))}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Avg Win/Loss</div>
                    <div class="metric-value">{self._format_ratio(metrics.get('avg_win_loss_ratio', 0))}</div>
                </div>
                <div class="metric-card positive">
                    <div class="metric-label">Avg Win</div>
                    <div class="metric-value">₹{metrics.get('avg_win', 0):,.0f}</div>
                </div>
                <div class="metric-card negative">
                    <div class="metric-label">Avg Loss</div>
                    <div class="metric-value">₹{metrics.get('avg_loss', 0):,.0f}</div>
                </div>
                <div class="metric-card positive">
                    <div class="metric-label">Largest Win</div>
                    <div class="metric-value">₹{metrics.get('largest_win', 0):,.0f}</div>
                </div>
                <div class="metric-card negative">
                    <div class="metric-label">Largest Loss</div>
                    <div class="metric-value">₹{abs(metrics.get('largest_loss', 0)):,.0f}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Max Consec. Wins</div>
                    <div class="metric-value">{metrics.get('max_consecutive_wins', 0)}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Max Consec. Losses</div>
                    <div class="metric-value">{metrics.get('max_consecutive_losses', 0)}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Sortino Ratio</div>
                    <div class="metric-value">{metrics.get('sortino_ratio', 0):.2f}</div>
                </div>
                <div class="metric-card">
                    <div class="metric-label">Recovery Factor</div>
                    <div class="metric-value">{metrics.get('recovery_factor', 0):.2f}</div>
                </div>
            </div>
        </section>
        
        <!-- Trade Distribution -->
        <section class="chart-section">
            <h2>📊 P&L Distribution</h2>
            <div class="chart-container small">
                <canvas id="pnlDistChart"></canvas>
            </div>
        </section>
        
        <!-- Trade List -->
        <section class="trades-section">
            <h2>📝 Trade Log</h2>
            <div class="table-container">
                {self._generate_trades_table(result.get('trades', []))}
            </div>
        </section>
        
        <footer class="footer">
            <p>Generated by MFT Backtesting Engine | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
            <p class="disclaimer">Past performance does not guarantee future results. Trade at your own risk.</p>
        </footer>
    </div>
    
    <script>
        {self._generate_charts_js(result)}
    </script>
</body>
</html>"""
        
        return html
    
    def _get_css(self) -> str:
        """Get CSS styles"""
        return """
        :root {
            --bg-dark: #0f0f14;
            --bg-card: #1a1a24;
            --bg-hover: #252535;
            --text-primary: #e8e6e3;
            --text-secondary: #8e8c89;
            --accent-green: #00d67d;
            --accent-red: #ff4757;
            --accent-blue: #3b82f6;
            --accent-purple: #8b5cf6;
            --border-color: #2d2d3d;
        }
        
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'JetBrains Mono', 'Fira Code', monospace;
            background: var(--bg-dark);
            color: var(--text-primary);
            line-height: 1.6;
        }
        
        .container {
            max-width: 1400px;
            margin: 0 auto;
            padding: 2rem;
        }
        
        .header {
            text-align: center;
            margin-bottom: 3rem;
            padding-bottom: 2rem;
            border-bottom: 1px solid var(--border-color);
        }
        
        .header h1 {
            font-size: 2.5rem;
            font-weight: 700;
            margin-bottom: 0.5rem;
            background: linear-gradient(135deg, var(--accent-blue), var(--accent-purple));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }
        
        .subtitle {
            font-size: 1.2rem;
            color: var(--text-secondary);
            margin-bottom: 0.25rem;
        }
        
        .date-range {
            font-size: 0.9rem;
            color: var(--accent-blue);
        }
        
        /* Summary Cards */
        .summary-cards {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1.5rem;
            margin-bottom: 3rem;
        }
        
        .card {
            background: var(--bg-card);
            border-radius: 12px;
            padding: 1.5rem;
            border: 1px solid var(--border-color);
            transition: transform 0.2s, box-shadow 0.2s;
        }
        
        .card:hover {
            transform: translateY(-4px);
            box-shadow: 0 8px 25px rgba(0, 0, 0, 0.3);
        }
        
        .card.positive {
            border-left: 4px solid var(--accent-green);
        }
        
        .card.negative {
            border-left: 4px solid var(--accent-red);
        }
        
        .card-label {
            font-size: 0.8rem;
            color: var(--text-secondary);
            text-transform: uppercase;
            letter-spacing: 0.5px;
            margin-bottom: 0.5rem;
        }
        
        .card-value {
            font-size: 1.8rem;
            font-weight: 700;
        }
        
        .card.positive .card-value {
            color: var(--accent-green);
        }
        
        .card.negative .card-value {
            color: var(--accent-red);
        }
        
        .card-subtext {
            font-size: 0.85rem;
            color: var(--text-secondary);
            margin-top: 0.25rem;
        }
        
        /* Chart Sections */
        .chart-section, .metrics-section, .trades-section {
            background: var(--bg-card);
            border-radius: 12px;
            padding: 2rem;
            margin-bottom: 2rem;
            border: 1px solid var(--border-color);
        }
        
        .chart-section h2, .metrics-section h2, .trades-section h2 {
            font-size: 1.3rem;
            margin-bottom: 1.5rem;
            color: var(--text-primary);
        }
        
        .chart-container {
            height: 350px;
            position: relative;
        }
        
        .chart-container.small {
            height: 250px;
        }
        
        /* Metrics Grid */
        .metrics-grid {
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
            gap: 1rem;
        }
        
        .metric-card {
            background: var(--bg-hover);
            border-radius: 8px;
            padding: 1rem;
            text-align: center;
        }
        
        .metric-card.positive .metric-value {
            color: var(--accent-green);
        }
        
        .metric-card.negative .metric-value {
            color: var(--accent-red);
        }
        
        .metric-label {
            font-size: 0.75rem;
            color: var(--text-secondary);
            margin-bottom: 0.5rem;
        }
        
        .metric-value {
            font-size: 1.2rem;
            font-weight: 600;
        }
        
        /* Monthly Heatmap */
        .heatmap-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
        }
        
        .heatmap-table th, .heatmap-table td {
            padding: 0.75rem;
            text-align: center;
            border: 1px solid var(--border-color);
        }
        
        .heatmap-table th {
            background: var(--bg-hover);
            color: var(--text-secondary);
            font-weight: 500;
        }
        
        .heatmap-cell {
            font-weight: 600;
        }
        
        .heatmap-positive {
            background: rgba(0, 214, 125, 0.2);
            color: var(--accent-green);
        }
        
        .heatmap-negative {
            background: rgba(255, 71, 87, 0.2);
            color: var(--accent-red);
        }
        
        /* Trades Table */
        .table-container {
            overflow-x: auto;
            max-height: 400px;
            overflow-y: auto;
        }
        
        .trades-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.8rem;
        }
        
        .trades-table th, .trades-table td {
            padding: 0.75rem;
            text-align: left;
            border-bottom: 1px solid var(--border-color);
        }
        
        .trades-table th {
            background: var(--bg-hover);
            color: var(--text-secondary);
            position: sticky;
            top: 0;
            font-weight: 500;
        }
        
        .trades-table tr:hover {
            background: var(--bg-hover);
        }
        
        .pnl-positive {
            color: var(--accent-green);
            font-weight: 600;
        }
        
        .pnl-negative {
            color: var(--accent-red);
            font-weight: 600;
        }
        
        /* Footer */
        .footer {
            text-align: center;
            padding: 2rem;
            color: var(--text-secondary);
            font-size: 0.85rem;
            border-top: 1px solid var(--border-color);
            margin-top: 2rem;
        }
        
        .disclaimer {
            font-size: 0.75rem;
            margin-top: 0.5rem;
            opacity: 0.7;
        }
        
        @media (max-width: 768px) {
            .container {
                padding: 1rem;
            }
            
            .header h1 {
                font-size: 1.8rem;
            }
            
            .summary-cards {
                grid-template-columns: repeat(2, 1fr);
            }
            
            .chart-container {
                height: 250px;
            }
        }
        """
    
    def _generate_charts_js(self, result: Dict) -> str:
        """Generate Chart.js initialization code"""
        equity_curve = result.get('equity_curve', [])
        equity_dates = result.get('equity_dates', [])
        drawdown_series = result.get('drawdown_series', [])
        trades = result.get('trades', [])
        
        # Format dates for display
        labels = [d[:10] if len(d) >= 10 else d for d in equity_dates]
        
        # Sample data if too many points
        sample_rate = max(1, len(labels) // 500)
        sampled_labels = labels[::sample_rate]
        sampled_equity = equity_curve[::sample_rate]
        sampled_drawdown = drawdown_series[::sample_rate] if drawdown_series else []
        
        # P&L distribution
        pnls = [t.get('pnl', 0) for t in trades]
        
        return f"""
        // Equity Curve Chart
        const equityCtx = document.getElementById('equityChart').getContext('2d');
        new Chart(equityCtx, {{
            type: 'line',
            data: {{
                labels: {json.dumps(sampled_labels)},
                datasets: [{{
                    label: 'Portfolio Value',
                    data: {json.dumps(sampled_equity)},
                    borderColor: '#3b82f6',
                    backgroundColor: 'rgba(59, 130, 246, 0.1)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    borderWidth: 2
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{
                    legend: {{
                        display: false
                    }}
                }},
                scales: {{
                    x: {{
                        display: true,
                        ticks: {{
                            maxTicksLimit: 10,
                            color: '#8e8c89'
                        }},
                        grid: {{
                            color: '#2d2d3d'
                        }}
                    }},
                    y: {{
                        display: true,
                        ticks: {{
                            color: '#8e8c89',
                            callback: function(value) {{
                                return '₹' + value.toLocaleString();
                            }}
                        }},
                        grid: {{
                            color: '#2d2d3d'
                        }}
                    }}
                }}
            }}
        }});
        
        // Drawdown Chart
        const ddCtx = document.getElementById('drawdownChart').getContext('2d');
        new Chart(ddCtx, {{
            type: 'line',
            data: {{
                labels: {json.dumps(sampled_labels)},
                datasets: [{{
                    label: 'Drawdown %',
                    data: {json.dumps(sampled_drawdown)},
                    borderColor: '#ff4757',
                    backgroundColor: 'rgba(255, 71, 87, 0.2)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    borderWidth: 2
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{
                    legend: {{
                        display: false
                    }}
                }},
                scales: {{
                    x: {{
                        display: true,
                        ticks: {{
                            maxTicksLimit: 10,
                            color: '#8e8c89'
                        }},
                        grid: {{
                            color: '#2d2d3d'
                        }}
                    }},
                    y: {{
                        display: true,
                        reverse: true,
                        ticks: {{
                            color: '#8e8c89',
                            callback: function(value) {{
                                return value.toFixed(1) + '%';
                            }}
                        }},
                        grid: {{
                            color: '#2d2d3d'
                        }}
                    }}
                }}
            }}
        }});
        
        // P&L Distribution
        const pnlData = {json.dumps(pnls)};
        const pnlBins = [];
        const binSize = 1000;
        const minPnl = Math.min(...pnlData, -5000);
        const maxPnl = Math.max(...pnlData, 5000);
        
        for (let i = Math.floor(minPnl / binSize) * binSize; i <= maxPnl; i += binSize) {{
            pnlBins.push({{
                label: '₹' + i.toLocaleString(),
                count: pnlData.filter(p => p >= i && p < i + binSize).length
            }});
        }}
        
        const pnlDistCtx = document.getElementById('pnlDistChart').getContext('2d');
        new Chart(pnlDistCtx, {{
            type: 'bar',
            data: {{
                labels: pnlBins.map(b => b.label),
                datasets: [{{
                    label: 'Trade Count',
                    data: pnlBins.map(b => b.count),
                    backgroundColor: pnlBins.map(b => {{
                        const val = parseInt(b.label.replace(/[₹,]/g, ''));
                        return val >= 0 ? 'rgba(0, 214, 125, 0.7)' : 'rgba(255, 71, 87, 0.7)';
                    }}),
                    borderRadius: 4
                }}]
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                plugins: {{
                    legend: {{
                        display: false
                    }}
                }},
                scales: {{
                    x: {{
                        ticks: {{
                            color: '#8e8c89',
                            maxRotation: 45
                        }},
                        grid: {{
                            display: false
                        }}
                    }},
                    y: {{
                        ticks: {{
                            color: '#8e8c89'
                        }},
                        grid: {{
                            color: '#2d2d3d'
                        }}
                    }}
                }}
            }}
        }});
        """
    
    def _generate_monthly_heatmap(self, monthly_returns: Dict) -> str:
        """Generate monthly returns heatmap table"""
        if not monthly_returns:
            return '<p style="color: var(--text-secondary);">No monthly data available</p>'
        
        months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 
                  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
        
        html = '<table class="heatmap-table"><thead><tr><th>Year</th>'
        for month in months:
            html += f'<th>{month}</th>'
        html += '<th>Total</th></tr></thead><tbody>'
        
        for year in sorted(monthly_returns.keys()):
            html += f'<tr><td><strong>{year}</strong></td>'
            year_total = 0
            
            for month in months:
                ret = monthly_returns[year].get(month, None)
                if ret is not None:
                    year_total += ret
                    cell_class = 'heatmap-positive' if ret >= 0 else 'heatmap-negative'
                    html += f'<td class="heatmap-cell {cell_class}">{ret:.1f}%</td>'
                else:
                    html += '<td>-</td>'
            
            total_class = 'heatmap-positive' if year_total >= 0 else 'heatmap-negative'
            html += f'<td class="heatmap-cell {total_class}"><strong>{year_total:.1f}%</strong></td></tr>'
        
        html += '</tbody></table>'
        return html
    
    def _generate_trades_table(self, trades: List[Dict]) -> str:
        """Generate trades table HTML"""
        if not trades:
            return '<p style="color: var(--text-secondary);">No trades executed</p>'
        
        html = '''<table class="trades-table">
        <thead>
            <tr>
                <th>#</th>
                <th>Date</th>
                <th>Type</th>
                <th>Symbol</th>
                <th>Entry</th>
                <th>Exit</th>
                <th>Qty</th>
                <th>Gross P&L</th>
                <th>Costs</th>
                <th>Net P&L</th>
            </tr>
        </thead>
        <tbody>'''
        
        for i, trade in enumerate(trades[:100], 1):  # Limit to 100 trades
            timestamp = trade.get('timestamp', '')[:10] if trade.get('timestamp') else '-'
            side = trade.get('side', 'N/A')
            symbol = trade.get('symbol', 'N/A')
            entry = trade.get('entry_price', 0)
            exit_price = trade.get('exit_price', 0)
            qty = trade.get('quantity', 0)
            gross_pnl = trade.get('gross_pnl', 0)
            costs = trade.get('total_costs', 0)
            net_pnl = trade.get('net_pnl', 0)
            
            pnl_class = 'pnl-positive' if net_pnl >= 0 else 'pnl-negative'
            
            html += f'''<tr>
                <td>{i}</td>
                <td>{timestamp}</td>
                <td>{side}</td>
                <td>{symbol}</td>
                <td>₹{entry:,.2f}</td>
                <td>₹{exit_price:,.2f}</td>
                <td>{qty}</td>
                <td>₹{gross_pnl:,.0f}</td>
                <td>₹{costs:,.0f}</td>
                <td class="{pnl_class}">₹{net_pnl:,.0f}</td>
            </tr>'''
        
        if len(trades) > 100:
            html += f'<tr><td colspan="10" style="text-align: center; color: var(--text-secondary);">... and {len(trades) - 100} more trades</td></tr>'
        
        html += '</tbody></table>'
        return html
    
    def _get_pnl_class(self, pnl: float) -> str:
        """Get CSS class based on P&L"""
        if pnl > 0:
            return 'positive'
        elif pnl < 0:
            return 'negative'
        return ''
    
    def _format_ratio(self, value: float) -> str:
        """Format ratio value"""
        if value == float('inf'):
            return '∞'
        return f'{value:.2f}'

