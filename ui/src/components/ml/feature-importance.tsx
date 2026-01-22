'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { BarChart3, ChevronDown, ChevronUp } from 'lucide-react';

interface Feature {
  name: string;
  importance: number;
  category: 'price' | 'volume' | 'volatility' | 'orderflow' | 'technical' | 'greeks';
}

interface FeatureImportanceProps {
  features?: Feature[];
  modelName?: string;
  onFeatureClick?: (featureName: string) => void;
}

const CATEGORY_COLORS = {
  price: 'bg-blue-500',
  volume: 'bg-purple-500',
  volatility: 'bg-orange-500',
  orderflow: 'bg-cyan-500',
  technical: 'bg-green-500',
  greeks: 'bg-pink-500',
};

const SAMPLE_FEATURES: Feature[] = [
  { name: 'vix', importance: 0.142, category: 'volatility' },
  { name: 'atr_5m', importance: 0.128, category: 'volatility' },
  { name: 'momentum_5m', importance: 0.098, category: 'price' },
  { name: 'rsi_14', importance: 0.087, category: 'technical' },
  { name: 'volume_ratio', importance: 0.076, category: 'volume' },
  { name: 'bid_ask_imbalance', importance: 0.068, category: 'orderflow' },
  { name: 'ema_20_cross', importance: 0.062, category: 'technical' },
  { name: 'iv_rank', importance: 0.055, category: 'greeks' },
  { name: 'delta_neutral', importance: 0.048, category: 'greeks' },
  { name: 'pcr_change', importance: 0.045, category: 'orderflow' },
  { name: 'macd_hist', importance: 0.042, category: 'technical' },
  { name: 'oi_buildup', importance: 0.038, category: 'orderflow' },
  { name: 'bollinger_pos', importance: 0.035, category: 'technical' },
  { name: 'gamma_exposure', importance: 0.032, category: 'greeks' },
  { name: 'theta_decay', importance: 0.028, category: 'greeks' },
  { name: 'price_velocity', importance: 0.025, category: 'price' },
  { name: 'candle_pattern', importance: 0.022, category: 'technical' },
  { name: 'volume_spike', importance: 0.019, category: 'volume' },
  { name: 'support_distance', importance: 0.016, category: 'price' },
  { name: 'resistance_distance', importance: 0.014, category: 'price' },
];

export function FeatureImportance({
  features = SAMPLE_FEATURES,
  modelName = 'Regime Classifier',
  onFeatureClick,
}: FeatureImportanceProps) {
  const [showAll, setShowAll] = useState(false);
  const [filterCategory, setFilterCategory] = useState<string | null>(null);

  const displayFeatures = features
    .filter((f) => !filterCategory || f.category === filterCategory)
    .slice(0, showAll ? features.length : 10);

  const maxImportance = Math.max(...features.map((f) => f.importance));

  const categories = Array.from(new Set(features.map((f) => f.category)));

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <BarChart3 className="w-5 h-5 text-primary" />
          <div>
            <h3 className="font-semibold">Feature Importance</h3>
            <p className="text-xs text-muted-foreground">{modelName}</p>
          </div>
        </div>
      </div>

      {/* Category Filter */}
      <div className="px-4 py-2 border-b border-border flex items-center gap-2 overflow-x-auto">
        <button
          onClick={() => setFilterCategory(null)}
          className={cn(
            'px-2 py-1 text-xs rounded transition-colors whitespace-nowrap',
            !filterCategory ? 'bg-primary text-primary-foreground' : 'bg-muted hover:bg-muted/80'
          )}
        >
          All
        </button>
        {categories.map((cat) => (
          <button
            key={cat}
            onClick={() => setFilterCategory(cat)}
            className={cn(
              'px-2 py-1 text-xs rounded transition-colors capitalize whitespace-nowrap flex items-center gap-1',
              filterCategory === cat ? 'bg-primary text-primary-foreground' : 'bg-muted hover:bg-muted/80'
            )}
          >
            <span className={cn('w-2 h-2 rounded', CATEGORY_COLORS[cat as keyof typeof CATEGORY_COLORS])} />
            {cat}
          </button>
        ))}
      </div>

      {/* Features List */}
      <div className="p-4 space-y-2">
        {displayFeatures.map((feature, i) => (
          <button
            key={feature.name}
            onClick={() => onFeatureClick?.(feature.name)}
            className="w-full text-left hover:bg-muted/30 rounded-lg p-2 transition-colors"
          >
            <div className="flex items-center justify-between text-sm mb-1">
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground w-4">{i + 1}</span>
                <span className={cn('w-2 h-2 rounded', CATEGORY_COLORS[feature.category])} />
                <span className="font-mono">{feature.name}</span>
              </div>
              <span className="font-mono font-bold">{(feature.importance * 100).toFixed(1)}%</span>
            </div>
            <div className="ml-6 h-2 bg-muted rounded-full overflow-hidden">
              <div
                className={cn('h-full rounded-full', CATEGORY_COLORS[feature.category])}
                style={{ width: `${(feature.importance / maxImportance) * 100}%` }}
              />
            </div>
          </button>
        ))}
      </div>

      {/* Show More/Less */}
      {features.length > 10 && (
        <div className="px-4 py-3 border-t border-border">
          <button
            onClick={() => setShowAll(!showAll)}
            className="flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
          >
            {showAll ? (
              <>
                <ChevronUp className="w-4 h-4" />
                Show Top 10
              </>
            ) : (
              <>
                <ChevronDown className="w-4 h-4" />
                Show All ({features.length})
              </>
            )}
          </button>
        </div>
      )}

      {/* Legend */}
      <div className="px-4 py-3 border-t border-border bg-muted/20">
        <div className="flex flex-wrap gap-3">
          {Object.entries(CATEGORY_COLORS).map(([cat, color]) => (
            <div key={cat} className="flex items-center gap-1 text-xs">
              <span className={cn('w-2 h-2 rounded', color)} />
              <span className="text-muted-foreground capitalize">{cat}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

