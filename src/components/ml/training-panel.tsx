'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import { Play, Settings, ChevronDown, ChevronUp, Loader2 } from 'lucide-react';

interface TrainingConfig {
  modelType: 'regime' | 'direction' | 'volatility';
  symbol: string;
  dateRange: string;
  nEstimators: number;
  maxDepth: number;
  learningRate: number;
  classWeights: 'balanced' | 'none';
  validationSplit: number;
  walkForwardFolds: number;
}

interface TrainingPanelProps {
  onStartTraining: (config: TrainingConfig) => void;
  isTraining?: boolean;
  progress?: number;
}

export function TrainingPanel({ onStartTraining, isTraining = false, progress = 0 }: TrainingPanelProps) {
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [config, setConfig] = useState<TrainingConfig>({
    modelType: 'regime',
    symbol: 'NIFTY',
    dateRange: '6m',
    nEstimators: 100,
    maxDepth: 10,
    learningRate: 0.1,
    classWeights: 'balanced',
    validationSplit: 0.2,
    walkForwardFolds: 5,
  });

  const handleSubmit = () => {
    onStartTraining(config);
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Train New Model</h3>
      </div>

      <div className="p-4 space-y-4">
        {/* Model Type */}
        <div>
          <label className="block text-sm font-medium mb-2">Model Type</label>
          <select
            value={config.modelType}
            onChange={(e) => setConfig({ ...config, modelType: e.target.value as any })}
            className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
          >
            <option value="regime">Regime Classifier</option>
            <option value="direction">Direction Predictor</option>
            <option value="volatility">Volatility Model</option>
          </select>
        </div>

        {/* Symbol */}
        <div>
          <label className="block text-sm font-medium mb-2">Symbol</label>
          <select
            value={config.symbol}
            onChange={(e) => setConfig({ ...config, symbol: e.target.value })}
            className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
          >
            <option value="NIFTY">NIFTY</option>
            <option value="BANKNIFTY">BANKNIFTY</option>
            <option value="FINNIFTY">FINNIFTY</option>
          </select>
        </div>

        {/* Date Range */}
        <div>
          <label className="block text-sm font-medium mb-2">Training Period</label>
          <select
            value={config.dateRange}
            onChange={(e) => setConfig({ ...config, dateRange: e.target.value })}
            className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
          >
            <option value="1m">1 Month</option>
            <option value="3m">3 Months</option>
            <option value="6m">6 Months</option>
            <option value="1y">1 Year</option>
            <option value="2y">2 Years</option>
          </select>
        </div>

        {/* Advanced Options */}
        <div>
          <button
            onClick={() => setShowAdvanced(!showAdvanced)}
            className="flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground"
          >
            <Settings className="w-4 h-4" />
            Hyperparameters
            {showAdvanced ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>

          {showAdvanced && (
            <div className="mt-4 p-4 bg-muted/30 rounded-lg space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">n_estimators</label>
                  <input
                    type="number"
                    value={config.nEstimators}
                    onChange={(e) => setConfig({ ...config, nEstimators: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">max_depth</label>
                  <input
                    type="number"
                    value={config.maxDepth}
                    onChange={(e) => setConfig({ ...config, maxDepth: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">learning_rate</label>
                  <input
                    type="number"
                    step="0.01"
                    value={config.learningRate}
                    onChange={(e) => setConfig({ ...config, learningRate: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">class_weights</label>
                  <select
                    value={config.classWeights}
                    onChange={(e) => setConfig({ ...config, classWeights: e.target.value as any })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm"
                  >
                    <option value="balanced">Balanced</option>
                    <option value="none">None</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">Validation Split</label>
                  <input
                    type="number"
                    step="0.05"
                    min="0.1"
                    max="0.4"
                    value={config.validationSplit}
                    onChange={(e) => setConfig({ ...config, validationSplit: parseFloat(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs text-muted-foreground mb-1">Walk-Forward Folds</label>
                  <input
                    type="number"
                    min="3"
                    max="10"
                    value={config.walkForwardFolds}
                    onChange={(e) => setConfig({ ...config, walkForwardFolds: parseInt(e.target.value) })}
                    className="w-full px-3 py-2 bg-muted border border-border rounded-lg text-sm font-mono"
                  />
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Progress Bar */}
        {isTraining && (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-sm">
              <span>Training in progress...</span>
              <span className="font-mono">{(progress * 100).toFixed(0)}%</span>
            </div>
            <div className="h-2 bg-muted rounded-full overflow-hidden">
              <div
                className="h-full bg-primary rounded-full transition-all"
                style={{ width: `${progress * 100}%` }}
              />
            </div>
          </div>
        )}

        {/* Submit Button */}
        <button
          onClick={handleSubmit}
          disabled={isTraining}
          className={cn(
            'w-full py-3 rounded-lg font-bold flex items-center justify-center gap-2 transition-all',
            isTraining
              ? 'bg-muted text-muted-foreground cursor-not-allowed'
              : 'bg-primary text-primary-foreground hover:bg-primary/90'
          )}
        >
          {isTraining ? (
            <>
              <Loader2 className="w-5 h-5 animate-spin" />
              Training...
            </>
          ) : (
            <>
              <Play className="w-5 h-5" />
              Start Training
            </>
          )}
        </button>
      </div>
    </div>
  );
}

