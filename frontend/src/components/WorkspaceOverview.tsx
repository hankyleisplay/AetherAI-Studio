import React, { useState, useEffect, useCallback } from 'react';
import {
  FileDiff,
  FileText,
  Terminal,
  Wrench,
  X,
  RefreshCw,
  ChevronRight,
  Cpu
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { DiffView } from './DiffView';

interface GitChangedFile {
  path: string;
  status: string;
  added: number;
  removed: number;
}

interface WorkspaceOverviewProps {
  isOpen: boolean;
  onClose: () => void;
  activeProject: string | null;
  enabledToolCount: number;
  totalToolCount: number;
  onOpenFiles: () => void;
  onOpenTerminal: (tab?: 'shell' | 'ollama') => void;
  onOpenToolsSettings: () => void;
}

export const WorkspaceOverview: React.FC<WorkspaceOverviewProps> = ({
  isOpen,
  onClose,
  activeProject,
  enabledToolCount,
  totalToolCount,
  onOpenFiles,
  onOpenTerminal,
  onOpenToolsSettings
}) => {
  const { t } = useI18n();
  const [gitStats, setGitStats] = useState<{
    is_git: boolean;
    branch: string | null;
    additions: number;
    deletions: number;
    files: GitChangedFile[];
  }>({ is_git: false, branch: null, additions: 0, deletions: 0, files: [] });
  const [ollamaStatus, setOllamaStatus] = useState<{ running: boolean; warming_up: boolean; active_model: string }>({
    running: false,
    warming_up: false,
    active_model: ''
  });
  const [isReviewExpanded, setIsReviewExpanded] = useState(false);
  const [visibleReviewCount, setVisibleReviewCount] = useState(60);
  const [selectedFileDiff, setSelectedFileDiff] = useState<{ path: string; diff: string } | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const fetchOverviewData = useCallback(async () => {
    setIsLoading(true);
    try {
      const projParam = activeProject ? `?project=${encodeURIComponent(activeProject)}` : '';
      const [gitRes, ollamaRes] = await Promise.all([
        fetch(`/api/git/status${projParam}`),
        fetch('/api/ollama/logs?limit=1')
      ]);
      if (gitRes.ok) {
        const g = await gitRes.json();
        setGitStats({
          is_git: Boolean(g.is_git),
          branch: g.branch || null,
          additions: g.additions || 0,
          deletions: g.deletions || 0,
          files: Array.isArray(g.files) ? g.files : []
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
    setVisibleReviewCount(60);
  }, [activeProject, isReviewExpanded]);

  useEffect(() => {
    if (!isOpen) return;
    fetchOverviewData();
    const timer = window.setInterval(() => {
      if (!document.hidden) {
        fetchOverviewData();
      }
    }, 8000);
    return () => window.clearInterval(timer);
  }, [isOpen, fetchOverviewData]);

  const handleViewFileDiff = async (filePath: string) => {
    if (selectedFileDiff?.path === filePath) {
      setSelectedFileDiff(null);
      return;
    }
    try {
      const params = new URLSearchParams();
      if (activeProject) params.set('project', activeProject);
      params.set('path', filePath);
      const res = await fetch(`/api/git/diff?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setSelectedFileDiff({ path: filePath, diff: data.diff || '' });
      }
    } catch {}
  };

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

      {/* Menu Rows modeled on screenshot 6 */}
      <div className="flex-1 overflow-y-auto p-2.5 space-y-1">
        {/* Review Row with +N -M */}
        <button
          type="button"
          onClick={() => setIsReviewExpanded((prev) => !prev)}
          className="w-full px-3 py-2 rounded-lg hover:bg-white/[0.05] text-[13px] text-zinc-200 flex items-center justify-between transition-colors"
        >
          <span className="flex items-center gap-2.5">
            <FileDiff className="w-4 h-4 text-zinc-400" />
            <span>Review</span>
          </span>
          {gitStats.is_git ? (
            <span className="text-xs font-mono flex items-center gap-1.5">
              <span className="text-emerald-400">+{gitStats.additions}</span>
              <span className="text-rose-400">-{gitStats.deletions}</span>
            </span>
          ) : (
            <span className="text-[11px] text-zinc-500 font-mono">—</span>
          )}
        </button>

        {/* Expanded Review Changed Files List */}
        {isReviewExpanded && (
          <div className="mx-2 my-1 p-2 rounded-lg bg-[#0B0B0D] border border-white/[0.07] space-y-1.5">
            {!gitStats.is_git ? (
              <div className="text-[11px] text-zinc-500 px-1 py-1">
                {t('not_git_repo', '目前專案尚未初始化 Git 倉庫')}
              </div>
            ) : gitStats.files.length === 0 ? (
              <div className="text-[11px] text-zinc-500 px-1 py-1">
                {t('git_clean_working_tree', '無未提交變更')} ({gitStats.branch})
              </div>
            ) : (
              <>
                {gitStats.files.slice(0, visibleReviewCount).map((f) => (
                  <div key={f.path} className="space-y-1">
                    <button
                      type="button"
                      onClick={() => handleViewFileDiff(f.path)}
                      className="w-full px-2 py-1 rounded hover:bg-white/[0.05] text-left text-[11px] font-mono flex items-center justify-between gap-2 text-zinc-300"
                    >
                      <span className="truncate">{f.path}</span>
                      <span className="shrink-0 flex items-center gap-1 text-[10px]">
                        {f.added > 0 && <span className="text-emerald-400">+{f.added}</span>}
                        {f.removed > 0 && <span className="text-rose-400">-{f.removed}</span>}
                        {f.added === 0 && f.removed === 0 && <span className="text-zinc-500">{f.status}</span>}
                      </span>
                    </button>
                    {selectedFileDiff?.path === f.path && (
                      <div className="max-h-56 overflow-y-auto rounded border border-white/[0.06]">
                        <DiffView diff={selectedFileDiff.diff || t('no_diff_preview', '(無文字差異預覽)')} />
                      </div>
                    )}
                  </div>
                ))}
                {gitStats.files.length > visibleReviewCount && (
                  <button
                    type="button"
                    onClick={() => setVisibleReviewCount((prev) => prev + 60)}
                    className="w-full py-1.5 mt-1 rounded bg-white/[0.05] hover:bg-white/[0.09] text-[11px] text-zinc-300 transition-colors"
                  >
                    顯示更多 (剩餘 {gitStats.files.length - visibleReviewCount} 個檔案)
                  </button>
                )}
              </>
            )}
          </div>
        )}

        {/* Files Row */}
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

        {/* Terminal Row */}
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

        {/* Tools / Plugins Row */}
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
