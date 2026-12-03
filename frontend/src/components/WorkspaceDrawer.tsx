import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Folder, FileText, Code2, GitBranch, UploadCloud, Edit3, Save, CheckCircle2, Image as ImageIcon, FileSpreadsheet,
  File, Eye, Download, Trash2, Sparkles, X, RotateCw, Search,
  ExternalLink, Check, Copy, ChevronRight, ArrowUp, AlertTriangle
} from 'lucide-react';
import { WorkspaceFile } from '../types';
import { useI18n } from '../i18n/I18nContext';
import { copyText } from '../utils/clipboard';

interface WorkspaceDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onAskAgent: (filePath: string) => void;
  activeProject?: string | null;
}

const PAGE_LIMIT = 150;
const GIT_PAGE_STEP = 80;

export const WorkspaceDrawer: React.FC<WorkspaceDrawerProps> = ({
  isOpen,
  onClose,
  onAskAgent,
  activeProject
}) => {
  const { t } = useI18n();
  const [files, setFiles] = useState<WorkspaceFile[]>([]);
  const [currentPath, setCurrentPath] = useState<string>('');
  const [totalCount, setTotalCount] = useState<number>(0);
  const [hasMore, setHasMore] = useState<boolean>(false);
  const [isTruncated, setIsTruncated] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isLoadingMore, setIsLoadingMore] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const fetchAbortRef = useRef<AbortController | null>(null);

  // Preview Modal State
  const [previewFile, setPreviewFile] = useState<WorkspaceFile | null>(null);
  const [previewContent, setPreviewContent] = useState<string>('');
  const [previewTruncated, setPreviewTruncated] = useState<boolean>(false);
  const [isPreviewLoading, setIsPreviewLoading] = useState<boolean>(false);
  const [copied, setCopied] = useState<boolean>(false);

  // In-Studio Code Editor State
  const [isEditing, setIsEditing] = useState<boolean>(false);
  const [editContent, setEditContent] = useState<string>('');
  const [isSaving, setIsSaving] = useState<boolean>(false);
  const [saveSuccess, setSaveSuccess] = useState<boolean>(false);

  // Git Panel State
  const [drawerTab, setDrawerTab] = useState<'files' | 'git'>('files');
  const [gitStatus, setGitStatus] = useState<any>(null);
  const [isGitLoading, setIsGitLoading] = useState<boolean>(false);
  const [gitShowLimit, setGitShowLimit] = useState<number>(GIT_PAGE_STEP);
  const [commitMsg, setCommitMsg] = useState<string>('');
  const [isAiCommitLoading, setIsAiCommitLoading] = useState<boolean>(false);
  const [isPushing, setIsPushing] = useState<boolean>(false);
  const [gitNotice, setGitNotice] = useState<string>('');

  const projectQuerySuffix = activeProject ? `&project=${encodeURIComponent(activeProject)}` : '';

  const fetchGitStatus = async () => {
    setIsGitLoading(true);
    setGitNotice('');
    setGitShowLimit(GIT_PAGE_STEP);
    try {
      const res = await fetch(`/api/git/status?project=${encodeURIComponent(activeProject || '')}`);
      if (res.ok) {
        const data = await res.json();
        setGitStatus(data);
      }
    } catch (err: any) {
      console.error('Git status error:', err);
    } finally {
      setIsGitLoading(false);
    }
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
        if (data.commit_message) {
          setCommitMsg(data.commit_message);
        }
      }
    } catch (err: any) {
      setGitNotice(t('ai_generate_failed', 'AI 生成失敗: {error}', { error: err.message }));
    } finally {
      setIsAiCommitLoading(false);
    }
  };

  const handleCommitAndPush = async () => {
    if (!commitMsg.trim()) {
      setGitNotice(t('commit_msg_required', '請先輸入或生成 Commit 訊息'));
      return;
    }
    setIsPushing(true);
    setGitNotice('');
    try {
      const commitRes = await fetch('/api/git/commit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: commitMsg.trim(), stage_all: true, project: activeProject })
      });
      if (!commitRes.ok) {
        const err = await commitRes.json().catch(() => ({}));
        throw new Error(err.detail || t('commit_failed', 'Commit 失敗'));
      }
      const pushRes = await fetch('/api/git/push', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: activeProject })
      });
      if (!pushRes.ok) {
        const err = await pushRes.json().catch(() => ({}));
        throw new Error(err.detail || t('push_failed', 'Push 失敗'));
      }
      setGitNotice(t('push_success', '🎉 成功提交並推送至 GitHub 遠端版本庫！'));
      setCommitMsg('');
      fetchGitStatus();
    } catch (err: any) {
      setGitNotice(t('operation_failed', '操作失敗: {error}', { error: err.message }));
    } finally {
      setIsPushing(false);
    }
  };

  const fetchFiles = useCallback(
    async (targetPath: string, query: string, offset: number = 0, append: boolean = false) => {
      if (!append) {
        fetchAbortRef.current?.abort();
      }
      const controller = new AbortController();
      fetchAbortRef.current = controller;

      if (append) {
        setIsLoadingMore(true);
      } else {
        setIsLoading(true);
      }

      try {
        const params = new URLSearchParams({
          structured: 'true',
          recursive: 'false',
          limit: String(PAGE_LIMIT),
          offset: String(offset),
        });
        if (activeProject) params.set('project', activeProject);
        const trimmedQ = query.trim();
        if (trimmedQ) {
          params.set('q', trimmedQ);
          if (targetPath) params.set('subpath', targetPath);
        } else if (targetPath) {
          params.set('subpath', targetPath);
        }

        const res = await fetch(`/api/workspace/files?${params.toString()}`, {
          signal: controller.signal,
        });
        if (res.ok) {
          const data = await res.json();
          const nextItems: WorkspaceFile[] = Array.isArray(data) ? data : (data.items || []);
          setFiles(prev => (append ? [...prev, ...nextItems] : nextItems));
          setTotalCount(Array.isArray(data) ? nextItems.length : (data.total ?? nextItems.length));
          setHasMore(Boolean(!Array.isArray(data) && data.has_more));
          setIsTruncated(Boolean(!Array.isArray(data) && data.truncated));
        }
      } catch (err: any) {
        if (err?.name !== 'AbortError') {
          console.error('Failed to load workspace files:', err);
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
          setIsLoadingMore(false);
        }
      }
    },
    [activeProject]
  );

  // Reset folder path and search when drawer opens or project switches
  useEffect(() => {
    if (isOpen) {
      setCurrentPath('');
      setSearchQuery('');
      setGitShowLimit(GIT_PAGE_STEP);
    } else {
      fetchAbortRef.current?.abort();
    }
  }, [isOpen, activeProject]);

  // Fetch directory immediately on path/open change, or debounce 250ms when searching
  useEffect(() => {
    if (!isOpen) return;
    if (searchQuery.trim()) {
      const timer = window.setTimeout(() => {
        fetchFiles(currentPath, searchQuery, 0, false);
      }, 250);
      return () => window.clearTimeout(timer);
    }
    fetchFiles(currentPath, '', 0, false);
  }, [isOpen, currentPath, searchQuery, fetchFiles]);

  const handleSaveFile = async () => {
    if (!previewFile || previewTruncated) return;
    setIsSaving(true);
    setSaveSuccess(false);
    try {
      const url = activeProject
        ? `/api/workspace/file?project=${encodeURIComponent(activeProject)}`
        : '/api/workspace/file';
      const res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: previewFile.path, content: editContent })
      });
      if (res.ok) {
        setPreviewContent(editContent);
        setSaveSuccess(true);
        setTimeout(() => setSaveSuccess(false), 2000);
        fetchFiles(currentPath, searchQuery, 0, false);
      } else {
        alert(t('save_file_failed', '儲存檔案失敗'));
      }
    } catch (err: any) {
      alert(`${t('save_failed', '儲存失敗')}: ${err.message}`);
    } finally {
      setIsSaving(false);
    }
  };

  const handleOpenPreview = async (file: WorkspaceFile) => {
    setPreviewFile(file);
    setPreviewTruncated(false);
    setIsEditing(false);
    setSaveSuccess(false);
    setIsPreviewLoading(true);
    setCopied(false);
    try {
      const isImg = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp'].includes(file.extension);
      if (!isImg) {
        const res = await fetch(`/api/workspace/file?path=${encodeURIComponent(file.path)}${projectQuerySuffix}`);
        if (res.ok) {
          const data = await res.json();
          const content = data.content || '';
          setPreviewContent(content);
          setEditContent(content);
          setPreviewTruncated(Boolean(data.truncated));
        } else {
          setPreviewContent(t('file_unreadable', '無法讀取檔案內容或為二進位檔案。'));
          setEditContent('');
        }
      }
    } catch (err) {
      setPreviewContent(t('read_failed', '讀取失敗: {error}', { error: String(err) }));
    } finally {
      setIsPreviewLoading(false);
    }
  };

  const handleDelete = async (file: WorkspaceFile, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!window.confirm(`${t('confirm_delete_file', '確定要刪除工作區檔案嗎？')} \n\n${file.path}`)) {
      return;
    }
    try {
      const res = await fetch(`/api/workspace/file?path=${encodeURIComponent(file.path)}${projectQuerySuffix}`, {
        method: 'DELETE'
      });
      if (res.ok) {
        setFiles(prev => prev.filter(f => f.path !== file.path));
        setTotalCount(prev => Math.max(0, prev - 1));
        if (previewFile?.path === file.path) {
          setPreviewFile(null);
        }
      }
    } catch (err) {
      alert(t('delete_failed', '刪除失敗: {error}', { error: String(err) }));
    }
  };

  const handleDownload = (file: WorkspaceFile, e: React.MouseEvent) => {
    e.stopPropagation();
    window.open(`/api/workspace/file?path=${encodeURIComponent(file.path)}&raw=true${projectQuerySuffix}`, '_blank');
  };

  const handleCopyPreview = () => {
    if (previewContent) {
      copyText(previewContent);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const formatSize = (bytes: number) => {
    if (bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
  };

  const getFileIcon = (ext: string, isDir: boolean) => {
    if (isDir) return <Folder className="w-4 h-4 text-amber-400 shrink-0" />;
    const lower = ext.toLowerCase();
    if (['py', 'js', 'ts', 'tsx', 'jsx', 'html', 'css', 'json', 'sh', 'sql'].includes(lower)) {
      return <Code2 className="w-4 h-4 text-cyan-400 shrink-0" />;
    }
    if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp'].includes(lower)) {
      return <ImageIcon className="w-4 h-4 text-emerald-400 shrink-0" />;
    }
    if (['csv', 'xlsx', 'xls', 'tsv'].includes(lower)) {
      return <FileSpreadsheet className="w-4 h-4 text-green-400 shrink-0" />;
    }
    if (['md', 'txt', 'log', 'pdf'].includes(lower)) {
      return <FileText className="w-4 h-4 text-indigo-400 shrink-0" />;
    }
    return <File className="w-4 h-4 text-slate-400 shrink-0" />;
  };

  const handleEntryClick = (file: WorkspaceFile) => {
    if (file.is_dir) {
      if (searchQuery.trim()) {
        setSearchQuery('');
      }
      setCurrentPath(file.path);
    } else {
      handleOpenPreview(file);
    }
  };

  const handleNavigateUp = () => {
    if (!currentPath) return;
    const idx = currentPath.lastIndexOf('/');
    setCurrentPath(idx === -1 ? '' : currentPath.slice(0, idx));
  };

  const pathSegments = currentPath ? currentPath.split('/').filter(Boolean) : [];
  const modifiedList: string[] = gitStatus?.modified || [];
  const untrackedList: string[] = gitStatus?.untracked || [];
  const displayedModified = modifiedList.slice(0, gitShowLimit);
  const remainingSlots = Math.max(0, gitShowLimit - displayedModified.length);
  const displayedUntracked = untrackedList.slice(0, remainingSlots);
  const hiddenGitCount = Math.max(0, (modifiedList.length + untrackedList.length) - (displayedModified.length + displayedUntracked.length));

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Dimmed backdrop */}
      <div
        className="absolute inset-0 lg-scrim animate-fade-in"
        onClick={onClose}
      />

      {/* Slide-out Drawer Panel */}
      <div className="w-full max-w-md h-full sm:h-auto sm:my-3 sm:mr-3 glass-modal rounded-l-2xl sm:rounded-2xl overflow-hidden flex flex-col z-10 animate-slide-left text-zinc-100">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-white/10 bg-white/5">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-cyan-500/10 border border-cyan-500/20 text-cyan-400">
              <Folder className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-semibold text-sm tracking-wide text-white flex items-center gap-2">
                {t('workspace_explorer', '工作區檔案導航')}
                <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-cyan-500/20 text-cyan-300 border border-cyan-500/30">
                  {totalCount}
                </span>
              </h3>
              <p className="text-[11px] text-slate-400 font-mono truncate max-w-[220px]">
                {activeProject ? `📂 ${t('project_label', '專案')}: ${activeProject}` : 'backend/workspace/'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() => fetchFiles(currentPath, searchQuery, 0, false)}
              disabled={isLoading}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
              title={t('refresh', '重新整理')}
            >
              <RotateCw className={`w-4 h-4 ${isLoading ? 'animate-spin text-cyan-400' : ''}`} />
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
              title={t('close', '關閉')}
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Top Tab Bar: Files vs Git */}
        <div className="grid grid-cols-2 p-1.5 mx-3 mt-2 rounded-xl bg-black/40 border border-white/10 text-xs">
          <button
            type="button"
            onClick={() => setDrawerTab('files')}
            className={`py-1.5 px-3 rounded-lg font-semibold flex items-center justify-center gap-1.5 transition-all ${
              drawerTab === 'files'
                ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-400/40 shadow-sm'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Folder className="w-3.5 h-3.5 text-cyan-400" />
            <span>{t('file_explorer', '檔案總管')} ({totalCount})</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setDrawerTab('git');
              fetchGitStatus();
            }}
            className={`py-1.5 px-3 rounded-lg font-semibold flex items-center justify-center gap-1.5 transition-all ${
              drawerTab === 'git'
                ? 'bg-emerald-500/20 text-emerald-200 border border-emerald-400/40 shadow-sm'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <GitBranch className="w-3.5 h-3.5 text-emerald-400" />
            <span>{t('git_repo', 'Git 版本庫')}</span>
          </button>
        </div>

        {drawerTab === 'git' ? (
          /* Git Visual Panel */
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            <div className="p-3 rounded-2xl bg-black/40 border border-emerald-500/30 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">{t('git_branch', '當前分支 (Branch):')}</span>
                <span className="font-mono font-bold text-emerald-300 flex items-center gap-1 bg-emerald-950/40 px-2 py-0.5 rounded-full border border-emerald-500/30">
                  <GitBranch className="w-3 h-3 text-emerald-400" />
                  {gitStatus?.branch || 'main'}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs">
                <span className="text-slate-400">{t('git_changed_files', '變更檔案數:')}</span>
                <span className="font-mono font-bold text-white">
                  {t('git_change_count', '{count} 個變更', { count: gitStatus?.total_changes ?? 0 })}
                </span>
              </div>
            </div>

            {/* Changed files list */}
            <div>
              <div className="text-[11px] font-bold text-slate-400 mb-2 uppercase tracking-wider">
                {t('git_change_list', '變更清單 (Modified & Untracked)')}
              </div>
              {isGitLoading ? (
                <div className="py-6 text-center text-xs text-slate-400">{t('git_loading', '讀取 Git 狀態中...')}</div>
              ) : !gitStatus?.is_git ? (
                <div className="p-4 rounded-xl bg-black/30 text-center text-xs text-slate-400 border border-white/5">
                  {t('git_not_repo', '目前專案非 Git 版本庫')}
                </div>
              ) : (gitStatus?.total_changes ?? 0) === 0 ? (
                <div className="p-4 rounded-xl bg-emerald-950/20 text-center text-xs text-emerald-300 border border-emerald-500/30">
                  {t('git_clean', '✨ 工作區乾淨，無任何未提交變更！')}
                </div>
              ) : (
                <div className="max-h-52 overflow-y-auto space-y-1 bg-black/30 rounded-xl p-2 border border-white/10 font-mono text-xs">
                  {displayedModified.map((m: string) => (
                    <div key={m} className="flex items-center justify-between p-1 rounded hover:bg-white/5 text-amber-300">
                      <span className="truncate">{m}</span>
                      <span className="text-[10px] px-1.5 py-0.2 rounded bg-amber-500/20 border border-amber-500/40">M</span>
                    </div>
                  ))}
                  {displayedUntracked.map((u: string) => (
                    <div key={u} className="flex items-center justify-between p-1 rounded hover:bg-white/5 text-cyan-300">
                      <span className="truncate">{u}</span>
                      <span className="text-[10px] px-1.5 py-0.2 rounded bg-cyan-500/20 border border-cyan-500/40">?</span>
                    </div>
                  ))}
                  {hiddenGitCount > 0 && (
                    <button
                      type="button"
                      onClick={() => setGitShowLimit(prev => prev + GIT_PAGE_STEP)}
                      className="w-full py-1.5 mt-1 rounded-lg bg-white/[0.04] hover:bg-white/[0.08] text-[11px] text-zinc-300 transition-colors"
                    >
                      {t('show_more_changes', '顯示更多變更（剩餘 {count} 項）...', { count: hiddenGitCount })}
                    </button>
                  )}
                  {gitStatus?.truncated && hiddenGitCount === 0 && (
                    <div className="text-[10px] text-zinc-500 text-center pt-1">
                      {t('git_list_capped', '列表已限制前 300 筆以維持流暢')}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Commit Message & AI Assistant */}
            <div className="space-y-2 pt-2 border-t border-white/10">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold text-slate-300">{t('commit_message', 'Commit 訊息')}</label>
                <button
                  type="button"
                  onClick={handleGenerateAiCommit}
                  disabled={isAiCommitLoading || (gitStatus?.total_changes ?? 0) === 0}
                  className="text-xs text-cyan-300 hover:text-cyan-200 flex items-center gap-1 font-bold disabled:opacity-40"
                >
                  <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                  <span>{isAiCommitLoading ? t('ai_analyzing', 'AI 分析中...') : t('ai_commit_msg', '✨ AI 生成 Commit 訊息')}</span>
                </button>
              </div>

              <input
                type="text"
                value={commitMsg}
                onChange={(e) => setCommitMsg(e.target.value)}
                placeholder={t('commit_placeholder', '例如: feat: 新增網頁目錄選取器')}
                className="w-full px-3 py-2 rounded-xl bg-black/50 border border-white/15 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-cyan-400 font-mono"
              />

              {gitNotice && (
                <p className="text-xs font-medium text-emerald-300 bg-emerald-950/30 p-2 rounded-lg border border-emerald-500/30">
                  {gitNotice}
                </p>
              )}

              <button
                type="button"
                onClick={handleCommitAndPush}
                disabled={isPushing || (gitStatus?.total_changes ?? 0) === 0 || !commitMsg.trim()}
                className="w-full py-2.5 px-4 rounded-xl glass-button-primary text-xs flex items-center justify-center gap-2 disabled:opacity-40 transition-all"
              >
                <UploadCloud className="w-4 h-4" />
                <span>{isPushing ? t('pushing', '正在提交並推送到 GitHub...') : t('commit_push_btn', '🚀 一鍵 Commit & Push 到 GitHub')}</span>
              </button>
            </div>
          </div>
        ) : (
          /* Files View */
          <>
            {/* Search Filter Bar */}
            <div className="p-3 border-b border-white/5 space-y-2">
              <div className="relative">
                <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={t('search_files', '搜尋工作區檔案...')}
                  className="w-full pl-9 pr-8 py-1.5 text-xs bg-black/40 border border-white/10 rounded-xl text-slate-200 placeholder-slate-500 focus:outline-none focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-all"
                />
                {searchQuery && (
                  <button
                    onClick={() => setSearchQuery('')}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-white"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              {/* Breadcrumb navigation when inside a subfolder */}
              {currentPath && !searchQuery.trim() && (
                <div className="flex items-center gap-1 text-[11px] font-mono text-zinc-400 overflow-x-auto pb-0.5">
                  <button
                    type="button"
                    onClick={handleNavigateUp}
                    className="p-1 rounded bg-white/[0.06] hover:bg-white/[0.12] text-zinc-200 shrink-0"
                    title={t('parent_folder', '上一層 (..)')}
                  >
                    <ArrowUp className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setCurrentPath('')}
                    className="px-1.5 py-0.5 rounded hover:bg-white/[0.07] text-zinc-300 shrink-0"
                  >
                    {t('root_dir', '根目錄')}
                  </button>
                  {pathSegments.map((seg, idx) => {
                    const segPath = pathSegments.slice(0, idx + 1).join('/');
                    const isLast = idx === pathSegments.length - 1;
                    return (
                      <React.Fragment key={segPath}>
                        <ChevronRight className="w-3 h-3 text-zinc-600 shrink-0" />
                        <button
                          type="button"
                          onClick={() => setCurrentPath(segPath)}
                          className={`px-1.5 py-0.5 rounded truncate max-w-[110px] ${
                            isLast ? 'bg-white/[0.08] text-zinc-100' : 'hover:bg-white/[0.07] text-zinc-400'
                          }`}
                          title={segPath}
                        >
                          {seg}
                        </button>
                      </React.Fragment>
                    );
                  })}
                </div>
              )}
            </div>

            {/* File Tree List */}
            <div className="flex-1 overflow-y-auto p-3 space-y-1.5">
              {isLoading ? (
                <div className="flex flex-col items-center justify-center h-48 text-slate-400 gap-2">
                  <RotateCw className="w-6 h-6 animate-spin text-cyan-400" />
                  <span className="text-xs">{t('loading_files', '載入工作區檔案中...')}</span>
                </div>
              ) : files.length === 0 ? (
                <div className="flex flex-col items-center justify-center h-48 text-slate-500 gap-2">
                  <Folder className="w-8 h-8 opacity-40" />
                  <span className="text-xs">{t('workspace_empty', '工作區目前無檔案')}</span>
                </div>
              ) : (
                <>
                  {files.map((file) => (
                    <div
                      key={file.path}
                      onClick={() => handleEntryClick(file)}
                      className={`group flex items-center justify-between p-2.5 rounded-xl border border-white/5 bg-white/[0.02] hover:bg-white/[0.06] hover:border-cyan-500/20 transition-all cursor-pointer ${
                        file.is_dir ? 'bg-amber-500/[0.02]' : ''
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0 pr-2">
                        {getFileIcon(file.extension, file.is_dir)}
                        <div className="min-w-0">
                          <p className="text-xs font-medium text-slate-200 truncate group-hover:text-cyan-300 transition-colors flex items-center gap-1">
                            <span className="truncate">{file.name}</span>
                            {file.is_dir && <ChevronRight className="w-3 h-3 text-zinc-500 shrink-0" />}
                          </p>
                          <div className="flex items-center gap-2 text-[10px] text-slate-500 truncate">
                            <span className="truncate">{file.path}</span>
                            {!file.is_dir && (
                              <>
                                <span>•</span>
                                <span className="shrink-0">{formatSize(file.size)}</span>
                              </>
                            )}
                          </div>
                        </div>
                      </div>

                      {/* Actions */}
                      <div className="flex items-center gap-1 opacity-80 group-hover:opacity-100 transition-opacity shrink-0">
                        {!file.is_dir && (
                          <>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                onAskAgent(file.path);
                                onClose();
                              }}
                              className="p-1 rounded-lg text-slate-400 hover:text-cyan-300 hover:bg-cyan-500/10 transition-colors"
                              title={t('ask_about_file', '向 Agent 詢問此檔案')}
                            >
                              <Sparkles className="w-3.5 h-3.5" />
                            </button>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleOpenPreview(file);
                              }}
                              className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
                              title={t('file_preview', '檔案內容檢視')}
                            >
                              <Eye className="w-3.5 h-3.5" />
                            </button>
                            <button
                              onClick={(e) => handleDownload(file, e)}
                              className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
                              title={t('download_file', '下載檔案')}
                            >
                              <Download className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                        <button
                          onClick={(e) => handleDelete(file, e)}
                          className="p-1 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                          title={t('delete_file', '刪除檔案')}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}

                  {hasMore && (
                    <button
                      type="button"
                      disabled={isLoadingMore}
                      onClick={() => fetchFiles(currentPath, searchQuery, files.length, true)}
                      className="w-full py-2 mt-2 rounded-xl bg-white/[0.04] hover:bg-white/[0.08] border border-white/[0.08] text-xs text-zinc-200 font-medium transition-colors disabled:opacity-50"
                    >
                      {isLoadingMore
                        ? t('loading_more', '載入中...')
                        : t('load_more_files', '載入更多 ({shown} / {total})', { shown: files.length, total: totalCount })}
                    </button>
                  )}

                  {isTruncated && (
                    <div className="text-[10px] text-zinc-500 text-center pt-1 px-2">
                      {t('workspace_scan_capped_hint', '已自動略過 node_modules / target 等大型目錄，或搜尋結果已達上限')}
                    </div>
                  )}
                </>
              )}
            </div>
          </>
        )}

        {/* Footer Quick Action */}
        <div className="p-3 border-t border-white/10 bg-white/[0.02] flex items-center justify-between text-[11px] text-slate-400">
          <span>{t('workspace_click_hint', '點選資料夾展開、點選檔案預覽內容')}</span>
          <span className="font-mono text-cyan-400">
            {files.length}{totalCount > files.length ? ` / ${totalCount}` : ''} {t('workspace_items_count', '檔案/資料夾')}
          </span>
        </div>
      </div>

      {/* File Preview Modal */}
      {previewFile && (
        <div className="fixed inset-0 z-60 flex items-center justify-center p-4 sm:p-6 lg-scrim animate-fade-in">
          <div className="w-full max-w-3xl max-h-[85vh] glass-modal rounded-2xl flex flex-col overflow-hidden text-zinc-100 animate-in fade-in zoom-in-95">
            {/* Modal Header */}
            <div className="flex items-center justify-between p-4 border-b border-white/10 bg-white/5">
              <div className="flex items-center gap-2.5 min-w-0">
                {getFileIcon(previewFile.extension, previewFile.is_dir)}
                <div className="min-w-0">
                  <h4 className="text-sm font-semibold text-white truncate">{previewFile.name}</h4>
                  <p className="text-[11px] text-slate-400 font-mono">
                    {previewFile.path} • {formatSize(previewFile.size)}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                {!['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp'].includes(previewFile.extension) && (
                  <button
                    type="button"
                    disabled={previewTruncated}
                    onClick={() => {
                      if (!isEditing) setEditContent(previewContent);
                      setIsEditing(!isEditing);
                    }}
                    className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-xl border text-xs font-medium transition-all disabled:opacity-40 disabled:cursor-not-allowed ${
                      isEditing
                        ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                        : 'bg-white/5 text-slate-300 border-white/10 hover:text-white'
                    }`}
                  >
                    <Edit3 className="w-3.5 h-3.5 text-amber-400" />
                    <span>{isEditing ? t('view_mode', '檢視模式') : t('edit_mode', '編輯模式')}</span>
                  </button>
                )}

                {isEditing && !previewTruncated && (
                  <button
                    type="button"
                    onClick={handleSaveFile}
                    disabled={isSaving}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg glass-button-primary text-xs font-semibold text-zinc-950 transition-all disabled:opacity-50"
                  >
                    {saveSuccess ? (
                      <>
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>{t('saved_ok', '已儲存！')}</span>
                      </>
                    ) : (
                      <>
                        <Save className="w-3.5 h-3.5" />
                        <span>{isSaving ? t('saving', '儲存中...') : t('save_file', '儲存檔案')}</span>
                      </>
                    )}
                  </button>
                )}

                <button
                  onClick={() => {
                    onAskAgent(previewFile.path);
                    setPreviewFile(null);
                    onClose();
                  }}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-gradient-to-r from-cyan-500/20 to-blue-500/20 border border-cyan-500/30 text-cyan-300 text-xs font-medium hover:brightness-125 transition-all"
                >
                  <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
                  {t('ask_about_file', '向 Agent 詢問此檔案')}
                </button>

                <button
                  onClick={handleCopyPreview}
                  className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
                  title={t('copy_content', '複製內容')}
                >
                  {copied ? <Check className="w-4 h-4 text-green-400" /> : <Copy className="w-4 h-4" />}
                </button>

                <button
                  onClick={() => window.open(`/api/workspace/file?path=${encodeURIComponent(previewFile.path)}&raw=true${projectQuerySuffix}`, '_blank')}
                  className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
                  title={t('download_file', '下載檔案')}
                >
                  <ExternalLink className="w-4 h-4" />
                </button>

                <button
                  onClick={() => setPreviewFile(null)}
                  className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-white/10 transition-colors"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {previewTruncated && (
              <div className="px-4 py-2 bg-amber-500/10 border-b border-amber-500/25 text-amber-200 text-xs flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" />
                <span>{t('preview_truncated_notice', '檔案超過 512 KB，僅顯示前段預覽並鎖定編輯；請點擊右上角下載檢視完整內容。')}</span>
              </div>
            )}

            {/* Modal Body */}
            <div className="flex-1 overflow-auto p-4 bg-black/40 font-mono text-xs text-slate-300 leading-relaxed">
              {isPreviewLoading ? (
                <div className="flex items-center justify-center h-64 gap-2 text-slate-400">
                  <RotateCw className="w-5 h-5 animate-spin text-cyan-400" />
                  <span>{t('file_loading', '載入檔案內容中...')}</span>
                </div>
              ) : ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp'].includes(previewFile.extension) ? (
                <div className="flex flex-col items-center justify-center p-6 gap-4">
                  <img
                    src={`/api/workspace/file?path=${encodeURIComponent(previewFile.path)}&raw=true${projectQuerySuffix}`}
                    alt={previewFile.name}
                    className="max-w-full max-h-[60vh] object-contain rounded-xl border border-white/10 shadow-lg"
                  />
                  <span className="text-xs text-slate-400">{previewFile.name}</span>
                </div>
              ) : isEditing && !previewTruncated ? (
                <textarea
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  className="w-full h-[58vh] bg-black/50 border border-white/10 rounded-xl p-3 font-mono text-xs text-zinc-100 focus:outline-none focus:border-cyan-500/40 resize-none"
                />
              ) : (
                <pre className="whitespace-pre-wrap select-text selection:bg-cyan-500/30 selection:text-white">
                  {previewContent || t('file_empty', '(檔案內容為空)')}
                </pre>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
