'use client';

import { useState, useCallback } from 'react';
import { cn } from '@/lib/utils';
import { Layout, Eye, EyeOff, GripVertical, RotateCcw, Save, Maximize2, Minimize2 } from 'lucide-react';

interface Widget {
  id: string;
  name: string;
  visible: boolean;
  size: 'small' | 'medium' | 'large';
  order: number;
}

interface LayoutPreset {
  id: string;
  name: string;
  widgets: Widget[];
}

interface LayoutCustomizerProps {
  widgets?: Widget[];
  presets?: LayoutPreset[];
  onSave?: (widgets: Widget[]) => void;
  onReset?: () => void;
  onPresetSelect?: (presetId: string) => void;
}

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
  { id: 'greeks', name: 'Greeks Dashboard', visible: false, size: 'medium', order: 9 },
  { id: 'orderbook', name: 'Order Book', visible: false, size: 'medium', order: 10 },
];

const DEFAULT_PRESETS: LayoutPreset[] = [
  { id: 'default', name: 'Default', widgets: DEFAULT_WIDGETS },
  {
    id: 'trading',
    name: 'Trading Focus',
    widgets: DEFAULT_WIDGETS.map((w) => ({
      ...w,
      visible: ['chart', 'position', 'orderbook', 'greeks'].includes(w.id),
    })),
  },
  {
    id: 'analysis',
    name: 'Analysis',
    widgets: DEFAULT_WIDGETS.map((w) => ({
      ...w,
      visible: ['chart', 'features', 'predictions', 'regime'].includes(w.id),
    })),
  },
  {
    id: 'minimal',
    name: 'Minimal',
    widgets: DEFAULT_WIDGETS.map((w) => ({
      ...w,
      visible: ['pnl', 'position', 'chart'].includes(w.id),
    })),
  },
];

const SIZE_OPTIONS = [
  { value: 'small', label: 'S', title: 'Small' },
  { value: 'medium', label: 'M', title: 'Medium' },
  { value: 'large', label: 'L', title: 'Large' },
];

export function LayoutCustomizer({
  widgets: initialWidgets = DEFAULT_WIDGETS,
  presets = DEFAULT_PRESETS,
  onSave,
  onReset,
  onPresetSelect,
}: LayoutCustomizerProps) {
  const [widgets, setWidgets] = useState<Widget[]>(initialWidgets);
  const [hasChanges, setHasChanges] = useState(false);
  const [draggedId, setDraggedId] = useState<string | null>(null);

  const toggleWidget = (id: string) => {
    setWidgets((prev) =>
      prev.map((w) => (w.id === id ? { ...w, visible: !w.visible } : w))
    );
    setHasChanges(true);
  };

  const resizeWidget = (id: string, size: Widget['size']) => {
    setWidgets((prev) =>
      prev.map((w) => (w.id === id ? { ...w, size } : w))
    );
    setHasChanges(true);
  };

  const handleDragStart = (id: string) => {
    setDraggedId(id);
  };

  const handleDragOver = (e: React.DragEvent, targetId: string) => {
    e.preventDefault();
    if (!draggedId || draggedId === targetId) return;

    setWidgets((prev) => {
      const draggedIndex = prev.findIndex((w) => w.id === draggedId);
      const targetIndex = prev.findIndex((w) => w.id === targetId);
      
      const newWidgets = [...prev];
      const [dragged] = newWidgets.splice(draggedIndex, 1);
      newWidgets.splice(targetIndex, 0, dragged);
      
      return newWidgets.map((w, i) => ({ ...w, order: i }));
    });
    setHasChanges(true);
  };

  const handleDragEnd = () => {
    setDraggedId(null);
  };

  const handlePresetSelect = (presetId: string) => {
    const preset = presets.find((p) => p.id === presetId);
    if (preset) {
      setWidgets(preset.widgets);
      setHasChanges(true);
      onPresetSelect?.(presetId);
    }
  };

  const handleSave = () => {
    onSave?.(widgets);
    setHasChanges(false);
  };

  const handleReset = () => {
    setWidgets(DEFAULT_WIDGETS);
    setHasChanges(false);
    onReset?.();
  };

  const visibleCount = widgets.filter((w) => w.visible).length;

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Layout className="w-5 h-5 text-muted-foreground" />
          <h3 className="font-semibold">Layout Customizer</h3>
        </div>
        <span className="text-xs text-muted-foreground">
          {visibleCount} widgets visible
        </span>
      </div>

      {/* Presets */}
      <div className="p-4 border-b border-border">
        <p className="text-xs text-muted-foreground mb-2">Layout Presets</p>
        <div className="flex flex-wrap gap-2">
          {presets.map((preset) => (
            <button
              key={preset.id}
              onClick={() => handlePresetSelect(preset.id)}
              className="px-3 py-1.5 text-sm border border-border rounded hover:bg-muted transition-colors"
            >
              {preset.name}
            </button>
          ))}
        </div>
      </div>

      {/* Widget List */}
      <div className="p-4 space-y-2 max-h-96 overflow-y-auto">
        {widgets.map((widget) => (
          <div
            key={widget.id}
            draggable
            onDragStart={() => handleDragStart(widget.id)}
            onDragOver={(e) => handleDragOver(e, widget.id)}
            onDragEnd={handleDragEnd}
            className={cn(
              'flex items-center gap-3 p-3 rounded-lg border transition-all',
              widget.visible ? 'border-border bg-card' : 'border-border/50 bg-muted/20 opacity-60',
              draggedId === widget.id && 'ring-2 ring-primary'
            )}
          >
            <GripVertical className="w-4 h-4 text-muted-foreground cursor-grab" />
            
            <button
              onClick={() => toggleWidget(widget.id)}
              className="p-1.5 rounded hover:bg-muted"
            >
              {widget.visible ? (
                <Eye className="w-4 h-4 text-primary" />
              ) : (
                <EyeOff className="w-4 h-4 text-muted-foreground" />
              )}
            </button>

            <span className={cn(
              'flex-1 text-sm font-medium',
              !widget.visible && 'text-muted-foreground'
            )}>
              {widget.name}
            </span>

            {/* Size Toggle */}
            <div className="flex items-center gap-1">
              {SIZE_OPTIONS.map((option) => (
                <button
                  key={option.value}
                  onClick={() => resizeWidget(widget.id, option.value as Widget['size'])}
                  disabled={!widget.visible}
                  className={cn(
                    'w-6 h-6 text-xs rounded transition-colors',
                    widget.size === option.value
                      ? 'bg-primary text-primary-foreground'
                      : 'bg-muted text-muted-foreground hover:bg-muted/80',
                    !widget.visible && 'opacity-50 cursor-not-allowed'
                  )}
                  title={option.title}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>

      {/* Actions */}
      <div className="px-4 py-3 border-t border-border bg-muted/30 flex items-center justify-between">
        <button
          onClick={handleReset}
          className="px-3 py-1.5 text-sm hover:bg-muted rounded flex items-center gap-1"
        >
          <RotateCcw className="w-4 h-4" />
          Reset
        </button>
        <button
          onClick={handleSave}
          disabled={!hasChanges}
          className={cn(
            'px-4 py-1.5 text-sm rounded flex items-center gap-1',
            hasChanges
              ? 'bg-primary text-primary-foreground hover:bg-primary/90'
              : 'bg-muted text-muted-foreground cursor-not-allowed'
          )}
        >
          <Save className="w-4 h-4" />
          Save Layout
        </button>
      </div>
    </div>
  );
}

