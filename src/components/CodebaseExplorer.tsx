import React, { useEffect, useState } from 'react';
import { Copy, Check, Download, FileCode } from 'lucide-react';

interface ProjectFile {
  path: string;
  size: number;
  category: string;
}

export const CodebaseExplorer: React.FC = () => {
  const [files, setFiles] = useState<ProjectFile[]>([]);
  const [selectedPath, setSelectedPath] = useState<string>('DOCUMENTATION.md');
  const [content, setContent] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [copied, setCopied] = useState<boolean>(false);
  const [filter, setFilter] = useState<string>('');

  useEffect(() => {
    fetch('/api/project/tree')
      .then((r) => r.json())
      .then((data) => {
        const list: ProjectFile[] = data.files || [];
        setFiles(list);
        if (list.length > 0 && !list.some((f) => f.path === selectedPath)) {
          setSelectedPath(list[0].path);
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedPath) return;
    setLoading(true);
    fetch(`/api/project/file?path=${encodeURIComponent(selectedPath)}`)
      .then((r) => r.json())
      .then((data) => setContent(data.content || ''))
      .catch(() => setContent('Failed to load file.'))
      .finally(() => setLoading(false));
  }, [selectedPath]);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const filtered = files.filter((f) =>
    f.path.toLowerCase().includes(filter.toLowerCase())
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 min-h-[580px]">
      <div className="lg:col-span-4 border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 flex flex-col overflow-hidden">
        <div className="p-3 border-b border-slate-200 dark:border-slate-800 space-y-2">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Linux Package Files</span>
            <span className="font-mono tabular-nums">{files.length} files</span>
          </div>
          <input
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Filter path (e.g. wmba, ui, install)"
            className="w-full px-3 py-1.5 text-xs rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 text-slate-900 dark:text-slate-100"
          />
        </div>
        <div className="flex-1 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800/70 max-h-[540px]">
          {filtered.map((f) => (
            <button
              key={f.path}
              type="button"
              onClick={() => setSelectedPath(f.path)}
              className={`w-full text-left px-3 py-2.5 flex items-center justify-between gap-2 text-xs transition-colors ${
                selectedPath === f.path
                  ? 'bg-sky-50 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 font-medium'
                  : 'text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800/40'
              }`}
            >
              <span className="flex items-center gap-2 truncate">
                <FileCode className="w-3.5 h-3.5 shrink-0 opacity-70" />
                <span className="truncate font-mono">{f.path}</span>
              </span>
              <span className="font-mono tabular-nums text-[11px] text-slate-400 shrink-0">
                {(f.size / 1024).toFixed(1)}K
              </span>
            </button>
          ))}
        </div>
      </div>

      <div className="lg:col-span-8 border border-slate-200 dark:border-slate-800 rounded-lg bg-white dark:bg-slate-900 flex flex-col overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-4">
          <span className="font-mono text-xs text-slate-800 dark:text-slate-200 truncate">
            {selectedPath}
          </span>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? 'Copied' : 'Copy'}
            </button>
            <a
              href="/api/project/download"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded bg-sky-600 text-white hover:bg-sky-700 whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5" />
              Download .tar.gz
            </a>
          </div>
        </div>
        <pre className="p-4 text-xs font-mono leading-relaxed overflow-auto max-h-[540px] bg-slate-50 dark:bg-slate-950 text-slate-800 dark:text-slate-200">
          {loading ? 'Loading file…' : content}
        </pre>
      </div>
    </div>
  );
};
