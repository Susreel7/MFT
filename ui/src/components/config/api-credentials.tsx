'use client';

import { useState } from 'react';
import { cn, formatDateTime, getRelativeTime } from '@/lib/utils';
import { Key, RefreshCw, Shield, CheckCircle, XCircle, Eye, EyeOff, Loader2 } from 'lucide-react';

interface ApiCredentialsProps {
  apiKey?: string;
  accessToken?: string;
  tokenExpiry?: string;
  lastRefresh?: string;
  isConnected?: boolean;
  onRefreshToken?: () => void;
  onTestConnection?: () => void;
}

export function ApiCredentials({
  apiKey = 'kite_xxxxxxxxxxxxxx',
  accessToken = 'xxxx....xxxx',
  tokenExpiry = '2026-01-17T06:00:00',
  lastRefresh = '2026-01-16T09:15:00',
  isConnected = true,
  onRefreshToken,
  onTestConnection,
}: ApiCredentialsProps) {
  const [showApiKey, setShowApiKey] = useState(false);
  const [showToken, setShowToken] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isTesting, setIsTesting] = useState(false);

  const handleRefresh = async () => {
    setIsRefreshing(true);
    await new Promise((r) => setTimeout(r, 2000));
    onRefreshToken?.();
    setIsRefreshing(false);
  };

  const handleTest = async () => {
    setIsTesting(true);
    await new Promise((r) => setTimeout(r, 1500));
    onTestConnection?.();
    setIsTesting(false);
  };

  const isTokenExpiringSoon = new Date(tokenExpiry).getTime() - Date.now() < 2 * 60 * 60 * 1000;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Key className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">API Credentials</h3>
        </div>
        <div className="flex items-center gap-2">
          {isConnected ? (
            <span className="flex items-center gap-1 text-xs text-green-500">
              <CheckCircle className="w-4 h-4" />
              Connected
            </span>
          ) : (
            <span className="flex items-center gap-1 text-xs text-red-500">
              <XCircle className="w-4 h-4" />
              Disconnected
            </span>
          )}
        </div>
      </div>

      <div className="p-4 space-y-4">
        {/* API Key */}
        <div>
          <label className="block text-sm font-medium mb-1">Zerodha API Key</label>
          <div className="relative">
            <input
              type={showApiKey ? 'text' : 'password'}
              value={apiKey}
              readOnly
              className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-10"
            />
            <button
              onClick={() => setShowApiKey(!showApiKey)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              {showApiKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Access Token */}
        <div>
          <label className="block text-sm font-medium mb-1">Access Token</label>
          <div className="relative">
            <input
              type={showToken ? 'text' : 'password'}
              value={accessToken}
              readOnly
              className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono pr-10"
            />
            <button
              onClick={() => setShowToken(!showToken)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
            >
              {showToken ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Token Status */}
        <div className={cn(
          'p-3 rounded-lg',
          isTokenExpiringSoon ? 'bg-yellow-500/10 border border-yellow-500/30' : 'bg-green-500/10 border border-green-500/30'
        )}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-sm font-medium">Token Status</span>
            <span className={cn(
              'text-xs px-2 py-0.5 rounded',
              isTokenExpiringSoon ? 'bg-yellow-500/20 text-yellow-500' : 'bg-green-500/20 text-green-500'
            )}>
              {isTokenExpiringSoon ? 'Expiring Soon' : 'Valid'}
            </span>
          </div>
          <div className="grid grid-cols-2 gap-4 text-sm">
            <div>
              <p className="text-xs text-muted-foreground">Expires</p>
              <p className="font-mono">{formatDateTime(tokenExpiry)}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">Last Refresh</p>
              <p className="font-mono">{getRelativeTime(lastRefresh)}</p>
            </div>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-2">
          <button
            onClick={handleRefresh}
            disabled={isRefreshing}
            className="flex-1 py-2 border border-border rounded-lg flex items-center justify-center gap-2 hover:bg-muted transition-colors disabled:opacity-50"
          >
            {isRefreshing ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <RefreshCw className="w-4 h-4" />
            )}
            Refresh Token
          </button>
          <button
            onClick={handleTest}
            disabled={isTesting}
            className="flex-1 py-2 border border-border rounded-lg flex items-center justify-center gap-2 hover:bg-muted transition-colors disabled:opacity-50"
          >
            {isTesting ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Shield className="w-4 h-4" />
            )}
            Test Connection
          </button>
        </div>

        {/* Connection Info */}
        <div className="p-3 bg-muted/30 rounded-lg">
          <h4 className="text-xs font-medium text-muted-foreground mb-2">Connection Info</h4>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Broker:</span>
              <span>Zerodha</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Latency:</span>
              <span className="text-green-500">12ms</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Rate Limit:</span>
              <span>10 req/s</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">WebSocket:</span>
              <span className="text-green-500">Connected</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

