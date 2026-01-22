'use client';

import { useState } from 'react';
import { cn } from '@/lib/utils';
import {
  TestSuiteList,
  TestRunner,
  TestResults,
  CoverageReport,
  TestHistory,
} from '@/components/tests';
import { TestTube, Play, RotateCcw, FileText, History, BarChart3 } from 'lucide-react';

type TabType = 'runner' | 'results' | 'coverage' | 'history';

export default function TestsPage() {
  const [activeTab, setActiveTab] = useState<TabType>('runner');
  const [selectedSuites, setSelectedSuites] = useState<string[]>(['unit', 'integration', 'strategy']);
  const [testResults, setTestResults] = useState<any>(null);

  const tabs: { id: TabType; label: string; icon: any }[] = [
    { id: 'runner', label: 'Runner', icon: Play },
    { id: 'results', label: 'Results', icon: FileText },
    { id: 'coverage', label: 'Coverage', icon: BarChart3 },
    { id: 'history', label: 'History', icon: History },
  ];

  const handleSuiteSelect = (suiteId: string, selected: boolean) => {
    if (selected) {
      setSelectedSuites((prev) => [...prev, suiteId]);
    } else {
      setSelectedSuites((prev) => prev.filter((id) => id !== suiteId));
    }
  };

  const handleRunComplete = (results: any) => {
    setTestResults(results);
    setActiveTab('results');
  };

  // Quick Action Buttons
  const QuickActions = () => (
    <div className="flex items-center gap-2">
      <button
        onClick={() => setSelectedSuites(['unit', 'integration', 'strategy', 'api', 'performance'])}
        className="px-3 py-2 text-sm bg-muted hover:bg-muted/80 rounded flex items-center gap-2"
      >
        <Play className="w-4 h-4" />
        Run All
      </button>
      <button
        onClick={() => setSelectedSuites(['strategy'])}
        className="px-3 py-2 text-sm bg-red-500/10 text-red-500 hover:bg-red-500/20 rounded flex items-center gap-2"
      >
        <RotateCcw className="w-4 h-4" />
        Run Failed Only
      </button>
    </div>
  );

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <TestTube className="w-7 h-7" />
            Test Runner
          </h1>
          <p className="text-muted-foreground">
            Run and manage automated tests for the MFT system
          </p>
        </div>
        <QuickActions />
      </div>

      {/* Tabs */}
      <div className="border-b border-border">
        <div className="flex gap-1">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                'px-4 py-2 text-sm font-medium border-b-2 transition-colors flex items-center gap-2',
                activeTab === tab.id
                  ? 'border-primary text-primary'
                  : 'border-transparent text-muted-foreground hover:text-foreground'
              )}
            >
              <tab.icon className="w-4 h-4" />
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab Content */}
      {activeTab === 'runner' && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Test Suite Selection */}
          <div className="lg:col-span-1">
            <TestSuiteList
              selectedSuites={selectedSuites}
              onSelect={handleSuiteSelect}
            />
          </div>

          {/* Test Runner */}
          <div className="lg:col-span-2">
            <TestRunner
              selectedSuites={selectedSuites}
              onRunComplete={handleRunComplete}
            />
          </div>
        </div>
      )}

      {activeTab === 'results' && (
        <div className="space-y-6">
          <TestResults
            total={testResults?.total || 330}
            passed={testResults?.passed || 328}
            failed={testResults?.failed || 2}
          />
        </div>
      )}

      {activeTab === 'coverage' && (
        <div className="space-y-6">
          <CoverageReport />
        </div>
      )}

      {activeTab === 'history' && (
        <div className="space-y-6">
          <TestHistory />
        </div>
      )}
    </div>
  );
}

