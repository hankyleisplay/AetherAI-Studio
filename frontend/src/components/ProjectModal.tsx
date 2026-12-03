import React, { useState } from 'react';
import {
  FolderGit2,
  Folder,
  Plus,
  X,
  Check,
  Loader2,
  FolderOpen,
  Trash2,
  Monitor
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { CodeExecutionMode } from '../types';

interface ProjectItem {
  name: string;
  path: string;
  custom?: boolean;
  file_count: number;
  updated_at: number;
}

interface ProjectModalProps {
  isOpen: boolean;
  onClose: () => void;
  projects: ProjectItem[];
  activeProject: string | null;
  codeExecutionMode?: CodeExecutionMode;
  onProjectCreated: (name: string, execMode: CodeExecutionMode) => void;
  onSelectProject: (name: string | null) => void;
  onSelectExecutionMode?: (mode: CodeExecutionMode) => void;
  onProjectRemoved?: (name: string) => void;
}

export const ProjectModal: React.FC<ProjectModalProps> = ({
  isOpen,
  onClose,
  projects,
  activeProject,
  codeExecutionMode = 'auto',
  onProjectCreated,
  onSelectProject,
  onProjectRemoved
}) => {
  const { t } = useI18n();
  const [folderType, setFolderType] = useState<'custom' | 'workspace'>('custom');
  const [customPath, setCustomPath] = useState('');
  const [projectName, setProjectName] = useState('');
  const [template, setTemplate] = useState<'empty' | 'python' | 'web' | 'node'>('empty');
  const [isCreating, setIsCreating] = useState(false);
  const [isBrowsing, setIsBrowsing] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [isWebPickerOpen, setIsWebPickerOpen] = useState(false);
  const [webPickerCurrent, setWebPickerCurrent] = useState('');
  const [webPickerParent, setWebPickerParent] = useState<string | null>(null);
  const [webPickerItems, setWebPickerItems] = useState<Array<{ name: string; path: string; is_dir: boolean }>>([]);
  const [isWebPickerLoading, setIsWebPickerLoading] = useState(false);

  if (!isOpen) return null;

  const loadWebPicker = async (targetPath: string = '') => {
    setIsWebPickerLoading(true);
    setErrorMsg('');
    try {
      const url = targetPath ? `/api/system/fs-browse?path=${encodeURIComponent(targetPath)}` : '/api/system/fs-browse';
      const res = await fetch(url);
      if (res.ok) {
        const data = await res.json();
        setWebPickerCurrent(data.current || '');
        setWebPickerParent(data.parent || null);
        setWebPickerItems(data.items || []);
        setIsWebPickerOpen(true);
      } else {
        setErrorMsg(t('dir_list_failed', '無法讀取目錄清單'));
      }
    } catch (e: any) {
      setErrorMsg(t('dir_read_failed', '目錄讀取失敗: {error}', { error: e.message }));
    } finally {
      setIsWebPickerLoading(false);
    }
  };

  const handleSelectWebDirectory = (dirPath: string, dirName?: string) => {
    setCustomPath(dirPath);
    setFolderType('custom');
    const name = dirName || dirPath.split(/[\\/]/).filter(Boolean).pop() || '';
    const clean = name.replace(/[^a-zA-Z0-9_\-]/g, '');
    if (clean && !projectName.trim()) setProjectName(clean);
    setIsWebPickerOpen(false);
  };

  const handleBrowseFolder = async () => {
    setIsBrowsing(true);
    setErrorMsg('');
    try {
      const res = await fetch('/api/projects/browse-folder', { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        if (data.status === 'ok' && data.path) {
          setCustomPath(data.path);
          setFolderType('custom');
          if (!projectName.trim() || projectName === customPath.split(/[/\\]/).pop()) {
            const derivedName = data.name ? data.name.replace(/[^a-zA-Z0-9_\-]/g, '') : '';
            if (derivedName) setProjectName(derivedName);
          }
        }
      } else {
        await loadWebPicker('');
      }
    } catch {
      await loadWebPicker('');
    } finally {
      setIsBrowsing(false);
    }
  };

  const handleDeleteProject = async (e: React.MouseEvent, proj: ProjectItem) => {
    e.stopPropagation();
    const name = proj.name;
    if (!window.confirm(t('confirm_remove_project', '確定要從專案列表中移除「{name}」嗎？（本機實體檔案仍會保留）', { name }))) {
      return;
    }
    const deleteFiles =
      !proj.custom &&
      window.confirm(
        t('confirm_delete_project_files', '是否也要永久刪除「{name}」在工作區中的所有檔案？此操作無法復原。按「取消」則只從列表移除。', { name })
      );
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(name)}?delete_files=${deleteFiles}`, { method: 'DELETE' });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setErrorMsg(err.detail || t('operation_failed', '操作失敗: {error}', { error: String(res.status) }));
        return;
      }
      onProjectRemoved?.(name);
    } catch (err) {
      setErrorMsg(t('operation_failed', '操作失敗: {error}', { error: String(err) }));
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const derivedDefaultName =
      folderType === 'custom' && customPath
        ? customPath.trim().split(/[/\\]/).filter(Boolean).pop()?.replace(/[^a-zA-Z0-9_\-]/g, '') || ''
        : '';
    const cleanName = (projectName.trim() || derivedDefaultName).replace(/[^a-zA-Z0-9_\-]/g, '');

    if (folderType === 'custom' && !customPath.trim()) {
      setErrorMsg(t('custom_path_required', '請先選擇本機資料夾路徑'));
      return;
    }
    if (!cleanName) {
      setErrorMsg(t('invalid_project_name', '請輸入有效的專案名稱 (英數字母、底線或連字號)'));
      return;
    }

    setIsCreating(true);
    setErrorMsg('');

    try {
      const res = await fetch('/api/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: cleanName,
          template: folderType === 'custom' ? 'empty' : template,
          custom_path: folderType === 'custom' ? customPath.trim() : null
        })
      });

      if (res.ok) {
        const data = await res.json();
        onProjectCreated(data.project, codeExecutionMode);
        setProjectName('');
        setCustomPath('');
        onClose();
      } else {
        const err = await res.json();
        setErrorMsg(err.detail || t('create_project_failed', '建立專案失敗'));
      }
    } catch (err: any) {
      setErrorMsg(err.message || t('network_error', '連線錯誤'));
    } finally {
      setIsCreating(false);
    }
  };

  const templates: Array<{ id: 'empty' | 'python' | 'web' | 'node'; label: string }> = [
    { id: 'empty', label: t('tpl_empty_short', '空白') },
    { id: 'python', label: 'Python' },
    { id: 'web', label: 'Web' },
    { id: 'node', label: 'Node.js' }
  ];

  const canSubmit =
    folderType === 'custom' ? Boolean(customPath.trim()) : Boolean(projectName.trim());

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 lg-scrim animate-fade-in">
      <div className="w-full max-w-md bg-[#141416] border border-white/[0.11] rounded-xl shadow-[0_24px_64px_rgba(0,0,0,0.7)] overflow-hidden flex flex-col max-h-[88vh] animate-in fade-in zoom-in-95">
        {/* Clean Header */}
        <div className="px-5 pt-4 pb-3 flex items-center justify-between">
          <h2 className="text-[15px] font-semibold text-zinc-100 tracking-tight">
            {t('create_project_title', '建立或開啟專案')}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-md text-zinc-500 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="px-5 pb-5 overflow-y-auto space-y-4">
          {/* 2-tab pill bar modeled on screenshot 4 */}
          <div className="grid grid-cols-2 gap-1 p-1 rounded-full bg-[#0B0B0D] border border-white/[0.08]">
            <button
              type="button"
              onClick={() => {
                setFolderType('custom');
                setErrorMsg('');
              }}
              className={`py-1.5 px-3 rounded-full text-xs font-medium flex items-center justify-center gap-1.5 transition-colors ${
                folderType === 'custom'
                  ? 'bg-[#222227] text-zinc-100 shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Monitor className="w-3.5 h-3.5" />
              <span>{t('project_tab_folder', '本機資料夾')}</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setFolderType('workspace');
                setErrorMsg('');
              }}
              className={`py-1.5 px-3 rounded-full text-xs font-medium flex items-center justify-center gap-1.5 transition-colors ${
                folderType === 'workspace'
                  ? 'bg-[#222227] text-zinc-100 shadow-sm'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Plus className="w-3.5 h-3.5" />
              <span>{t('project_tab_new', '新建專案')}</span>
            </button>
          </div>

          <form onSubmit={handleCreate} className="space-y-3.5">
            {folderType === 'custom' ? (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-zinc-400">{t('select_folders_label', '選擇本機資料夾')}</span>
                  <button
                    type="button"
                    onClick={() => loadWebPicker('')}
                    className="text-[11px] text-zinc-500 hover:text-zinc-300 transition-colors"
                  >
                    {t('browse_in_panel', '路徑清單瀏覽')}
                  </button>
                </div>

                {/* Prominent + Add Folder Button */}
                <button
                  type="button"
                  onClick={handleBrowseFolder}
                  disabled={isBrowsing}
                  className="w-full py-3 px-4 rounded-lg bg-[#1C1C20] hover:bg-[#242429] border border-white/[0.10] hover:border-white/[0.18] text-[13px] font-medium text-zinc-200 flex items-center justify-center gap-2 transition-colors"
                >
                  {isBrowsing ? (
                    <Loader2 className="w-4 h-4 animate-spin text-zinc-400" />
                  ) : (
                    <Plus className="w-4 h-4 text-zinc-400" />
                  )}
                  <span>{customPath ? t('change_folder', '更換資料夾') : t('add_folder_btn', '選擇資料夾 (Add Folder)')}</span>
                </button>

                {customPath && (
                  <div className="space-y-2 p-2.5 rounded-lg bg-[#0B0B0D] border border-white/[0.08]">
                    <div className="flex items-center gap-2 text-xs font-mono text-zinc-300 truncate" title={customPath}>
                      <FolderOpen className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                      <span className="truncate">{customPath}</span>
                    </div>
                    <input
                      type="text"
                      value={projectName}
                      onChange={(e) => setProjectName(e.target.value)}
                      placeholder={t('project_alias_placeholder', '顯示名稱（選填，預設使用資料夾名稱）')}
                      className="w-full px-2.5 py-1.5 rounded-md bg-[#141416] border border-white/[0.08] focus:border-white/25 focus:outline-none text-xs font-mono text-zinc-100 placeholder-zinc-600"
                    />
                  </div>
                )}
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <label className="block text-xs text-zinc-400 mb-1.5">
                    {t('project_name_label', '專案名稱')}
                  </label>
                  <input
                    type="text"
                    value={projectName}
                    onChange={(e) => setProjectName(e.target.value)}
                    placeholder="my-project"
                    autoFocus
                    className="w-full px-3 py-2 rounded-lg bg-[#0B0B0D] border border-white/[0.10] focus:border-white/25 focus:outline-none text-xs font-mono text-zinc-100 placeholder-zinc-600"
                  />
                </div>

                <div>
                  <label className="block text-xs text-zinc-400 mb-1.5">
                    {t('starter_template_label', '初始範本')}
                  </label>
                  <div className="grid grid-cols-4 gap-1.5">
                    {templates.map((tpl) => (
                      <button
                        key={tpl.id}
                        type="button"
                        onClick={() => setTemplate(tpl.id)}
                        className={`py-1.5 px-2 rounded-lg text-xs font-medium border transition-colors ${
                          template === tpl.id
                            ? 'bg-white/[0.10] border-white/[0.22] text-zinc-100'
                            : 'bg-[#0B0B0D] border-white/[0.07] text-zinc-400 hover:text-zinc-200'
                        }`}
                      >
                        {tpl.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {/* Inline Web Directory Picker */}
            {isWebPickerOpen && (
              <div className="rounded-lg bg-[#0B0B0D] border border-white/[0.10] p-2.5 space-y-2">
                <div className="flex items-center justify-between text-[11px] font-mono text-zinc-400">
                  <span className="truncate flex-1 pr-2">{webPickerCurrent || '/'}</span>
                  <div className="flex items-center gap-1 shrink-0">
                    {webPickerParent && (
                      <button
                        type="button"
                        onClick={() => loadWebPicker(webPickerParent)}
                        className="px-2 py-0.5 rounded bg-white/[0.06] hover:bg-white/[0.12] text-zinc-300"
                      >
                        ..
                      </button>
                    )}
                    {webPickerCurrent && (
                      <button
                        type="button"
                        onClick={() => handleSelectWebDirectory(webPickerCurrent)}
                        className="px-2 py-0.5 rounded bg-zinc-100 text-zinc-950 font-medium"
                      >
                        {t('select_this_dir', '選取')}
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setIsWebPickerOpen(false)}
                      className="p-0.5 text-zinc-500 hover:text-zinc-200"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                <div className="max-h-36 overflow-y-auto space-y-0.5">
                  {isWebPickerLoading ? (
                    <div className="py-4 flex justify-center text-zinc-500">
                      <Loader2 className="w-4 h-4 animate-spin" />
                    </div>
                  ) : (
                    webPickerItems
                      .filter((i) => i.is_dir)
                      .map((item) => (
                        <button
                          key={item.path}
                          type="button"
                          onClick={() => loadWebPicker(item.path)}
                          className="w-full px-2 py-1 rounded text-left text-xs font-mono text-zinc-300 hover:bg-white/[0.06] flex items-center gap-2"
                        >
                          <Folder className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                          <span className="truncate">{item.name}</span>
                        </button>
                      ))
                  )}
                </div>
              </div>
            )}

            {errorMsg && (
              <p className="text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
                {errorMsg}
              </p>
            )}

            {/* Existing Recent Projects */}
            {projects.length > 0 && (
              <div className="pt-2 border-t border-white/[0.07] space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-zinc-500 px-0.5">
                  <span>{t('recent_projects', '最近專案')}</span>
                  {activeProject && (
                    <button
                      type="button"
                      onClick={() => {
                        onSelectProject(null as any);
                        onClose();
                      }}
                      className="text-zinc-400 hover:text-zinc-200 transition-colors"
                    >
                      {t('use_root_workspace', '切回 Root')}
                    </button>
                  )}
                </div>
                <div className="max-h-36 overflow-y-auto space-y-1">
                  {projects.map((p) => {
                    const isActive = p.name === activeProject;
                    return (
                      <div
                        key={p.name}
                        onClick={() => {
                          onSelectProject(p.name);
                          onClose();
                        }}
                        className={`group flex items-center justify-between px-2.5 py-2 rounded-lg cursor-pointer transition-colors border ${
                          isActive
                            ? 'bg-white/[0.08] border-white/[0.16] text-zinc-100'
                            : 'bg-[#0B0B0D] border-white/[0.06] hover:border-white/[0.14] text-zinc-300'
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0 pr-2">
                          <FolderGit2 className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                          <div className="min-w-0">
                            <div className="text-xs font-medium truncate">{p.name}</div>
                            <div className="text-[10px] font-mono text-zinc-500 truncate">{p.path}</div>
                          </div>
                        </div>
                        <div className="flex items-center gap-1 shrink-0">
                          {isActive && <Check className="w-3.5 h-3.5 text-zinc-200" />}
                          <button
                            type="button"
                            onClick={(e) => handleDeleteProject(e, p)}
                            className="p-1 rounded text-zinc-500 hover:text-red-400 opacity-0 group-hover:opacity-100 transition-opacity"
                            title={t('remove_project', '移除專案')}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Footer Actions: Skip / Open */}
            <div className="pt-2 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-1.5 rounded-full bg-[#1F1F24] hover:bg-[#2A2A30] border border-white/[0.08] text-xs font-medium text-zinc-300 transition-colors"
              >
                {t('skip_btn', '略過')}
              </button>
              <button
                type="submit"
                disabled={isCreating || !canSubmit}
                className="px-4 py-1.5 rounded-full glass-button-primary text-xs flex items-center gap-1.5 disabled:opacity-40"
              >
                {isCreating && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                <span>{folderType === 'custom' ? t('open_project_btn', '開啟專案') : t('create_project_btn', '建立專案')}</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};
export default ProjectModal;
