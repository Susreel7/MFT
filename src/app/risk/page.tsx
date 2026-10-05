'use client';

import { useState } from 'react';
import { LimitGauge, CircularGauge } from '@/components/risk/limit-gauge';
import { GreeksPanel } from '@/components/risk/greeks-panel';
import { KillSwitchPanel } from '@/components/risk/kill-switch-panel';
import { RiskEventsLog } from '@/components/risk/risk-events-log';
import { ExposureChart } from '@/components/risk/exposure-chart';
import { PreTradeCheck } from '@/components/risk/pre-trade-check';
import { cn, formatCurrency } from '@/lib/utils';
import { ShieldAlert, BarChart3, Activity, AlertTriangle } from 'lucide-react';

export default function RiskPage() {
  const [isKillSwitchActive, setIsKillSwitchActive] = useState(false);

  const handleActivateKillSwitch = (reason: string) => {
    console.log('Kill switch activated:', reason);
    setIsKillSwitchActive(true);
  };

  const handleResetKillSwitch = () => {
    console.log('Kill switch reset');
    setIsKillSwitchActive(false);
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <AlertTriangle className="w-6 h-6 text-yellow-500" />
            Risk Dashboard
          </h1>
          <p className="text-muted-foreground">Monitor and manage trading risk in real-time</p>
        </div>
        <button
          onClick={() => handleActivateKillSwitch('Manual activation')}
          disabled={isKillSwitchActive}
          className={cn(
            'px-6 py-3 rounded-lg font-bold flex items-center gap-2 transition-all',
            isKillSwitchActive
              ? 'bg-muted text-muted-foreground cursor-not-allowed'
              : 'bg-red-500 text-white hover:bg-red-600 animate-pulse'
          )}
        >
          <ShieldAlert className="w-5 h-5" />
          {isKillSwitchActive ? 'KILL SWITCH ACTIVE' : 'KILL SWITCH'}
        </button>
      </div>

      {/* Kill Switch Alert Banner */}
      {isKillSwitchActive && (
        <div className="bg-red-500/20 border-2 border-red-500 rounded-lg p-4 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <ShieldAlert className="w-6 h-6 text-red-500 animate-pulse" />
            <div>
              <p className="font-bold text-red-500">Kill Switch is Active</p>
              <p className="text-sm text-muted-foreground">All trading has been halted</p>
            </div>
          </div>
          <button
            onClick={handleResetKillSwitch}
            className="px-4 py-2 bg-green-500 text-white rounded-lg font-bold hover:bg-green-600"
          >
            Reset Kill Switch
          </button>
        </div>
      )}

      {/* Daily Limits */}
      <div>
        <h2 className="text-lg font-semibold mb-4">Daily Limits</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <LimitGauge
            label="Daily P&L"
            current={-1200}
            limit={-3000}
            isInverted={true}
            size="lg"
          />
          <LimitGauge
            label="Trade Count"
            current={2}
            limit={3}
            size="lg"
          />
          <LimitGauge
            label="Margin Used"
            current={45000}
            limit={80000}
            size="lg"
          />
        </div>
      </div>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column - Greeks & Kill Switch */}
        <div className="lg:col-span-2 space-y-6">
          <GreeksPanel />
          <ExposureChart />
        </div>

        {/* Right Column - Kill Switch & Events */}
        <div className="space-y-6">
          <KillSwitchPanel
            isActive={isKillSwitchActive}
            onActivate={handleActivateKillSwitch}
            onReset={handleResetKillSwitch}
          />
          <RiskEventsLog maxHeight={300} />
        </div>
      </div>

      {/* Pre-Trade Check */}
      <PreTradeCheck />

      {/* Additional Stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="bg-card rounded-lg border border-border p-4">
          <p className="text-sm text-muted-foreground">Open Positions</p>
          <p className="text-2xl font-bold">2</p>
        </div>
        <div className="bg-card rounded-lg border border-border p-4">
          <p className="text-sm text-muted-foreground">Unrealized P&L</p>
          <p className="text-2xl font-bold font-mono text-green-500">+₹850</p>
        </div>
        <div className="bg-card rounded-lg border border-border p-4">
          <p className="text-sm text-muted-foreground">API Latency</p>
          <p className="text-2xl font-bold font-mono">12ms</p>
        </div>
        <div className="bg-card rounded-lg border border-border p-4">
          <p className="text-sm text-muted-foreground">Time Remaining</p>
          <p className="text-2xl font-bold font-mono">2:15:00</p>
        </div>
      </div>
    </div>
  );
}
