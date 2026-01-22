'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { X, Maximize2, Minimize2, Download, Printer, Share2, Link2, Check } from 'lucide-react';

interface ReportViewerProps {
  reportHtml?: string;
  reportUrl?: string;
  isOpen: boolean;
  onClose: () => void;
}

export function ReportViewer({ reportHtml, reportUrl, isOpen, onClose }: ReportViewerProps) {
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [copied, setCopied] = useState(false);

  if (!isOpen) return null;

  const handlePrint = () => {
    window.print();
  };

  const handleDownload = () => {
    if (reportHtml) {
      const blob = new Blob([reportHtml], { type: 'text/html' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'backtest_report.html';
      a.click();
    }
  };

  const handleShare = async () => {
    const shareUrl = reportUrl || window.location.href;
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      console.error('Failed to copy:', err);
    }
  };

  const sampleReportHtml = `
    <!DOCTYPE html>
    <html>
    <head>
      <title>Backtest Report</title>
      <style>
        body { font-family: system-ui, -apple-system, sans-serif; padding: 20px; background: #0f172a; color: #e2e8f0; }
        h1 { color: #3b82f6; }
        .metric { padding: 10px; margin: 5px 0; background: #1e293b; border-radius: 8px; }
        .positive { color: #22c55e; }
        .negative { color: #ef4444; }
        table { width: 100%; border-collapse: collapse; margin-top: 20px; }
        th, td { padding: 10px; text-align: left; border-bottom: 1px solid #334155; }
        th { background: #1e293b; }
      </style>
    </head>
    <body>
      <h1>Backtest Report</h1>
      <p>Generated: ${new Date().toLocaleString()}</p>
      
      <h2>Summary</h2>
      <div class="metric">
        <strong>Total Return:</strong> <span class="positive">+₹75,090 (+37.55%)</span>
      </div>
      <div class="metric">
        <strong>Win Rate:</strong> 98.0% (48 wins / 1 loss)
      </div>
      <div class="metric">
        <strong>Sharpe Ratio:</strong> 2.45
      </div>
      <div class="metric">
        <strong>Max Drawdown:</strong> <span class="negative">-3.2% (₹6,400)</span>
      </div>
      
      <h2>Strategy Performance</h2>
      <table>
        <thead>
          <tr>
            <th>Strategy</th>
            <th>Trades</th>
            <th>Win Rate</th>
            <th>P&L</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Long Straddle</td>
            <td>48</td>
            <td>98%</td>
            <td class="positive">+₹73,953</td>
          </tr>
          <tr>
            <td>Iron Condor</td>
            <td>1</td>
            <td>100%</td>
            <td class="positive">+₹1,136</td>
          </tr>
        </tbody>
      </table>
    </body>
    </html>
  `;

  return (
    <div
      className={cn(
        'fixed z-50 bg-background flex flex-col transition-all',
        isFullscreen ? 'inset-0' : 'inset-4 rounded-lg border border-border shadow-xl'
      )}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-border bg-muted/30">
        <h2 className="font-semibold">Backtest Report</h2>
        <div className="flex items-center gap-2">
          <button
            onClick={handleDownload}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
          >
            <Download className="w-4 h-4" />
            Download
          </button>
          <button
            onClick={handlePrint}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
          >
            <Printer className="w-4 h-4" />
            Print
          </button>
          <button
            onClick={handleShare}
            className="flex items-center gap-1.5 px-3 py-1.5 text-sm border border-border rounded-lg hover:bg-muted"
          >
            {copied ? <Check className="w-4 h-4 text-green-500" /> : <Link2 className="w-4 h-4" />}
            {copied ? 'Copied!' : 'Copy Link'}
          </button>
          <button
            onClick={() => setIsFullscreen(!isFullscreen)}
            className="p-2 hover:bg-muted rounded-lg"
          >
            {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>
          <button onClick={onClose} className="p-2 hover:bg-muted rounded-lg">
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {reportUrl ? (
          <iframe
            src={reportUrl}
            className="w-full h-full border-0"
            title="Backtest Report"
          />
        ) : (
          <iframe
            srcDoc={reportHtml || sampleReportHtml}
            className="w-full h-full border-0"
            title="Backtest Report"
          />
        )}
      </div>
    </div>
  );
}

