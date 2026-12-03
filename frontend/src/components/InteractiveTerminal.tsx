import React, { useState, useRef, useEffect } from 'react';
import {
  Terminal as TerminalIcon,
  Plus,
  X,
  Maximize2,
  Minimize2,
  PanelRight,
  Cpu,
  Square,
  Sparkles
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

interface TerminalEntry {
  id: string;
  command: string;
  cwd: string;
  output: string;
  exitCode: number | null;
  durationMs: number | null;
  isRunning: boolean;
}

interface ShellTab {
  id: string;
  title: string;
  entries: TerminalEntry[];
  history: string[];
  historyIndex: number;
  input: string;
  cwd: string;
  activeProcId: string | null;
  abortController: AbortController | null;
}

interface InteractiveTerminalProps {
  isOpen: boolean;
  onClose: () => void;
  activeProject: string | null;
  projects?: Array<{ name: string; path: string }>;
  onSelectProject?: (name: string | null) => void;
  onAutoFix?: (command: string, stderr: string) => void;
  initialTab?: 'shell' | 'ollama';
  onTabChange?: (tab: 'shell' | 'ollama') => void;
  pendingCommand?: { id: number; command: string; shell?: string } | null;
  onPendingCommandConsumed?: () => void;
}

export const InteractiveTerminal: React.FC<InteractiveTerminalProps> = ({
  isOpen,
  onClose,
  activeProject,
  onAutoFix,
  initialTab = 'shell',
  onTabChange,
  pendingCommand,
  onPendingCommandConsumed
}) => {
  const { t } = useI18n();
  const [tabs, setTabs] = useState<ShellTab[]>([
    {
      id: 'shell-1',
      title: 'powershell',
      entries: [],
      history: [],
      historyIndex: -1,
      input: '',
      cwd: '',
      activeProcId: null,
      abortController: null
    }
  ]);
  const [activeTabId, setActiveTabId] = useState<string>('shell-1');
  const [showOllamaTab, setShowOllamaTab] = useState<boolean>(initialTab === 'ollama');
  const [ollamaLogs, setOllamaLogs] = useState<string[]>([]);
  const [ollamaStatus, setOllamaStatus] = useState<{ running: boolean; warming_up: boolean; active_model: string }>({
    running: false,
    warming_up: false,
    active_model: ''
  });
  const [isExpanded, setIsExpanded] = useState(false);
  const [showRightRail, setShowRightRail] = useState(true);

  const inputRef = useRef<HTMLInputElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const ollamaBottomRef = useRef<HTMLDivElement>(null);
  const lastHandledCmdIdRef = useRef<number | null>(null);

  useEffect(() => {
    if (initialTab === 'ollama') {
      setShowOllamaTab(true);
      setActiveTabId('ollama');
    } else if (activeTabId === 'ollama' && initialTab === 'shell') {
      setActiveTabId(tabs[0]?.id || 'shell-1');
    }
  }, [initialTab]);

  // Stream live Ollama runtime logs whenever Ollama tab is open (or panel is open to show status dot)
  useEffect(() => {
    if (!isOpen) return;
    const ctrl = new AbortController();
    let mounted = true;

    (async () => {
      try {
        const res = await fetch('/api/ollama/logs/stream', { signal: ctrl.signal });
        if (!res.ok || !res.body) return;
        const reader = res.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buf = '';
        let currentEvent = 'message';
        while (mounted) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          const lines = buf.split('\n');
          buf = lines.pop() || '';
          for (const raw of lines) {
            const line = raw.trim();
            if (!line) {
              currentEvent = 'message';
              continue;
            }
            if (line.startsWith('event:')) {
              currentEvent = line.slice(6).trim();
              continue;
            }
            if (!line.startsWith('data:')) continue;
            try {
              const data = JSON.parse(line.slice(5).trim());
              if (currentEvent === 'status') {
                setOllamaStatus({
                  running: Boolean(data.running),
                  warming_up: Boolean(data.warming_up),
                  active_model: data.active_model || ''
                });
              } else if (data.text) {
                setOllamaLogs((prev) => [...prev.slice(-240), data.text]);
              }
            } catch {}
          }
        }
      } catch {
        // stream closed
      }
    })();

    return () => {
      mounted = false;
      ctrl.abort();
    };
  }, [isOpen]);

  useEffect(() => {
    if (isOpen && activeTabId !== 'ollama') {
      setTimeout(() => inputRef.current?.focus(), 60);
    }
  }, [isOpen, activeTabId]);

  useEffect(() => {
    if (!isOpen) return;
    if (activeTabId === 'ollama') {
      ollamaBottomRef.current?.scrollIntoView({ behavior: 'auto' });
    } else {
      bottomRef.current?.scrollIntoView({ behavior: 'auto' });
    }
  }, [tabs, ollamaLogs, activeTabId, isOpen]);

  const updateTab = (tabId: string, updater: (tb: ShellTab) => ShellTab) => {
    setTabs((prev) => prev.map((tb) => (tb.id === tabId ? updater(tb) : tb)));
  };

  const streamCommandEntry = async (
    tabId: string,
    cmd: string,
    entryId: string,
    ctrl: AbortController,
    shell?: string
  ) => {
    try {
      const res = await fetch('/api/terminal/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: cmd, project: activeProject, ...(shell ? { shell } : {}) }),
        signal: ctrl.signal
      });

      if (!res.ok || !res.body) {
        updateTab(tabId, (tb) => ({
          ...tb,
          activeProcId: null,
          abortController: null,
          entries: tb.entries.map((en) =>
            en.id === entryId ? { ...en, output: `HTTP ${res.status}`, exitCode: 1, isRunning: false } : en
          )
        }));
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buf = '';
      let evName = 'message';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split('\n');
        buf = lines.pop() || '';
        for (const raw of lines) {
          const trimmed = raw.trim();
          if (!trimmed) {
            evName = 'message';
            continue;
          }
          if (trimmed.startsWith('event:')) {
            evName = trimmed.slice(6).trim();
            continue;
          }
          if (!trimmed.startsWith('data:')) continue;
          try {
            const data = JSON.parse(trimmed.slice(5).trim());
            if (evName === 'start') {
              const shortCwd = data.cwd ? String(data.cwd).split(/[\\/]/).filter(Boolean).pop() || 'workspace' : 'workspace';
              updateTab(tabId, (tb) => ({
                ...tb,
                cwd: shortCwd,
                activeProcId: data.proc_id || 'running',
                entries: tb.entries.map((en) => (en.id === entryId ? { ...en, cwd: shortCwd } : en))
              }));
            } else if (evName === 'line' && data.text !== undefined) {
              updateTab(tabId, (tb) => ({
                ...tb,
                entries: tb.entries.map((en) =>
                  en.id === entryId ? { ...en, output: en.output + data.text } : en
                )
              }));
            } else if (evName === 'done') {
              updateTab(tabId, (tb) => ({
                ...tb,
                activeProcId: null,
                abortController: null,
                entries: tb.entries.map((en) =>
                  en.id === entryId
                    ? { ...en, exitCode: data.exit_code ?? 0, durationMs: data.duration_ms ?? 0, isRunning: false }
                    : en
                )
              }));
            } else if (evName === 'error') {
              updateTab(tabId, (tb) => ({
                ...tb,
                activeProcId: null,
                abortController: null,
                entries: tb.entries.map((en) =>
                  en.id === entryId
                    ? { ...en, output: en.output + `\n${data.error || 'Execution error'}`, exitCode: 1, isRunning: false }
                    : en
                )
              }));
            }
          } catch {}
        }
      }
    } catch (err: any) {
      updateTab(tabId, (tb) => ({
        ...tb,
        activeProcId: null,
        abortController: null,
        entries: tb.entries.map((en) =>
          en.id === entryId
            ? {
                ...en,
                output: en.output + (err?.name === 'AbortError' ? '\n^C' : `\n${err?.message || err}`),
                exitCode: 130,
                isRunning: false
              }
            : en
        )
      }));
    } finally {
      updateTab(tabId, (tb) => ({
        ...tb,
        activeProcId: null,
        abortController: null,
        entries: tb.entries.map((en) => (en.id === entryId && en.isRunning ? { ...en, isRunning: false } : en))
      }));
      setTimeout(() => inputRef.current?.focus(), 40);
    }
  };

  const runCommand = async (tabId: string, rawCmd: string, shell?: string) => {
    const cmd = rawCmd.trim();
    const tab = tabs.find((tb) => tb.id === tabId);
    if (!cmd || !tab || tab.activeProcId) return;

    if (cmd === 'clear' || cmd === 'cls') {
      updateTab(tabId, (tb) => ({
        ...tb,
        entries: [],
        input: '',
        historyIndex: -1
      }));
      return;
    }

    const entryId = `cmd_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    const ctrl = new AbortController();

    updateTab(tabId, (tb) => ({
      ...tb,
      input: '',
      history: [cmd, ...tb.history.filter((c) => c !== cmd)],
      historyIndex: -1,
      abortController: ctrl,
      entries: [
        ...tb.entries,
        {
          id: entryId,
          command: cmd,
          cwd: tb.cwd || activeProject || 'workspace',
          output: '',
          exitCode: null,
          durationMs: null,
          isRunning: true
        }
      ]
    }));

    await streamCommandEntry(tabId, cmd, entryId, ctrl, shell);
  };

  useEffect(() => {
    if (!isOpen || !pendingCommand) return;
    if (lastHandledCmdIdRef.current === pendingCommand.id) return;
    lastHandledCmdIdRef.current = pendingCommand.id;
    onPendingCommandConsumed?.();

    const cmd = pendingCommand.command.trim();
    if (!cmd) return;

    const currentActiveTab = tabs.find((tb) => tb.id === activeTabId);
    const idleTab =
      (activeTabId !== 'ollama' && currentActiveTab && !currentActiveTab.activeProcId
        ? currentActiveTab
        : tabs.find((tb) => !tb.activeProcId)) || null;

    if (idleTab) {
      setActiveTabId(idleTab.id);
      onTabChange?.('shell');
      runCommand(idleTab.id, cmd, pendingCommand.shell);
      return;
    }

    // All existing tabs are busy: spawn a fresh Shell tab with the initial entry already attached
    const newId = `shell-${Date.now()}`;
    const entryId = `cmd_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    const ctrl = new AbortController();
    const newTab: ShellTab = {
      id: newId,
      title: `powershell ${tabs.length + 1}`,
      entries: [
        {
          id: entryId,
          command: cmd,
          cwd: activeProject || 'workspace',
          output: '',
          exitCode: null,
          durationMs: null,
          isRunning: true
        }
      ],
      history: [cmd],
      historyIndex: -1,
      input: '',
      cwd: '',
      activeProcId: 'starting',
      abortController: ctrl
    };
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    onTabChange?.('shell');
    streamCommandEntry(newId, cmd, entryId, ctrl, pendingCommand.shell);
  }, [isOpen, pendingCommand]);

  if (!isOpen) return null;

  const activeShellTab = tabs.find((tb) => tb.id === activeTabId) || tabs[0];

  const addShellTab = () => {
    const nextNum = tabs.length + 1;
    const newId = `shell-${Date.now()}`;
    const newTab: ShellTab = {
      id: newId,
      title: `powershell ${nextNum}`,
      entries: [],
      history: [],
      historyIndex: -1,
      input: '',
      cwd: '',
      activeProcId: null,
      abortController: null
    };
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    onTabChange?.('shell');
  };

  const closeShellTab = (tabId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    const target = tabs.find((tb) => tb.id === tabId);
    if (target?.activeProcId) {
      fetch('/api/terminal/kill', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ proc_id: target.activeProcId })
      }).catch(() => {});
    }
    target?.abortController?.abort();

    if (tabs.length <= 1) {
      updateTab(tabId, (tb) => ({
        ...tb,
        entries: [],
        input: '',
        activeProcId: null,
        abortController: null
      }));
      return;
    }
    const remaining = tabs.filter((tb) => tb.id !== tabId);
    setTabs(remaining);
    if (activeTabId === tabId) {
      setActiveTabId(remaining[remaining.length - 1].id);
    }
  };

  const killActiveCommand = async (tab: ShellTab) => {
    if (!tab.activeProcId) return;
    try {
      await fetch('/api/terminal/kill', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ proc_id: tab.activeProcId })
      });
    } catch {}
    tab.abortController?.abort();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!activeShellTab) return;
    if (e.key === 'c' && e.ctrlKey && activeShellTab.activeProcId) {
      e.preventDefault();
      killActiveCommand(activeShellTab);
      return;
    }
    if (e.key === 'l' && e.ctrlKey) {
      e.preventDefault();
      updateTab(activeShellTab.id, (tb) => ({ ...tb, entries: [] }));
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      runCommand(activeShellTab.id, activeShellTab.input);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (activeShellTab.history.length > 0) {
        const nextIdx = Math.min(activeShellTab.historyIndex + 1, activeShellTab.history.length - 1);
        updateTab(activeShellTab.id, (tb) => ({
          ...tb,
          historyIndex: nextIdx,
          input: tb.history[nextIdx]
        }));
      }
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (activeShellTab.historyIndex > 0) {
        const nextIdx = activeShellTab.historyIndex - 1;
        updateTab(activeShellTab.id, (tb) => ({
          ...tb,
          historyIndex: nextIdx,
          input: tb.history[nextIdx]
        }));
      } else {
        updateTab(activeShellTab.id, (tb) => ({
          ...tb,
          historyIndex: -1,
          input: ''
        }));
      }
    }
  };

  const promptDir = activeShellTab?.cwd || activeProject || 'Aether';
  const runningCount = tabs.filter((tb) => Boolean(tb.activeProcId)).length;

  return (
    <div
      className={`fixed top-0 right-0 bottom-0 sm:top-2 sm:right-2 sm:bottom-2 z-50 flex flex-col bg-[#111113] border border-white/[0.09] sm:rounded-xl shadow-[0_24px_64px_rgba(0,0,0,0.75)] overflow-hidden transition-[width] duration-200 ease-out ${
        isExpanded ? 'w-[82vw] md:w-[68vw]' : 'w-[480px] sm:w-[560px] md:w-[640px] max-w-[96vw]'
      }`}
    >
      {/* Top IDE Tab Bar (mirrors screenshot 7) */}
      <div className="h-10 px-2 bg-[#111113] border-b border-white/[0.08] flex items-center justify-between gap-2 shrink-0 select-none">
        <div className="flex items-center gap-1 overflow-x-auto no-scrollbar min-w-0">
          {tabs.map((tab) => {
            const isActive = activeTabId === tab.id;
            return (
              <div
                key={tab.id}
                onClick={() => {
                  setActiveTabId(tab.id);
                  onTabChange?.('shell');
                }}
                className={`group flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs cursor-pointer transition-colors shrink-0 ${
                  isActive
                    ? 'bg-[#222227] text-zinc-100 font-medium border border-white/[0.10]'
                    : 'text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.05] border border-transparent'
                }`}
              >
                <TerminalIcon className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                <span className="font-mono text-[11.5px]">{tab.title}</span>
                {tab.activeProcId && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />}
                {tabs.length > 1 && (
                  <button
                    type="button"
                    onClick={(e) => closeShellTab(tab.id, e)}
                    className="ml-0.5 text-zinc-500 hover:text-zinc-100 opacity-0 group-hover:opacity-100 transition-opacity"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            );
          })}

          {showOllamaTab && (
            <div
              onClick={() => {
                setActiveTabId('ollama');
                onTabChange?.('ollama');
              }}
              className={`group flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs cursor-pointer transition-colors shrink-0 ${
                activeTabId === 'ollama'
                  ? 'bg-[#222227] text-zinc-100 font-medium border border-white/[0.10]'
                  : 'text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.05] border border-transparent'
              }`}
            >
              <Cpu className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
              <span className="font-mono text-[11.5px]">Ollama Runtime</span>
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  ollamaStatus.warming_up
                    ? 'bg-amber-400 animate-pulse'
                    : ollamaStatus.running
                      ? 'bg-emerald-400'
                      : 'bg-zinc-600'
                }`}
              />
            </div>
          )}

          <button
            type="button"
            onClick={addShellTab}
            className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors shrink-0"
            title={t('new_terminal_tab', '新增終端分頁')}
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Window Controls */}
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setIsExpanded(!isExpanded)}
            className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
            title={isExpanded ? t('term_narrow', '收窄') : t('term_widen', '展開')}
          >
            {isExpanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>

          <button
            type="button"
            onClick={() => setShowRightRail((prev) => !prev)}
            className={`p-1.5 rounded-md transition-colors ${
              showRightRail ? 'text-zinc-100 bg-white/[0.08]' : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06]'
            }`}
            title={t('toggle_tasks_rail', '顯示/隱藏工作側欄')}
          >
            <PanelRight className="w-3.5 h-3.5" />
          </button>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
            title={t('close', '關閉')}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Main Split Area: Pure #050507 Terminal Viewport + Right Rail */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Terminal Canvas */}
        <div className="flex-1 flex flex-col min-w-0 bg-[#050507]">
          {/* Sub-header Bar */}
          <div className="h-8 px-3 border-b border-white/[0.06] flex items-center justify-between text-[11px] font-mono text-zinc-400 select-none shrink-0">
            <span className="truncate">
              {activeTabId === 'ollama' ? 'ollama serve (live stdout)' : `${activeShellTab?.title || 'powershell'} — ${promptDir}`}
            </span>
            <div className="flex items-center gap-2">
              {activeTabId !== 'ollama' && activeShellTab?.activeProcId && (
                <button
                  type="button"
                  onClick={() => killActiveCommand(activeShellTab)}
                  className="flex items-center gap-1 px-1.5 py-0.5 rounded bg-red-500/15 hover:bg-red-500/25 text-red-300 border border-red-500/25 text-[10px]"
                >
                  <Square className="w-2.5 h-2.5 fill-current" />
                  <span>Ctrl+C</span>
                </button>
              )}
            </div>
          </div>

          {activeTabId === 'ollama' ? (
            /* Live Ollama Output Stream */
            <div className="flex-1 overflow-y-auto p-3.5 font-mono text-[12px] leading-relaxed text-zinc-300 select-text space-y-0.5">
              {ollamaLogs.length === 0 ? (
                <div className="text-zinc-500">
                  {t('ollama_logs_empty', '尚無本機 Ollama 輸出日誌（當透過 Aether 啟動或預熱 Ollama 時，即時日誌會串流顯示於此）。')}
                </div>
              ) : (
                ollamaLogs.map((ln, idx) => (
                  <div key={idx} className="whitespace-pre-wrap break-all">
                    {ln}
                  </div>
                ))
              )}
              <div ref={ollamaBottomRef} />
            </div>
          ) : (
            /* Authentic Interactive Shell Stream with Inline Prompt */
            <div
              onClick={() => inputRef.current?.focus()}
              className="flex-1 overflow-y-auto p-3.5 font-mono text-[12.5px] leading-[1.55] text-zinc-200 select-text cursor-text"
            >
              <div className="text-zinc-500 text-[11.5px] mb-3 select-none">
                Aether Integrated Terminal · {promptDir}
              </div>

              {activeShellTab?.entries.map((entry) => (
                <div key={entry.id} className="mb-3">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-emerald-400">➜</span>
                    <span className="text-zinc-400">{entry.cwd}</span>
                    <span className="text-zinc-100">{entry.command}</span>
                    {entry.exitCode !== null && entry.exitCode !== 0 && (
                      <span className="ml-auto text-[10px] px-1.5 py-0.2 rounded bg-red-500/15 text-red-400">
                        exit {entry.exitCode}
                      </span>
                    )}
                  </div>
                  {entry.output && (
                    <pre className="mt-1 whitespace-pre-wrap break-all text-zinc-300 font-mono text-[12px] leading-[1.5]">
                      {entry.output}
                    </pre>
                  )}
                  {entry.exitCode !== null && entry.exitCode !== 0 && entry.output && onAutoFix && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onAutoFix(entry.command, entry.output);
                      }}
                      className="mt-1.5 inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/25 text-amber-300 text-[11px]"
                    >
                      <Sparkles className="w-3 h-3" />
                      <span>{t('term_autofix', '交給 Agent 分析修復')}</span>
                    </button>
                  )}
                </div>
              ))}

              {/* Seamless Inline Prompt Line */}
              <div className="flex items-center gap-1.5">
                <span className="text-emerald-400 shrink-0">➜</span>
                <span className="text-zinc-400 shrink-0">{promptDir}</span>
                <input
                  ref={inputRef}
                  type="text"
                  value={activeShellTab?.input || ''}
                  onChange={(e) =>
                    activeShellTab && updateTab(activeShellTab.id, (tb) => ({ ...tb, input: e.target.value }))
                  }
                  onKeyDown={handleKeyDown}
                  disabled={Boolean(activeShellTab?.activeProcId)}
                  spellCheck={false}
                  autoComplete="off"
                  className="flex-1 bg-transparent text-zinc-100 focus:outline-none font-mono text-[12.5px] caret-zinc-100 min-w-0"
                  placeholder={activeShellTab?.activeProcId ? '' : ''}
                />
              </div>
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Right Rail: Terminals & Background Tasks (mirrors screenshot 7) */}
        {showRightRail && (
          <div className="w-48 bg-[#111113] border-l border-white/[0.08] p-2.5 flex flex-col gap-4 shrink-0 select-none overflow-y-auto">
            <div>
              <div className="text-[11px] font-medium text-zinc-500 px-1.5 mb-1.5">
                {t('terminals_section', 'Terminals')}
              </div>
              <div className="space-y-0.5">
                {tabs.map((tab) => {
                  const isActive = activeTabId === tab.id;
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => {
                        setActiveTabId(tab.id);
                        onTabChange?.('shell');
                      }}
                      className={`w-full px-2 py-1.5 rounded-md text-left text-xs flex items-center justify-between transition-colors ${
                        isActive
                          ? 'bg-[#1F1F24] text-zinc-100 font-medium'
                          : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
                      }`}
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <TerminalIcon className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                        <span className="truncate font-mono text-[11px]">{tab.title}</span>
                      </span>
                      {tab.activeProcId && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />}
                    </button>
                  );
                })}
              </div>
            </div>

            <div>
              <div className="text-[11px] font-medium text-zinc-500 px-1.5 mb-1.5 flex items-center justify-between">
                <span>{t('background_tasks', 'Background Tasks')}</span>
                <span className="text-[10px] font-mono text-zinc-500">
                  {(ollamaStatus.running ? 1 : 0) + runningCount}
                </span>
              </div>
              <div className="space-y-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setShowOllamaTab(true);
                    setActiveTabId('ollama');
                    onTabChange?.('ollama');
                  }}
                  className={`w-full px-2 py-1.5 rounded-md text-left text-xs flex items-center justify-between transition-colors ${
                    activeTabId === 'ollama'
                      ? 'bg-[#1F1F24] text-zinc-100 font-medium'
                      : 'text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200'
                  }`}
                >
                  <span className="flex items-center gap-2 min-w-0">
                    <Cpu className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                    <span className="truncate text-[11px]">
                      {ollamaStatus.active_model ? `ollama (${ollamaStatus.active_model})` : 'ollama serve'}
                    </span>
                  </span>
                  <span
                    className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                      ollamaStatus.warming_up
                        ? 'bg-amber-400 animate-pulse'
                        : ollamaStatus.running
                          ? 'bg-emerald-400'
                          : 'bg-zinc-600'
                    }`}
                  />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
export default InteractiveTerminal;
