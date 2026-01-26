// =============================================================================
// MFT Trading Dashboard - Theme System
// =============================================================================

export interface ThemeColors {
  background: string;
  foreground: string;
  card: string;
  cardForeground: string;
  popover: string;
  popoverForeground: string;
  primary: string;
  primaryForeground: string;
  secondary: string;
  secondaryForeground: string;
  muted: string;
  mutedForeground: string;
  accent: string;
  accentForeground: string;
  destructive: string;
  destructiveForeground: string;
  border: string;
  input: string;
  ring: string;
  // Trading specific
  profit: string;
  loss: string;
  bullish: string;
  bearish: string;
  neutral: string;
}

export interface Theme {
  name: string;
  label: string;
  isDark: boolean;
  colors: ThemeColors;
}

export const themes: Record<string, Theme> = {
  dark: {
    name: 'dark',
    label: 'Dark Mode',
    isDark: true,
    colors: {
      background: '#0f172a',
      foreground: '#f8fafc',
      card: '#1e293b',
      cardForeground: '#f8fafc',
      popover: '#1e293b',
      popoverForeground: '#f8fafc',
      primary: '#3b82f6',
      primaryForeground: '#ffffff',
      secondary: '#334155',
      secondaryForeground: '#f8fafc',
      muted: '#334155',
      mutedForeground: '#94a3b8',
      accent: '#334155',
      accentForeground: '#f8fafc',
      destructive: '#ef4444',
      destructiveForeground: '#ffffff',
      border: '#334155',
      input: '#334155',
      ring: '#3b82f6',
      profit: '#22c55e',
      loss: '#ef4444',
      bullish: '#22c55e',
      bearish: '#ef4444',
      neutral: '#94a3b8',
    },
  },
  light: {
    name: 'light',
    label: 'Light Mode',
    isDark: false,
    colors: {
      background: '#ffffff',
      foreground: '#0f172a',
      card: '#f8fafc',
      cardForeground: '#0f172a',
      popover: '#ffffff',
      popoverForeground: '#0f172a',
      primary: '#2563eb',
      primaryForeground: '#ffffff',
      secondary: '#f1f5f9',
      secondaryForeground: '#0f172a',
      muted: '#f1f5f9',
      mutedForeground: '#64748b',
      accent: '#f1f5f9',
      accentForeground: '#0f172a',
      destructive: '#dc2626',
      destructiveForeground: '#ffffff',
      border: '#e2e8f0',
      input: '#e2e8f0',
      ring: '#2563eb',
      profit: '#16a34a',
      loss: '#dc2626',
      bullish: '#16a34a',
      bearish: '#dc2626',
      neutral: '#64748b',
    },
  },
  bloomberg: {
    name: 'bloomberg',
    label: 'Bloomberg Terminal',
    isDark: true,
    colors: {
      background: '#000000',
      foreground: '#ff6600',
      card: '#1a1a1a',
      cardForeground: '#ff6600',
      popover: '#1a1a1a',
      popoverForeground: '#ff6600',
      primary: '#ff6600',
      primaryForeground: '#000000',
      secondary: '#2a2a2a',
      secondaryForeground: '#ff6600',
      muted: '#2a2a2a',
      mutedForeground: '#cc5500',
      accent: '#2a2a2a',
      accentForeground: '#ff6600',
      destructive: '#ff0000',
      destructiveForeground: '#ffffff',
      border: '#333333',
      input: '#333333',
      ring: '#ff6600',
      profit: '#00ff00',
      loss: '#ff0000',
      bullish: '#00ff00',
      bearish: '#ff0000',
      neutral: '#ff6600',
    },
  },
  tradingview: {
    name: 'tradingview',
    label: 'TradingView',
    isDark: true,
    colors: {
      background: '#131722',
      foreground: '#d1d4dc',
      card: '#1e222d',
      cardForeground: '#d1d4dc',
      popover: '#1e222d',
      popoverForeground: '#d1d4dc',
      primary: '#2962ff',
      primaryForeground: '#ffffff',
      secondary: '#2a2e39',
      secondaryForeground: '#d1d4dc',
      muted: '#2a2e39',
      mutedForeground: '#787b86',
      accent: '#2a2e39',
      accentForeground: '#d1d4dc',
      destructive: '#f23645',
      destructiveForeground: '#ffffff',
      border: '#2a2e39',
      input: '#2a2e39',
      ring: '#2962ff',
      profit: '#26a69a',
      loss: '#ef5350',
      bullish: '#26a69a',
      bearish: '#ef5350',
      neutral: '#787b86',
    },
  },
  midnight: {
    name: 'midnight',
    label: 'Midnight Blue',
    isDark: true,
    colors: {
      background: '#0d1117',
      foreground: '#c9d1d9',
      card: '#161b22',
      cardForeground: '#c9d1d9',
      popover: '#161b22',
      popoverForeground: '#c9d1d9',
      primary: '#58a6ff',
      primaryForeground: '#0d1117',
      secondary: '#21262d',
      secondaryForeground: '#c9d1d9',
      muted: '#21262d',
      mutedForeground: '#8b949e',
      accent: '#21262d',
      accentForeground: '#c9d1d9',
      destructive: '#f85149',
      destructiveForeground: '#ffffff',
      border: '#30363d',
      input: '#30363d',
      ring: '#58a6ff',
      profit: '#3fb950',
      loss: '#f85149',
      bullish: '#3fb950',
      bearish: '#f85149',
      neutral: '#8b949e',
    },
  },
  cyberpunk: {
    name: 'cyberpunk',
    label: 'Cyberpunk',
    isDark: true,
    colors: {
      background: '#0a0a0f',
      foreground: '#00ffff',
      card: '#12121a',
      cardForeground: '#00ffff',
      popover: '#12121a',
      popoverForeground: '#00ffff',
      primary: '#ff00ff',
      primaryForeground: '#000000',
      secondary: '#1a1a2e',
      secondaryForeground: '#00ffff',
      muted: '#1a1a2e',
      mutedForeground: '#00cccc',
      accent: '#1a1a2e',
      accentForeground: '#00ffff',
      destructive: '#ff0055',
      destructiveForeground: '#ffffff',
      border: '#2a2a4a',
      input: '#2a2a4a',
      ring: '#ff00ff',
      profit: '#00ff88',
      loss: '#ff0055',
      bullish: '#00ff88',
      bearish: '#ff0055',
      neutral: '#00cccc',
    },
  },
};

// Apply theme to CSS variables
export function applyTheme(themeName: string) {
  const theme = themes[themeName];
  if (!theme) return;

  const root = document.documentElement;
  
  Object.entries(theme.colors).forEach(([key, value]) => {
    // Convert camelCase to kebab-case
    const cssVar = key.replace(/([A-Z])/g, '-$1').toLowerCase();
    root.style.setProperty(`--${cssVar}`, value);
  });

  // Set dark mode class
  if (theme.isDark) {
    root.classList.add('dark');
  } else {
    root.classList.remove('dark');
  }
}

// Get theme from localStorage or system preference
export function getInitialTheme(): string {
  if (typeof window === 'undefined') return 'dark';
  
  const stored = localStorage.getItem('mft-theme');
  if (stored && themes[stored]) return stored;
  
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  return prefersDark ? 'dark' : 'light';
}

// Save theme to localStorage
export function saveTheme(themeName: string) {
  if (typeof window !== 'undefined') {
    localStorage.setItem('mft-theme', themeName);
  }
}

