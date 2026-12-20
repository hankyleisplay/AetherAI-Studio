import React, { useState, useEffect } from 'react';
import {
  Plus,
  MessageSquare,
  Trash2,
  Settings as SettingsIcon,
  Sparkles,
  Code2,
  Search,
  Terminal,
  ShieldCheck,
  Cpu,
  PanelLeftClose,
  Star,
  X,
  FolderGit2,
  ChevronDown,
  Bot,
  Zap,
  Monitor,
  Eye,
  OctagonAlert
} from 'lucide-react';
import { Session, Persona, Message, CodeExecutionMode, AppMode, ComputerExecutionMode } from '../types';
import { useI18n } from '../i18n/I18nContext';
import { APP_VERSION } from '../version';
import { Tooltip } from './Tooltip';

interface SidebarProps {
  sessions: Session[];
  activeSessionId: string | null;
  onSelectSession: (id: string) => void;
  onNewSession: (mode?: AppMode) => void;
  onDeleteSession: (id: string, e: React.MouseEvent) => void;
  personas: Persona[];
  selectedPersonaId: string;
  onSelectPersona: (id: string) => void;
  onDeletePersona?: (id: string) => Promise<void>;
  onOpenNewPersona: () => void;
  onOpenSettings: () => void;
  isOpen: boolean;
  onToggle: () => void;
  bookmarkVersion?: number;
  onSelectBookmark?: (sessionId: string, messageId: string) => void;
  onBookmarkToggle?: (messageId: string) => void;
  onUpdateSessionTitle?: (id: string, newTitle: string) => void;
  mode?: AppMode;
  onToggleMode?: (m: AppMode) => void;
  projects?: Array<{ name: string; path: string; file_count: number }>;
  activeProject?: string | null;
  onSelectProject?: (name: string | null) => void;
  onOpenNewProject?: () => void;
  codeExecutionMode?: CodeExecutionMode;
  onCodeExecutionModeChange?: (mode: CodeExecutionMode) => void;
  isTerminalOpen?: boolean;
  onToggleTerminal?: () => void;
  computerExecutionMode?: ComputerExecutionMode;
  onComputerExecutionModeChange?: (mode: ComputerExecutionMode) => void;
  isComputerMonitorOpen?: boolean;
  onToggleComputerMonitor?: () => void;
  isStreaming?: boolean;
  onEmergencyStop?: () => void;
  onOpenSecuritySettings?: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
  onDeleteSession,
  personas,
  selectedPersonaId,
  onSelectPersona,
  onDeletePersona,
  onOpenNewPersona,
  onOpenSettings,
  isOpen,
  onToggle,
  bookmarkVersion,
  onSelectBookmark,
  onBookmarkToggle,
  onUpdateSessionTitle,
  mode = 'chat',
  onToggleMode,
  projects = [],
  activeProject = null,
  onSelectProject,
  onOpenNewProject,
  codeExecutionMode = 'auto',
  onCodeExecutionModeChange,
  isTerminalOpen = false,
  onToggleTerminal,
  computerExecutionMode = 'confirm',
  onComputerExecutionModeChange,
  isComputerMonitorOpen = false,
  onToggleComputerMonitor,
  isStreaming = false,
  onEmergencyStop,
  onOpenSecuritySettings
}) => {
  const { t } = useI18n();
  const [activeTab, setActiveTab] = useState<'sessions' | 'bookmarks'>('sessions');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [searchResults, setSearchResults] = useState<Session[] | null>(null);
  const [bookmarks, setBookmarks] = useState<Message[]>([]);
  const [, setIsSearching] = useState<boolean>(false);
  const [generatingTitleId, setGeneratingTitleId] = useState<string | null>(null);
  const [isAgentsExpanded, setIsAgentsExpanded] = useState<boolean>(true);
  const [isChatGroupOpen, setIsChatGroupOpen] = useState<boolean>(true);
  const [isCodeGroupOpen, setIsCodeGroupOpen] = useState<boolean>(true);
  const [isComputerGroupOpen, setIsComputerGroupOpen] = useState<boolean>(true);
  const [isProjectMenuOpen, setIsProjectMenuOpen] = useState<boolean>(false);
  const [isProjectSettingsOpen, setIsProjectSettingsOpen] = useState<boolean>(false);

  const handleAiTitle = async (sessionId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (generatingTitleId) return;
    setGeneratingTitleId(sessionId);
    try {
      const res = await fetch(`/api/sessions/${sessionId}/ai_title`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        if (data.title && onUpdateSessionTitle) {
          onUpdateSessionTitle(sessionId, data.title);
        }
      }
    } catch (err) {
      console.error('Failed to generate AI title:', err);
    } finally {
      setGeneratingTitleId(null);
    }
  };

  useEffect(() => {
    if (!searchQuery.trim()) {
      setSearchResults(null);
      return;
    }

    const timer = setTimeout(async () => {
      setIsSearching(true);
      try {
        const res = await fetch(`/api/sessions/search?q=${encodeURIComponent(searchQuery.trim())}`);
        if (res.ok) {
          const data = await res.json();
          setSearchResults(data);
        }
      } catch (err) {
        console.error('Search sessions failed:', err);
      } finally {
        setIsSearching(false);
      }
    }, 250);

    return () => clearTimeout(timer);
  }, [searchQuery]);

  const fetchBookmarks = async () => {
    try {
      const res = await fetch('/api/bookmarks');
      if (res.ok) {
        const data = await res.json();
        setBookmarks(data);
      }
    } catch (err) {
      console.error('Failed to load bookmarks:', err);
    }
  };

  useEffect(() => {
    if (activeTab === 'bookmarks') {
      fetchBookmarks();
    }
  }, [activeTab, bookmarkVersion]);

  const getPersonaIcon = (icon: string) => {
    switch (icon) {
      case 'Code2':
        return <Code2 className="w-3.5 h-3.5" />;
      case 'Search':
        return <Search className="w-3.5 h-3.5" />;
      case 'Terminal':
        return <Terminal className="w-3.5 h-3.5" />;
      case 'ShieldCheck':
        return <ShieldCheck className="w-3.5 h-3.5" />;
      case 'Cpu':
        return <Cpu className="w-3.5 h-3.5" />;
      case 'Sparkles':
      default:
        return <Sparkles className="w-3.5 h-3.5" />;
    }
  };

  const displayedSessions = searchResults !== null ? searchResults : sessions;
  const chatSessions = displayedSessions.filter(s => s.mode !== 'code' && s.mode !== 'computer');
  const codeSessions = displayedSessions.filter(s => s.mode === 'code');
  const computerSessions = displayedSessions.filter(s => s.mode === 'computer');

  const renderSessionRow = (s: Session, rowMode: AppMode) => {
    const isActive = s.id === activeSessionId;
    const isCode = rowMode === 'code';
    const isComputer = rowMode === 'computer';
    return (
      <div
        key={s.id}
        onClick={() => onSelectSession(s.id)}
        className={`group relative flex items-center justify-between px-2.5 py-1.5 rounded-lg cursor-pointer text-[12.5px] transition-colors ${
          isActive
            ? 'bg-white/[0.08] text-zinc-100 font-medium'
            : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
        }`}
      >
        <div className="flex items-center gap-2 overflow-hidden pr-1 min-w-0">
          {isCode ? (
            <Code2 className={`w-3.5 h-3.5 shrink-0 ${isActive ? 'text-cyan-300' : 'text-cyan-500/80'}`} />
          ) : isComputer ? (
            <Monitor className={`w-3.5 h-3.5 shrink-0 ${isActive ? 'text-violet-300' : 'text-violet-400/80'}`} />
          ) : (
            <MessageSquare className={`w-3.5 h-3.5 shrink-0 ${isActive ? 'text-zinc-200' : 'text-zinc-500'}`} />
          )}
          <span className="truncate">{s.title}</span>
          {isCode && s.project && (
            <span className="text-[9.5px] px-1.5 py-0.2 rounded bg-cyan-500/10 border border-cyan-500/20 text-cyan-300/90 font-mono truncate max-w-[70px] shrink-0">
              {s.project}
            </span>
          )}
        </div>

        <div className="flex items-center gap-0.5 shrink-0">
          <button
            type="button"
            onClick={(e) => handleAiTitle(s.id, e)}
            disabled={generatingTitleId === s.id}
            className="opacity-70 md:opacity-0 group-hover:opacity-100 p-1 text-zinc-500 hover:text-zinc-100 transition-opacity rounded hover:bg-white/[0.08]"
            title={generatingTitleId === s.id ? t('generating_title', 'AI 正在發想標題...') : t('ai_generate_title', 'AI 發想標題')}
          >
            <Sparkles className={`w-3.5 h-3.5 ${generatingTitleId === s.id ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={(e) => onDeleteSession(s.id, e)}
            className="opacity-70 md:opacity-0 group-hover:opacity-100 p-1 text-zinc-500 hover:text-red-400 transition-opacity rounded hover:bg-white/[0.08] shrink-0"
            title={t('delete_session', '刪除會話')}
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    );
  };

  return (
    <>
      {/* Mobile Backdrop */}
      {isOpen && (
        <div
          onClick={onToggle}
          className="md:hidden fixed inset-0 lg-scrim z-30 animate-fade-in"
        />
      )}

      {/* Seamless Matte Sidebar Rail */}
      <aside
        className={`fixed md:relative inset-y-0 left-0 z-40 h-full bg-[#111113] border-r border-white/[0.07] md:border-r-0 flex flex-col overflow-hidden transition-all duration-200 ease-out shrink-0 ${
          isOpen
            ? 'w-64 md:w-[264px] min-w-[16rem] md:min-w-[264px] translate-x-0 opacity-100 pointer-events-auto'
            : 'w-0 min-w-0 max-w-0 -translate-x-full md:translate-x-0 opacity-0 border-0 pointer-events-none p-0 m-0'
        }`}
      >
        <div className="w-64 md:w-[264px] h-full flex flex-col shrink-0">
          {/* Top Brand Bar */}
          <div className="h-12 px-3 flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2 min-w-0">
              <div className="w-6 h-6 rounded-md bg-[#18181B] border border-white/[0.10] flex items-center justify-center shrink-0 overflow-hidden">
                <img src="/icon.png" alt="Aether" className="w-4 h-4 object-contain" />
              </div>
              <div className="flex items-baseline gap-1.5 min-w-0">
                <h1 className="text-[13px] font-semibold text-zinc-100 tracking-tight truncate">
                  {t('brand_name', 'Aether AI Studio')}
                </h1>
                <span className="text-[10px] font-mono text-zinc-500 shrink-0">
                  v{APP_VERSION}
                </span>
              </div>
            </div>

            <button
              onClick={onToggle}
              className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors shrink-0"
              title={t('collapse_sidebar', '收合側邊欄')}
              aria-label={t('collapse_sidebar', '收合側邊欄')}
            >
              <PanelLeftClose className="w-4 h-4" />
            </button>
          </div>

          {/* Primary Action: New Conversation */}
          <div className="px-2.5 pb-2">
            <button
              onClick={() => onNewSession()}
              className="w-full px-3 py-2 rounded-lg bg-[#1A1A1E] hover:bg-[#222227] border border-white/[0.09] text-[13px] font-medium text-zinc-100 flex items-center gap-2 transition-colors active:scale-[0.99]"
              title={t('new_session', '開啟新對話')}
            >
              <Plus className="w-4 h-4 text-zinc-300 shrink-0" />
              <span className="truncate">{t('new_session', '開啟新對話')}</span>
            </button>
          </div>

          {/* Work Mode Switcher: Chat vs Code vs Computer */}
          <div className="px-2.5 pb-2">
            <div className="grid grid-cols-3 gap-1 p-0.5 rounded-lg bg-[#161619] border border-white/[0.06]">
              <button
                type="button"
                onClick={() => onToggleMode?.('chat')}
                className={`py-1 px-1.5 rounded-md text-[11px] font-medium flex items-center justify-center gap-1 transition-colors ${
                  mode === 'chat'
                    ? 'bg-[#242429] text-zinc-100 shadow-sm'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
                title={t('mode_chat', '對話模式 (Chat)')}
              >
                <MessageSquare className="w-3 h-3 shrink-0" />
                <span className="truncate">{t('mode_chat_short', '對話')}</span>
              </button>

              <button
                type="button"
                onClick={() => onToggleMode?.('code')}
                className={`py-1 px-1.5 rounded-md text-[11px] font-medium flex items-center justify-center gap-1 transition-colors ${
                  mode === 'code'
                    ? 'bg-[#242429] text-zinc-100 shadow-sm'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
                title={t('mode_code', 'Code 模式 (Aether Code)')}
              >
                <Terminal className="w-3 h-3 shrink-0" />
                <span className="truncate">Code</span>
              </button>

              <button
                type="button"
                onClick={() => onToggleMode?.('computer')}
                className={`py-1 px-1.5 rounded-md text-[11px] font-medium flex items-center justify-center gap-1 transition-colors ${
                  mode === 'computer'
                    ? 'bg-violet-500/20 text-violet-100 border border-violet-500/30 shadow-sm'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
                title={t('mode_computer', '電腦操控模式 (Aether Computer)')}
              >
                <Monitor className="w-3 h-3 shrink-0" />
                <span className="truncate">{t('mode_computer_short', '電腦')}</span>
              </button>
            </div>
          </div>

          {/* Code Mode Workspace Hub: Project Dropdown + Collapsible Project Settings */}
          {mode === 'code' && (
            <div className="mx-2.5 mb-2 p-2 rounded-lg bg-[#161619] border border-white/[0.08] space-y-1.5 animate-in fade-in duration-150">
              {/* Project Selector Dropdown */}
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setIsProjectMenuOpen((prev) => !prev)}
                  className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-md bg-[#0E0E10] border border-white/[0.08] hover:border-white/[0.16] text-xs font-mono text-zinc-200 transition-colors text-left group"
                  title={t('switch_project_path_tooltip', '點擊切換專案或新增資料夾')}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <FolderGit2 className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                    <span className="font-medium truncate">
                      {activeProject || t('root_workspace', 'Root Workspace')}
                    </span>
                  </div>
                  <ChevronDown className={`w-3.5 h-3.5 text-zinc-500 transition-transform duration-150 shrink-0 ${isProjectMenuOpen ? 'rotate-180' : ''}`} />
                </button>

                {isProjectMenuOpen && (
                  <div className="mt-1 rounded-md bg-[#0E0E10] border border-white/[0.09] p-1 space-y-0.5 max-h-44 overflow-y-auto">
                    <button
                      type="button"
                      onClick={() => {
                        onSelectProject?.(null);
                        setIsProjectMenuOpen(false);
                      }}
                      className={`w-full px-2 py-1.5 rounded text-left text-xs font-mono flex items-center justify-between transition-colors ${
                        !activeProject ? 'bg-white/[0.08] text-zinc-100' : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
                      }`}
                    >
                      <span className="truncate">{t('root_workspace', 'Root Workspace')}</span>
                    </button>
                    {projects.map((p) => (
                      <button
                        key={p.name}
                        type="button"
                        onClick={() => {
                          onSelectProject?.(p.name);
                          setIsProjectMenuOpen(false);
                        }}
                        className={`w-full px-2 py-1.5 rounded text-left text-xs font-mono flex items-center justify-between transition-colors ${
                          activeProject === p.name ? 'bg-white/[0.08] text-zinc-100' : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
                        }`}
                      >
                        <span className="truncate">{p.name}</span>
                      </button>
                    ))}
                    {onOpenNewProject && (
                      <button
                        type="button"
                        onClick={() => {
                          setIsProjectMenuOpen(false);
                          onOpenNewProject();
                        }}
                        className="w-full px-2 py-1.5 rounded text-left text-xs text-zinc-300 hover:text-white hover:bg-white/[0.06] border-t border-white/[0.06] mt-0.5 pt-1.5 flex items-center gap-1.5"
                      >
                        <Plus className="w-3 h-3" />
                        <span>{t('new_or_open_project', '新增或選擇資料夾...')}</span>
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* Collapsible Project Settings Dropdown */}
              <div>
                <button
                  type="button"
                  onClick={() => setIsProjectSettingsOpen((prev) => !prev)}
                  className="w-full flex items-center justify-between px-1.5 py-1 rounded text-[11px] font-medium text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.04] transition-colors"
                >
                  <span>{t('project_settings_dropdown', '專案設定')}</span>
                  <ChevronDown className={`w-3.5 h-3.5 transition-transform duration-150 ${isProjectSettingsOpen ? 'rotate-180' : ''}`} />
                </button>

                {isProjectSettingsOpen && (
                  <div className="mt-1.5 space-y-2 px-1 pb-0.5">
                    <div>
                      <div className="text-[10px] text-zinc-500 mb-1">{t('execution_mode_title', '執行模式')}</div>
                      <div className="grid grid-cols-3 gap-1">
                        <button
                          type="button"
                          onClick={() => onCodeExecutionModeChange?.('auto')}
                          className={`py-1 px-1 rounded text-center transition-colors border ${
                            codeExecutionMode === 'auto'
                              ? 'bg-white/[0.10] text-zinc-100 border-white/[0.18] font-medium'
                              : 'bg-[#111113] text-zinc-400 hover:text-zinc-200 border-transparent'
                          }`}
                          title={t('exec_mode_auto_tooltip', 'Auto 模式: 全自主讀寫程式碼與自我除錯')}
                        >
                          <div className="text-[10px] flex items-center justify-center gap-1">
                            <Bot className="w-3 h-3" />
                            <span>Auto</span>
                          </div>
                        </button>
                        <button
                          type="button"
                          onClick={() => onCodeExecutionModeChange?.('accept_edit')}
                          className={`py-1 px-1 rounded text-center transition-colors border ${
                            codeExecutionMode === 'accept_edit'
                              ? 'bg-white/[0.10] text-zinc-100 border-white/[0.18] font-medium'
                              : 'bg-[#111113] text-zinc-400 hover:text-zinc-200 border-transparent'
                          }`}
                          title={t('exec_mode_accept_tooltip', 'Accept Edit 模式: 檔案修改前呈現 Diff 需經確認')}
                        >
                          <div className="text-[10px] flex items-center justify-center gap-1">
                            <ShieldCheck className="w-3 h-3" />
                            <span>Accept</span>
                          </div>
                        </button>
                        <button
                          type="button"
                          onClick={() => onCodeExecutionModeChange?.('turbo')}
                          className={`py-1 px-1 rounded text-center transition-colors border ${
                            codeExecutionMode === 'turbo'
                              ? 'bg-white/[0.10] text-zinc-100 border-white/[0.18] font-medium'
                              : 'bg-[#111113] text-zinc-400 hover:text-zinc-200 border-transparent'
                          }`}
                          title={t('exec_mode_turbo_tooltip', 'Turbo 模式: 極速生成代碼，精簡思維鋪陳')}
                        >
                          <div className="text-[10px] flex items-center justify-center gap-1">
                            <Zap className="w-3 h-3" />
                            <span>Turbo</span>
                          </div>
                        </button>
                      </div>
                    </div>

                    {onToggleTerminal && (
                      <button
                        type="button"
                        onClick={onToggleTerminal}
                        className={`w-full py-1.5 px-2.5 rounded-md text-xs font-mono flex items-center justify-center gap-2 transition-colors border ${
                          isTerminalOpen
                            ? 'bg-white/[0.10] text-zinc-100 border-white/[0.18] font-medium'
                            : 'bg-[#0E0E10] text-zinc-400 hover:text-zinc-100 border-white/[0.07]'
                        }`}
                      >
                        <Terminal className="w-3.5 h-3.5" />
                        <span>{isTerminalOpen ? t('terminal_collapse', '收合終端機') : t('terminal_expand', '展開終端機')}</span>
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Computer Control Hub */}
          {mode === 'computer' && (
            <div className="mx-2.5 mb-2 p-2 rounded-lg bg-[#161619] border border-violet-500/25 space-y-2 animate-in fade-in duration-150">
              <div className="flex items-center justify-between text-[11px] font-medium text-violet-200 px-0.5">
                <span className="flex items-center gap-1.5">
                  <Monitor className="w-3.5 h-3.5 text-violet-400" />
                  <span>{t('computer_mode_short', '電腦操控')}</span>
                </span>
                <Tooltip
                  title={t('computer_failsafe_title', '左上角實體緊急停止')}
                  badge="(0, 0)"
                  badgeTone="rose"
                  placement="right"
                  content={t('computer_failsafe_hint', '提示：隨時將實體滑鼠移至螢幕最左上角 (0, 0) 即可立即強制中止自動化。')}
                >
                  <span className="text-[10px] font-mono text-zinc-500 hover:text-zinc-300 cursor-help underline decoration-dotted underline-offset-2">
                    Failsafe (0,0)
                  </span>
                </Tooltip>
              </div>

              <div className="grid grid-cols-3 gap-1">
                <Tooltip
                  title={t('computer_mode_confirm', '確認')}
                  badge={t('computer_mode_confirm_badge', '推薦')}
                  badgeTone="amber"
                  placement="right"
                  className="flex w-full"
                  content={t('computer_mode_confirm_tip', '只讀截圖與系統檢視自動執行；任何會移動滑鼠、輸入文字、開啟程式或修改檔案的動作，都會先於畫面標記目標並顯示懸浮確認列等待你核准。')}
                >
                  <button
                    type="button"
                    onClick={() => onComputerExecutionModeChange?.('confirm')}
                    className={`w-full py-1 px-1 rounded text-center transition-colors border ${
                      computerExecutionMode === 'confirm'
                        ? 'bg-amber-500/15 text-amber-200 border-amber-500/35 font-medium'
                        : 'bg-[#111113] text-zinc-400 hover:text-zinc-200 border-transparent'
                    }`}
                  >
                    <div className="text-[10px] flex items-center justify-center gap-1">
                      <ShieldCheck className="w-3 h-3" />
                      <span>{t('computer_mode_confirm', '確認')}</span>
                    </div>
                  </button>
                </Tooltip>
                <Tooltip
                  title={t('computer_mode_auto', '自動')}
                  badge={t('computer_mode_auto_badge', '高效')}
                  badgeTone="emerald"
                  placement="right"
                  className="flex w-full"
                  content={t('computer_mode_auto_tip', '一般滑鼠點擊、打字、視窗切換與開啟程式會由 Agent 自主連續執行；唯有刪除檔案、強制結束程序、毀滅性指令或鎖定螢幕等高風險動作才會暫停請求確認。')}
                >
                  <button
                    type="button"
                    onClick={() => onComputerExecutionModeChange?.('auto')}
                    className={`w-full py-1 px-1 rounded text-center transition-colors border ${
                      computerExecutionMode === 'auto'
                        ? 'bg-emerald-500/15 text-emerald-200 border-emerald-500/35 font-medium'
                        : 'bg-[#111113] text-zinc-400 hover:text-zinc-200 border-transparent'
                    }`}
                  >
                    <div className="text-[10px] flex items-center justify-center gap-1">
                      <Zap className="w-3 h-3" />
                      <span>{t('computer_mode_auto', '自動')}</span>
                    </div>
                  </button>
                </Tooltip>
                <Tooltip
                  title={t('computer_mode_observe', '觀察')}
                  badge={t('computer_mode_observe_badge', '唯讀')}
                  badgeTone="sky"
                  placement="right"
                  className="flex w-full"
                  content={t('computer_mode_observe_tip', '嚴格禁止任何會改變電腦狀態的操作（包含點擊、鍵盤輸入、啟動程式與修改檔案）。AI 僅能截圖、查看視窗與系統狀態，並為你提供操作指引。')}
                >
                  <button
                    type="button"
                    onClick={() => onComputerExecutionModeChange?.('observe')}
                    className={`w-full py-1 px-1 rounded text-center transition-colors border ${
                      computerExecutionMode === 'observe'
                        ? 'bg-sky-500/15 text-sky-200 border-sky-500/35 font-medium'
                        : 'bg-[#111113] text-zinc-400 hover:text-zinc-200 border-transparent'
                    }`}
                  >
                    <div className="text-[10px] flex items-center justify-center gap-1">
                      <Eye className="w-3 h-3" />
                      <span>{t('computer_mode_observe', '觀察')}</span>
                    </div>
                  </button>
                </Tooltip>
              </div>

              <div className={`px-2 py-1 rounded text-[10px] leading-snug border ${
                computerExecutionMode === 'confirm'
                  ? 'bg-amber-500/[0.07] border-amber-500/20 text-amber-200/90'
                  : computerExecutionMode === 'auto'
                    ? 'bg-emerald-500/[0.07] border-emerald-500/20 text-emerald-200/90'
                    : 'bg-sky-500/[0.07] border-sky-500/20 text-sky-200/90'
              }`}>
                {computerExecutionMode === 'confirm'
                  ? t('computer_mode_confirm_short_desc', '變更操作前顯示懸浮確認列（不關主視窗）')
                  : computerExecutionMode === 'auto'
                    ? t('computer_mode_auto_short_desc', '一般操作自主執行，高風險操作仍確認')
                    : t('computer_mode_observe_short_desc', '僅限唯讀檢視與截圖，禁止任何修改')}
              </div>

              <div className="grid grid-cols-2 gap-1">
                {onToggleComputerMonitor && (
                  <Tooltip
                    title={t('computer_monitor_title', '即時桌面監看')}
                    placement="right"
                    className="flex w-full"
                    content={t('computer_monitor_toggle_tip', '開啟或收合右側即時桌面預覽、協作滑鼠控制與一鍵修復面板。')}
                  >
                    <button
                      type="button"
                      onClick={onToggleComputerMonitor}
                      className={`w-full py-1.5 px-2 rounded-md text-[11px] flex items-center justify-center gap-1.5 transition-colors border ${
                        isComputerMonitorOpen
                          ? 'bg-violet-500/15 text-violet-200 border-violet-500/35 font-medium'
                          : 'bg-[#0E0E10] text-zinc-400 hover:text-zinc-100 border-white/[0.07]'
                      }`}
                    >
                      <Monitor className="w-3 h-3" />
                      <span>{t('computer_monitor_short', '螢幕監看')}</span>
                    </button>
                  </Tooltip>
                )}
                {onOpenSecuritySettings && (
                  <Tooltip
                    title={t('computer_security_settings', '安全與權限設定')}
                    placement="right"
                    className="flex w-full"
                    content={t('computer_security_settings_tip', '開啟「設定 → 外網與操控安全」調整全域開關、步驟上限、協作滑鼠與一鍵環境診斷。')}
                  >
                    <button
                      type="button"
                      onClick={onOpenSecuritySettings}
                      className="w-full py-1.5 px-2 rounded-md text-[11px] flex items-center justify-center gap-1.5 bg-[#0E0E10] text-zinc-400 hover:text-zinc-100 border border-white/[0.07] transition-colors"
                    >
                      <ShieldCheck className="w-3 h-3" />
                      <span>{t('computer_safety_btn', '安全設定')}</span>
                    </button>
                  </Tooltip>
                )}
              </div>

              {isStreaming && onEmergencyStop && (
                <Tooltip
                  title={t('computer_emergency_stop', '緊急停止所有操控')}
                  badge="E-Stop"
                  badgeTone="rose"
                  placement="right"
                  className="flex w-full"
                  content={t('computer_emergency_stop_tip', '立即終止所有進行中的電腦操控回合、取消待核准動作並關閉螢幕光暈動畫。')}
                >
                  <button
                    type="button"
                    onClick={onEmergencyStop}
                    className="w-full py-1.5 px-2 rounded-md bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 text-rose-200 text-[11px] font-semibold flex items-center justify-center gap-1.5 animate-pulse"
                  >
                    <OctagonAlert className="w-3.5 h-3.5 text-rose-400" />
                    <span>{t('computer_emergency_stop_short', '緊急停止')}</span>
                  </button>
                </Tooltip>
              )}
            </div>
          )}

          {/* Search Bar */}
          <div className="px-2.5 pb-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder={t('search_placeholder', '搜尋會話或對話內容...')}
                className="w-full pl-8 pr-7 py-1.5 text-xs bg-[#161619] border border-white/[0.07] focus:border-white/[0.18] focus:outline-none rounded-lg text-zinc-200 placeholder-zinc-500 transition-colors"
              />
              {searchQuery && (
                <button
                  onClick={() => setSearchQuery('')}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-zinc-500 hover:text-zinc-200"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          </div>

          {/* Persona / Agent Selector */}
          <div className="px-2.5 py-1.5 border-b border-white/[0.06]">
            <button
              type="button"
              onClick={() => setIsAgentsExpanded((prev) => !prev)}
              className="w-full flex items-center justify-between px-1.5 py-1 text-[11px] font-medium text-zinc-500 hover:text-zinc-300 transition-colors"
            >
              <span>{t('specialized_agents', '工程代理角色')}</span>
              <ChevronDown className={`w-3.5 h-3.5 transition-transform duration-150 ${isAgentsExpanded ? '' : '-rotate-90'}`} />
            </button>

            {isAgentsExpanded && (
              <div className="mt-1 space-y-1">
                <div className="grid grid-cols-2 gap-1">
                  {personas.map((p) => {
                    const isSelected = p.id === selectedPersonaId;
                    const isDefault = ['assistant', 'coder', 'researcher', 'sysadmin'].includes(p.id);
                    const displayName = t(`persona_${p.id}_name`, p.name);
                    const displayDesc = t(`persona_${p.id}_desc`, p.description);
                    return (
                      <div key={p.id} className="relative group/persona">
                        <button
                          onClick={() => onSelectPersona(p.id)}
                          title={`${displayName}\n${displayDesc}`}
                          className={`w-full px-2 py-1.5 rounded-md text-left text-xs transition-colors flex items-center gap-1.5 border ${
                            isSelected
                              ? 'bg-white/[0.08] border-white/[0.16] text-zinc-100 font-medium'
                              : 'bg-transparent border-transparent text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
                          }`}
                        >
                          <span className={`shrink-0 ${isSelected ? 'text-zinc-100' : 'text-zinc-500'}`}>
                            {getPersonaIcon(p.icon)}
                          </span>
                          <span className="truncate text-[11px] pr-3">{displayName}</span>
                        </button>
                        {!isDefault && onDeletePersona && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              if (window.confirm(t('confirm_delete_persona', '確定要刪除自訂角色「{name}」嗎？').replace('{name}', displayName))) {
                                onDeletePersona(p.id);
                              }
                            }}
                            className="absolute right-1 top-1/2 -translate-y-1/2 p-1 rounded text-zinc-500 hover:text-red-400 hover:bg-white/[0.06] opacity-0 group-hover/persona:opacity-100 transition-opacity"
                            title={t('delete_persona', '刪除自訂角色')}
                          >
                            <Trash2 className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
                <button
                  onClick={onOpenNewPersona}
                  className="w-full py-1 px-2 rounded-md text-[11px] text-zinc-500 hover:text-zinc-200 hover:bg-white/[0.04] flex items-center gap-1.5 transition-colors"
                >
                  <Plus className="w-3 h-3 shrink-0" />
                  <span className="truncate">{t('create_agent', '配置自訂角色')}</span>
                </button>
              </div>
            )}
          </div>

          {/* Tab Selector: Sessions vs Bookmarks */}
          <div className="px-2.5 pt-2">
            <div className="grid grid-cols-2 gap-1 p-0.5 bg-[#161619] border border-white/[0.06] rounded-lg">
              <button
                onClick={() => setActiveTab('sessions')}
                className={`flex items-center justify-center gap-1.5 py-1 text-xs font-medium rounded-md transition-colors ${
                  activeTab === 'sessions'
                    ? 'bg-[#242429] text-zinc-100'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                <MessageSquare className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">{t('tab_sessions', '會話列表')}</span>
              </button>
              <button
                onClick={() => {
                  setActiveTab('bookmarks');
                  fetchBookmarks();
                }}
                className={`flex items-center justify-center gap-1.5 py-1 text-xs font-medium rounded-md transition-colors ${
                  activeTab === 'bookmarks'
                    ? 'bg-[#242429] text-zinc-100'
                    : 'text-zinc-400 hover:text-zinc-200'
                }`}
              >
                <Star className={`w-3.5 h-3.5 shrink-0 ${activeTab === 'bookmarks' ? 'text-amber-400 fill-amber-400/30' : 'text-zinc-400'}`} />
                <span className="truncate">{t('tab_bookmarks', '收藏清單')}</span>
              </button>
            </div>
          </div>

          {/* Session / Bookmark List */}
          <div className="flex-1 overflow-y-auto px-2.5 py-2 space-y-0.5">
            {activeTab === 'sessions' ? (
              <>
                <div className="flex items-center justify-between px-1.5 py-1">
                  <span className="text-[11px] font-medium text-zinc-500">
                    {searchQuery ? `${t('search_results', '搜尋結果')} (${displayedSessions.length})` : t('session_history', '會話歷程')}
                  </span>
                </div>

                {displayedSessions.length === 0 ? (
                  <div className="text-center py-8 text-xs text-zinc-500">
                    {searchQuery ? t('no_search_results', '未找到符合的會話') : t('no_history', '尚無歷史會話紀錄')}
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {/* Chat Sessions Group */}
                    <div>
                      <div className="flex items-center justify-between px-1.5 py-1">
                        <button
                          type="button"
                          onClick={() => setIsChatGroupOpen(v => !v)}
                          className="flex items-center gap-1.5 text-[11px] font-medium text-zinc-400 hover:text-zinc-200 transition-colors"
                        >
                          <MessageSquare className="w-3 h-3 text-zinc-400" />
                          <span>{t('sessions_chat_tab', '一般對話')} ({chatSessions.length})</span>
                          <ChevronDown className={`w-3 h-3 transition-transform ${isChatGroupOpen ? '' : '-rotate-90'}`} />
                        </button>
                        <button
                          type="button"
                          onClick={() => onNewSession('chat')}
                          className="p-0.5 rounded text-zinc-500 hover:text-zinc-200 hover:bg-white/[0.06]"
                          title={t('new_session', '開啟新對話')}
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                      </div>
                      {isChatGroupOpen && (
                        <div className="space-y-0.5">
                          {chatSessions.length === 0 ? (
                            <div className="px-2.5 py-2 text-[11px] text-zinc-600">
                              {t('sessions_chat_empty', '尚無一般對話紀錄')}
                            </div>
                          ) : (
                            chatSessions.map(s => renderSessionRow(s, 'chat'))
                          )}
                        </div>
                      )}
                    </div>

                    {/* Code Sessions Group */}
                    <div className="pt-1.5 border-t border-white/[0.06]">
                      <div className="flex items-center justify-between px-1.5 py-1">
                        <button
                          type="button"
                          onClick={() => setIsCodeGroupOpen(v => !v)}
                          className="flex items-center gap-1.5 text-[11px] font-medium text-cyan-300/90 hover:text-cyan-200 transition-colors"
                        >
                          <Code2 className="w-3 h-3 text-cyan-400" />
                          <span>{t('sessions_code_tab', 'Code 對話')} ({codeSessions.length})</span>
                          <ChevronDown className={`w-3 h-3 transition-transform ${isCodeGroupOpen ? '' : '-rotate-90'}`} />
                        </button>
                        <button
                          type="button"
                          onClick={() => onNewSession('code')}
                          className="p-0.5 rounded text-zinc-500 hover:text-cyan-200 hover:bg-white/[0.06]"
                          title={t('new_code_session', '開啟 Code 對話')}
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                      </div>
                      {isCodeGroupOpen && (
                        <div className="space-y-0.5">
                          {codeSessions.length === 0 ? (
                            <div className="px-2.5 py-2 text-[11px] text-zinc-600">
                              {t('sessions_code_empty', '尚無 Code 對話紀錄')}
                            </div>
                          ) : (
                            codeSessions.map(s => renderSessionRow(s, 'code'))
                          )}
                        </div>
                      )}
                    </div>

                    {/* Computer Control Sessions Group */}
                    <div className="pt-1.5 border-t border-white/[0.06]">
                      <div className="flex items-center justify-between px-1.5 py-1">
                        <button
                          type="button"
                          onClick={() => setIsComputerGroupOpen(v => !v)}
                          className="flex items-center gap-1.5 text-[11px] font-medium text-violet-300/90 hover:text-violet-200 transition-colors"
                        >
                          <Monitor className="w-3 h-3 text-violet-400" />
                          <span>{t('sessions_computer_tab', '電腦操控')} ({computerSessions.length})</span>
                          <ChevronDown className={`w-3 h-3 transition-transform ${isComputerGroupOpen ? '' : '-rotate-90'}`} />
                        </button>
                        <button
                          type="button"
                          onClick={() => onNewSession('computer')}
                          className="p-0.5 rounded text-zinc-500 hover:text-violet-200 hover:bg-white/[0.06]"
                          title={t('new_computer_session', '開啟電腦操控')}
                        >
                          <Plus className="w-3 h-3" />
                        </button>
                      </div>
                      {isComputerGroupOpen && (
                        <div className="space-y-0.5">
                          {computerSessions.length === 0 ? (
                            <div className="px-2.5 py-2 text-[11px] text-zinc-600">
                              {t('sessions_computer_empty', '尚無電腦操控紀錄')}
                            </div>
                          ) : (
                            computerSessions.map(s => renderSessionRow(s, 'computer'))
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="flex items-center justify-between px-1.5 py-1">
                  <span className="text-[11px] font-medium text-zinc-500 flex items-center gap-1.5">
                    <Star className="w-3 h-3 text-amber-400 fill-amber-400/50" />
                    {t('bookmarked_messages', '精選收藏訊息')} ({bookmarks.length})
                  </span>
                </div>

                {bookmarks.length === 0 ? (
                  <div className="text-center py-8 text-xs text-zinc-500">
                    {t('no_bookmarks', '尚無任何收藏的訊息')}
                  </div>
                ) : (
                  bookmarks.map((bm) => (
                    <div
                      key={bm.id}
                      onClick={() => {
                        if (onSelectBookmark && bm.session_id) {
                          onSelectBookmark(bm.session_id, bm.id);
                        } else if (bm.session_id) {
                          onSelectSession(bm.session_id);
                        }
                      }}
                      className="group/bm p-2.5 rounded-lg bg-[#161619] hover:bg-[#1B1B1F] border border-white/[0.07] hover:border-white/[0.14] cursor-pointer transition-colors space-y-1 relative"
                    >
                      <div className="flex items-center justify-between text-[11px] text-zinc-400">
                        <span className="font-medium text-zinc-200 truncate max-w-[125px]">
                          {bm.session_title || t('session_record', '會話紀錄')}
                        </span>
                        <div className="flex items-center gap-1">
                          <span className="text-[10px] text-zinc-500 font-mono">
                            {bm.created_at ? bm.created_at.substring(5, 16).replace('T', ' ') : ''}
                          </span>
                          <button
                            onClick={async (e) => {
                              e.stopPropagation();
                              try {
                                if (onBookmarkToggle) {
                                  await onBookmarkToggle(bm.id);
                                } else {
                                  await fetch(`/api/messages/${bm.id}/bookmark`, { method: 'POST' });
                                  fetchBookmarks();
                                }
                              } catch (err) {
                                console.error('Failed to unbookmark:', err);
                              }
                            }}
                            className="p-0.5 rounded hover:bg-white/[0.08] text-amber-400 hover:text-red-400 opacity-80 group-hover/bm:opacity-100 transition-colors"
                            title={t('unbookmark_message', '取消收藏')}
                          >
                            <Star className="w-3 h-3 fill-amber-400" />
                          </button>
                        </div>
                      </div>
                      <p className="text-xs text-zinc-400 line-clamp-2 leading-snug">
                        {bm.content || (bm.thought ? `[${t('thought_tag', '思考')}] ${bm.thought}` : t('no_content', '(無內容)'))}
                      </p>
                    </div>
                  ))
                )}
              </>
            )}
          </div>

          {/* Bottom Settings Row */}
          <div className="p-2.5 border-t border-white/[0.06]">
            <button
              onClick={onOpenSettings}
              className="w-full px-2.5 py-2 rounded-lg text-[13px] font-medium text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.05] flex items-center gap-2.5 transition-colors"
            >
              <SettingsIcon className="w-4 h-4 text-zinc-400 shrink-0" />
              <span className="truncate">{t('system_settings', '模型與系統配置')}</span>
            </button>
          </div>
        </div>
      </aside>
    </>
  );
};
export default Sidebar;
