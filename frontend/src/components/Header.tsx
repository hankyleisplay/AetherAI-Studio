import React, { useState, useRef, useEffect, useLayoutEffect } from 'react';
import {
  Globe,
  Code2,
  Terminal,
  FolderGit2,
  AlertCircle,
  Settings2,
  Zap,
  Loader2,
  Download,
  PanelLeftOpen,
  ChevronDown,
  Check,
  Users,
  ImagePlus,
  RefreshCw,
  Cpu,
  Wrench,
  PanelRight,
  Monitor,
  OctagonAlert
} from 'lucide-react';
import { ModelConfig, ToolDefinition, AgentState, Persona, AppMode, ComputerExecutionMode } from '../types';
import { useI18n } from '../i18n/I18nContext';
import { Tooltip } from './Tooltip';

interface HeaderProps {
  onToggleSidebar: () => void;
  isSidebarOpen: boolean;
  modelConfig: ModelConfig;
  agentState: AgentState;
  tools: ToolDefinition[];
  onToggleTool: (name: string, enabled: boolean) => void;
  onOpenSettings: (tab?: 'model' | 'telegram' | 'tools' | 'security') => void;
  onExportSession?: () => void;
  onOpenWorkspace?: () => void;
  onOpenSwarm?: () => void;
  onOpenMedia?: () => void;
  activePersona?: Persona;
  availableModels?: string[];
  isProbingModels?: boolean;
  onSelectModel?: (model: string) => void;
  onRefreshModels?: () => void;
  mode?: AppMode;
  onToggleMode?: (m: AppMode) => void;
  projects?: Array<{ name: string; path: string; file_count: number }>;
  activeProject?: string | null;
  onSelectProject?: (name: string | null) => void;
  onOpenNewProject?: () => void;
  codeExecutionMode?: 'auto' | 'accept_edit' | 'turbo';
  onCodeExecutionModeChange?: (mode: 'auto' | 'accept_edit' | 'turbo') => void;
  isTerminalOpen?: boolean;
  onToggleTerminal?: () => void;
  computerExecutionMode?: ComputerExecutionMode;
  isComputerMonitorOpen?: boolean;
  onToggleComputerMonitor?: () => void;
  isStreaming?: boolean;
  onEmergencyStop?: () => void;
  isOverviewOpen?: boolean;
  onToggleOverview?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  onToggleSidebar,
  isSidebarOpen,
  modelConfig,
  agentState,
  tools,
  onToggleTool,
  onOpenSettings,
  onExportSession,
  onOpenWorkspace,
  onOpenSwarm,
  onOpenMedia,
  activePersona,
  availableModels = [],
  isProbingModels = false,
  onSelectModel,
  onRefreshModels,
  mode = 'chat',
  activeProject = null,
  onOpenNewProject,
  codeExecutionMode = 'auto',
  isTerminalOpen = false,
  onToggleTerminal,
  computerExecutionMode = 'confirm',
  isComputerMonitorOpen = false,
  onToggleComputerMonitor,
  isStreaming = false,
  onEmergencyStop,
  isOverviewOpen = false,
  onToggleOverview
}) => {
  const { currentLang, setLanguage, availableLanguages, t } = useI18n();
  const [isLangOpen, setIsLangOpen] = useState(false);
  const [isModelMenuOpen, setIsModelMenuOpen] = useState(false);
  const langDropdownRef = useRef<HTMLDivElement>(null);
  const modelDropdownRef = useRef<HTMLDivElement>(null);

  // Adaptive collapse by header's own width
  const headerRef = useRef<HTMLElement>(null);
  const [headerWidth, setHeaderWidth] = useState<number>(1400);
  useLayoutEffect(() => {
    const el = headerRef.current;
    if (!el) return;
    const measure = () => setHeaderWidth(el.getBoundingClientRect().width);
    measure();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : null;
    ro?.observe(el);
    window.addEventListener('resize', measure);
    return () => {
      ro?.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, []);

  const leftGroupRef = useRef<HTMLDivElement>(null);
  const rightGroupRef = useRef<HTMLDivElement>(null);
  const MAX_LEVEL = 7;
  const [level, setLevel] = useState(0);
  const fitKey = [
    headerWidth,
    currentLang,
    isSidebarOpen,
    mode,
    activeProject,
    codeExecutionMode,
    computerExecutionMode,
    modelConfig.provider,
    modelConfig.model,
    agentState,
    tools.length
  ].join('|');

  useLayoutEffect(() => {
    setLevel(0);
  }, [fitKey]);

  useLayoutEffect(() => {
    const header = headerRef.current,
      left = leftGroupRef.current,
      right = rightGroupRef.current;
    if (!header || !left || !right || level >= MAX_LEVEL) return;
    const style = getComputedStyle(header);
    const available = header.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) - 8;
    const kids = Array.from(left.children) as HTMLElement[];
    const leftNeeded = kids.reduce((sum, el) => sum + el.scrollWidth, 0) + Math.max(0, kids.length - 1) * 12;
    if (leftNeeded + right.scrollWidth > available) setLevel((l) => Math.min(MAX_LEVEL, l + 1));
  });

  const showToolPills = !isSidebarOpen && level < 1;
  const showButtonLabels = level < 2;
  const showLangLabel = level < 3;
  const showProvider = level < 3;
  const showCodeBadge = mode === 'code' && level < 4;
  const showComputerBadge = mode === 'computer' && level < 4;
  const showStateText = level < 5;
  const showPersonaName = level < 5;
  const showSecondary = level < 6;
  const showModelName = level < 7;
  const showTerminalBtn = level < 7;
  const showToolButton = level < 7;
  const modelNameMax = level < 3 ? 'max-w-[150px]' : level < 5 ? 'max-w-[100px]' : 'max-w-[70px]';

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (langDropdownRef.current && !langDropdownRef.current.contains(e.target as Node)) {
        setIsLangOpen(false);
      }
      if (modelDropdownRef.current && !modelDropdownRef.current.contains(e.target as Node)) {
        setIsModelMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const getToolIcon = (name: string) => {
    switch (name) {
      case 'web_search':
        return <Globe className="w-3.5 h-3.5 shrink-0" />;
      case 'python_eval':
        return <Code2 className="w-3.5 h-3.5 shrink-0" />;
      case 'bash_executor':
        return <Terminal className="w-3.5 h-3.5 shrink-0" />;
      case 'file_system':
        return <FolderGit2 className="w-3.5 h-3.5 shrink-0" />;
      default:
        return <Zap className="w-3.5 h-3.5 shrink-0" />;
    }
  };

  const getStateBadge = () => {
    switch (agentState) {
      case 'thinking':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-white/[0.05] text-zinc-300 border border-white/[0.09] text-[11px] font-medium whitespace-nowrap shrink-0">
            <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse shrink-0" />
            {showStateText && t('status_thinking', '深度思考中...')}
          </span>
        );
      case 'calling_tool':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-white/[0.05] text-zinc-300 border border-white/[0.09] text-[11px] font-medium whitespace-nowrap shrink-0">
            <Loader2 className="w-3 h-3 animate-spin text-zinc-300 shrink-0" />
            {showStateText && t('status_calling_tool', '調用工具中...')}
          </span>
        );
      case 'generating':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-white/[0.05] text-zinc-200 border border-white/[0.11] text-[11px] font-medium whitespace-nowrap shrink-0">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
            {showStateText && t('status_generating', '正在生成...')}
          </span>
        );
      case 'error':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-red-500/10 text-red-300 border border-red-500/25 text-[11px] font-medium whitespace-nowrap shrink-0">
            <AlertCircle className="w-3 h-3 text-red-400 shrink-0" />
            {showStateText && t('status_error', '異常中斷')}
          </span>
        );
      case 'idle':
      default:
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-white/[0.03] text-zinc-400 border border-white/[0.07] text-[11px] font-medium whitespace-nowrap shrink-0">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400/80 shrink-0" />
            {showStateText && t('status_idle', '就緒')}
          </span>
        );
    }
  };

  const activeLangOption = availableLanguages.find((l) => l.code === currentLang) || availableLanguages[0];
  const displayPersonaName = activePersona
    ? t(`persona_${activePersona.id}_name`, activePersona.name)
    : t('default_agent_name', 'Aether 核心架構系統');

  return (
    <header
      ref={headerRef}
      className="h-12 px-2.5 sm:px-3.5 bg-transparent flex items-center justify-between gap-2 relative z-30 shrink-0"
    >
      {/* Left: Sidebar Toggle, Persona & Status */}
      <div ref={leftGroupRef} className="flex items-center gap-2 min-w-0 flex-1 overflow-hidden">
        {!isSidebarOpen && (
          <button
            onClick={onToggleSidebar}
            className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors shrink-0"
            title={t('expand_sidebar', '展開側邊欄')}
            aria-label={t('expand_sidebar', '展開側邊欄')}
          >
            <PanelLeftOpen className="w-4 h-4" />
          </button>
        )}

        <div className="flex items-center gap-2 min-w-0">
          {showPersonaName && (
            <span
              className="text-xs font-medium text-zinc-200 truncate min-w-0 max-w-[180px]"
              title={displayPersonaName}
            >
              {displayPersonaName}
            </span>
          )}
          {getStateBadge()}
        </div>

        {/* Code Mode compact badge */}
        {showCodeBadge && (
          <button
            type="button"
            onClick={onOpenNewProject}
            className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-[#18181B] hover:bg-[#222227] border border-white/[0.09] text-zinc-200 text-xs font-mono transition-colors min-w-0 ml-1"
            title={t('code_project_settings_tooltip', '點擊設定 Code 專案與執行模式')}
          >
            <Terminal className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
            <span className="font-medium truncate max-w-[110px]">{activeProject || 'Root'}</span>
            <span className="text-[10px] px-1 py-0.5 rounded bg-white/[0.07] text-zinc-300 uppercase shrink-0">
              {codeExecutionMode}
            </span>
          </button>
        )}

        {/* Computer Control Mode compact badge */}
        {showComputerBadge && (
          <Tooltip
            title={t('computer_security_settings', '安全與權限設定')}
            badge={computerExecutionMode?.toUpperCase()}
            badgeTone="violet"
            placement="bottom"
            content={t('computer_security_settings_tip', '開啟「設定 → 外網與操控安全」調整全域開關、步驟上限、協作滑鼠與一鍵環境診斷。')}
          >
            <button
              type="button"
              onClick={() => onOpenSettings('security')}
              className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-[#18181B] hover:bg-[#222227] border border-violet-500/25 text-zinc-200 text-xs font-mono transition-colors min-w-0 ml-1"
            >
              <Monitor className="w-3.5 h-3.5 text-violet-400 shrink-0" />
              <span className="font-medium truncate max-w-[110px]">{t('computer_mode_short', '電腦操控')}</span>
              <span className="text-[10px] px-1 py-0.5 rounded bg-violet-500/15 text-violet-200 uppercase shrink-0">
                {computerExecutionMode}
              </span>
            </button>
          </Tooltip>
        )}
      </div>

      {/* Right: Quiet Monochrome Workstation Controls */}
      <div ref={rightGroupRef} className="flex items-center gap-1 shrink-0">
        {/* Computer Mode: Emergency Stop + Desktop Monitor */}
        {mode === 'computer' && isStreaming && onEmergencyStop && (
          <Tooltip
            title={t('computer_emergency_stop', '緊急停止所有操控')}
            badge="E-Stop"
            badgeTone="rose"
            placement="bottom"
            content={t('computer_emergency_stop_tip', '立即終止所有進行中的電腦操控回合、取消待核准動作並關閉螢幕光暈動畫。')}
          >
            <button
              type="button"
              onClick={onEmergencyStop}
              className="flex items-center gap-1.5 h-8 px-2.5 rounded-lg text-xs font-semibold bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/40 shrink-0 animate-pulse"
            >
              <OctagonAlert className="w-3.5 h-3.5 text-rose-400 shrink-0" />
              {showButtonLabels && <span className="whitespace-nowrap">{t('computer_emergency_stop_short', '緊急停止')}</span>}
            </button>
          </Tooltip>
        )}

        {mode === 'computer' && onToggleComputerMonitor && showTerminalBtn && (
          <Tooltip
            title={t('computer_monitor_title', '即時桌面監看')}
            placement="bottom"
            content={t('computer_monitor_toggle_tip', '開啟或收合右側即時桌面預覽、協作滑鼠控制與一鍵修復面板。')}
          >
            <button
              type="button"
              onClick={onToggleComputerMonitor}
              className={`flex items-center gap-1.5 h-8 px-2.5 rounded-lg text-xs font-medium transition-colors shrink-0 border ${
                isComputerMonitorOpen
                  ? 'bg-violet-500/15 text-violet-200 border-violet-500/35'
                  : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] border-transparent'
              }`}
            >
              <Monitor className="w-3.5 h-3.5 shrink-0" />
              {showButtonLabels && <span className="whitespace-nowrap">{t('computer_monitor_short', '螢幕監看')}</span>}
            </button>
          </Tooltip>
        )}

        {/* Code Mode: Interactive Terminal */}
        {mode === 'code' && onToggleTerminal && showTerminalBtn && (
          <button
            onClick={onToggleTerminal}
            className={`flex items-center gap-1.5 h-8 px-2.5 rounded-lg text-xs font-mono transition-colors shrink-0 border ${
              isTerminalOpen
                ? 'bg-white/[0.09] text-zinc-100 border-white/[0.16] font-medium'
                : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] border-transparent'
            }`}
            title={t('terminal_title', '開啟/收合右側終端機 (Terminal)')}
          >
            <Terminal className="w-3.5 h-3.5 shrink-0" />
            {showButtonLabels && <span className="whitespace-nowrap">{t('terminal_title', '終端機')}</span>}
            {isTerminalOpen && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 ml-0.5" />}
          </button>
        )}

        {/* Quick Tools Toggle Pills (shown when sidebar collapsed on wide viewports) */}
        <div className={`${showToolPills ? 'flex' : 'hidden'} items-center gap-0.5 p-0.5 rounded-lg bg-[#161619] border border-white/[0.07] shrink-0`}>
          {tools.slice(0, 4).map((tool) => (
            <button
              key={tool.name}
              onClick={() => onToggleTool(tool.name, !tool.enabled)}
              title={`${tool.description} (${tool.enabled ? 'Enabled' : 'Disabled'})`}
              className={`px-2 py-1 rounded-md text-xs font-mono flex items-center gap-1.5 transition-colors whitespace-nowrap shrink-0 ${
                tool.enabled
                  ? 'bg-white/[0.08] text-zinc-200'
                  : 'text-zinc-500 hover:text-zinc-300'
              }`}
            >
              {getToolIcon(tool.name)}
              <span className="text-[11px]">{tool.name}</span>
            </button>
          ))}

          <button
            onClick={() => onOpenSettings('tools')}
            title={t('open_toolbox_full_tooltip', '開啟完整工具箱設定 (管理 22 大工具)')}
            className="px-2 py-1 rounded-md text-xs font-mono flex items-center gap-1.5 transition-colors whitespace-nowrap shrink-0 text-zinc-300 hover:text-white hover:bg-white/[0.06]"
          >
            <Wrench className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
            <span className="text-[11px]">
              {tools.filter((tool) => tool.enabled).length}/{tools.length}
            </span>
          </button>
        </div>

        {/* Compact Tool Manager Button */}
        <button
          onClick={() => onOpenSettings('tools')}
          title={t('open_toolbox_tooltip', '開啟工具箱設定 (22 大工具管理)')}
          className={`${showToolPills || !showToolButton ? 'hidden' : 'flex'} items-center gap-1.5 h-8 px-2 rounded-lg text-xs font-mono text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors whitespace-nowrap shrink-0`}
        >
          <Wrench className="w-3.5 h-3.5 shrink-0" />
          <span className="text-xs">
            {tools.filter((tl) => tl.enabled).length}/{tools.length}
          </span>
        </button>

        {/* Language Selector */}
        <div className="relative shrink-0" ref={langDropdownRef}>
          <button
            onClick={() => setIsLangOpen(!isLangOpen)}
            className="flex items-center gap-1.5 h-8 px-2 rounded-lg text-xs font-medium text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors whitespace-nowrap shrink-0"
            title={t('language_selector', '切換語系 (Language)')}
          >
            <Globe className="w-3.5 h-3.5 shrink-0" />
            {showLangLabel && <span className="whitespace-nowrap">{activeLangOption.label}</span>}
            <ChevronDown className={`w-3 h-3 text-zinc-500 shrink-0 transition-transform duration-150 ${isLangOpen ? 'rotate-180' : ''}`} />
          </button>

          {isLangOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-40 bg-[#18181B] border border-white/[0.11] rounded-xl shadow-2xl p-1 z-50 animate-in fade-in zoom-in-95 duration-150">
              {availableLanguages.map((lang) => {
                const isSelected = currentLang === lang.code;
                return (
                  <button
                    key={lang.code}
                    onClick={() => {
                      setLanguage(lang.code);
                      setIsLangOpen(false);
                    }}
                    className={`w-full px-2.5 py-1.5 rounded-lg text-left text-xs flex items-center justify-between transition-colors whitespace-nowrap ${
                      isSelected
                        ? 'text-zinc-100 font-medium bg-white/[0.08]'
                        : 'text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-100'
                    }`}
                  >
                    <span className="whitespace-nowrap">{lang.label}</span>
                    {isSelected && <Check className="w-3.5 h-3.5 text-zinc-100 shrink-0" />}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Model Quick Switcher */}
        <div className="relative flex items-center shrink-0" ref={modelDropdownRef}>
          <div className="flex items-center h-8 rounded-lg bg-[#161619] border border-white/[0.08] hover:border-white/[0.16] transition-colors overflow-hidden">
            <button
              type="button"
              onClick={() => setIsModelMenuOpen(!isModelMenuOpen)}
              className="flex items-center gap-1.5 px-2.5 h-full text-xs font-medium text-zinc-200 hover:bg-white/[0.04] transition-colors whitespace-nowrap"
              title={t('available_models', '可用模型列表')}
            >
              <div
                className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                  modelConfig.model ? 'bg-emerald-400' : 'bg-amber-400'
                }`}
              />
              {showProvider && (
                <>
                  <span className="uppercase text-[10px] tracking-wider text-zinc-400 font-medium whitespace-nowrap">
                    {modelConfig.provider}
                  </span>
                  <span className="text-zinc-600">/</span>
                </>
              )}
              <span
                className={`font-mono truncate ${modelNameMax} ${showModelName ? '' : 'hidden'} ${
                  modelConfig.model ? 'text-zinc-200' : 'text-amber-300 text-[11px]'
                }`}
              >
                {modelConfig.model || t('no_model_selected', '未選取模型')}
              </span>
              <ChevronDown className={`w-3 h-3 text-zinc-500 shrink-0 transition-transform duration-150 ${isModelMenuOpen ? 'rotate-180' : ''}`} />
            </button>

            <button
              type="button"
              onClick={() => onOpenSettings('model')}
              className="px-2 h-full border-l border-white/[0.07] text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.05] transition-colors shrink-0"
              title={t('settings_center', 'Aether AI Studio 設定中心')}
            >
              <Settings2 className="w-3.5 h-3.5" />
            </button>
          </div>

          {isModelMenuOpen && (
            <div className="absolute right-0 top-full mt-1.5 w-64 bg-[#18181B] border border-white/[0.11] rounded-xl shadow-2xl py-1.5 z-50 animate-in fade-in zoom-in-95 duration-150">
              <div className="px-3 py-1.5 border-b border-white/[0.07] flex items-center justify-between">
                <span className="text-[11px] font-medium text-zinc-400 flex items-center gap-1.5">
                  <Cpu className="w-3.5 h-3.5 text-zinc-400" />
                  {t('available_models', '可用模型列表')}
                </span>
                {onRefreshModels && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      onRefreshModels();
                    }}
                    disabled={isProbingModels}
                    className="p-1 rounded-md hover:bg-white/[0.07] text-zinc-400 hover:text-zinc-100 transition-colors"
                    title={t('refresh', '重新整理')}
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${isProbingModels ? 'animate-spin' : ''}`} />
                  </button>
                )}
              </div>

              <div className="max-h-60 overflow-y-auto py-1">
                {isProbingModels && availableModels.length === 0 ? (
                  <div className="px-3 py-4 text-center text-xs text-zinc-400 flex items-center justify-center gap-2">
                    <Loader2 className="w-3.5 h-3.5 animate-spin text-zinc-400" />
                    <span>{t('probing_models', '正在自動探測可用模型...')}</span>
                  </div>
                ) : availableModels.length > 0 ? (
                  availableModels.map((m) => {
                    const isCurrent = m === modelConfig.model;
                    return (
                      <button
                        key={m}
                        type="button"
                        onClick={() => {
                          if (onSelectModel) onSelectModel(m);
                          setIsModelMenuOpen(false);
                        }}
                        className={`w-full px-3 py-1.5 text-left text-xs font-mono flex items-center justify-between transition-colors ${
                          isCurrent
                            ? 'text-zinc-100 font-medium bg-white/[0.08]'
                            : 'text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-100'
                        }`}
                      >
                        <span className="truncate pr-2">{m}</span>
                        {isCurrent && <Check className="w-3.5 h-3.5 text-zinc-100 shrink-0" />}
                      </button>
                    );
                  })
                ) : (
                  <div className="px-3 py-3 text-center text-xs text-zinc-400 space-y-1">
                    <div className="font-medium text-amber-300">{t('no_models_detected', '尚未探測到模型')}</div>
                    <div className="text-[11px] text-zinc-500">
                      {t('no_models_installed_hint', '請先下載模型或設定 API Key')}
                    </div>
                  </div>
                )}
              </div>

              <div className="pt-1 mt-1 border-t border-white/[0.07] px-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setIsModelMenuOpen(false);
                    onOpenSettings();
                  }}
                  className="w-full px-2.5 py-1.5 rounded-lg text-xs font-medium text-zinc-300 hover:text-white hover:bg-white/[0.06] flex items-center justify-center gap-1.5 transition-colors"
                >
                  <Settings2 className="w-3.5 h-3.5" />
                  <span>{t('open_model_settings', '端點與引擎設定...')}</span>
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Media Studio */}
        {onOpenMedia && (
          <button
            onClick={onOpenMedia}
            className="flex items-center gap-1.5 h-8 px-2.5 rounded-lg text-xs font-medium text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors whitespace-nowrap shrink-0"
            title={t('media_studio_title', '媒體工作室')}
          >
            <ImagePlus className="w-3.5 h-3.5 shrink-0" />
            {showButtonLabels && <span className="whitespace-nowrap">{t('media_btn', '媒體')}</span>}
          </button>
        )}

        {/* Swarm Roundtable */}
        {onOpenSwarm && showSecondary && (
          <button
            onClick={onOpenSwarm}
            className="flex items-center gap-1.5 h-8 px-2.5 rounded-lg text-xs font-medium text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors whitespace-nowrap shrink-0"
            title={t('swarm_debate', '多智能體圓桌辯論 (Swarm)')}
          >
            <Users className="w-3.5 h-3.5 shrink-0" />
            {showButtonLabels && <span className="whitespace-nowrap">{t('swarm_btn', '論辯')}</span>}
          </button>
        )}

        {/* Overview Panel Toggle */}
        {onToggleOverview && (
          <button
            onClick={onToggleOverview}
            className={`flex items-center gap-1.5 h-8 px-2.5 rounded-lg border text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
              isOverviewOpen
                ? 'bg-white/[0.11] border-white/[0.18] text-white'
                : 'bg-[#1A1A1E] hover:bg-[#222227] border-white/[0.09] text-zinc-200'
            }`}
            title={t('overview_panel', '工作區總覽 (Overview)')}
          >
            <PanelRight className="w-3.5 h-3.5 text-zinc-300 shrink-0" />
            {showButtonLabels && <span className="whitespace-nowrap">Overview</span>}
          </button>
        )}

        {/* Workspace Explorer (matches the subtle framed pill on top-right of the reference UI) */}
        {onOpenWorkspace && (
          <button
            onClick={onOpenWorkspace}
            className="flex items-center gap-1.5 h-8 px-2.5 rounded-lg bg-[#1A1A1E] hover:bg-[#222227] border border-white/[0.09] text-xs font-medium text-zinc-200 transition-colors whitespace-nowrap shrink-0"
            title={t('workspace_explorer', '工作區檔案導航')}
          >
            <FolderGit2 className="w-3.5 h-3.5 text-zinc-300 shrink-0" />
            {showButtonLabels && <span className="whitespace-nowrap">{t('workspace_btn', '工作區')}</span>}
          </button>
        )}

        {/* Export Session */}
        {onExportSession && showSecondary && (
          <button
            onClick={onExportSession}
            className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors shrink-0"
            title={t('export_session', '匯出對話紀錄 (Markdown)')}
          >
            <Download className="w-4 h-4" />
          </button>
        )}
      </div>
    </header>
  );
};
export default Header;
