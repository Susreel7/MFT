// =============================================================================
// MFT Trading Dashboard - User Preferences Store
// =============================================================================

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

// Widget configuration
interface Widget {
  id: string;
  name: string;
  visible: boolean;
  size: 'small' | 'medium' | 'large';
  order: number;
}

// Chart settings
interface ChartSettings {
  defaultTimeframe: string;
  chartStyle: 'candle' | 'line' | 'area' | 'bars';
  showGrid: boolean;
  showVolume: boolean;
  showCrosshair: boolean;
  autoScale: boolean;
  colorScheme: 'default' | 'colorblind' | 'monochrome';
  indicators: {
    sma: { enabled: boolean; period: number };
    ema: { enabled: boolean; period: number };
    rsi: { enabled: boolean; period: number };
    macd: { enabled: boolean };
    bollinger: { enabled: boolean; period: number; stdDev: number };
  };
}

// Notification preferences
interface NotificationPreferences {
  trade: { enabled: boolean; channels: string[] };
  risk: { enabled: boolean; channels: string[] };
  system: { enabled: boolean; channels: string[] };
  price: { enabled: boolean; channels: string[] };
  sound: boolean;
}

// Main preferences state
interface PreferencesState {
  // Theme
  theme: string;
  
  // Layout
  sidebarCollapsed: boolean;
  dashboardWidgets: Widget[];
  
  // Charts
  chartSettings: ChartSettings;
  
  // Notifications
  notifications: NotificationPreferences;
  
  // Trading defaults
  defaultSymbol: string;
  defaultQuantity: number;
  confirmOrders: boolean;
  
  // Actions
  setTheme: (theme: string) => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  setDashboardWidgets: (widgets: Widget[]) => void;
  setChartSettings: (settings: Partial<ChartSettings>) => void;
  setNotificationPreferences: (prefs: Partial<NotificationPreferences>) => void;
  setDefaultSymbol: (symbol: string) => void;
  setDefaultQuantity: (quantity: number) => void;
  setConfirmOrders: (confirm: boolean) => void;
  resetPreferences: () => void;
}

// Default values
const DEFAULT_WIDGETS: Widget[] = [
  { id: 'pnl', name: 'P&L Card', visible: true, size: 'medium', order: 0 },
  { id: 'position', name: 'Current Position', visible: true, size: 'medium', order: 1 },
  { id: 'regime', name: 'Market Regime', visible: true, size: 'small', order: 2 },
  { id: 'strategies', name: 'Active Strategies', visible: true, size: 'medium', order: 3 },
  { id: 'chart', name: 'Price Chart', visible: true, size: 'large', order: 4 },
  { id: 'features', name: 'Features Panel', visible: true, size: 'medium', order: 5 },
  { id: 'predictions', name: 'Predictions', visible: true, size: 'medium', order: 6 },
  { id: 'signals', name: 'Recent Signals', visible: true, size: 'medium', order: 7 },
  { id: 'system', name: 'System Status', visible: true, size: 'small', order: 8 },
];

const DEFAULT_CHART_SETTINGS: ChartSettings = {
  defaultTimeframe: '5m',
  chartStyle: 'candle',
  showGrid: true,
  showVolume: true,
  showCrosshair: true,
  autoScale: true,
  colorScheme: 'default',
  indicators: {
    sma: { enabled: false, period: 20 },
    ema: { enabled: false, period: 9 },
    rsi: { enabled: false, period: 14 },
    macd: { enabled: false },
    bollinger: { enabled: false, period: 20, stdDev: 2 },
  },
};

const DEFAULT_NOTIFICATIONS: NotificationPreferences = {
  trade: { enabled: true, channels: ['in_app', 'browser'] },
  risk: { enabled: true, channels: ['in_app', 'browser', 'email'] },
  system: { enabled: true, channels: ['in_app'] },
  price: { enabled: false, channels: ['in_app', 'browser'] },
  sound: true,
};

const DEFAULT_STATE = {
  theme: 'dark',
  sidebarCollapsed: false,
  dashboardWidgets: DEFAULT_WIDGETS,
  chartSettings: DEFAULT_CHART_SETTINGS,
  notifications: DEFAULT_NOTIFICATIONS,
  defaultSymbol: 'NIFTY',
  defaultQuantity: 1,
  confirmOrders: true,
};

export const usePreferencesStore = create<PreferencesState>()(
  persist(
    (set) => ({
      ...DEFAULT_STATE,

      setTheme: (theme) => set({ theme }),
      
      setSidebarCollapsed: (sidebarCollapsed) => set({ sidebarCollapsed }),
      
      setDashboardWidgets: (dashboardWidgets) => set({ dashboardWidgets }),
      
      setChartSettings: (settings) =>
        set((state) => ({
          chartSettings: { ...state.chartSettings, ...settings },
        })),
      
      setNotificationPreferences: (prefs) =>
        set((state) => ({
          notifications: { ...state.notifications, ...prefs },
        })),
      
      setDefaultSymbol: (defaultSymbol) => set({ defaultSymbol }),
      
      setDefaultQuantity: (defaultQuantity) => set({ defaultQuantity }),
      
      setConfirmOrders: (confirmOrders) => set({ confirmOrders }),
      
      resetPreferences: () => set(DEFAULT_STATE),
    }),
    {
      name: 'mft-preferences',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        theme: state.theme,
        sidebarCollapsed: state.sidebarCollapsed,
        dashboardWidgets: state.dashboardWidgets,
        chartSettings: state.chartSettings,
        notifications: state.notifications,
        defaultSymbol: state.defaultSymbol,
        defaultQuantity: state.defaultQuantity,
        confirmOrders: state.confirmOrders,
      }),
    }
  )
);

// Sync preferences across devices (optional - requires backend)
export async function syncPreferencesToServer(preferences: Partial<PreferencesState>) {
  try {
    const response = await fetch('/api/preferences', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(preferences),
    });
    return response.ok;
  } catch (error) {
    console.error('Failed to sync preferences:', error);
    return false;
  }
}

export async function loadPreferencesFromServer(): Promise<Partial<PreferencesState> | null> {
  try {
    const response = await fetch('/api/preferences');
    if (response.ok) {
      return await response.json();
    }
  } catch (error) {
    console.error('Failed to load preferences:', error);
  }
  return null;
}

