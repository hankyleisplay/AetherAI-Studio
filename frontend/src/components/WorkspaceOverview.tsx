import React, { useState, useEffect, useCallback } from 'react';
import {
  FileDiff,
  GitBranch,
  FileText,
  Terminal,
  Wrench,
  X,
  RefreshCw,
  ChevronRight,
  ChevronDown,
  Cpu
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { LocalReviewFile } from './ReviewModal';

interface WorkspaceOverviewProps {
  isOpen: boolean;
  onClose: () => void;
  activeProject: string | null;
  enabledToolCount: number;
  totalToolCount: number;
  onOpenFiles: () => void;
  onOpenTerminal: (tab?: 'shell' | 'ollama') => void;
  onOpenToolsSettings: () => void;
  onOpenReview?: (tab: 'local' | 'git') => void;
}

export const WorkspaceOverview: React.FC<WorkspaceOverviewProps> = ({
  isOpen,
  onClose,
  activeProject,
  enabledToolCount,
  totalToolCount,
  onOpenFiles,
  onOpenTerminal,
  onOpenToolsSettings,
  onOpenReview
}) => {
  const { t } = useI18n();
  const [localStats, setLocalStats] = useState<{
    additions: number;
    deletions: number;
    total_files: number;
    files: LocalReviewFile[];
  }>({ additions: 0, deletions: 0, total_files: 0, files: [] });
  const [gitStats, setGitStats] = useState<{
    is_git: boolean;
    branch: string | null;
    additions: number;
    deletions: number;
    total_changes: number;
  }>({ is_git: false, branch: null, additions: 0, deletions: 0, total_changes: 0 });
  const [ollamaStatus, setOllamaStatus] = useState<{ running: boolean; warming_up: boolean; active_model: string }>({
    running: false,
    warming_up: false,
    active_model: ''
  });
  const [isLocalExpanded, setIsLocalExpanded] = useState(true);
  const [isLoading, setIsLoading] = useState(false);

  const fetchOverviewData = useCallback(async () => {
    setIsLoading(true);
    try {
      const projParam = activeProject ? `?project=${encodeURIComponent(activeProject)}` : '';
      const [localRes, gitRes, ollamaRes] = await Promise.all([
        fetch(`/api/review/changes${projParam}`),
        fetch(`/api/git/status${projParam}`),
        fetch('/api/ollama/logs?limit=1')
      ]);
      if (localRes.ok) {
        const l = await localRes.json();
        setLocalStats({
          additions: l.additions || 0,
          deletions: l.deletions || 0,
          total_files: l.total_files || 0,
          files: Array.isArray(l.files) ? l.files : []
        });
      }
      if (gitRes.ok) {
        const g = await gitRes.json();
        setGitStats({
          is_git: Boolean(g.is_git),
          branch: g.branch || null,
          additions: g.additions || 0,
          deletions: g.deletions || 0,
          total_changes: g.total_changes || 0
        });
      }
      if (ollamaRes.ok) {
        const o = await ollamaRes.json();
        if (o.status) {
          setOllamaStatus({
            running: Boolean(o.status.running),
            warming_up: Boolean(o.status.warming_up),
            active_model: o.status.active_model || ''
          });
        }
      }
    } catch {
      // ignore transient network errors
    } finally {
      setIsLoading(false);
    }
  }, [activeProject]);

  useEffect(() => {
    if (!isOpen) return;
    fetchOverviewData();
    const timer = window.setInterval(() => {
      if (!document.hidden) {
        fetchOverviewData();
      }
    }, 6000);
    return () => window.clearInterval(timer);
  }, [isOpen, fetchOverviewData]);

  if (!isOpen) return null;

  const taskCount = ollamaStatus.running || ollamaStatus.warming_up ? 1 : 0;

  return (
    <aside className="fixed inset-y-0 right-0 sm:relative z-40 w-72 sm:w-76 bg-[#111113] border-l border-white/[0.08] flex flex-col shrink-0 animate-slide-left">
      {/* Header */}
      <div className="h-12 px-4 flex items-center justify-between border-b border-white/[0.06] shrink-0">
        <span className="text-[13px] font-semibold text-zinc-100">Overview</span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={fetchOverviewData}
            className="p-1.5 rounded-md text-zinc-500 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
            title={t('refresh', '重新整理')}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-md text-zinc-500 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
            title={t('close', '關閉')}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Menu Rows */}
      <div className="flex-1 overflow-y-auto p-2.5 space-y-1">
        {/* 1. Local Review Row (tracks local & Agent edits independent of Git) */}
        <div className="rounded-lg">
          <div className="w-full px-3 py-2 rounded-lg hover:bg-white/[0.05] text-[13px] text-zinc-200 flex items-center justify-between transition-colors">
            <button
              type="button"
              onClick={() => onOpenReview ? onOpenReview('local') : setIsLocalExpanded((p) => !p)}
              className="flex items-center gap-2.5 flex-1 text-left min-w-0"
              title={t('open_local_review', '開啟本地檔案變更審查視窗')}
            >
              <FileDiff className="w-4 h-4 text-zinc-400 shrink-0" />
              <span className="truncate">Review</span>
              {localStats.total_files > 0 && (
                <span className="px-1.5 py-0.2 rounded-full bg-white/[0.07] text-[10px] font-mono text-zinc-300">
                  {localStats.total_files}
                </span>
              )}
            </button>
            <div className="flex items-center gap-1.5 shrink-0">
              <span className="text-xs font-mono flex items-center gap-1.5">
                <span className="text-emerald-400">+{localStats.additions}</span>
                <span className="text-rose-400">-{localStats.deletions}</span>
              </span>
              <button
                type="button"
                onClick={() => setIsLocalExpanded((prev) => !prev)}
                className="p-0.5 rounded text-zinc-500 hover:text-zinc-200"
              >
                {isLocalExpanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {isLocalExpanded && localStats.files.length > 0 && (
            <div className="mx-2 mt-0.5 mb-1.5 p-1.5 rounded-lg bg-[#0B0B0D] border border-white/[0.07] space-y-0.5">
              {localStats.files.slice(0, 12).map((f) => (
                <button
                  key={f.path}
                  type="button"
                  onClick={() => onOpenReview?.('local')}
                  className="w-full px-2 py-1 rounded hover:bg-white/[0.05] text-left text-[11px] font-mono flex items-center justify-between gap-2 text-zinc-300"
                >
                  <span className="truncate">{f.name}</span>
                  <span className="shrink-0 flex items-center gap-1 text-[10px]">
                    {f.added > 0 && <span className="text-emerald-400">+{f.added}</span>}
                    {f.removed > 0 && <span className="text-rose-400">-{f.removed}</span>}
                  </span>
                </button>
              ))}
              {localStats.files.length > 12 && (
                <button
                  type="button"
                  onClick={() => onOpenReview?.('local')}
                  className="w-full py-1 text-[10px] text-zinc-400 hover:text-zinc-200 text-center"
                >
                  檢視全部 {localStats.files.length} 個本地變更...
                </button>
              )}
            </div>
          )}
        </div>

        {/* 2. Git / GitHub Row (explicitly separated from Local Review) */}
        <button
          type="button"
          onClick={() => onOpenReview?.('git')}
          className="w-full px-3 py-2 rounded-lg hover:bg-white/[0.05] text-[13px] text-zinc-200 flex items-center justify-between transition-colors"
          title={t('open_git_review', '檢視 Git 倉庫差異與提交推送至 GitHub')}
        >
          <span className="flex items-center gap-2.5 min-w-0">
            <GitBranch className="w-4 h-4 text-zinc-400 shrink-0" />
            <span className="truncate">Git / GitHub</span>
          </span>
          {gitStats.is_git ? (
            <span className="text-xs font-mono flex items-center gap-1.5 shrink-0">
              <span className="text-zinc-500 text-[10px]">{gitStats.branch}</span>
              <span className="text-emerald-400">+{gitStats.additions}</span>
              <span className="text-rose-400">-{gitStats.deletions}</span>
            </span>
          ) : (
            <span className="text-[11px] text-zinc-500 font-mono">N/A</span>
          )}
        </button>

        {/* 3. Files Row */}
        <button
          type="button"
          onClick={onOpenFiles}
          className="w-full px-3 py-2 rounded-lg hover:bg-white/[0.05] text-[13px] text-zinc-200 flex items-center justify-between transition-colors"
        >
          <span className="flex items-center gap-2.5">
            <FileText className="w-4 h-4 text-zinc-400" />
            <span>Files</span>
          </span>
          <ChevronRight className="w-3.5 h-3.5 text-zinc-600" />
        </button>

        {/* 4. Terminal Row */}
        <button
          type="button"
          onClick={() => onOpenTerminal('shell')}
          className="w-full px-3 py-2 rounded-lg hover:bg-white/[0.05] text-[13px] text-zinc-200 flex items-center justify-between transition-colors"
        >
          <span className="flex items-center gap-2.5">
            <Terminal className="w-4 h-4 text-zinc-400" />
            <span>Terminal</span>
          </span>
          <ChevronRight className="w-3.5 h-3.5 text-zinc-600" />
        </button>

        {/* 5. Tools Row */}
        <button
          type="button"
          onClick={onOpenToolsSettings}
          className="w-full px-3 py-2 rounded-lg hover:bg-white/[0.05] text-[13px] text-zinc-200 flex items-center justify-between transition-colors"
        >
          <span className="flex items-center gap-2.5">
            <Wrench className="w-4 h-4 text-zinc-400" />
            <span>Tools</span>
          </span>
          <div className="flex items-center gap-1.5 text-xs font-mono text-zinc-500">
            <span>
              {enabledToolCount}/{totalToolCount}
            </span>
            <ChevronRight className="w-3.5 h-3.5 text-zinc-600" />
          </div>
        </button>
      </div>

      {/* Bottom Background Tasks Section */}
      <div className="p-2.5 border-t border-white/[0.07] space-y-1">
        <div className="px-2 py-1 flex items-center justify-between">
          <span className="text-xs font-medium text-zinc-300">Background Tasks</span>
          <span className="px-1.5 py-0.2 rounded-full bg-white/[0.07] text-[11px] font-mono text-zinc-300">
            {taskCount}
          </span>
        </div>
        <button
          type="button"
          onClick={() => onOpenTerminal('ollama')}
          className="w-full px-2.5 py-2 rounded-lg bg-[#161619] hover:bg-[#1C1C21] border border-white/[0.07] text-xs flex items-center justify-between transition-colors"
        >
          <span className="flex items-center gap-2 min-w-0">
            <Cpu className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
            <span className="truncate text-zinc-200 font-mono text-[11px]">
              {ollamaStatus.active_model ? `Ollama · ${ollamaStatus.active_model}` : 'Ollama Runtime'}
            </span>
          </span>
          <span
            className={`w-2 h-2 rounded-full shrink-0 ${
              ollamaStatus.warming_up
                ? 'bg-amber-400 animate-pulse'
                : ollamaStatus.running
                  ? 'bg-emerald-400'
                  : 'bg-zinc-600'
            }`}
          />
        </button>
      </div>
    </aside>
  );
};

export default WorkspaceOverview;
