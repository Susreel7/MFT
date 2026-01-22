'use client';

import { useState, useRef, useEffect, ReactNode } from 'react';
import { cn } from '@/lib/utils';
import { ChevronUp, ChevronDown, GripHorizontal } from 'lucide-react';

interface SwipeablePanelProps {
  children: ReactNode;
  title?: string;
  defaultOpen?: boolean;
  minHeight?: number;
  maxHeight?: number;
  onOpenChange?: (open: boolean) => void;
}

export function SwipeablePanel({
  children,
  title,
  defaultOpen = false,
  minHeight = 60,
  maxHeight = 400,
  onOpenChange,
}: SwipeablePanelProps) {
  const [isOpen, setIsOpen] = useState(defaultOpen);
  const [height, setHeight] = useState(defaultOpen ? maxHeight : minHeight);
  const [isDragging, setIsDragging] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const startY = useRef(0);
  const startHeight = useRef(0);

  const handleTouchStart = (e: React.TouchEvent) => {
    setIsDragging(true);
    startY.current = e.touches[0].clientY;
    startHeight.current = height;
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (!isDragging) return;
    const deltaY = startY.current - e.touches[0].clientY;
    const newHeight = Math.min(maxHeight, Math.max(minHeight, startHeight.current + deltaY));
    setHeight(newHeight);
  };

  const handleTouchEnd = () => {
    setIsDragging(false);
    // Snap to open or closed based on threshold
    const threshold = (maxHeight - minHeight) / 2;
    if (height > minHeight + threshold) {
      setHeight(maxHeight);
      setIsOpen(true);
      onOpenChange?.(true);
    } else {
      setHeight(minHeight);
      setIsOpen(false);
      onOpenChange?.(false);
    }
  };

  const togglePanel = () => {
    const newOpen = !isOpen;
    setIsOpen(newOpen);
    setHeight(newOpen ? maxHeight : minHeight);
    onOpenChange?.(newOpen);
  };

  return (
    <div
      ref={panelRef}
      className="fixed bottom-16 left-0 right-0 bg-card border-t border-border rounded-t-xl shadow-lg md:hidden z-30 transition-all"
      style={{ height: isDragging ? height : isOpen ? maxHeight : minHeight }}
    >
      {/* Handle */}
      <div
        className="flex items-center justify-center py-2 cursor-grab active:cursor-grabbing touch-none"
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        onClick={togglePanel}
      >
        <div className="w-10 h-1 bg-muted-foreground/30 rounded-full" />
      </div>

      {/* Header */}
      {title && (
        <div className="px-4 pb-2 flex items-center justify-between border-b border-border">
          <span className="font-medium">{title}</span>
          <button onClick={togglePanel} className="p-1">
            {isOpen ? (
              <ChevronDown className="w-5 h-5 text-muted-foreground" />
            ) : (
              <ChevronUp className="w-5 h-5 text-muted-foreground" />
            )}
          </button>
        </div>
      )}

      {/* Content */}
      <div
        className={cn(
          'overflow-y-auto transition-opacity',
          isOpen ? 'opacity-100' : 'opacity-0 pointer-events-none'
        )}
        style={{ maxHeight: maxHeight - 60 }}
      >
        {children}
      </div>
    </div>
  );
}

// Mobile Order Entry Component
export function MobileOrderEntry() {
  const [orderType, setOrderType] = useState<'market' | 'limit'>('market');
  const [side, setSide] = useState<'buy' | 'sell'>('buy');
  const [quantity, setQuantity] = useState('1');

  return (
    <div className="p-4 space-y-4">
      {/* Side Selection */}
      <div className="grid grid-cols-2 gap-2">
        <button
          onClick={() => setSide('buy')}
          className={cn(
            'py-3 rounded-lg font-medium transition-colors',
            side === 'buy'
              ? 'bg-green-500 text-white'
              : 'bg-muted text-muted-foreground'
          )}
        >
          BUY
        </button>
        <button
          onClick={() => setSide('sell')}
          className={cn(
            'py-3 rounded-lg font-medium transition-colors',
            side === 'sell'
              ? 'bg-red-500 text-white'
              : 'bg-muted text-muted-foreground'
          )}
        >
          SELL
        </button>
      </div>

      {/* Order Type */}
      <div className="flex gap-2">
        <button
          onClick={() => setOrderType('market')}
          className={cn(
            'flex-1 py-2 rounded text-sm',
            orderType === 'market' ? 'bg-primary/10 text-primary' : 'bg-muted'
          )}
        >
          Market
        </button>
        <button
          onClick={() => setOrderType('limit')}
          className={cn(
            'flex-1 py-2 rounded text-sm',
            orderType === 'limit' ? 'bg-primary/10 text-primary' : 'bg-muted'
          )}
        >
          Limit
        </button>
      </div>

      {/* Quantity */}
      <div>
        <label className="text-xs text-muted-foreground mb-1 block">Quantity</label>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setQuantity((q) => String(Math.max(1, Number(q) - 1)))}
            className="w-10 h-10 bg-muted rounded text-xl"
          >
            -
          </button>
          <input
            type="number"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value)}
            className="flex-1 h-10 text-center bg-muted border border-border rounded"
          />
          <button
            onClick={() => setQuantity((q) => String(Number(q) + 1))}
            className="w-10 h-10 bg-muted rounded text-xl"
          >
            +
          </button>
        </div>
      </div>

      {/* Submit Button */}
      <button
        className={cn(
          'w-full py-4 rounded-lg font-bold text-white',
          side === 'buy' ? 'bg-green-500' : 'bg-red-500'
        )}
      >
        {side === 'buy' ? 'BUY' : 'SELL'} {quantity} Lot(s)
      </button>
    </div>
  );
}

