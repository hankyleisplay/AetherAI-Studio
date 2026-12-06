import React, { useState, useEffect, useCallback } from 'react';
import {
  FileDiff,
  GitBranch,
  X,
  RefreshCw,
  RotateCcw,
  PanelRight,
  Sparkles,
  UploadCloud,
  FileCode,
  FileText,
  CheckCircle2
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { DiffView } from './DiffView';

export interface LocalReviewFile {
  path: string;
  name: string;
  dir: string;
  status: string;
  added: number;
  removed: number;
  agent_edited: boolean;
  mtime: number;
}

export interface LocalReviewState {
  additions: number;
  deletions: number;
  total_files: number;
  truncated?: boolean;
  last_turn?: string;
  files: LocalReviewFile[];
}

export interface GitChangedFile {
  path: string;
  status: string;
  added: number;
  removed: number;
}

export interface GitReviewState {
  is_git: boolean;
  branch: string | null;
  total_changes?: number;
  additions: number;
  deletions: number;
  files: GitChangedFile[];
}

interface ReviewModalProps {
  isOpen: boolean;
  initialTab?: 'local' | 'git';
  onClose: () => void;
  activeProject: string | null;
  onRefreshOverview?: () => void;
}

export const ReviewModal: React.FC<ReviewModalProps> = ({
  isOpen,
  initialTab = 'local',
  onClose,
  activeProject,
  onRefreshOverview
}) => {
  const { t } = useI18n();
  const [activeTab, setActiveTab] = useState<'local' | 'git'>(initialTab);
  const [showRightRail, setShowRightRail] = useState(true);
  const [filterAgentOnly, setFilterAgentOnly] = useState(false);

  // Local Review State
  const [localReview, setLocalReview] = useState<LocalReviewState>({
    additions: 0,
    deletions: 0,
    total_files: 0,
    files: []
  });
  const [selectedLocalPath, setSelectedLocalPath] = useState<string>('');
  const [localDiff, setLocalDiff] = useState<string>('');
  const [isLoadingLocalDiff, setIsLoadingLocalDiff] = useState(false);

  // Git / GitHub State
  const [gitState, setGitState] = useState<GitReviewState>({
    is_git: false,
    branch: null,
    total_changes: 0,
    additions: 0,
    deletions: 0,
    files: []
  });
  const [selectedGitPath, setSelectedGitPath] = useState<string>('');
  const [gitDiff, setGitDiff] = useState<string>('');
  const [isLoadingGitDiff, setIsLoadingGitDiff] = useState(false);

  // Git Commit & Push controls
  const [commitMsg, setCommitMsg] = useState('');
  const [isAiCommitLoading, setIsAiCommitLoading] = useState(false);
  const [isPushing, setIsPushing] = useState(false);
  const [isInitializingGit, setIsInitializingGit] = useState(false);
  const [gitNotice, setGitNotice] = useState('');
  const [isRefreshing, setIsRefreshing] = useState(false);

  useEffect(() => {
    if (isOpen) {
      setActiveTab(initialTab);
      setGitNotice('');
    }
  }, [isOpen, initialTab]);

  const fetchLocalChanges = useCallback(async () => {
    try {
      const q = activeProject ? `?project=${encodeURIComponent(activeProject)}` : '';
      const res = await fetch(`/api/review/changes${q}`);
      if (res.ok) {
        const data = await res.json();
        const nextFiles: LocalReviewFile[] = Array.isArray(data.files) ? data.files : [];
        setLocalReview({
          additions: data.additions || 0,
          deletions: data.deletions || 0,
          total_files: data.total_files ?? nextFiles.length,
          truncated: Boolean(data.truncated),
          last_turn: data.last_turn || '',
          files: nextFiles
        });
        setSelectedLocalPath((prev) =>
          prev && nextFiles.some((f) => f.path === prev) ? prev : (nextFiles[0]?.path || '')
        );
      }
    } catch {}
  }, [activeProject]);

  const fetchGitStatus = useCallback(async () => {
    try {
      const q = activeProject ? `?project=${encodeURIComponent(activeProject)}` : '';
      const res = await fetch(`/api/git/status${q}`);
      if (res.ok) {
        const g = await res.json();
        const nextFiles: GitChangedFile[] = Array.isArray(g.files) ? g.files : [];
        setGitState({
          is_git: Boolean(g.is_git),
          branch: g.branch || null,
          total_changes: g.total_changes || 0,
          additions: g.additions || 0,
          deletions: g.deletions || 0,
          files: nextFiles
        });
        setSelectedGitPath((prev) =>
          prev && nextFiles.some((f) => f.path === prev) ? prev : (nextFiles[0]?.path || '')
        );
      }
    } catch {}
  }, [activeProject]);

  const refreshAll = useCallback(async () => {
    setIsRefreshing(true);
    await Promise.all([fetchLocalChanges(), fetchGitStatus()]);
    setIsRefreshing(false);
    onRefreshOverview?.();
  }, [fetchLocalChanges, fetchGitStatus, onRefreshOverview]);

  useEffect(() => {
    if (!isOpen) return;
    refreshAll();
    const timer = window.setInterval(() => {
      if (!document.hidden) {
        refreshAll();
      }
    }, 4000);
    return () => window.clearInterval(timer);
  }, [isOpen, refreshAll]);

  // Fetch selected local file diff
  useEffect(() => {
    if (!isOpen || activeTab !== 'local' || !selectedLocalPath) {
      if (!selectedLocalPath) setLocalDiff('');
      return;
    }
    let cancelled = false;
    setIsLoadingLocalDiff(true);
    (async () => {
      try {
        const params = new URLSearchParams({ path: selectedLocalPath });
        if (activeProject) params.set('project', activeProject);
        const res = await fetch(`/api/review/diff?${params.toString()}`);
        if (res.ok && !cancelled) {
          const data = await res.json();
          setLocalDiff(data.diff || '');
        }
      } catch {
      } finally {
        if (!cancelled) setIsLoadingLocalDiff(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isOpen, activeTab, selectedLocalPath, activeProject, localReview.additions, localReview.deletions]);

  // Fetch selected Git file diff
  useEffect(() => {
    if (!isOpen || activeTab !== 'git' || !selectedGitPath) {
      if (!selectedGitPath) setGitDiff('');
      return;
    }
    let cancelled = false;
    setIsLoadingGitDiff(true);
    (async () => {
      try {
        const params = new URLSearchParams({ path: selectedGitPath });
        if (activeProject) params.set('project', activeProject);
        const res = await fetch(`/api/git/diff?${params.toString()}`);
        if (res.ok && !cancelled) {
          const data = await res.json();
          setGitDiff(data.diff || '');
        }
      } catch {
      } finally {
        if (!cancelled) setIsLoadingGitDiff(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isOpen, activeTab, selectedGitPath, activeProject]);

  const handleResetBaseline = async () => {
    try {
      const q = activeProject ? `?project=${encodeURIComponent(activeProject)}` : '';
      const res = await fetch(`/api/review/reset${q}`, { method: 'POST' });
      if (res.ok) {
        setSelectedLocalPath('');
        setLocalDiff('');
        await fetchLocalChanges();
        onRefreshOverview?.();
      }
    } catch {}
  };

  const handleGenerateAiCommit = async () => {
    setIsAiCommitLoading(true);
    setGitNotice('');
    try {
      const res = await fetch('/api/git/ai-commit-msg', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: activeProject })
      });
      if (res.ok) {
        const data = await res.json();
        if (data.commit_message) setCommitMsg(data.commit_message);
      }
    } catch (err: any) {
      setGitNotice(err.message);
    } finally {
      setIsAiCommitLoading(false);
    }
  };

  const handleCommit = async (withPush: boolean) => {
    if (!commitMsg.trim()) {
      setGitNotice(t('commit_msg_required', '請先輸入或生成 Commit 訊息'));
      return;
    }
    setIsPushing(true);
    setGitNotice('');
    try {
      const cRes = await fetch('/api/git/commit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: commitMsg.trim(), stage_all: true, project: activeProject })
      });
      if (!cRes.ok) {
        const err = await cRes.json().catch(() => ({}));
        throw new Error(err.detail || t('commit_failed', 'Commit 失敗'));
      }
      if (withPush) {
        const pRes = await fetch('/api/git/push', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ project: activeProject })
        });
        if (!pRes.ok) {
          const err = await pRes.json().catch(() => ({}));
          throw new Error(err.detail || t('push_failed', 'Push 失敗'));
        }
        setGitNotice(t('push_success', '成功提交並推送至遠端版本庫'));
      } else {
        setGitNotice(t('commit_success', 'Commit 提交成功'));
      }
      setCommitMsg('');
      await fetchGitStatus();
      onRefreshOverview?.();
    } catch (err: any) {
      setGitNotice(err.message || 'Operation failed');
    } finally {
      setIsPushing(false);
    }
  };

  if (!isOpen) return null;

  const displayedLocalFiles = filterAgentOnly
    ? localReview.files.filter((f) => f.agent_edited)
    : localReview.files;
  const agentFiles = displayedLocalFiles.filter((f) => f.agent_edited);
  const manualFiles = displayedLocalFiles.filter((f) => !f.agent_edited);
  const selectedLocalMeta = localReview.files.find((f) => f.path === selectedLocalPath);
  const selectedGitMeta = gitState.files.find((f) => f.path === selectedGitPath);

  const fileIcon = (path: string) => {
    const lower = path.toLowerCase();
    if (/\.(py|ts|tsx|js|jsx|rs|go|html|css|json|sql)$/.test(lower)) {
      return <FileCode className="w-3.5 h-3.5 text-cyan-400 shrink-0" />;
    }
    return <FileText className="w-3.5 h-3.5 text-zinc-400 shrink-0" />;
  };

  const renderLocalFileRow = (f: LocalReviewFile) => {
    const active = f.path === selectedLocalPath;
    return (
      <button
        key={f.path}
        type="button"
        onClick={() => setSelectedLocalPath(f.path)}
        className={`w-full px-2.5 py-1.5 rounded-lg text-left flex items-center justify-between gap-2 transition-colors ${
          active ? 'bg-white/[0.10] text-white' : 'hover:bg-white/[0.05] text-zinc-300'
        }`}
      >
        <div className="flex items-center gap-2 min-w-0">
          {fileIcon(f.path)}
          <div className="min-w-0">
            <div className="text-xs font-mono truncate">{f.name}</div>
            <div className="text-[10px] font-mono text-zinc-500 truncate">{f.dir}</div>
          </div>
        </div>
        <span className="shrink-0 font-mono text-[10px] flex items-center gap-1">
          {f.added > 0 && <span className="text-emerald-400">+{f.added}</span>}
          {f.removed > 0 && <span className="text-rose-400">-{f.removed}</span>}
          {f.added === 0 && f.removed === 0 && <span className="text-zinc-500">{f.status[0]?.toUpperCase()}</span>}
        </span>
      </button>
    );
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-5 lg-scrim animate-fade-in">
      <div className="w-full max-w-6xl h-[88vh] bg-[#0B0B0D] border border-white/[0.10] rounded-2xl shadow-[0_24px_80px_rgba(0,0,0,0.85)] flex flex-col overflow-hidden text-zinc-100">
        {/* Top IDE Tab Bar: Review (Local) vs Git / GitHub (Separate) */}
        <div className="h-11 px-3 bg-[#111113] border-b border-white/[0.08] flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setActiveTab('local')}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-2 transition-colors ${
                activeTab === 'local'
                  ? 'bg-[#1D1D22] text-zinc-100 border border-white/[0.12]'
                  : 'text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.05] border border-transparent'
              }`}
            >
              <FileDiff className="w-3.5 h-3.5 text-zinc-300" />
              <span>Review</span>
              <span className="font-mono text-[11px] flex items-center gap-1">
                <span className="text-emerald-400">+{localReview.additions}</span>
                <span className="text-rose-400">-{localReview.deletions}</span>
              </span>
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('git')}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium flex items-center gap-2 transition-colors ${
                activeTab === 'git'
                  ? 'bg-[#1D1D22] text-zinc-100 border border-white/[0.12]'
                  : 'text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.05] border border-transparent'
              }`}
            >
              <GitBranch className="w-3.5 h-3.5 text-emerald-400" />
              <span>Git / GitHub</span>
              {gitState.is_git ? (
                <span className="font-mono text-[11px] text-zinc-400 flex items-center gap-1">
                  <span className="text-zinc-400">{gitState.branch}</span>
                  <span className="text-emerald-400">+{gitState.additions}</span>
                  <span className="text-rose-400">-{gitState.deletions}</span>
                </span>
              ) : (
                <span className="font-mono text-[10px] text-zinc-500">N/A</span>
              )}
            </button>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={refreshAll}
              disabled={isRefreshing}
              className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07] transition-colors"
              title={t('refresh', '重新整理')}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isRefreshing ? 'animate-spin' : ''}`} />
            </button>
            <button
              type="button"
              onClick={() => setShowRightRail((p) => !p)}
              className={`p-1.5 rounded-md transition-colors ${
                showRightRail ? 'bg-white/[0.09] text-zinc-100' : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07]'
              }`}
              title={t('toggle_file_list', '切換右側檔案清單')}
            >
              <PanelRight className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07] transition-colors"
              title={t('close', '關閉')}
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Sub-Toolbar matching screenshot's "For Turn" + action pill */}
        {activeTab === 'local' ? (
          <div className="px-3 py-2 bg-[#0E0E10] border-b border-white/[0.07] flex items-center justify-between gap-3 shrink-0 flex-wrap">
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <span className="px-2 py-0.5 rounded bg-white/[0.07] text-[11px] font-medium text-zinc-200 shrink-0">
                {localReview.last_turn ? 'For Turn' : t('local_changes', '本地變更')}
              </span>
              <span className="text-xs text-zinc-400 truncate font-mono">
                {localReview.last_turn || (activeProject ? `專案：${activeProject}` : t('workspace_root', '工作區根目錄'))}
              </span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setFilterAgentOnly((p) => !p)}
                className={`px-2.5 py-1 rounded-md text-[11px] border transition-colors ${
                  filterAgentOnly
                    ? 'bg-white/[0.10] border-white/[0.18] text-zinc-100'
                    : 'bg-[#161619] border-white/[0.08] text-zinc-400 hover:text-zinc-200'
                }`}
              >
                {filterAgentOnly
                  ? `Agent Edits (${agentFiles.length})`
                  : t('review_all_changes', '全部變更 ({count})', { count: localReview.total_files })}
              </button>
              <button
                type="button"
                onClick={handleResetBaseline}
                disabled={localReview.total_files === 0}
                className="px-2.5 py-1 rounded-md text-[11px] glass-button flex items-center gap-1 disabled:opacity-40"
                title={t('reset_baseline_tip', '將目前本地檔案狀態設為新的基準線（標記為已審查）')}
              >
                <RotateCcw className="w-3 h-3" />
                <span>{t('reset_baseline', '清除審查基準')}</span>
              </button>
              {gitState.is_git && (
                <button
                  type="button"
                  onClick={() => setActiveTab('git')}
                  className="px-3 py-1 rounded-md text-[11px] font-semibold bg-sky-600 hover:bg-sky-500 text-white transition-colors"
                >
                  Git Commit
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="px-3 py-2 bg-[#0E0E10] border-b border-white/[0.07] flex items-center justify-between gap-3 shrink-0">
            <div className="flex items-center gap-2 text-xs text-zinc-300">
              <GitBranch className="w-3.5 h-3.5 text-emerald-400" />
              <span className="font-mono font-semibold">{gitState.branch || '—'}</span>
              <span className="text-zinc-500">•</span>
              <span className="text-zinc-400">
                {gitState.is_git
                  ? `${gitState.total_changes ?? gitState.files.length} 個 Git 變更檔案`
                  : t('not_git_repo', '目前專案尚未初始化 Git 倉庫')}
              </span>
            </div>
          </div>
        )}

        {/* Split Body: Main Diff Pane + Right Rail */}
        <div className="flex-1 flex min-h-0 overflow-hidden">
          {/* Left Main Diff Viewer */}
          <div className="flex-1 flex flex-col min-w-0 min-h-0 bg-[#070709]">
            {activeTab === 'local' ? (
              !selectedLocalMeta ? (
                <div className="flex-1 flex flex-col items-center justify-center text-zinc-500 gap-2 p-6">
                  <CheckCircle2 className="w-8 h-8 opacity-35" />
                  <p className="text-sm font-medium text-zinc-300">
                    {localReview.total_files === 0 ? '目前本地檔案與基準一致，無未審查變更' : '請從右側清單點選檔案檢視差異'}
                  </p>
                  <p className="text-xs text-zinc-500">
                    不論專案是否使用 Git，Agent 或本地修改任何檔案時這裡都會即時統計 +N -M 與完整 Diff
                  </p>
                </div>
              ) : (
                <>
                  <div className="px-4 py-2 bg-[#141416] border-b border-white/[0.07] flex items-center justify-between gap-3 shrink-0">
                    <div className="flex items-center gap-2 min-w-0">
                      {fileIcon(selectedLocalMeta.path)}
                      <span className="text-xs font-mono font-semibold text-zinc-100">{selectedLocalMeta.name}</span>
                      <span className="text-xs font-mono text-zinc-500 truncate">{selectedLocalMeta.dir}</span>
                    </div>
                    <div className="flex items-center gap-2 font-mono text-xs shrink-0">
                      <span className="text-emerald-400">+{selectedLocalMeta.added}</span>
                      <span className="text-rose-400">-{selectedLocalMeta.removed}</span>
                    </div>
                  </div>
                  <div className="flex-1 overflow-auto p-2">
                    {isLoadingLocalDiff ? (
                      <div className="p-6 text-xs text-zinc-500 font-mono">載入差異中...</div>
                    ) : (
                      <DiffView diff={localDiff} maxHeightClass="max-h-none" />
                    )}
                  </div>
                </>
              )
            ) : !gitState.is_git ? (
              <div className="flex-1 flex flex-col items-center justify-center text-zinc-500 gap-3 p-6 text-center">
                <GitBranch className="w-9 h-9 opacity-45 text-emerald-400" />
                <div className="space-y-1">
                  <p className="text-sm font-medium text-zinc-200">{t('not_git_repo', '目前專案尚未初始化 Git 倉庫')}</p>
                  <p className="text-xs text-zinc-500 max-w-sm">
                    {t('git_init_desc', '初始化後即可使用 Git 分支管理、Diff 追蹤與一鍵 Commit & Push 到 GitHub（同時自動建立 .gitignore）。')}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isInitializingGit}
                  onClick={async () => {
                    setIsInitializingGit(true);
                    setGitNotice('');
                    try {
                      const res = await fetch('/api/git/init', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ project: activeProject, default_branch: 'main', create_gitignore: true }),
                      });
                      const data = await res.json().catch(() => ({}));
                      if (!res.ok) throw new Error(data.detail || 'git init failed');
                      setGitNotice(t('git_init_success', '✅ 已成功初始化為 Git 儲存庫（分支 main）'));
                      await refreshAll();
                    } catch (err: any) {
                      setGitNotice(err.message || 'git init failed');
                    } finally {
                      setIsInitializingGit(false);
                    }
                  }}
                  className="px-4 py-2 rounded-xl glass-button-primary text-xs font-semibold text-zinc-950 flex items-center gap-2 disabled:opacity-50"
                >
                  <GitBranch className="w-3.5 h-3.5" />
                  <span>{isInitializingGit ? t('git_init_running', '正在初始化 Git 儲存庫...') : t('git_init_btn', '一鍵初始化為 Git 儲存庫')}</span>
                </button>
                {gitNotice && <p className="text-xs text-emerald-300">{gitNotice}</p>}
              </div>
            ) : !selectedGitMeta ? (
              <div className="flex-1 flex flex-col items-center justify-center text-zinc-500 gap-2 p-6">
                <CheckCircle2 className="w-8 h-8 opacity-35" />
                <p className="text-sm font-medium text-zinc-300">Git 工作區乾淨，沒有未提交變更</p>
              </div>
            ) : (
              <>
                <div className="px-4 py-2 bg-[#141416] border-b border-white/[0.07] flex items-center justify-between gap-3 shrink-0">
                  <div className="flex items-center gap-2 min-w-0">
                    {fileIcon(selectedGitMeta.path)}
                    <span className="text-xs font-mono text-zinc-100 truncate">{selectedGitMeta.path}</span>
                  </div>
                  <div className="flex items-center gap-2 font-mono text-xs shrink-0">
                    <span className="text-emerald-400">+{selectedGitMeta.added}</span>
                    <span className="text-rose-400">-{selectedGitMeta.removed}</span>
                  </div>
                </div>
                <div className="flex-1 overflow-auto p-2">
                  {isLoadingGitDiff ? (
                    <div className="p-6 text-xs text-zinc-500 font-mono">載入 Git 差異中...</div>
                  ) : (
                    <DiffView diff={gitDiff || '(未追蹤檔案或二進位變更)'} maxHeightClass="max-h-none" />
                  )}
                </div>
              </>
            )}
          </div>

          {/* Right File Rail (mirrors "Agent Edits" in user screenshot) */}
          {showRightRail && (
            <aside className="w-64 sm:w-72 border-l border-white/[0.08] bg-[#111113] flex flex-col shrink-0">
              {activeTab === 'local' ? (
                <div className="flex-1 overflow-y-auto p-2.5 space-y-3">
                  {displayedLocalFiles.length === 0 ? (
                    <div className="text-xs text-zinc-500 p-3 text-center">尚無變更檔案</div>
                  ) : (
                    <>
                      {agentFiles.length > 0 && (
                        <div className="space-y-1">
                          <div className="px-2 py-1 text-[11px] font-semibold text-zinc-400">Agent Edits</div>
                          {agentFiles.map(renderLocalFileRow)}
                        </div>
                      )}
                      {manualFiles.length > 0 && (
                        <div className="space-y-1">
                          <div className="px-2 py-1 text-[11px] font-semibold text-zinc-400">Local Changes</div>
                          {manualFiles.map(renderLocalFileRow)}
                        </div>
                      )}
                    </>
                  )}
                </div>
              ) : (
                <div className="flex-1 flex flex-col min-h-0">
                  <div className="flex-1 overflow-y-auto p-2.5 space-y-1">
                    <div className="px-2 py-1 text-[11px] font-semibold text-zinc-400">Git Changes</div>
                    {gitState.files.length === 0 ? (
                      <div className="text-xs text-zinc-500 p-3 text-center">無未提交變更</div>
                    ) : (
                      gitState.files.map((f) => {
                        const active = f.path === selectedGitPath;
                        return (
                          <button
                            key={f.path}
                            type="button"
                            onClick={() => setSelectedGitPath(f.path)}
                            className={`w-full px-2.5 py-1.5 rounded-lg text-left flex items-center justify-between gap-2 transition-colors ${
                              active ? 'bg-white/[0.10] text-white' : 'hover:bg-white/[0.05] text-zinc-300'
                            }`}
                          >
                            <span className="text-xs font-mono truncate">{f.path}</span>
                            <span className="shrink-0 font-mono text-[10px] flex items-center gap-1">
                              {f.added > 0 && <span className="text-emerald-400">+{f.added}</span>}
                              {f.removed > 0 && <span className="text-rose-400">-{f.removed}</span>}
                              {f.added === 0 && f.removed === 0 && <span className="text-zinc-500">{f.status}</span>}
                            </span>
                          </button>
                        );
                      })
                    )}
                  </div>

                  {gitState.is_git && (
                    <div className="p-2.5 border-t border-white/[0.08] space-y-2 bg-[#0E0E10]">
                      <div className="flex items-center justify-between">
                        <span className="text-[11px] text-zinc-400 font-medium">Commit & Push</span>
                        <button
                          type="button"
                          onClick={handleGenerateAiCommit}
                          disabled={isAiCommitLoading || gitState.files.length === 0}
                          className="text-[11px] text-cyan-300 hover:text-cyan-200 flex items-center gap-1 disabled:opacity-40"
                        >
                          <Sparkles className="w-3 h-3" />
                          <span>{isAiCommitLoading ? '生成中...' : 'AI 訊息'}</span>
                        </button>
                      </div>
                      <input
                        type="text"
                        value={commitMsg}
                        onChange={(e) => setCommitMsg(e.target.value)}
                        placeholder="Commit message..."
                        className="w-full px-2.5 py-1.5 rounded-lg glass-input text-xs font-mono"
                      />
                      {gitNotice && (
                        <div className="text-[11px] text-emerald-300 bg-emerald-950/30 px-2 py-1 rounded border border-emerald-500/30 break-words">
                          {gitNotice}
                        </div>
                      )}
                      <div className="flex gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleCommit(false)}
                          disabled={isPushing || gitState.files.length === 0 || !commitMsg.trim()}
                          className="flex-1 py-1.5 rounded-lg glass-button text-[11px] font-medium disabled:opacity-40"
                        >
                          Commit
                        </button>
                        <button
                          type="button"
                          onClick={() => handleCommit(true)}
                          disabled={isPushing || gitState.files.length === 0 || !commitMsg.trim()}
                          className="flex-1 py-1.5 rounded-lg glass-button-primary text-[11px] flex items-center justify-center gap-1 disabled:opacity-40"
                        >
                          <UploadCloud className="w-3 h-3" />
                          <span>Push</span>
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </aside>
          )}
        </div>
      </div>
    </div>
  );
};

export default ReviewModal;
