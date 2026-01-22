'use client';

import { useState, useEffect } from 'react';
import { cn } from '@/lib/utils';
import { themes, applyTheme, saveTheme, getInitialTheme, Theme } from '@/lib/themes';
import { Check, Palette, Moon, Sun, Monitor } from 'lucide-react';

interface ThemeSelectorProps {
  onThemeChange?: (themeName: string) => void;
}

export function ThemeSelector({ onThemeChange }: ThemeSelectorProps) {
  const [currentTheme, setCurrentTheme] = useState<string>('dark');
  const [previewTheme, setPreviewTheme] = useState<string | null>(null);

  useEffect(() => {
    const initial = getInitialTheme();
    setCurrentTheme(initial);
    applyTheme(initial);
  }, []);

  const handleThemeSelect = (themeName: string) => {
    setCurrentTheme(themeName);
    setPreviewTheme(null);
    applyTheme(themeName);
    saveTheme(themeName);
    onThemeChange?.(themeName);
  };

  const handlePreview = (themeName: string) => {
    setPreviewTheme(themeName);
    applyTheme(themeName);
  };

  const handlePreviewEnd = () => {
    if (previewTheme) {
      applyTheme(currentTheme);
      setPreviewTheme(null);
    }
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center gap-2">
        <Palette className="w-5 h-5 text-muted-foreground" />
        <h3 className="font-semibold">Theme</h3>
      </div>

      <div className="p-4">
        {/* Quick Toggle */}
        <div className="flex items-center gap-2 mb-4 p-1 bg-muted rounded-lg">
          <button
            onClick={() => handleThemeSelect('light')}
            className={cn(
              'flex-1 py-2 rounded flex items-center justify-center gap-2 transition-colors',
              currentTheme === 'light' ? 'bg-card shadow-sm' : 'hover:bg-card/50'
            )}
          >
            <Sun className="w-4 h-4" />
            Light
          </button>
          <button
            onClick={() => handleThemeSelect('dark')}
            className={cn(
              'flex-1 py-2 rounded flex items-center justify-center gap-2 transition-colors',
              currentTheme === 'dark' ? 'bg-card shadow-sm' : 'hover:bg-card/50'
            )}
          >
            <Moon className="w-4 h-4" />
            Dark
          </button>
          <button
            onClick={() => {
              const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
              handleThemeSelect(prefersDark ? 'dark' : 'light');
            }}
            className={cn(
              'flex-1 py-2 rounded flex items-center justify-center gap-2 transition-colors',
              'hover:bg-card/50'
            )}
          >
            <Monitor className="w-4 h-4" />
            System
          </button>
        </div>

        {/* Theme Cards */}
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
          {Object.values(themes).map((theme) => (
            <ThemeCard
              key={theme.name}
              theme={theme}
              isSelected={currentTheme === theme.name}
              isPreview={previewTheme === theme.name}
              onClick={() => handleThemeSelect(theme.name)}
              onMouseEnter={() => handlePreview(theme.name)}
              onMouseLeave={handlePreviewEnd}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

interface ThemeCardProps {
  theme: Theme;
  isSelected: boolean;
  isPreview: boolean;
  onClick: () => void;
  onMouseEnter: () => void;
  onMouseLeave: () => void;
}

function ThemeCard({
  theme,
  isSelected,
  isPreview,
  onClick,
  onMouseEnter,
  onMouseLeave,
}: ThemeCardProps) {
  return (
    <button
      onClick={onClick}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      className={cn(
        'relative p-3 rounded-lg border-2 transition-all text-left',
        isSelected
          ? 'border-primary'
          : isPreview
          ? 'border-primary/50'
          : 'border-transparent hover:border-muted-foreground/30'
      )}
      style={{ backgroundColor: theme.colors.card }}
    >
      {/* Preview Bars */}
      <div className="space-y-1 mb-3">
        <div
          className="h-2 w-full rounded"
          style={{ backgroundColor: theme.colors.primary }}
        />
        <div className="flex gap-1">
          <div
            className="h-2 flex-1 rounded"
            style={{ backgroundColor: theme.colors.profit }}
          />
          <div
            className="h-2 flex-1 rounded"
            style={{ backgroundColor: theme.colors.loss }}
          />
        </div>
        <div
          className="h-2 w-3/4 rounded"
          style={{ backgroundColor: theme.colors.muted }}
        />
      </div>

      {/* Label */}
      <p
        className="text-xs font-medium truncate"
        style={{ color: theme.colors.foreground }}
      >
        {theme.label}
      </p>

      {/* Selected Indicator */}
      {isSelected && (
        <div className="absolute top-2 right-2 w-5 h-5 bg-primary rounded-full flex items-center justify-center">
          <Check className="w-3 h-3 text-primary-foreground" />
        </div>
      )}
    </button>
  );
}

// Compact theme toggle for header
export function ThemeToggle() {
  const [isDark, setIsDark] = useState(true);

  useEffect(() => {
    const current = getInitialTheme();
    setIsDark(themes[current]?.isDark ?? true);
  }, []);

  const toggle = () => {
    const newTheme = isDark ? 'light' : 'dark';
    setIsDark(!isDark);
    applyTheme(newTheme);
    saveTheme(newTheme);
  };

  return (
    <button
      onClick={toggle}
      className="p-2 hover:bg-muted rounded-lg transition-colors"
      title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
    >
      {isDark ? <Moon className="w-5 h-5" /> : <Sun className="w-5 h-5" />}
    </button>
  );
}

