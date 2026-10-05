'use client';

import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { apiClient } from '@/lib/api-client';
import { StrategyCard } from '@/components/strategies/strategy-card';
import { StrategyConfig } from '@/components/strategies/strategy-config';
import { SignalHistory } from '@/components/strategies/signal-history';
import { StrategyComparison } from '@/components/strategies/strategy-comparison';
import { cn, formatCurrency } from '@/lib/utils';
import { Zap, BarChart3, History, GitCompare, Plus } from 'lucide-react';

type ViewTab = 'cards' | 'signals' | 'compare';

type StrategyType = 'debit_spread' | 'credit_spread' | 'iron_condor' | 'straddle' | 'directional';
type StrategyStatus = 'in_trade' | 'waiting' | 'disabled';

interface LocalStrategy {
  id: string;
  name: string;
  type: StrategyType;
  enabled: boolean;
  status: StrategyStatus;
  winRate: number;
  sharpeRatio: number;
  tradesToday: number;
  pnlToday: number;
  tradesTotal: number;
  pnlTotal: number;
}

// Sample strategies data
const SAMPLE_STRATEGIES: LocalStrategy[] = [
  {
    id: '1',
    name: 'momentum_breakout',
    type: 'debit_spread',
    enabled: true,
    status: 'in_trade',
    winRate: 0.45,
    sharpeRatio: 1.2,
    tradesToday: 2,
    pnlToday: 1250,
    tradesTotal: 156,
    pnlTotal: 45000,
  },
  {
    id: '2',
    name: 'range_trading',
    type: 'credit_spread',
    enabled: true,
    status: 'waiting',
    winRate: 0.65,
    sharpeRatio: 0.9,
    tradesToday: 1,
    pnlToday: 800,
    tradesTotal: 245,
    pnlTotal: 32000,
  },
  {
    id: '3',
    name: 'iron_condor',
    type: 'iron_condor',
    enabled: true,
    status: 'waiting',
    winRate: 0.72,
    sharpeRatio: 1.5,
    tradesToday: 0,
    pnlToday: 0,
    tradesTotal: 89,
    pnlTotal: 28500,
  },
  {
    id: '4',
    name: 'expiry_day_straddle',
    type: 'straddle',
    enabled: false,
    status: 'disabled',
    winRate: 0.38,
    sharpeRatio: 0.7,
    tradesToday: 0,
    pnlToday: 0,
    tradesTotal: 48,
    pnlTotal: 15200,
  },
  {
    id: '5',
    name: 'iv_crush',
    type: 'credit_spread',
    enabled: true,
    status: 'waiting',
    winRate: 0.58,
    sharpeRatio: 1.1,
    tradesToday: 0,
    pnlToday: 0,
    tradesTotal: 67,
    pnlTotal: 18900,
  },
  {
    id: '6',
    name: 'trend_following',
    type: 'directional',
    enabled: false,
    status: 'disabled',
    winRate: 0.42,
    sharpeRatio: 0.85,
    tradesToday: 0,
    pnlToday: 0,
    tradesTotal: 34,
    pnlTotal: 8500,
  },
];

export default function StrategiesPage() {
  const queryClient = useQueryClient();
  const [viewTab, setViewTab] = useState<ViewTab>('cards');
  const [configStrategy, setConfigStrategy] = useState<string | null>(null);
  const [strategies, setStrategies] = useState(SAMPLE_STRATEGIES);

  // Fetch strategies from API (fallback to sample)
  const { data: apiStrategies } = useQuery({
    queryKey: ['strategies'],
    queryFn: () => apiClient.getStrategies(),
    refetchInterval: 30000,
  });

  const activeStrategies = strategies.filter((s) => s.enabled);
  const totalPnlToday = strategies.reduce((sum, s) => sum + s.pnlToday, 0);
  const activeSignals = strategies.filter((s) => s.status === 'in_trade').length;

  const handleToggle = (id: string, enabled: boolean) => {
    setStrategies((prev) =>
      prev.map((s): LocalStrategy =>
        s.id === id ? { ...s, enabled, status: enabled ? 'waiting' : 'disabled' } : s
      )
    );
  };

  const tabs = [
    { id: 'cards', label: 'Strategies', icon: Zap },
    { id: 'signals', label: 'Signal History', icon: History },
    { id: 'compare', label: 'Comparison', icon: GitCompare },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Strategy Management</h1>
          <p className="text-muted-foreground">Configure and monitor trading strategies</p>
        </div>
      </div>

      {/* Overview Stats */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-muted-foreground">Total Strategies</p>
              <p className="text-3xl font-bold">{strategies.length}</p>
            </div>
            <Zap className="w-8 h-8 text-muted-foreground" />
          </div>
        </div>
        <div className="bg-card rounded-lg border border-green-500/50 p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-green-500">Enabled</p>
              <p className="text-3xl font-bold text-green-500">{activeStrategies.length}</p>
            </div>
            <div className="w-8 h-8 rounded-full bg-green-500/20 flex items-center justify-center">
              <span className="text-green-500 font-bold">{activeStrategies.length}</span>
            </div>
          </div>
        </div>
        <div className="bg-card rounded-lg border border-primary/50 p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-primary">Active Signals</p>
              <p className="text-3xl font-bold text-primary">{activeSignals}</p>
            </div>
            <div className="w-8 h-8 rounded-full bg-primary/20 flex items-center justify-center">
              <span className="w-3 h-3 rounded-full bg-primary animate-pulse" />
            </div>
          </div>
        </div>
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-muted-foreground">Today&apos;s P&amp;L</p>
              <p className={cn(
                'text-3xl font-bold font-mono',
                totalPnlToday > 0 ? 'text-green-500' : totalPnlToday < 0 ? 'text-red-500' : ''
              )}>
                {formatCurrency(totalPnlToday, { showSign: true })}
              </p>
            </div>
            <BarChart3 className="w-8 h-8 text-muted-foreground" />
          </div>
        </div>
      </div>

      {/* Tab Navigation */}
      <div className="flex items-center gap-2 border-b border-border">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setViewTab(tab.id as ViewTab)}
            className={cn(
              'flex items-center gap-2 px-4 py-2 border-b-2 transition-colors',
              viewTab === tab.id
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground'
            )}
          >
            <tab.icon className="w-4 h-4" />
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {viewTab === 'cards' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {strategies.map((strategy) => (
            <StrategyCard
              key={strategy.id}
              {...strategy}
              onToggle={(enabled) => handleToggle(strategy.id, enabled)}
              onConfigure={() => setConfigStrategy(strategy.name)}
              onBacktest={() => window.location.href = `/backtest?strategy=${strategy.name}`}
              onViewHistory={() => setViewTab('signals')}
            />
          ))}
        </div>
      )}

      {viewTab === 'signals' && <SignalHistory />}

      {viewTab === 'compare' && <StrategyComparison />}

      {/* Strategy Config Modal */}
      <StrategyConfig
        strategyName={configStrategy || ''}
        isOpen={!!configStrategy}
        onClose={() => setConfigStrategy(null)}
        onSave={(config) => {
          console.log('Saving config:', config);
          setConfigStrategy(null);
        }}
      />
    </div>
  );
}
