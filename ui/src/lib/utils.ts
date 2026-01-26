// =============================================================================
// MFT Trading Dashboard - Utility Functions
// =============================================================================

import { type ClassValue, clsx } from 'clsx';
import { twMerge } from 'tailwind-merge';

// Combine Tailwind classes
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// Format currency (INR)
export function formatCurrency(
  value: number,
  options?: { compact?: boolean; showSign?: boolean }
): string {
  const { compact = false, showSign = false } = options || {};
  
  const sign = showSign && value > 0 ? '+' : '';
  
  if (compact) {
    if (Math.abs(value) >= 10000000) {
      return `${sign}₹${(value / 10000000).toFixed(2)}Cr`;
    }
    if (Math.abs(value) >= 100000) {
      return `${sign}₹${(value / 100000).toFixed(2)}L`;
    }
    if (Math.abs(value) >= 1000) {
      return `${sign}₹${(value / 1000).toFixed(1)}K`;
    }
  }
  
  return `${sign}₹${value.toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

// Format percentage
export function formatPercent(value: number, decimals: number = 2): string {
  const sign = value > 0 ? '+' : '';
  return `${sign}${(value * 100).toFixed(decimals)}%`;
}

// Format number with abbreviation
export function formatNumber(value: number, decimals: number = 2): string {
  if (Math.abs(value) >= 1e9) {
    return `${(value / 1e9).toFixed(decimals)}B`;
  }
  if (Math.abs(value) >= 1e6) {
    return `${(value / 1e6).toFixed(decimals)}M`;
  }
  if (Math.abs(value) >= 1e3) {
    return `${(value / 1e3).toFixed(decimals)}K`;
  }
  return value.toFixed(decimals);
}

// Format timestamp to readable time
export function formatTime(timestamp: number | string | Date): string {
  const date = new Date(timestamp);
  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

// Format date
export function formatDate(timestamp: number | string | Date): string {
  const date = new Date(timestamp);
  return date.toLocaleDateString('en-IN', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

// Format datetime
export function formatDateTime(timestamp: number | string | Date): string {
  return `${formatDate(timestamp)} ${formatTime(timestamp)}`;
}

// Get relative time (e.g., "2 minutes ago")
export function getRelativeTime(timestamp: number | string | Date): string {
  const now = new Date();
  const date = new Date(timestamp);
  const diffMs = now.getTime() - date.getTime();
  
  const seconds = Math.floor(diffMs / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  
  if (days > 0) return `${days}d ago`;
  if (hours > 0) return `${hours}h ago`;
  if (minutes > 0) return `${minutes}m ago`;
  if (seconds > 0) return `${seconds}s ago`;
  return 'just now';
}

// Get P&L color class
export function getPnLColorClass(value: number): string {
  if (value > 0) return 'text-profit';
  if (value < 0) return 'text-loss';
  return 'text-muted-foreground';
}

// Get P&L background class
export function getPnLBgClass(value: number): string {
  if (value > 0) return 'bg-profit/10';
  if (value < 0) return 'bg-loss/10';
  return 'bg-muted';
}

// Get direction color class
export function getDirectionColorClass(direction: string): string {
  switch (direction.toLowerCase()) {
    case 'bullish':
      return 'text-bullish';
    case 'bearish':
      return 'text-bearish';
    default:
      return 'text-neutral';
  }
}

// Get status color class
export function getStatusColorClass(status: string): string {
  switch (status.toLowerCase()) {
    case 'healthy':
    case 'connected':
    case 'filled':
    case 'executed':
    case 'pass':
      return 'text-green-500';
    case 'degraded':
    case 'partial':
    case 'warn':
      return 'text-yellow-500';
    case 'unhealthy':
    case 'disconnected':
    case 'failed':
    case 'rejected':
      return 'text-red-500';
    default:
      return 'text-muted-foreground';
  }
}

// Get status badge variant
export function getStatusBadgeVariant(status: string): 'default' | 'secondary' | 'destructive' | 'outline' {
  switch (status.toLowerCase()) {
    case 'healthy':
    case 'connected':
    case 'filled':
      return 'default';
    case 'degraded':
    case 'partial':
      return 'secondary';
    case 'unhealthy':
    case 'disconnected':
    case 'failed':
    case 'rejected':
      return 'destructive';
    default:
      return 'outline';
  }
}

// Calculate win rate
export function calculateWinRate(wins: number, total: number): number {
  if (total === 0) return 0;
  return wins / total;
}

// Calculate profit factor
export function calculateProfitFactor(grossProfit: number, grossLoss: number): number {
  if (grossLoss === 0) return grossProfit > 0 ? Infinity : 0;
  return Math.abs(grossProfit / grossLoss);
}

// Debounce function
export function debounce<T extends (...args: any[]) => any>(
  func: T,
  wait: number
): (...args: Parameters<T>) => void {
  let timeout: NodeJS.Timeout | null = null;
  
  return (...args: Parameters<T>) => {
    if (timeout) clearTimeout(timeout);
    timeout = setTimeout(() => func(...args), wait);
  };
}

// Throttle function
export function throttle<T extends (...args: any[]) => any>(
  func: T,
  limit: number
): (...args: Parameters<T>) => void {
  let inThrottle = false;
  
  return (...args: Parameters<T>) => {
    if (!inThrottle) {
      func(...args);
      inThrottle = true;
      setTimeout(() => (inThrottle = false), limit);
    }
  };
}

// Generate unique ID
export function generateId(): string {
  return Math.random().toString(36).substring(2, 9);
}

// Check if market is open (IST)
export function isMarketOpen(): boolean {
  const now = new Date();
  const istOffset = 5.5 * 60 * 60 * 1000;
  const istTime = new Date(now.getTime() + istOffset);
  
  const day = istTime.getUTCDay();
  const hours = istTime.getUTCHours();
  const minutes = istTime.getUTCMinutes();
  const time = hours * 60 + minutes;
  
  // Market open: Mon-Fri, 9:15 AM - 3:30 PM IST
  const marketOpen = 9 * 60 + 15;  // 9:15 AM
  const marketClose = 15 * 60 + 30; // 3:30 PM
  
  return day >= 1 && day <= 5 && time >= marketOpen && time <= marketClose;
}

// Get market status text
export function getMarketStatusText(): string {
  if (isMarketOpen()) return 'Market Open';
  return 'Market Closed';
}

// Sleep function
export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// Clamp value between min and max
export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

// Round to precision
export function roundTo(value: number, precision: number): number {
  const multiplier = Math.pow(10, precision);
  return Math.round(value * multiplier) / multiplier;
}

