import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import {
  Terminal as TerminalIcon,
  Plus,
  X,
  Maximize2,
  Minimize2,
  PanelRight,
  Cpu,
  Square,
  Sparkles,
} from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';
import { renderHighlightedCommand, renderAnsiOutput } from '../utils/terminalHighlight';

interface TerminalContext {
  cwd: string;
  cwd_name: string;
  shell: string;
  shell_version?: string | null;
  git_branch?: string | null;
  git_dirty?: boolean;
  git_modified?: number;
  git_untracked?: number;
  venv?: string | null;
  python_version?: string | null;
  node_version?: string | null;
}

interface CompletionItem {
  value: string;
  display: string;
  kind: 'cmdlet' | 'exe' | 'subcmd' | 'script' | 'flag' | 'dir' | 'file' | string;
  desc?: string;
}

interface CompletionState {
  items: CompletionItem[];
  index: number;
  replaceStart: number;
  replaceEnd: number;
}

interface GhostSuggestion {
  suffix: string;
  fullInput: string;
}

interface TerminalEntry {
  id: string;
  command: string;
  cwd: string;
  gitBranch?: string | null;
  gitDirty?: boolean;
  venv?: string | null;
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
  fullCwd: string;
  shellName: string;
  context: TerminalContext | null;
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

const HISTORY_STORAGE_KEY = 'aether_terminal_history';

function loadPersistedHistory(): string[] {
  try {
    const raw = localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return parsed.filter((x): x is string => typeof x === 'string' && x.trim().length > 0).slice(0, 100);
    }
  } catch {}
  return [];
}

function savePersistedHistory(cmd: string): string[] {
  const prev = loadPersistedHistory();
  const next = [cmd, ...prev.filter((c) => c !== cmd)].slice(0, 100);
  try {
    localStorage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(next));
  } catch {}
  return next;
}

function folderBasename(pathStr: string | undefined | null, fallback: string): string {
  if (!pathStr) return fallback;
  const parts = String(pathStr).split(/[\\/]/).filter(Boolean);
  return parts.length > 0 ? parts[parts.length - 1] : pathStr;
}

function longestCommonPrefix(values: string[]): string {
  if (values.length === 0) return '';
  let prefix = values[0];
  for (let i = 1; i < values.length; i++) {
    const cur = values[i];
    let j = 0;
    const maxLen = Math.min(prefix.length, cur.length);
    while (j < maxLen && prefix[j].toLowerCase() === cur[j].toLowerCase()) {
      j++;
    }
    prefix = prefix.slice(0, j);
    if (!prefix) break;
  }
  return prefix;
}

const KIND_BADGE_STYLES: Record<string, string> = {
  cmdlet: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
  exe: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  subcmd: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  script: 'bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/30',
  flag: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
  dir: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  file: 'bg-zinc-500/15 text-zinc-300 border-zinc-500/30',
};

const OhMyPoshHeader: React.FC<{
  folder: string;
  fullPath?: string;
  gitBranch?: string | null;
  gitDirty?: boolean;
  gitModified?: number;
  gitUntracked?: number;
  venv?: string | null;
  rightContent?: React.ReactNode;
}> = ({ folder, fullPath, gitBranch, gitDirty, gitModified, gitUntracked, venv, rightContent }) => {
  const dirtyCount = (gitModified || 0) + (gitUntracked || 0);
  return (
    <div className="flex items-center justify-between gap-2 flex-wrap select-none text-[12px] leading-tight">
      <div className="flex items-center gap-1.5 flex-wrap min-w-0">
        <span className="text-cyan-400 font-bold">➜</span>
        <span className="text-fuchsia-300 font-semibold truncate max-w-[240px]" title={fullPath || folder}>
          {folder}
        </span>
        {gitBranch && (
          <span className="inline-flex items-center gap-1 font-mono text-[11.5px]">
            <span className="text-amber-400">⚡</span>
            <span className="text-zinc-500">(</span>
            <span className="text-rose-300">⎇ {gitBranch}</span>
            {gitDirty ? (
              <span className="text-amber-300" title="Uncommitted changes">
                *{dirtyCount > 0 ? ` ${dirtyCount}` : ''}
              </span>
            ) : (
              <span className="text-emerald-400" title="Clean working tree">
                ≡
              </span>
            )}
            <span className="text-zinc-500">)</span>
          </span>
        )}
        {venv && (
          <span className="text-sky-300 font-mono text-[11px]" title="Active Python environment">
            ({venv})
          </span>
        )}
      </div>
      {rightContent}
    </div>
  );
};

