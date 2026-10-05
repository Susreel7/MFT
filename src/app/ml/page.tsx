'use client';

import { useState } from 'react';
import { ModelCard } from '@/components/ml/model-card';
import { TrainingPanel } from '@/components/ml/training-panel';
import { ModelPerformance } from '@/components/ml/model-performance';
import { LivePrediction } from '@/components/ml/live-prediction';
import { FeatureImportance } from '@/components/ml/feature-importance';
import { TrainingHistory } from '@/components/ml/training-history';
import { cn } from '@/lib/utils';
import { Brain, BarChart3, History, Zap } from 'lucide-react';

type ViewTab = 'models' | 'live' | 'features' | 'history';

const SAMPLE_MODELS = [
  {
    id: '1',
    name: 'Regime Classifier',
    type: 'regime' as const,
    version: 'v3',
    status: 'loaded' as const,
    accuracy: 0.672,
    f1Score: 0.65,
    lastTrained: '2026-01-16',
    samples: 15432,
  },
  {
    id: '2',
    name: 'Direction Model',
    type: 'direction' as const,
    version: 'v2',
    status: 'loaded' as const,
    accuracy: 0.584,
    f1Score: 0.56,
    lastTrained: '2026-01-14',
    samples: 12156,
  },
  {
    id: '3',
    name: 'Volatility Predictor',
    type: 'volatility' as const,
    version: 'v1',
    status: 'unloaded' as const,
    accuracy: 0.62,
    f1Score: 0.58,
    lastTrained: '2026-01-08',
    samples: 10500,
  },
];

export default function MLPage() {
  const [viewTab, setViewTab] = useState<ViewTab>('models');
  const [isTraining, setIsTraining] = useState(false);
  const [trainingProgress, setTrainingProgress] = useState(0);
  const [selectedModel, setSelectedModel] = useState<string | null>(null);
  const [showPerformance, setShowPerformance] = useState(false);
  const [retrainingModelId, setRetrainingModelId] = useState<string | null>(null);

  const handleStartTraining = (config: any) => {
    setIsTraining(true);
    setTrainingProgress(0);

    // Simulate training progress
    const interval = setInterval(() => {
      setTrainingProgress((p) => {
        if (p >= 1) {
          clearInterval(interval);
          setIsTraining(false);
          return 1;
        }
        return p + 0.02;
      });
    }, 100);
  };

  const handleRetrain = (modelId: string) => {
    setRetrainingModelId(modelId);
    // Simulate retraining
    setTimeout(() => setRetrainingModelId(null), 5000);
  };

  const tabs = [
    { id: 'models', label: 'Models', icon: Brain },
    { id: 'live', label: 'Live Predictions', icon: Zap },
    { id: 'features', label: 'Feature Analysis', icon: BarChart3 },
    { id: 'history', label: 'Training History', icon: History },
  ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">ML Model Management</h1>
          <p className="text-muted-foreground">Train, monitor, and manage ML models</p>
        </div>
      </div>

      {/* Overview Stats */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-muted-foreground">Total Models</p>
              <p className="text-3xl font-bold">{SAMPLE_MODELS.length}</p>
            </div>
            <Brain className="w-8 h-8 text-muted-foreground" />
          </div>
        </div>
        <div className="bg-card rounded-lg border border-green-500/50 p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-green-500">Loaded</p>
              <p className="text-3xl font-bold text-green-500">
                {SAMPLE_MODELS.filter((m) => m.status === 'loaded').length}
              </p>
            </div>
            <div className="w-3 h-3 rounded-full bg-green-500 animate-pulse" />
          </div>
        </div>
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-muted-foreground">Avg Accuracy</p>
              <p className="text-3xl font-bold font-mono">
                {(SAMPLE_MODELS.reduce((sum, m) => sum + m.accuracy, 0) / SAMPLE_MODELS.length * 100).toFixed(1)}%
              </p>
            </div>
            <BarChart3 className="w-8 h-8 text-muted-foreground" />
          </div>
        </div>
        <div className="bg-card rounded-lg border border-border p-4">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm text-muted-foreground">Total Samples</p>
              <p className="text-3xl font-bold font-mono">
                {(SAMPLE_MODELS.reduce((sum, m) => sum + m.samples, 0) / 1000).toFixed(1)}K
              </p>
            </div>
            <History className="w-8 h-8 text-muted-foreground" />
          </div>
        </div>
      </div>

      {/* Tab Navigation */}
      <div className="flex items-center gap-2 border-b border-border">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setViewTab(tab.id as ViewTab)}
            className={cn(
              'flex items-center gap-2 px-4 py-2 border-b-2 transition-colors',
              viewTab === tab.id
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground'
            )}
          >
            <tab.icon className="w-4 h-4" />
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {viewTab === 'models' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Models Grid */}
          <div className="lg:col-span-2 space-y-4">
            <h2 className="text-lg font-semibold">Available Models</h2>
            {SAMPLE_MODELS.map((model) => (
              <ModelCard
                key={model.id}
                {...model}
                isRetraining={retrainingModelId === model.id}
                onRetrain={() => handleRetrain(model.id)}
                onPerformance={() => {
                  setSelectedModel(model.name);
                  setShowPerformance(true);
                }}
                onExport={() => console.log('Export', model.id)}
                onDelete={() => console.log('Delete', model.id)}
              />
            ))}
          </div>

          {/* Training Panel */}
          <div>
            <TrainingPanel
              onStartTraining={handleStartTraining}
              isTraining={isTraining}
              progress={trainingProgress}
            />
          </div>
        </div>
      )}

      {viewTab === 'live' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <LivePrediction />
          <FeatureImportance />
        </div>
      )}

      {viewTab === 'features' && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <FeatureImportance modelName="Regime Classifier v3" />
          <FeatureImportance modelName="Direction Model v2" />
        </div>
      )}

      {viewTab === 'history' && <TrainingHistory />}

      {/* Performance Modal */}
      <ModelPerformance
        modelName={selectedModel || ''}
        isOpen={showPerformance}
        onClose={() => setShowPerformance(false)}
      />
    </div>
  );
}
