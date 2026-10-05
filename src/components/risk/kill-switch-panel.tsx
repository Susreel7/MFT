'use client';

import { useState } from 'react';
import { cn, formatDateTime } from '@/lib/utils';
import { ShieldAlert, Check, X, AlertTriangle, Clock, Power, History, Lock } from 'lucide-react';

interface KillSwitchStatus {
  name: string;
  status: 'ok' | 'warning' | 'triggered';
  message: string;
  value?: string | number;
}

interface KillSwitchHistory {
  date: string;
  reason: string;
  duration: string;
  manual: boolean;
}

interface KillSwitchPanelProps {
  isActive?: boolean;
  statuses?: KillSwitchStatus[];
  history?: KillSwitchHistory[];
  onActivate?: (reason: string) => void;
  onReset?: () => void;
}

const DEFAULT_STATUSES: KillSwitchStatus[] = [
  { name: 'Daily Loss Limit', status: 'ok', message: 'Within limit', value: '-₹1,200 / -₹3,000' },
  { name: 'Consecutive Losses', status: 'ok', message: '0 of 3', value: '0/3' },
  { name: 'API Health', status: 'ok', message: 'Connected', value: '12ms' },
  { name: 'IV Spike', status: 'ok', message: 'VIX normal', value: '14.5' },
  { name: 'End of Day', status: 'ok', message: '2h 15m remaining', value: '2:15:00' },
];

const DEFAULT_HISTORY: KillSwitchHistory[] = [
  { date: '2026-01-10T14:30:00', reason: 'Daily loss limit reached', duration: '45m', manual: false },
  { date: '2026-01-08T11:20:00', reason: 'Manual activation (testing)', duration: '5m', manual: true },
  { date: '2026-01-03T09:45:00', reason: 'API connectivity issues', duration: '12m', manual: false },
];