export const InteractiveTerminal: React.FC<InteractiveTerminalProps> = ({
  isOpen,
  onClose,
  activeProject,
  onAutoFix,
  initialTab = 'shell',
  onTabChange,
  pendingCommand,
  onPendingCommandConsumed,
}) => {
  const { t, currentLang } = useI18n();
  const [persistedHistory, setPersistedHistory] = useState<string[]>(() => loadPersistedHistory());
  const [tabs, setTabs] = useState<ShellTab[]>([
    {
      id: 'shell-1',
      title: 'pwsh',
      entries: [],
      history: loadPersistedHistory(),
      historyIndex: -1,
      input: '',
      cwd: '',
      fullCwd: '',
      shellName: 'pwsh',
      context: null,
      activeProcId: null,
      abortController: null,
    },
  ]);
  const [activeTabId, setActiveTabId] = useState<string>('shell-1');
  const [showOllamaTab, setShowOllamaTab] = useState<boolean>(initialTab === 'ollama');
  const [ollamaLogs, setOllamaLogs] = useState<string[]>([]);
  const [ollamaStatus, setOllamaStatus] = useState<{ running: boolean; warming_up: boolean; active_model: string }>({
    running: false,
    warming_up: false,
    active_model: '',
  });
  const [isExpanded, setIsExpanded] = useState(false);
  const [showRightRail, setShowRightRail] = useState(true);
  const [completionState, setCompletionState] = useState<CompletionState | null>(null);
  const [apiGhost, setApiGhost] = useState<GhostSuggestion | null>(null);

  const inputRef = useRef<HTMLInputElement>(null);
  const overlayRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const ollamaBottomRef = useRef<HTMLDivElement>(null);
  const lastHandledCmdIdRef = useRef<number | null>(null);
  const prevProjectRef = useRef<string | null>(activeProject);

  const activeShellTab = tabs.find((tb) => tb.id === activeTabId) || tabs[0];

  const updateTab = useCallback((tabId: string, updater: (tb: ShellTab) => ShellTab) => {
    setTabs((prev) => prev.map((tb) => (tb.id === tabId ? updater(tb) : tb)));
  }, []);

  const fetchTabContext = useCallback(
    async (tabId: string, explicitCwd?: string) => {
      try {
        const params = new URLSearchParams();
        if (activeProject) params.set('project', activeProject);
        if (explicitCwd) params.set('cwd', explicitCwd);
        const res = await fetch(`/api/terminal/context?${params.toString()}`);
        if (!res.ok) return;
        const ctx: TerminalContext = await res.json();
        setTabs((prev) =>
          prev.map((tb, idx) => {
            if (tb.id !== tabId) return tb;
            const shellLabel = ctx.shell || tb.shellName || 'pwsh';
            const shouldRenameDefault =
              tb.title === 'powershell' ||
              tb.title === 'pwsh' ||
              tb.title.startsWith('powershell ') ||
              tb.title.startsWith('pwsh ');
            const nextTitle = shouldRenameDefault ? (idx === 0 ? shellLabel : `${shellLabel} ${idx + 1}`) : tb.title;
            return {
              ...tb,
              title: nextTitle,
              shellName: shellLabel,
              cwd: ctx.cwd_name || tb.cwd,
              fullCwd: ctx.cwd || tb.fullCwd,
              context: ctx,
            };
          })
        );
      } catch {}
    },
    [activeProject]
  );

  useEffect(() => {
    if (initialTab === 'ollama') {
      setShowOllamaTab(true);
      setActiveTabId('ollama');
    } else if (activeTabId === 'ollama' && initialTab === 'shell') {
      setActiveTabId(tabs[0]?.id || 'shell-1');
    }
  }, [initialTab]);

  // Reset cwd when project changes & refresh context when opened or active tab changes
  useEffect(() => {
    const projectChanged = prevProjectRef.current !== activeProject;
    prevProjectRef.current = activeProject;
    if (projectChanged) {
      setTabs((prev) => prev.map((tb) => ({ ...tb, cwd: '', fullCwd: '', context: null })));
      setCompletionState(null);
      setApiGhost(null);
    }
    if (isOpen && activeTabId !== 'ollama') {
      const targetTab = tabs.find((tb) => tb.id === activeTabId) || tabs[0];
      if (targetTab) {
        fetchTabContext(targetTab.id, projectChanged ? undefined : targetTab.fullCwd || undefined);
      }
    }
  }, [isOpen, activeProject, activeTabId]);

  // Stream live Ollama runtime logs whenever panel is open, localized to currentLang without duplicating history
  useEffect(() => {
    if (!isOpen) return;
    const ctrl = new AbortController();
    let mounted = true;
    setOllamaLogs([]);

    (async () => {
      try {
        const res = await fetch(`/api/ollama/logs/stream?lang=${encodeURIComponent(currentLang)}`, { signal: ctrl.signal });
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
                  active_model: data.active_model || '',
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
  }, [isOpen, currentLang]);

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
  }, [tabs, ollamaLogs, activeTabId, isOpen, completionState]);

  // History-first ghost autosuggestion, with debounced API completion fallback
  const historyGhost = useMemo<GhostSuggestion | null>(() => {
    const inp = activeShellTab?.input || '';
    if (!inp || activeShellTab?.activeProcId) return null;
    const inpLower = inp.toLowerCase();
    const combined = Array.from(new Set([...(activeShellTab?.history || []), ...persistedHistory]));
    for (const histCmd of combined) {
      if (histCmd.length > inp.length && histCmd.toLowerCase().startsWith(inpLower)) {
        return {
          suffix: histCmd.slice(inp.length),
          fullInput: histCmd,
        };
      }
    }
    return null;
  }, [activeShellTab?.input, activeShellTab?.history, activeShellTab?.activeProcId, persistedHistory]);

  useEffect(() => {
    const inp = activeShellTab?.input || '';
    if (
      !isOpen ||
      activeTabId === 'ollama' ||
      activeShellTab?.activeProcId ||
      completionState ||
      historyGhost ||
      inp.trim().length < 2
    ) {
      setApiGhost(null);
      return;
    }

    const ctrl = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const params = new URLSearchParams({ line: inp });
        if (activeProject) params.set('project', activeProject);
        if (activeShellTab?.fullCwd) params.set('cwd', activeShellTab.fullCwd);
        const res = await fetch(`/api/terminal/complete?${params.toString()}`, { signal: ctrl.signal });
        if (!res.ok) return;
        const data = await res.json();
        const items: CompletionItem[] = Array.isArray(data.candidates) ? data.candidates : [];
        const rStart: number = typeof data.replace_start === 'number' ? data.replace_start : inp.length;
        const rEnd: number = typeof data.replace_end === 'number' ? data.replace_end : inp.length;
        const typedToken = inp.slice(rStart, rEnd);
        if (!typedToken || items.length === 0) {
          setApiGhost(null);
          return;
        }
        const top = items[0];
        if (
          top.value.length > typedToken.length &&
          top.value.toLowerCase().startsWith(typedToken.toLowerCase())
        ) {
          setApiGhost({
            suffix: top.value.slice(typedToken.length),
            fullInput: inp.slice(0, rStart) + top.value + inp.slice(rEnd),
          });
        } else {
          setApiGhost(null);
        }
      } catch {
        // aborted or network error
      }
    }, 140);

    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [
    isOpen,
    activeTabId,
    activeShellTab?.input,
    activeShellTab?.fullCwd,
    activeShellTab?.activeProcId,
    activeProject,
    completionState,
    historyGhost,
  ]);

  const activeGhost = !completionState ? historyGhost || apiGhost : null;

  const streamCommandEntry = async (
    tabId: string,
    cmd: string,
    entryId: string,
    ctrl: AbortController,
    shell?: string,
    explicitCwd?: string
  ) => {
    let latestCwd = explicitCwd || '';
    try {
      const res = await fetch('/api/terminal/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          command: cmd,
          project: activeProject,
          ...(shell ? { shell } : {}),
          ...(explicitCwd ? { cwd: explicitCwd } : {}),
        }),
        signal: ctrl.signal,
      });

      if (!res.ok || !res.body) {
        updateTab(tabId, (tb) => ({
          ...tb,
          activeProcId: null,
          abortController: null,
          entries: tb.entries.map((en) =>
            en.id === entryId ? { ...en, output: `HTTP ${res.status}`, exitCode: 1, isRunning: false } : en
          ),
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
              const full = data.cwd ? String(data.cwd) : '';
              if (full) latestCwd = full;
              const shortCwd = folderBasename(full, 'workspace');
              updateTab(tabId, (tb) => ({
                ...tb,
                cwd: shortCwd,
                fullCwd: full || tb.fullCwd,
                shellName: data.shell || tb.shellName,
                activeProcId: data.proc_id || 'running',
                entries: tb.entries.map((en) => (en.id === entryId ? { ...en, cwd: shortCwd } : en)),
              }));
            } else if (evName === 'line' && data.text !== undefined) {
              updateTab(tabId, (tb) => ({
                ...tb,
                entries: tb.entries.map((en) =>
                  en.id === entryId ? { ...en, output: en.output + data.text } : en
                ),
              }));
            } else if (evName === 'done') {
              const nextFullCwd = data.cwd ? String(data.cwd) : latestCwd;
              if (nextFullCwd) latestCwd = nextFullCwd;
              const nextShortCwd = folderBasename(nextFullCwd, '');
              updateTab(tabId, (tb) => ({
                ...tb,
                cwd: nextShortCwd || tb.cwd,
                fullCwd: nextFullCwd || tb.fullCwd,
                activeProcId: null,
                abortController: null,
                entries: tb.entries.map((en) =>
                  en.id === entryId
                    ? { ...en, exitCode: data.exit_code ?? 0, durationMs: data.duration_ms ?? 0, isRunning: false }
                    : en
                ),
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
                ),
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
                isRunning: false,
              }
            : en
        ),
      }));
    } finally {
      updateTab(tabId, (tb) => ({
        ...tb,
        activeProcId: null,
        abortController: null,
        entries: tb.entries.map((en) => (en.id === entryId && en.isRunning ? { ...en, isRunning: false } : en)),
      }));
      fetchTabContext(tabId, latestCwd || undefined);
      setTimeout(() => inputRef.current?.focus(), 40);
    }
  };

  const runCommand = async (tabId: string, rawCmd: string, shell?: string) => {
    const cmd = rawCmd.trim();
    const tab = tabs.find((tb) => tb.id === tabId);
    if (!cmd || !tab || tab.activeProcId) return;

    setCompletionState(null);
    setApiGhost(null);
    const updatedPersisted = savePersistedHistory(cmd);
    setPersistedHistory(updatedPersisted);

    if (cmd === 'clear' || cmd === 'cls' || cmd.toLowerCase() === 'clear-host') {
      updateTab(tabId, (tb) => ({
        ...tb,
        entries: [],
        input: '',
        history: [cmd, ...tb.history.filter((c) => c !== cmd)],
        historyIndex: -1,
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
          gitBranch: tb.context?.git_branch,
          gitDirty: tb.context?.git_dirty,
          venv: tb.context?.venv,
          output: '',
          exitCode: null,
          durationMs: null,
          isRunning: true,
        },
      ],
    }));

    await streamCommandEntry(tabId, cmd, entryId, ctrl, shell, tab.fullCwd || undefined);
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
    const updatedPersisted = savePersistedHistory(cmd);
    setPersistedHistory(updatedPersisted);

    const newTab: ShellTab = {
      id: newId,
      title: `pwsh ${tabs.length + 1}`,
      entries: [
        {
          id: entryId,
          command: cmd,
          cwd: activeProject || 'workspace',
          output: '',
          exitCode: null,
          durationMs: null,
          isRunning: true,
        },
      ],
      history: [cmd, ...updatedPersisted.filter((c) => c !== cmd)],
      historyIndex: -1,
      input: '',
      cwd: '',
      fullCwd: '',
      shellName: 'pwsh',
      context: null,
      activeProcId: 'starting',
      abortController: ctrl,
    };
    setTabs((prev) => [...prev, newTab]);
    setActiveTabId(newId);
    onTabChange?.('shell');
    streamCommandEntry(newId, cmd, entryId, ctrl, pendingCommand.shell);
  }, [isOpen, pendingCommand]);

  if (!isOpen) return null;

  const addShellTab = () => {
    const nextNum = tabs.length + 1;
    const newId = `shell-${Date.now()}`;
    const baseName = activeShellTab?.shellName || 'pwsh';
    const newTab: ShellTab = {
      id: newId,
      title: `${baseName} ${nextNum}`,
      entries: [],
      history: [...persistedHistory],
      historyIndex: -1,
      input: '',
      cwd: activeShellTab?.cwd || '',
      fullCwd: activeShellTab?.fullCwd || '',
      shellName: baseName,
      context: activeShellTab?.context || null,
      activeProcId: null,
      abortController: null,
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
        body: JSON.stringify({ proc_id: target.activeProcId }),
      }).catch(() => {});
    }
    target?.abortController?.abort();

    if (tabs.length <= 1) {
      updateTab(tabId, (tb) => ({
        ...tb,
        entries: [],
        input: '',
        activeProcId: null,
        abortController: null,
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
        body: JSON.stringify({ proc_id: tab.activeProcId }),
      });
    } catch {}
    tab.abortController?.abort();
  };

  const applyCompletionItem = (item: CompletionItem, replaceStart: number, replaceEnd: number, appendSpace = true) => {
    if (!activeShellTab) return;
    const cur = activeShellTab.input;
    const addSpace = appendSpace && item.kind !== 'dir' && !cur.slice(replaceEnd).startsWith(' ');
    const nextInput = cur.slice(0, replaceStart) + item.value + (addSpace ? ' ' : '') + cur.slice(replaceEnd);
    updateTab(activeShellTab.id, (tb) => ({ ...tb, input: nextInput, historyIndex: -1 }));
    setCompletionState(null);
    setApiGhost(null);
    setTimeout(() => {
      if (inputRef.current) {
        const pos = replaceStart + item.value.length + (addSpace ? 1 : 0);
        inputRef.current.focus();
        inputRef.current.setSelectionRange(pos, pos);
      }
    }, 0);
  };

  const triggerTabCompletion = async (reverse: boolean) => {
    if (!activeShellTab || activeShellTab.activeProcId) return;
    if (completionState && completionState.items.length > 0) {
      const len = completionState.items.length;
      const nextIdx = (completionState.index + (reverse ? -1 : 1) + len) % len;
      setCompletionState({ ...completionState, index: nextIdx });
      return;
    }

    const line = activeShellTab.input;
    try {
      const params = new URLSearchParams({ line });
      if (activeProject) params.set('project', activeProject);
      if (activeShellTab.fullCwd) params.set('cwd', activeShellTab.fullCwd);
      const res = await fetch(`/api/terminal/complete?${params.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      const items: CompletionItem[] = Array.isArray(data.candidates) ? data.candidates : [];
      if (items.length === 0) return;

      const replaceStart: number = typeof data.replace_start === 'number' ? data.replace_start : line.length;
      const replaceEnd: number = typeof data.replace_end === 'number' ? data.replace_end : line.length;
      const typedPrefix = line.slice(replaceStart, replaceEnd);

      if (items.length === 1) {
        applyCompletionItem(items[0], replaceStart, replaceEnd, true);
        return;
      }

      const lcp = longestCommonPrefix(items.map((it) => it.value));
      let nextReplaceEnd = replaceEnd;
      if (lcp.length > typedPrefix.length) {
        const updatedLine = line.slice(0, replaceStart) + lcp + line.slice(replaceEnd);
        nextReplaceEnd = replaceStart + lcp.length;
        updateTab(activeShellTab.id, (tb) => ({ ...tb, input: updatedLine, historyIndex: -1 }));
      }
      setCompletionState({
        items,
        index: 0,
        replaceStart,
        replaceEnd: nextReplaceEnd,
      });
    } catch {}
  };

  const syncOverlayScroll = () => {
    if (overlayRef.current && inputRef.current) {
      overlayRef.current.scrollLeft = inputRef.current.scrollLeft;
    }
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

    if (e.key === 'Tab') {
      e.preventDefault();
      triggerTabCompletion(e.shiftKey);
      return;
    }

    if (completionState && completionState.items.length > 0) {
      if (e.key === 'Escape') {
        e.preventDefault();
        setCompletionState(null);
        return;
      }
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setCompletionState((prev) =>
          prev ? { ...prev, index: (prev.index + 1) % prev.items.length } : null
        );
        return;
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        setCompletionState((prev) =>
          prev ? { ...prev, index: (prev.index - 1 + prev.items.length) % prev.items.length } : null
        );
        return;
      }
      if (e.key === 'Enter') {
        e.preventDefault();
        const chosen = completionState.items[completionState.index];
        if (chosen) {
          applyCompletionItem(chosen, completionState.replaceStart, completionState.replaceEnd, true);
        }
        return;
      }
    }

    // Accept inline ghost-text autosuggestion with Right Arrow at end of input, or End
    if (
      activeGhost &&
      (e.key === 'End' ||
        (e.key === 'ArrowRight' && e.currentTarget.selectionStart === activeShellTab.input.length))
    ) {
      e.preventDefault();
      updateTab(activeShellTab.id, (tb) => ({
        ...tb,
        input: activeGhost.fullInput,
        historyIndex: -1,
      }));
      setApiGhost(null);
      setTimeout(() => {
        if (inputRef.current) {
          const endPos = activeGhost.fullInput.length;
          inputRef.current.setSelectionRange(endPos, endPos);
          syncOverlayScroll();
        }
      }, 0);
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
          input: tb.history[nextIdx],
        }));
      }
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (activeShellTab.historyIndex > 0) {
        const nextIdx = activeShellTab.historyIndex - 1;
        updateTab(activeShellTab.id, (tb) => ({
          ...tb,
          historyIndex: nextIdx,
          input: tb.history[nextIdx],
        }));
      } else {
        updateTab(activeShellTab.id, (tb) => ({
          ...tb,
          historyIndex: -1,
          input: '',
        }));
      }
    }
  };

  const promptDir = activeShellTab?.cwd || activeShellTab?.context?.cwd_name || activeProject || 'Aether';
  const ctx = activeShellTab?.context;
  const runningCount = tabs.filter((tb) => Boolean(tb.activeProcId)).length;

  return (
    <div
      className={`fixed top-0 right-0 bottom-0 sm:top-2 sm:right-2 sm:bottom-2 z-50 flex flex-col bg-[#111113] border border-white/[0.09] sm:rounded-xl shadow-[0_24px_64px_rgba(0,0,0,0.75)] overflow-hidden transition-[width] duration-200 ease-out ${
        isExpanded ? 'w-[82vw] md:w-[68vw]' : 'w-[480px] sm:w-[560px] md:w-[640px] max-w-[96vw]'
      }`}
    >
      {/* Top IDE Tab Bar */}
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
                <TerminalIcon className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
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
          <div className="h-8 px-3 border-b border-white/[0.06] flex items-center justify-between gap-2 text-[11px] font-mono text-zinc-400 select-none shrink-0">
            <span className="truncate" title={activeShellTab?.fullCwd || promptDir}>
              {activeTabId === 'ollama'
                ? 'ollama serve (live stdout)'
                : `${activeShellTab?.title || 'pwsh'} — ${activeShellTab?.fullCwd || promptDir}`}
            </span>
            <div className="flex items-center gap-2 shrink-0">
              {activeTabId !== 'ollama' && ctx?.git_branch && (
                <span className="hidden sm:inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-white/[0.04] border border-white/[0.08] text-rose-300">
                  ⎇ {ctx.git_branch}
                </span>
              )}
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
            /* Authentic Interactive PowerShell Stream with Oh My Posh Prompt & Highlighting */
            <div
              onClick={() => inputRef.current?.focus()}
              className="flex-1 overflow-y-auto p-3.5 font-mono text-[12.5px] leading-[1.55] text-zinc-200 select-text cursor-text"
            >
              <div className="text-zinc-500 text-[11px] mb-3.5 select-none flex items-center justify-between gap-2 flex-wrap">
                <span>
                  Aether PowerShell · {ctx?.shell_version ? `${ctx.shell} ${ctx.shell_version}` : activeShellTab?.shellName || 'pwsh'}
                </span>
                <span className="text-[10.5px] text-zinc-600">
                  {t('term_hints', 'Tab 補全 · → 採用建議 · Ctrl+L 清除')}
                </span>
              </div>

              {activeShellTab?.entries.map((entry) => (
                <div key={entry.id} className="mb-3.5">
                  <OhMyPoshHeader
                    folder={entry.cwd}
                    gitBranch={entry.gitBranch}
                    gitDirty={entry.gitDirty}
                    venv={entry.venv}
                    rightContent={
                      <div className="flex items-center gap-1.5 ml-auto text-[10px]">
                        {entry.durationMs !== null && (
                          <span className="text-zinc-500">{Math.round(entry.durationMs)}ms</span>
                        )}
                        {entry.exitCode !== null && entry.exitCode !== 0 && (
                          <span className="px-1.5 py-0.2 rounded bg-red-500/15 text-red-400 border border-red-500/20">
                            exit {entry.exitCode}
                          </span>
                        )}
                      </div>
                    }
                  />
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <span className={entry.exitCode && entry.exitCode !== 0 ? 'text-rose-400 font-bold' : 'text-emerald-400 font-bold'}>
                      ❯
                    </span>
                    <span className="break-all whitespace-pre-wrap">{renderHighlightedCommand(entry.command)}</span>
                  </div>
                  {entry.output && (
                    <pre className="mt-1 whitespace-pre-wrap break-all text-zinc-300 font-mono text-[12px] leading-[1.5]">
                      {renderAnsiOutput(entry.output)}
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

              {/* Active Oh My Posh Prompt + Highlighted Input + Ghost Text */}
              <div className="mt-1">
                <OhMyPoshHeader
                  folder={promptDir}
                  fullPath={activeShellTab?.fullCwd || undefined}
                  gitBranch={ctx?.git_branch}
                  gitDirty={ctx?.git_dirty}
                  gitModified={ctx?.git_modified}
                  gitUntracked={ctx?.git_untracked}
                  venv={ctx?.venv}
                  rightContent={
                    <div className="flex items-center gap-1.5 ml-auto text-[10px] font-mono">
                      {ctx?.shell && (
                        <span className="px-1.5 py-0.5 rounded bg-cyan-500/10 text-cyan-300/90 border border-cyan-500/20">
                          {ctx.shell}
                          {ctx.shell_version ? ` ${ctx.shell_version.split('.').slice(0, 2).join('.')}` : ''}
                        </span>
                      )}
                      {ctx?.python_version && (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-300/90 border border-emerald-500/20">
                          py {ctx.python_version}
                        </span>
                      )}
                      {ctx?.node_version && (
                        <span className="px-1.5 py-0.5 rounded bg-lime-500/10 text-lime-300/90 border border-lime-500/20">
                          node {ctx.node_version.split('.')[0]}
                        </span>
                      )}
                    </div>
                  }
                />

                <div className="flex items-center gap-1.5 mt-1">
                  <span className="text-emerald-400 font-bold shrink-0">❯</span>
                  <div className="relative flex-1 min-w-0 h-[22px] leading-[22px]">
                    {/* Syntax-highlighted overlay + Ghost-text autosuggestion */}
                    <div
                      ref={overlayRef}
                      aria-hidden="true"
                      className="pointer-events-none absolute inset-0 overflow-hidden whitespace-pre font-mono text-[12.5px] leading-[22px]"
                    >
                      {renderHighlightedCommand(activeShellTab?.input || '')}
                      {activeGhost && (
                        <span className="text-zinc-500/55">{activeGhost.suffix}</span>
                      )}
                    </div>
                    <input
                      ref={inputRef}
                      type="text"
                      value={activeShellTab?.input || ''}
                      onChange={(e) => {
                        const val = e.target.value;
                        if (completionState) setCompletionState(null);
                        activeShellTab &&
                          updateTab(activeShellTab.id, (tb) => ({ ...tb, input: val, historyIndex: -1 }));
                        setTimeout(syncOverlayScroll, 0);
                      }}
                      onScroll={syncOverlayScroll}
                      onKeyUp={syncOverlayScroll}
                      onKeyDown={handleKeyDown}
                      disabled={Boolean(activeShellTab?.activeProcId)}
                      spellCheck={false}
                      autoComplete="off"
                      className="relative z-10 w-full h-full bg-transparent text-transparent caret-emerald-400 selection:bg-sky-500/35 focus:outline-none font-mono text-[12.5px] leading-[22px] p-0 m-0"
                    />
                  </div>
                </div>

                {/* Interactive Tab Completion Menu */}
                {completionState && completionState.items.length > 0 && (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="mt-2 rounded-lg bg-[#141418] border border-white/[0.12] shadow-[0_12px_32px_rgba(0,0,0,0.65)] overflow-hidden"
                  >
                    <div className="px-2.5 py-1 border-b border-white/[0.06] flex items-center justify-between text-[10px] text-zinc-500 select-none">
                      <span>{t('term_tab_suggestions', 'Tab 補全建議 ({count})', { count: completionState.items.length })}</span>
                      <span>{t('term_tab_controls', 'Tab / ↑↓ 切換 · Enter 填入 · Esc 關閉')}</span>
                    </div>
                    <div className="max-h-44 overflow-y-auto divide-y divide-white/[0.03]">
                      {completionState.items.map((item, idx) => {
                        const isSelected = idx === completionState.index;
                        const badgeCls =
                          KIND_BADGE_STYLES[item.kind] || 'bg-zinc-500/15 text-zinc-300 border-zinc-500/30';
                        return (
                          <button
                            key={`${item.kind}-${item.value}-${idx}`}
                            type="button"
                            onClick={() =>
                              applyCompletionItem(
                                item,
                                completionState.replaceStart,
                                completionState.replaceEnd,
                                true
                              )
                            }
                            className={`w-full px-2.5 py-1.5 text-left flex items-center justify-between gap-2 text-[11.5px] font-mono transition-colors ${
                              isSelected ? 'bg-cyan-500/15 text-zinc-50' : 'text-zinc-300 hover:bg-white/[0.05]'
                            }`}
                          >
                            <span className="flex items-center gap-2 min-w-0">
                              <span
                                className={`text-[9.5px] px-1.5 py-0.2 rounded border uppercase shrink-0 ${badgeCls}`}
                              >
                                {item.kind}
                              </span>
                              <span className="truncate font-medium">{item.display}</span>
                            </span>
                            {item.desc && (
                              <span className="text-[10.5px] text-zinc-500 truncate max-w-[210px] font-sans">
                                {item.desc}
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Right Rail: Terminals & Background Tasks */}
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
                        <TerminalIcon className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
                        <span className="truncate font-mono text-[11px]">{tab.title}</span>
                      </span>
                      {tab.activeProcId && (
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
                      )}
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
