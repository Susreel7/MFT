'use client';

import { useState, useRef } from 'react';
import { cn } from '@/lib/utils';
import { Download, Upload, FileJson, FileCode, Check, AlertCircle, Loader2 } from 'lucide-react';

interface ConfigExportProps {
  onExport?: (format: 'json' | 'yaml', sections: string[]) => void;
  onImport?: (file: File) => Promise<{ success: boolean; errors?: string[] }>;
}

const CONFIG_SECTIONS = [
  { id: 'trading', label: 'Trading Config', description: 'Trading hours, position limits, instruments' },
  { id: 'risk', label: 'Risk Config', description: 'Loss limits, Greek limits, kill switch' },
  { id: 'strategies', label: 'Strategy Configs', description: 'All strategy parameters' },
  { id: 'api', label: 'API Settings', description: 'Connection settings (credentials excluded)' },
];

export function ConfigExport({ onExport, onImport }: ConfigExportProps) {
  const [exportFormat, setExportFormat] = useState<'json' | 'yaml'>('json');
  const [selectedSections, setSelectedSections] = useState<Set<string>>(new Set(['trading', 'risk', 'strategies', 'api']));
  const [isImporting, setIsImporting] = useState(false);
  const [importResult, setImportResult] = useState<{ success: boolean; errors?: string[] } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const toggleSection = (id: string) => {
    const newSelected = new Set(selectedSections);
    if (newSelected.has(id)) {
      newSelected.delete(id);
    } else {
      newSelected.add(id);
    }
    setSelectedSections(newSelected);
  };

  const handleExport = () => {
    onExport?.(exportFormat, Array.from(selectedSections));

    // Generate sample download
    const config = {
      version: '1.4',
      exportedAt: new Date().toISOString(),
      sections: Array.from(selectedSections),
      data: {
        trading: { hours: { start: '09:25', stop: '14:45' } },
        risk: { dailyLossLimit: 3000 },
      },
    };

    const content = exportFormat === 'json'
      ? JSON.stringify(config, null, 2)
      : `version: "1.4"\nexportedAt: "${config.exportedAt}"\nsections:\n${config.sections.map(s => `  - ${s}`).join('\n')}`;

    const blob = new Blob([content], { type: exportFormat === 'json' ? 'application/json' : 'text/yaml' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `mft_config.${exportFormat}`;
    a.click();
  };

  const handleFileSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setIsImporting(true);
    setImportResult(null);

    try {
      if (onImport) {
        const result = await onImport(file);
        setImportResult(result);
      } else {
        // Simulate import
        await new Promise((r) => setTimeout(r, 1500));
        setImportResult({ success: true });
      }
    } catch (error) {
      setImportResult({ success: false, errors: ['Failed to parse configuration file'] });
    }

    setIsImporting(false);
    e.target.value = '';
  };

  return (
    <div className="bg-card rounded-lg border border-border overflow-hidden">
      <div className="px-4 py-3 border-b border-border bg-muted/30">
        <h3 className="font-semibold">Export / Import Configuration</h3>
      </div>

      <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Export Section */}
        <div>
          <h4 className="font-medium mb-3 flex items-center gap-2">
            <Download className="w-4 h-4" />
            Export Configuration
          </h4>

          {/* Format Selection */}
          <div className="mb-4">
            <label className="block text-xs text-muted-foreground mb-2">Export Format</label>
            <div className="flex gap-2">
              <button
                onClick={() => setExportFormat('json')}
                className={cn(
                  'flex-1 py-2 rounded-lg flex items-center justify-center gap-2 transition-colors',
                  exportFormat === 'json'
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-muted text-muted-foreground hover:bg-muted/80'
                )}
              >
                <FileJson className="w-4 h-4" />
                JSON
              </button>
              <button
                onClick={() => setExportFormat('yaml')}
                className={cn(
                  'flex-1 py-2 rounded-lg flex items-center justify-center gap-2 transition-colors',
                  exportFormat === 'yaml'
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-muted text-muted-foreground hover:bg-muted/80'
                )}
              >
                <FileCode className="w-4 h-4" />
                YAML
              </button>
            </div>
          </div>

          {/* Section Selection */}
          <div className="mb-4">
            <label className="block text-xs text-muted-foreground mb-2">Select Sections</label>
            <div className="space-y-2">
              {CONFIG_SECTIONS.map((section) => (
                <label
                  key={section.id}
                  className={cn(
                    'flex items-center gap-3 p-2 rounded-lg cursor-pointer transition-colors',
                    selectedSections.has(section.id) ? 'bg-primary/10' : 'hover:bg-muted'
                  )}
                >
                  <input
                    type="checkbox"
                    checked={selectedSections.has(section.id)}
                    onChange={() => toggleSection(section.id)}
                    className="w-4 h-4 rounded"
                  />
                  <div>
                    <p className="text-sm font-medium">{section.label}</p>
                    <p className="text-xs text-muted-foreground">{section.description}</p>
                  </div>
                </label>
              ))}
            </div>
          </div>

          <button
            onClick={handleExport}
            disabled={selectedSections.size === 0}
            className="w-full py-2 bg-primary text-primary-foreground rounded-lg font-medium flex items-center justify-center gap-2 hover:bg-primary/90 disabled:opacity-50"
          >
            <Download className="w-4 h-4" />
            Export Selected
          </button>
        </div>

        {/* Import Section */}
        <div>
          <h4 className="font-medium mb-3 flex items-center gap-2">
            <Upload className="w-4 h-4" />
            Import Configuration
          </h4>

          <div
            className={cn(
              'border-2 border-dashed rounded-lg p-8 text-center transition-colors',
              'hover:border-primary/50 cursor-pointer'
            )}
            onClick={() => fileInputRef.current?.click()}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".json,.yaml,.yml"
              onChange={handleFileSelect}
              className="hidden"
            />
            {isImporting ? (
              <div className="flex flex-col items-center gap-2">
                <Loader2 className="w-8 h-8 text-primary animate-spin" />
                <p className="text-sm text-muted-foreground">Validating configuration...</p>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-2">
                <Upload className="w-8 h-8 text-muted-foreground" />
                <p className="text-sm font-medium">Click to upload or drag & drop</p>
                <p className="text-xs text-muted-foreground">JSON or YAML files</p>
              </div>
            )}
          </div>

          {/* Import Result */}
          {importResult && (
            <div
              className={cn(
                'mt-4 p-3 rounded-lg flex items-start gap-2',
                importResult.success ? 'bg-green-500/10' : 'bg-red-500/10'
              )}
            >
              {importResult.success ? (
                <>
                  <Check className="w-5 h-5 text-green-500 flex-shrink-0" />
                  <div>
                    <p className="text-sm font-medium text-green-500">Import Successful</p>
                    <p className="text-xs text-muted-foreground">Configuration has been updated</p>
                  </div>
                </>
              ) : (
                <>
                  <AlertCircle className="w-5 h-5 text-red-500 flex-shrink-0" />
                  <div>
                    <p className="text-sm font-medium text-red-500">Import Failed</p>
                    {importResult.errors?.map((err, i) => (
                      <p key={i} className="text-xs text-muted-foreground">{err}</p>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}

          {/* Validation Note */}
          <p className="mt-4 text-xs text-muted-foreground">
            <strong>Note:</strong> Imported configurations are validated before applying. 
            Invalid values will be rejected with detailed error messages.
          </p>
        </div>
      </div>
    </div>
  );
}