export function KillSwitchPanel({
  isActive = false,
  statuses = DEFAULT_STATUSES,
  history = DEFAULT_HISTORY,
  onActivate,
  onReset,
}: KillSwitchPanelProps) {
  const [showConfirm, setShowConfirm] = useState<'activate' | 'reset' | null>(null);
  const [reason, setReason] = useState('');
  const [showHistory, setShowHistory] = useState(false);

  const handleActivate = () => {
    if (reason.trim()) {
      onActivate?.(reason);
      setShowConfirm(null);
      setReason('');
    }
  };

  const handleReset = () => {
    onReset?.();
    setShowConfirm(null);
  };

  const triggeredCount = statuses.filter((s) => s.status === 'triggered').length;
  const warningCount = statuses.filter((s) => s.status === 'warning').length;

  return (
    <div className={cn(
      'bg-card rounded-lg border-2 overflow-hidden transition-colors',
      isActive ? 'border-red-500 bg-red-500/5' : 'border-border'
    )}>
      {/* Header */}
      <div className={cn(
        'px-4 py-3 border-b flex items-center justify-between',
        isActive ? 'bg-red-500/20 border-red-500/30' : 'bg-muted/30 border-border'
      )}>
        <div className="flex items-center gap-2">
          <ShieldAlert className={cn('w-5 h-5', isActive ? 'text-red-500' : 'text-muted-foreground')} />
          <h3 className="font-semibold">Kill Switch Status</h3>
        </div>
        {isActive && (
          <span className="px-2 py-1 bg-red-500 text-white text-xs rounded font-bold animate-pulse">
            ACTIVE
          </span>
        )}
      </div>

      {/* Active Alert */}
      {isActive && (
        <div className="p-4 border-b border-red-500/30 bg-red-500/10">
          <div className="flex items-center gap-2 mb-2">
            <AlertTriangle className="w-5 h-5 text-red-500" />
            <span className="font-bold text-red-500">Kill Switch is Active</span>
          </div>
          <p className="text-sm text-muted-foreground">
            All trading has been halted. Review the triggers below and reset when ready.
          </p>
        </div>
      )}

      {/* Status Checks */}
      <div className="p-4 space-y-2">
        {statuses.map((status) => (
          <div
            key={status.name}
            className={cn(
              'flex items-center justify-between p-2 rounded-lg',
              status.status === 'triggered' && 'bg-red-500/10',
              status.status === 'warning' && 'bg-yellow-500/10'
            )}
          >
            <div className="flex items-center gap-2">
              {status.status === 'ok' && <Check className="w-4 h-4 text-green-500" />}
              {status.status === 'warning' && <AlertTriangle className="w-4 h-4 text-yellow-500" />}
              {status.status === 'triggered' && <X className="w-4 h-4 text-red-500" />}
              <span className="text-sm">{status.name}</span>
            </div>
            <div className="flex items-center gap-2">
              <span className={cn(
                'text-sm',
                status.status === 'ok' && 'text-green-500',
                status.status === 'warning' && 'text-yellow-500',
                status.status === 'triggered' && 'text-red-500'
              )}>
                {status.message}
              </span>
              {status.value && (
                <span className="text-xs text-muted-foreground font-mono">({status.value})</span>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* Actions */}
      <div className="p-4 border-t border-border">
        {!showConfirm ? (
          <div className="flex items-center gap-2">
            {!isActive ? (
              <button
                onClick={() => setShowConfirm('activate')}
                className="flex-1 py-2 bg-red-500 text-white rounded-lg font-bold flex items-center justify-center gap-2 hover:bg-red-600 transition-colors"
              >
                <Power className="w-4 h-4" />
                Activate Kill Switch
              </button>
            ) : (
              <button
                onClick={() => setShowConfirm('reset')}
                className="flex-1 py-2 bg-green-500 text-white rounded-lg font-bold flex items-center justify-center gap-2 hover:bg-green-600 transition-colors"
              >
                <Lock className="w-4 h-4" />
                Reset Kill Switch
              </button>
            )}
            <button
              onClick={() => setShowHistory(!showHistory)}
              className="px-4 py-2 border border-border rounded-lg hover:bg-muted transition-colors"
            >
              <History className="w-4 h-4" />
            </button>
          </div>
        ) : (
          <div className="space-y-3">
            {showConfirm === 'activate' && (
              <>
                <p className="text-sm text-muted-foreground">
                  This will immediately halt all trading. Enter a reason:
                </p>
                <input
                  type="text"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Reason for activation..."
                  className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
                  autoFocus
                />
                <div className="flex gap-2">
                  <button
                    onClick={() => setShowConfirm(null)}
                    className="flex-1 py-2 border border-border rounded-lg hover:bg-muted"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleActivate}
                    disabled={!reason.trim()}
                    className="flex-1 py-2 bg-red-500 text-white rounded-lg font-bold disabled:opacity-50"
                  >
                    Confirm Activation
                  </button>
                </div>
              </>
            )}
            {showConfirm === 'reset' && (
              <>
                <p className="text-sm text-muted-foreground">
                  Are you sure you want to reset the kill switch and resume trading?
                </p>
                <div className="flex gap-2">
                  <button
                    onClick={() => setShowConfirm(null)}
                    className="flex-1 py-2 border border-border rounded-lg hover:bg-muted"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleReset}
                    className="flex-1 py-2 bg-green-500 text-white rounded-lg font-bold"
                  >
                    Confirm Reset
                  </button>
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* History */}
      {showHistory && (
        <div className="px-4 pb-4">
          <h4 className="text-sm font-medium mb-2">Activation History</h4>
          <div className="space-y-2">
            {history.map((h, i) => (
              <div key={i} className="p-2 bg-muted/30 rounded-lg text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">{formatDateTime(h.date)}</span>
                  <span className={cn(
                    'text-xs px-1.5 py-0.5 rounded',
                    h.manual ? 'bg-blue-500/10 text-blue-500' : 'bg-red-500/10 text-red-500'
                  )}>
                    {h.manual ? 'Manual' : 'Auto'}
                  </span>
                </div>
                <p className="mt-1">{h.reason}</p>
                <p className="text-xs text-muted-foreground">Duration: {h.duration}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

