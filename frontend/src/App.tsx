import React, { useState, useEffect, useRef, useCallback } from 'react';
import { LiquidBackground } from './components/LiquidBackground';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';
import { ChatView } from './components/ChatView';
import { SettingsModal } from './components/SettingsModal';
import { PersonaModal } from './components/PersonaModal';
import { WorkspaceDrawer } from './components/WorkspaceDrawer';
import { SwarmModal } from './components/SwarmModal';
import { InteractiveTerminal } from './components/InteractiveTerminal';
import { WorkspaceOverview } from './components/WorkspaceOverview';
import { ReviewModal } from './components/ReviewModal';
import { ProjectModal } from './components/ProjectModal';
import { PinLockModal } from './components/PinLockModal';
import { MediaStudioModal } from './components/MediaStudioModal';
import { OllamaSetupCard, OllamaSetupState, OllamaPullState } from './components/OllamaSetupCard';
import { ComputerMonitorPanel } from './components/ComputerMonitorPanel';
import {
  Session,
  Message,
  Persona,
  ModelConfig,
  ToolDefinition,
  AgentState,
  ToolCall,
  CodeExecutionMode,
  AppMode,
  ComputerExecutionMode,
  ComputerScreenState
} from './types';
import { useI18n } from './i18n/I18nContext';

export const App: React.FC = () => {
  const { t, currentLang } = useI18n();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [selectedPersonaId, setSelectedPersonaId] = useState<string>('assistant');
  const [tools, setTools] = useState<ToolDefinition[]>([]);
  const [agentState, setAgentState] = useState<AgentState>('idle');
  const [isStreaming, setIsStreaming] = useState<boolean>(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState<boolean>(false);
  const [settingsTab, setSettingsTab] = useState<'model' | 'telegram' | 'tools' | 'security'>('model');
  // On phones the sidebar is a full-screen overlay, so start closed there
  const [isSidebarOpen, setIsSidebarOpen] = useState<boolean>(() => typeof window === 'undefined' || window.innerWidth >= 768);
  const [isPersonaModalOpen, setIsPersonaModalOpen] = useState<boolean>(false);
  const [isWorkspaceDrawerOpen, setIsWorkspaceDrawerOpen] = useState<boolean>(false);
  const [isSwarmModalOpen, setIsSwarmModalOpen] = useState<boolean>(false);
  const [isMediaStudioOpen, setIsMediaStudioOpen] = useState<boolean>(false);
  const [isPinModalOpen, setIsPinModalOpen] = useState<boolean>(false);
  const [remoteSetupRequired, setRemoteSetupRequired] = useState<boolean>(false);

  const checkAuthStatus = async () => {
    try {
      const token = localStorage.getItem('aether_access_token');
      const res = await fetch('/api/auth/status', {
        headers: token ? { 'x-access-token': token } : {}
      });
      if (res.ok) {
        const data = await res.json();
        if (data.remote_setup_required) {
          // Opened from another device, but the host has no PIN yet, so remote use is switched off
          setRemoteSetupRequired(true);
          setIsPinModalOpen(true);
        } else if (data.pin_protected && !data.authenticated) {
          setIsPinModalOpen(true);
        }
      }
    } catch {}
  };

  useEffect(() => {
    checkAuthStatus();
  }, []);

  // Desktop mode (opened by start.py --desktop with ?desktop=1): tell the server the window is open, so it can
  // shut down when the window closes instead of lingering in the background
  useEffect(() => {
    let isDesktop = false;
    try {
      isDesktop = new URLSearchParams(window.location.search).get('desktop') === '1';
    } catch {
      isDesktop = false;
    }
    if (!isDesktop) return;
    const beat = () => fetch('/api/desktop/heartbeat', { method: 'POST' }).catch(() => {});
    beat();
    const timer = window.setInterval(beat, 20000);
    const onPageHide = () => {
      try {
        navigator.sendBeacon('/api/desktop/closing');
      } catch {
        // the server falls back to the heartbeat timeout
      }
    };
    window.addEventListener('pagehide', onPageHide);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('pagehide', onPageHide);
    };
  }, []);

  // Code, Computer Control & Projects state
  const [mode, setMode] = useState<AppMode>(() => {
    try {
      const stored = localStorage.getItem('aether_mode');
      return (stored === 'code' || stored === 'computer') ? stored : 'chat';
    } catch {
      return 'chat';
    }
  });
  const [codeExecutionMode, setCodeExecutionMode] = useState<CodeExecutionMode>(() => {
    try {
      return (localStorage.getItem('aether_code_exec_mode') as CodeExecutionMode) || 'auto';
    } catch {
      return 'auto';
    }
  });

  const handleSetCodeExecutionMode = (m: CodeExecutionMode) => {
    setCodeExecutionMode(m);
    try {
      localStorage.setItem('aether_code_exec_mode', m);
    } catch {}
  };
  const [computerExecutionMode, setComputerExecutionMode] = useState<ComputerExecutionMode>(() => {
    try {
      const stored = localStorage.getItem('aether_computer_exec_mode');
      return (stored === 'confirm' || stored === 'auto' || stored === 'observe') ? stored : 'confirm';
    } catch {
      return 'confirm';
    }
  });
  const handleSetComputerExecutionMode = (m: ComputerExecutionMode) => {
    setComputerExecutionMode(m);
    try {
      localStorage.setItem('aether_computer_exec_mode', m);
    } catch {}
  };
  const [isComputerMonitorOpen, setIsComputerMonitorOpen] = useState<boolean>(() => {
    try {
      return localStorage.getItem('aether_mode') === 'computer' && typeof window !== 'undefined' && window.innerWidth >= 1024;
    } catch {
      return false;
    }
  });
  const [computerScreen, setComputerScreen] = useState<ComputerScreenState | null>(null);
  const [projects, setProjects] = useState<any[]>([]);
  const [activeProject, setActiveProject] = useState<string | null>(null);
  const [isTerminalOpen, setIsTerminalOpen] = useState<boolean>(false);
  const [terminalTab, setTerminalTab] = useState<'shell' | 'ollama'>('shell');
  const [pendingTerminalCommand, setPendingTerminalCommand] = useState<{ id: number; command: string; shell?: string } | null>(null);
  const [isOverviewOpen, setIsOverviewOpen] = useState<boolean>(false);
  const [reviewModalTab, setReviewModalTab] = useState<'local' | 'git' | null>(null);
  const [isNewProjectModalOpen, setIsNewProjectModalOpen] = useState<boolean>(false);
  const [enableThinking, setEnableThinking] = useState<boolean>(() => {
    try {
      return localStorage.getItem('aether_enable_thinking') === 'true';
    } catch {
      return false;
    }
  });
  const [speedBoost, setSpeedBoost] = useState<boolean>(() => {
    try {
      return localStorage.getItem('aether_speed_boost') === 'true';
    } catch {
      return false;
    }
  });
  const speedBoostRef = useRef<boolean>(speedBoost);
  useEffect(() => {
    speedBoostRef.current = speedBoost;
  }, [speedBoost]);

  const handleToggleThinking = () => {
    setEnableThinking(prev => {
      const next = !prev;
      try {
        localStorage.setItem('aether_enable_thinking', String(next));
      } catch {}
      return next;
    });
  };

  const handleToggleSpeedBoost = () => {
    setSpeedBoost(prev => {
      const next = !prev;
      try {
        localStorage.setItem('aether_speed_boost', String(next));
      } catch {}
      return next;
    });
  };

  const openTerminalTab = (tab: 'shell' | 'ollama' = 'shell') => {
    setTerminalTab(tab);
    setIsTerminalOpen(true);
  };

  useEffect(() => {
    const onRunInTerminal = (ev: Event) => {
      const detail = (ev as CustomEvent<{ command?: string; shell?: string }>).detail;
      const command = detail?.command?.trim();
      if (!command) return;
      setTerminalTab('shell');
      setIsTerminalOpen(true);
      setPendingTerminalCommand({
        id: Date.now() + Math.random(),
        command,
        shell: detail?.shell
      });
    };
    window.addEventListener('aether:run-terminal', onRunInTerminal);
    return () => window.removeEventListener('aether:run-terminal', onRunInTerminal);
  }, []);

  const handleToggleMode = (m: AppMode) => {
    setMode(m);
    if (m !== 'code') {
      setIsTerminalOpen(false);
    }
    if (m !== 'computer') {
      setIsComputerMonitorOpen(false);
    } else if (typeof window !== 'undefined' && window.innerWidth >= 1024) {
      setIsComputerMonitorOpen(true);
    }
    try {
      localStorage.setItem('aether_mode', m);
    } catch {}
  };

  const fetchProjects = async () => {
    try {
      const res = await fetch('/api/projects');
      if (res.ok) {
        const data = await res.json();
        setProjects(data.projects || []);
        setActiveProject(data.active_project || null);
      }
    } catch (err) {
      console.error('Failed to load projects:', err);
    }
  };

  useEffect(() => {
    fetchProjects();
  }, []);

  const handleOpenSettings = (tab: 'model' | 'telegram' | 'tools' | 'security' = 'model') => {
    setSettingsTab(tab);
    setIsSettingsOpen(true);
  };

  const [modelConfig, setModelConfig] = useState<ModelConfig>({
    provider: 'ollama',
    base_url: 'http://localhost:11434',
    model: '',
    temperature: 0.7,
    max_tokens: 8192,
    context_window: 16384
  });
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [isProbingModels, setIsProbingModels] = useState<boolean>(false);
  // Local Ollama first-run state: shown when Ollama is missing, could not start, or has no model yet
  const [ollamaSetup, setOllamaSetup] = useState<OllamaSetupState | null>(null);
  const [ollamaPull, setOllamaPull] = useState<OllamaPullState | null>(null);
  const [bookmarkVersion, setBookmarkVersion] = useState<number>(0);

  const abortControllerRef = useRef<AbortController | null>(null);
  const isStreamingRef = useRef<boolean>(false);
  // Session id the running stream just assigned to a brand-new chat: adopting it must not reload messages
  const streamingSessionIdRef = useRef<string | null>(null);
  // Each send gets a number so a finished or aborted stream can't reset the state of the one that replaced it
  const streamRunRef = useRef<number>(0);
  // The session the running stream writes to, the session on screen, and what the stream has produced so far
  const streamSessionRef = useRef<string | null>(null);
  const viewSessionRef = useRef<string | null>(null);
  const streamLiveRef = useRef<{ assistantId: string; content: string; thought: string; personaId: string; detached: boolean } | null>(null);
  const [streamingMessageId, setStreamingMessageId] = useState<string | null>(null);
  const tokenBufferRef = useRef<{ [msgId: string]: string }>({});
  const tokenRafRef = useRef<number | null>(null);
  const thoughtBufferRef = useRef<{ [msgId: string]: string }>({});
  const lastFlushRef = useRef<number>(0);
  // Re-parsing on every animation frame starves long answers; 24ms keeps token paint snappy (~40fps cap) without blocking the stream reader.
  const FLUSH_INTERVAL_MS = 24;
  const scheduleFlush = () => {
    if (tokenRafRef.current) return;
    const interval = speedBoostRef.current ? 12 : FLUSH_INTERVAL_MS;
    const wait = Math.max(0, interval - (performance.now() - lastFlushRef.current));
    tokenRafRef.current = window.setTimeout(() => {
      tokenRafRef.current = null;
      flushTokenBuffer();
    }, wait);
  };
  const cancelScheduledFlush = () => {
    if (tokenRafRef.current) {
      clearTimeout(tokenRafRef.current);
      tokenRafRef.current = null;
    }
  };
  const streamStartTimeRef = useRef<number>(0);
  const firstTokenTimeRef = useRef<number | null>(null);
  const streamTokenCountRef = useRef<number>(0);

  const flushTokenBuffer = () => {
    const buffers = tokenBufferRef.current;
    const thoughtBuffers = thoughtBufferRef.current;
    if (Object.keys(buffers).length === 0 && Object.keys(thoughtBuffers).length === 0) return;

    const copy = { ...buffers };
    const thoughtCopy = { ...thoughtBuffers };
    tokenBufferRef.current = {};
    thoughtBufferRef.current = {};
    lastFlushRef.current = performance.now();

    setMessages(prev => {
      let changed = false;
      const next = prev.map(m => {
        if (thoughtCopy[m.id] && !copy[m.id]) {
          changed = true;
          return {
            ...m,
            thought: (m.thought || '') + thoughtCopy[m.id],
            status_text: m.status_text || t('slogan_thinking', '正在深度推理與分析問題架構...')
          };
        }
        if (copy[m.id]) {
          changed = true;
          if (thoughtCopy[m.id]) {
            m = { ...m, thought: (m.thought || '') + thoughtCopy[m.id] };
          }
          const elapsed = Math.max(0.01, (performance.now() - streamStartTimeRef.current) / 1000);
          const tps = streamTokenCountRef.current / elapsed;
          const ttft = firstTokenTimeRef.current ? Math.round(firstTokenTimeRef.current - streamStartTimeRef.current) : undefined;
          return { 
            ...m, 
            content: m.content + copy[m.id],
            telemetry: {
              tokens: streamTokenCountRef.current,
              duration_s: Number(elapsed.toFixed(2)),
              tokens_per_second: Number(tps.toFixed(1)),
              ttft_ms: ttft,
              temperature: modelConfig.temperature,
              model: modelConfig.model
            }
          };
        }
        return m;
      });
      return changed ? next : prev;
    });
  };

  // Initial Fetching
  useEffect(() => {
    fetchActiveModel();
    fetchTools();
    fetchPersonas();
    fetchSessions();
  }, []);

  // Fetch session messages when activeSessionId changes
  useEffect(() => {
    viewSessionRef.current = activeSessionId;
    if (activeSessionId) {
      if (streamingSessionIdRef.current === activeSessionId) {
        // Session ID was assigned by the active stream, do not wipe live streaming messages
        streamingSessionIdRef.current = null;
        return;
      }
      // Switching chats while a reply is streaming used to do nothing, leaving the other chat's messages on
      // screen. Load the chosen chat; the stream keeps running and is re-attached when its chat is reopened.
      if (isStreamingRef.current && streamLiveRef.current && streamSessionRef.current !== activeSessionId) {
        streamLiveRef.current.detached = true;
      }
      fetchSessionMessages(activeSessionId);
    } else {
      if (!isStreamingRef.current) {
        setMessages([]);
      } else if (streamSessionRef.current) {
        // "New chat" pressed while another chat is still streaming
        if (streamLiveRef.current) streamLiveRef.current.detached = true;
        setMessages([]);
      }
    }
  }, [activeSessionId]);

  const fetchOllamaStatus = async (silent: boolean = false) => {
    if (!silent) {
      setOllamaSetup(prev => (prev && prev.status !== 'checking' ? prev : { status: 'checking' }));
    }
    try {
      const res = await fetch('/api/ollama/status');
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: OllamaSetupState = await res.json();
      if ((data.status === 'running' || data.status === 'started') && (data.models || []).length > 0) {
        setAvailableModels(data.models!);
        setOllamaSetup(null);
      } else {
        setOllamaSetup(data);
      }
    } catch (e: any) {
      setOllamaSetup({ status: 'failed', error: e.message });
    }
  };

  useEffect(() => {
    if (ollamaSetup?.status !== 'checking' && ollamaSetup?.status !== 'starting') return;
    const timer = window.setInterval(() => {
      fetchOllamaStatus(true);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [ollamaSetup?.status]);

  const handlePullOllamaModel = async (model: string) => {
    setOllamaPull({ model, percent: null, status: '' });
    try {
      const res = await fetch('/api/ollama/pull', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model })
      });
      if (!res.ok || !res.body) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const reader = res.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      let event = 'message';
      let finished = false;
      while (!finished) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const raw of lines) {
          const line = raw.trim();
          if (!line) { event = 'message'; continue; }
          if (line.startsWith('event:')) { event = line.slice(6).trim(); continue; }
          if (!line.startsWith('data:')) continue;
          const data = JSON.parse(line.slice(5).trim());
          if (event === 'progress') {
            setOllamaPull({ model, percent: typeof data.percent === 'number' ? data.percent : null, status: data.status || '' });
          } else if (event === 'error') {
            throw new Error(data.error || 'download failed');
          } else if (event === 'done') {
            finished = true;
          }
        }
      }
      if (!finished) throw new Error(t('ollama_pull_interrupted', '連線中斷'));
      setOllamaPull(null);
      setOllamaSetup(null);
      // The server made the new model the active one; reload the config and model list
      fetchActiveModel();
    } catch (e: any) {
      setOllamaPull({ model, percent: null, status: '', error: e.message });
    }
  };

  const probeAvailableModels = async (configToProbe: ModelConfig) => {
    setIsProbingModels(true);
    if (configToProbe.provider === 'ollama' && availableModels.length === 0) {
      // Starting Ollama can take a few seconds; say so instead of showing an empty model list
      setOllamaSetup(prev => prev ?? { status: 'checking' });
    }
    try {
      const res = await fetch('/api/models/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(configToProbe)
      });
      if (res.ok) {
        const data = await res.json();
        const detected: string[] = Array.isArray(data.models) ? data.models : [];
        setAvailableModels(detected);
        if (configToProbe.provider === 'ollama' && (detected.length === 0 || !data.success)) {
          fetchOllamaStatus();
        } else {
          setOllamaSetup(null);
        }
        if (detected.length > 0) {
          // If the endpoint is live and current model is not in detected list, auto-select the first available model
          if (data.success && (!configToProbe.model || !detected.includes(configToProbe.model))) {
            const updatedConfig = { ...configToProbe, model: detected[0] };
            setModelConfig(updatedConfig);
            await fetch('/api/models/active', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(updatedConfig)
            });
          }
        } else {
          // No models detected - clear fake or nonexistent model
          if (configToProbe.model && ['ollama', 'lm_studio', 'openai_compatible'].includes(configToProbe.provider)) {
            const updatedConfig = { ...configToProbe, model: '' };
            setModelConfig(updatedConfig);
            await fetch('/api/models/active', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(updatedConfig)
            });
          }
        }
      } else {
        setAvailableModels([]);
        if (configToProbe.provider === 'ollama') fetchOllamaStatus();
      }
    } catch (e) {
      console.error('Failed to auto-probe models:', e);
      setAvailableModels([]);
      if (configToProbe.provider === 'ollama') fetchOllamaStatus();
    } finally {
      setIsProbingModels(false);
    }
  };

  const fetchActiveModel = async () => {
    try {
      const res = await fetch('/api/models/active');
      if (res.ok) {
        const data = await res.json();
        setModelConfig(data);
        probeAvailableModels(data);
      } else {
        probeAvailableModels(modelConfig);
      }
    } catch (e) {
      console.error('Failed to load active model:', e);
      probeAvailableModels(modelConfig);
    }
  };

  const fetchTools = async () => {
    try {
      const res = await fetch('/api/tools');
      if (res.ok) {
        const data = await res.json();
        setTools(data);
      }
    } catch (e) {
      console.error('Failed to load tools:', e);
    }
  };

  const fetchPersonas = async () => {
    try {
      const res = await fetch('/api/personas');
      if (res.ok) {
        const data = await res.json();
        setPersonas(data);
      }
    } catch (e) {
      console.error('Failed to load personas:', e);
    }
  };

  const fetchSessions = async () => {
    try {
      const res = await fetch('/api/sessions');
      if (res.ok) {
        const data = await res.json();
        setSessions(data);
        if (data.length > 0 && !activeSessionId) {
          setActiveSessionId(data[0].id);
          if (data[0].persona_id) {
            setSelectedPersonaId(data[0].persona_id);
          }
        }
      }
    } catch (e) {
      console.error('Failed to load sessions:', e);
    }
  };

  const fetchSessionMessages = async (id: string) => {
    try {
      const res = await fetch(`/api/sessions/${id}`);
      if (res.ok) {
        const data = await res.json();
        // The user may have picked another chat while this one was loading
        if (viewSessionRef.current !== id) return;
        let loaded: Message[] = data.messages || [];
        const live = streamLiveRef.current;
        if (isStreamingRef.current && live && streamSessionRef.current === id) {
          // Back on the chat that is still streaming: the reply isn't saved yet, so show what arrived so far
          loaded = [
            ...loaded.filter(m => m.id !== live.assistantId),
            {
              id: live.assistantId,
              role: 'assistant',
              content: live.content,
              thought: live.thought,
              tool_calls: [],
              persona_id: live.personaId,
              created_at: new Date().toISOString()
            }
          ];
        }
        setMessages(loaded);
        if (data.session?.persona_id) {
          setSelectedPersonaId(data.session.persona_id);
        }
      }
    } catch (e) {
      console.error('Failed to load session messages:', e);
    }
  };

  const handleToggleTool = async (name: string, enabled: boolean) => {
    try {
      await fetch(`/api/tools/${name}/toggle`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled })
      });
      setTools(prev => prev.map(t => t.name === name ? { ...t, enabled } : t));
    } catch (e) {
      console.error('Failed to toggle tool:', e);
    }
  };

  const handleSaveModelConfig = async (newConfig: ModelConfig) => {
    try {
      await fetch('/api/models/active', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newConfig)
      });
      const endpointChanged = newConfig.provider !== modelConfig.provider || newConfig.base_url !== modelConfig.base_url;
      setModelConfig(newConfig);
      if (endpointChanged) {
        probeAvailableModels(newConfig);
      } else if (newConfig.model && !availableModels.includes(newConfig.model)) {
        setAvailableModels(prev => [newConfig.model, ...prev]);
      }
    } catch (e) {
      console.error('Failed to save model config:', e);
    }
  };

  const handleQuickSelectModel = async (modelName: string) => {
    const updated = { ...modelConfig, model: modelName };
    await handleSaveModelConfig(updated);
  };

  const handleSavePersona = async (newPersona: Persona) => {
    try {
      const res = await fetch('/api/personas', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newPersona)
      });
      if (res.ok) {
        setPersonas(prev => {
          const exists = prev.some(p => p.id === newPersona.id);
          return exists ? prev.map(p => p.id === newPersona.id ? newPersona : p) : [...prev, newPersona];
        });
        setSelectedPersonaId(newPersona.id);
      }
    } catch (e) {
      console.error('Failed to save persona:', e);
    }
  };

  const handleDeletePersona = async (personaId: string) => {
    try {
      const res = await fetch(`/api/personas/${personaId}`, {
        method: 'DELETE'
      });
      if (res.ok) {
        setPersonas(prev => prev.filter(p => p.id !== personaId));
        if (selectedPersonaId === personaId) {
          setSelectedPersonaId('assistant');
        }
      } else {
        const err = await res.json().catch(() => ({}));
        alert(err.detail || t('delete_persona_failed', '刪除角色失敗'));
      }
    } catch (e) {
      console.error('Failed to delete persona:', e);
      alert(t('delete_persona_failed', '刪除角色失敗'));
    }
  };

  const handleExportSession = () => {
    if (!activeSessionId) {
      alert(t('alert_no_session', '請先在左側選取或開啟一個對話會話，方可匯出 Markdown。'));
      return;
    }
    if (messages.length === 0) {
      alert(t('alert_empty_session', '當前會話尚無任何對話訊息可供匯出。'));
      return;
    }
    window.open(`/api/sessions/${activeSessionId}/export?format=markdown`, '_blank');
  };

  const handleBookmarkToggle = async (messageId: string) => {
    try {
      const res = await fetch(`/api/messages/${messageId}/bookmark`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setMessages(prev => prev.map(m => m.id === messageId ? { ...m, is_bookmarked: data.is_bookmarked } : m));
        setBookmarkVersion(v => v + 1);
      }
    } catch (err) {
      console.error('Failed to toggle bookmark:', err);
    }
  };

  const handleSelectBookmark = (sessionId: string, messageId: string) => {
    if (activeSessionId !== sessionId) {
      setActiveSessionId(sessionId);
    }
    setTimeout(() => {
      const el = document.getElementById(`msg-${messageId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        el.classList.add('ring-1', 'ring-white/30', 'bg-white/[0.04]');
        setTimeout(() => {
          el.classList.remove('ring-1', 'ring-white/30', 'bg-white/[0.04]');
        }, 2500);
      }
    }, 300);
  };

  const handleTemperatureChange = async (temp: number) => {
    const updated = { ...modelConfig, temperature: temp };
    setModelConfig(updated);
    try {
      await fetch('/api/models/active', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(updated)
      });
    } catch (err) {
      console.error('Failed to persist temperature:', err);
    }
  };

  const handleAskAgent = (filePath: string) => {
    handleSendMessage(t('prompt_deep_analyze_file', '請深入分析並解讀工作區檔案 {path} 的架構、核心邏輯與技術細節。', { path: filePath }));
  };

  const handleApplySwarm = (summaryText: string) => {
    handleSendMessage(summaryText);
  };

  const handleSelectPersona = async (id: string) => {
    setSelectedPersonaId(id);
    if (activeSessionId) {
      try {
        await fetch(`/api/sessions/${activeSessionId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ persona_id: id })
        });
        setSessions(prev => prev.map(s => s.id === activeSessionId ? { ...s, persona_id: id } : s));
      } catch (e) {
        console.error('Failed to update session persona:', e);
      }
    }
  };

  const handleSelectSession = async (id: string) => {
    setActiveSessionId(id);
    setComputerScreen(null);
    const target = sessions.find(s => s.id === id);
    if (target?.mode === 'code' || target?.mode === 'chat' || target?.mode === 'computer') {
      handleToggleMode(target.mode);
      if (target.mode === 'code' && target.project) {
        const exists = projects.some(p => p.name === target.project);
        if (exists && target.project !== activeProject) {
          setActiveProject(target.project);
          fetch('/api/projects/select', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: target.project })
          }).catch(() => {});
        }
      }
    }
  };

  const handleNewSession = async (overrideMode?: AppMode) => {
    const targetMode = overrideMode || mode;
    if (overrideMode && overrideMode !== mode) {
      handleToggleMode(overrideMode);
    }
    const defaultTitle = targetMode === 'code'
      ? t('new_code_session', '開啟 Code 對話')
      : targetMode === 'computer'
        ? t('new_computer_session', '開啟電腦操控')
        : t('new_session', '開啟新對話');
    try {
      const res = await fetch('/api/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: defaultTitle,
          persona_id: selectedPersonaId,
          mode: targetMode,
          project: targetMode === 'code' ? (activeProject || '') : ''
        })
      });
      if (res.ok) {
        const newSess = await res.json();
        setSessions(prev => [newSess, ...prev]);
        setActiveSessionId(newSess.id);
        setMessages([]);
        setComputerScreen(null);
      }
    } catch (e) {
      console.error('Failed to create session:', e);
    }
  };

  const handleDeleteSession = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      const res = await fetch(`/api/sessions/${id}`, { method: 'DELETE' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setSessions(prev => prev.filter(s => s.id !== id));
      if (activeSessionId === id) {
        const remaining = sessions.filter(s => s.id !== id);
        setActiveSessionId(remaining.length > 0 ? remaining[0].id : null);
      }
    } catch (err) {
      console.error('Failed to delete session:', err);
    }
  };

  const handleStopGeneration = () => {
    const sessionId = streamSessionRef.current || activeSessionId;
    if ((mode === 'code' || mode === 'computer') && sessionId && abortControllerRef.current) {
      const controller = abortControllerRef.current;
      const stopUrl = mode === 'computer'
        ? `/api/computer/stop/${sessionId}`
        : `/api/code/stop/${sessionId}`;
      fetch(stopUrl, { method: 'POST' }).catch(() => {});
      // The agent finishes the current step and saves; abort only if it hasn't ended shortly after
      window.setTimeout(() => {
        if (abortControllerRef.current === controller) {
          controller.abort();
          abortControllerRef.current = null;
        }
      }, 4000);
      return;
    }
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    isStreamingRef.current = false;
    setIsStreaming(false);
    setAgentState('idle');
  };

  const handleEmergencyStop = () => {
    fetch('/api/computer/emergency-stop', { method: 'POST' }).catch(() => {});
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    isStreamingRef.current = false;
    setIsStreaming(false);
    setAgentState('idle');
  };

  const handleEditPrompt = async (messageId: string, newContent: string) => {
    if (!newContent.trim()) return;

    // If currently streaming, stop it and wait until it has really ended. Code mode stops gracefully (up to a
    // few seconds); sending before that was silently dropped after the old messages had already been deleted.
    if (isStreamingRef.current) {
      handleStopGeneration();
      const deadline = performance.now() + 6000;
      while (isStreamingRef.current && performance.now() < deadline) {
        await new Promise(r => setTimeout(r, 50));
      }
      if (isStreamingRef.current) return;
      // Give the server a moment to save the interrupted reply so the cleanup below removes it too
      await new Promise(r => setTimeout(r, 400));
    }

    const msgIdx = messages.findIndex(m => m.id === messageId);
    if (msgIdx === -1) return;

    const originalMsg = messages[msgIdx];
    const originalImages = originalMsg?.images;

    // Collect all subsequent messages (including preceding assistant reply) to delete
    const idsToDelete: string[] = [];
    for (let i = msgIdx + 1; i < messages.length; i++) {
      if (messages[i]?.id) {
        idsToDelete.push(messages[i].id);
      }
    }
    // Delete the original user message as well
    if (messageId) {
      idsToDelete.push(messageId);
    }

    // Delete from backend DB
    if (idsToDelete.length > 0) {
      await Promise.allSettled(
        idsToDelete.map(id => fetch(`/api/messages/${id}`, { method: 'DELETE' }))
      );
    }

    // Slice local messages state
    setMessages(prev => {
      const at = prev.findIndex(m => m.id === messageId);
      return at === -1 ? prev : prev.slice(0, at);
    });

    // Re-send revised prompt
    await handleSendMessage(newContent, originalImages);
  };

  const handleSendMessage = async (text: string, images?: string[]) => {
    if ((!text.trim() && (!images || images.length === 0)) || isStreamingRef.current) return;

    // Generate robust UUIDs for both messages
    const userMsgId = (typeof crypto !== 'undefined' && crypto.randomUUID) 
      ? crypto.randomUUID() 
      : `usr_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;

    const assistantMsgId = (typeof crypto !== 'undefined' && crypto.randomUUID) 
      ? crypto.randomUUID() 
      : `asst_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`;

    // Add User Message immediately
    const userMsg: Message = {
      id: userMsgId,
      role: 'user',
      content: text,
      images: images,
      created_at: new Date().toISOString()
    };

    // Check if model is selected/available
    let effectiveModelConfig = modelConfig;
    if (!effectiveModelConfig.model || !effectiveModelConfig.model.trim()) {
      if (availableModels.length > 0) {
        effectiveModelConfig = { ...effectiveModelConfig, model: availableModels[0] };
        setModelConfig(effectiveModelConfig);
      } else {
        // No models detected/installed
        const noModelMsg: Message = {
          id: assistantMsgId,
          role: 'assistant',
          content: t('no_model_message', '❌ **未偵測到可用的 AI 模型**\n\n目前本機尚未安裝或載入任何 AI 模型：\n- 若使用 **Ollama**：請在終端機執行 `ollama pull llama3` 或 `ollama pull qwen2.5:7b` 下載模型。\n- 若使用 **LM Studio** 或 **OpenAI 相容端點**：請確認本地伺服器已啟動並載入模型。\n- 若使用 **雲端 API**（Gemini / OpenAI / Anthropic / DeepSeek）：請點擊右上角設定圖示填入 API Key。'),
          created_at: new Date().toISOString()
        };
        setMessages(prev => [...prev, userMsg, noModelMsg]);
        return;
      }
    }

    // Prepare Assistant Message container with initial status and persona attribution
    const assistantMsg: Message = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      thought: '',
      tool_calls: [],
      persona_id: selectedPersonaId,
      status_text: t('slogan_thinking', '正在深度推理與分析問題架構...'),
      created_at: new Date().toISOString()
    };

    setMessages(prev => [...prev, userMsg, assistantMsg]);
    const runId = ++streamRunRef.current;
    let hadError = false;
    streamSessionRef.current = activeSessionId;
    streamLiveRef.current = { assistantId: assistantMsgId, content: '', thought: '', personaId: selectedPersonaId, detached: false };
    setStreamingMessageId(assistantMsgId);
    isStreamingRef.current = true;
    setIsStreaming(true);
    setAgentState('thinking');
    streamStartTimeRef.current = performance.now();
    firstTokenTimeRef.current = null;
    streamTokenCountRef.current = 0;

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      const response = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: activeSessionId,
          message: text,
          persona_id: selectedPersonaId,
          model_config_override: { ...effectiveModelConfig, think: enableThinking, speed_boost: speedBoost },
          user_message_id: userMsgId,
          assistant_message_id: assistantMsgId,
          images: images,
          mode: mode,
          project: mode === 'code' ? activeProject : null,
          code_execution_mode: codeExecutionMode,
          computer_execution_mode: computerExecutionMode,
          language: currentLang,
          speed_boost: speedBoost
        }),
        signal: controller.signal
      });

      if (!response.ok || !response.body) {
        throw new Error(`HTTP error ${response.status}`);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      // Persist across reads: an `event:` line and its `data:` line can arrive in different chunks
      let currentEvent = 'message';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) {
            currentEvent = 'message';
            continue;
          }

          if (trimmed.startsWith('event: ')) {
            currentEvent = trimmed.substring(7).trim();
          } else if (trimmed.startsWith('data: ')) {
            const jsonStr = trimmed.substring(6).trim();
            try {
              const data = JSON.parse(jsonStr);

              if (currentEvent === 'session_info' || data.type === 'session_info') {
                if (data.session_id && data.session_id !== activeSessionId) {
                  streamSessionRef.current = data.session_id;
                  // Only move the view to the new chat if the user is still where they started it
                  if (viewSessionRef.current === activeSessionId) {
                    streamingSessionIdRef.current = data.session_id;
                    setActiveSessionId(data.session_id);
                  }
                  fetchSessions();
                }
                if (data.user_message_id) {
                  setMessages(prev => prev.map(m => m.id === userMsgId ? { ...m, id: data.user_message_id } : m));
                }
              } else if (currentEvent === 'session_title' || data.type === 'session_title') {
                if (data.session_id && data.title) {
                  setSessions(prev => prev.map(s => s.id === data.session_id ? { ...s, title: data.title } : s));
                }
              } else if (currentEvent === 'status' || data.type === 'status') {
                if (data.stage) setAgentState(data.stage);
                if (data.text) {
                  const statusText = data.key ? t(data.key, data.text, data.params) : data.text;
                  setMessages(prev => prev.map(m => m.id === assistantMsgId ? { ...m, status_text: statusText } : m));
                }
              } else if (currentEvent === 'thought' || data.type === 'thought') {
                setAgentState('thinking');
                const isFirstThought = !streamLiveRef.current?.thought;
                thoughtBufferRef.current[assistantMsgId] = (thoughtBufferRef.current[assistantMsgId] || '') + (data.content || '');
                if (streamLiveRef.current) streamLiveRef.current.thought += (data.content || '');
                if (isFirstThought) {
                  flushTokenBuffer();
                } else {
                  scheduleFlush();
                }
              } else if (currentEvent === 'tool_start' || data.type === 'tool_start') {
                setAgentState('calling_tool');
                const newTool: ToolCall = {
                  id: data.id,
                  name: data.name,
                  args: data.args,
                  isRunning: true
                };
                setMessages(prev => {
                  return prev.map(m => {
                    if (m.id === assistantMsgId) {
                      const existing = m.tool_calls || [];
                      return { 
                        ...m, 
                        status_text: `${t('status_calling_tool', '調用工具中...')}: ${data.name}`,
                        tool_calls: [...existing, newTool] 
                      };
                    }
                    return m;
                  });
                });
              } else if (currentEvent === 'tool_result' || data.type === 'tool_result') {
                setMessages(prev => {
                  return prev.map(m => {
                    if (m.id === assistantMsgId) {
                      const existing = m.tool_calls || [];
                      const updated = existing.map(t => {
                        if (t.id === data.id) {
                          return {
                            ...t,
                            output: data.output,
                            success: data.success,
                            duration: data.duration,
                            display: data.display,
                            isRunning: false
                          };
                        }
                        return t;
                      });
                      return { ...m, tool_calls: updated };
                    }
                    return m;
                  });
                });
              } else if (currentEvent === 'todos' || data.type === 'todos') {
                setMessages(prev => prev.map(m => m.id === assistantMsgId ? { ...m, todos: data.todos || [] } : m));
              } else if (currentEvent === 'approval_request' || data.type === 'approval_request') {
                setAgentState('idle');
                setMessages(prev => prev.map(m => {
                  if (m.id !== assistantMsgId) return m;
                  const calls = (m.tool_calls || []).map(tc => tc.id === data.tool_id
                    ? {
                        ...tc,
                        approval: {
                          request_id: data.request_id,
                          status: 'pending' as const,
                          preview: data.preview,
                          endpoint: data.endpoint === 'computer' ? 'computer' as const : 'code' as const,
                          high_risk: Boolean(data.high_risk)
                        }
                      }
                    : tc);
                  return { ...m, tool_calls: calls, status_text: t('approval_waiting', '等待你的確認') };
                }));
              } else if (currentEvent === 'computer_screen' || data.type === 'computer_screen') {
                setComputerScreen({
                  screenshot_url: data.screenshot_url || null,
                  capture_id: data.capture_id,
                  image_width: data.image_width,
                  image_height: data.image_height,
                  screen_width: data.screen_width,
                  screen_height: data.screen_height,
                  cursor_x: data.cursor_x,
                  cursor_y: data.cursor_y,
                  agent_cursor_x: data.agent_cursor_x,
                  agent_cursor_y: data.agent_cursor_y,
                  active_window: data.active_window,
                  marker: data.marker,
                  display_available: true,
                  updated_at: new Date().toLocaleTimeString()
                });
              } else if (currentEvent === 'approval_resolved' || data.type === 'approval_resolved') {
                setAgentState('calling_tool');
                setMessages(prev => prev.map(m => {
                  if (m.id !== assistantMsgId) return m;
                  const calls = (m.tool_calls || []).map(tc => tc.id === data.tool_id && tc.approval
                    ? { ...tc, approval: { ...tc.approval, status: data.approved ? 'approved' as const : 'rejected' as const } }
                    : tc);
                  return { ...m, tool_calls: calls };
                }));
              } else if (currentEvent === 'token' || data.type === 'token') {
                const isFirstToken = firstTokenTimeRef.current === null;
                if (isFirstToken) {
                  firstTokenTimeRef.current = performance.now();
                }
                setAgentState('generating');
                const chunk = data.content || '';
                streamTokenCountRef.current += Math.max(1, Math.ceil(chunk.length / 2.8));
                tokenBufferRef.current[assistantMsgId] = (tokenBufferRef.current[assistantMsgId] || '') + chunk;
                if (streamLiveRef.current) streamLiveRef.current.content += chunk;
                if (isFirstToken) {
                  flushTokenBuffer();
                } else {
                  scheduleFlush();
                }
              } else if (currentEvent === 'done' || data.type === 'done') {
                cancelScheduledFlush();
                flushTokenBuffer();
                isStreamingRef.current = false;
                setAgentState('idle');
                setIsStreaming(false);
                setStreamingMessageId(null);

                const viewingStream = viewSessionRef.current === streamSessionRef.current;
                if (streamLiveRef.current?.detached) {
                  // The chat was left and maybe reopened mid-stream, so local state missed tool calls and status
                  // updates; the saved copy is complete now.
                  streamLiveRef.current = null;
                  if (viewingStream && streamSessionRef.current) fetchSessionMessages(streamSessionRef.current);
                  fetchSessions();
                  continue;
                }
                streamLiveRef.current = null;

                const finalElapsed = Math.max(0.01, (performance.now() - streamStartTimeRef.current) / 1000);
                const finalTps = streamTokenCountRef.current / finalElapsed;
                const finalTtft = firstTokenTimeRef.current ? Math.round(firstTokenTimeRef.current - streamStartTimeRef.current) : undefined;
                const finalTelemetry = {
                  tokens: streamTokenCountRef.current,
                  duration_s: Number(finalElapsed.toFixed(2)),
                  tokens_per_second: Number(finalTps.toFixed(1)),
                  ttft_ms: finalTtft,
                  temperature: modelConfig.temperature,
                  model: modelConfig.model
                };

                setMessages(prev => {
                  const exists = prev.some(m => m.id === assistantMsgId);
                  if (!exists && !viewingStream) return prev;
                  if (!exists && (data.content || data.thought)) {
                    return [
                      ...prev,
                      {
                        id: data.message_id || assistantMsgId,
                        role: 'assistant',
                        content: data.content || '',
                        thought: data.thought || '',
                        tool_calls: [],
                        persona_id: selectedPersonaId,
                        created_at: new Date().toISOString(),
                        telemetry: finalTelemetry
                      }
                    ];
                  }
                  return prev.map(m => {
                    if (m.id === assistantMsgId) {
                      return {
                        ...m,
                        id: data.message_id || m.id,
                        content: m.content || data.content || '',
                        thought: m.thought || data.thought || '',
                        status_text: undefined,
                        telemetry: finalTelemetry
                      };
                    }
                    return m;
                  });
                });
                fetchSessions();
              } else if (currentEvent === 'error' || data.type === 'error') {
                cancelScheduledFlush();
                flushTokenBuffer();
                isStreamingRef.current = false;
                hadError = true;
                setAgentState('error');
                setMessages(prev => {
                  return prev.map(m => {
                    if (m.id === assistantMsgId) {
                      return { ...m, content: m.content + `\n\n❌ **${t('exec_error', '執行錯誤')}**: ${data.error || t('unknown_error', '未知異常')}`, status_text: undefined };
                    }
                    return m;
                  });
                });
                setIsStreaming(false);
              }
            } catch (err) {
              console.error('Error parsing SSE data:', err, jsonStr);
            }
          }
        }
      }

    } catch (err: any) {
      if (err.name !== 'AbortError') {
        hadError = true;
        setAgentState('error');
        setMessages(prev => {
          return prev.map(m => {
            if (m.id === assistantMsgId) {
              return { ...m, content: m.content + `\n\n❌ **${t('connection_error', '連線異常')}**: ${err.message}` };
            }
            return m;
          });
        });
      }
    } finally {
      // A newer send may already be running (edit-and-resend aborts this one first); its state is not ours to reset
      if (streamRunRef.current === runId) {
        cancelScheduledFlush();
        flushTokenBuffer();
        isStreamingRef.current = false;
        setIsStreaming(false);
        setStreamingMessageId(null);
        streamLiveRef.current = null;
        abortControllerRef.current = null;
        setMessages(prev => prev.map(m => (m.id === assistantMsgId && m.status_text ? { ...m, status_text: undefined } : m)));
        if (hadError) {
          // Keep the error state visible for a moment; it used to be replaced by "idle" in the same tick
          window.setTimeout(() => {
            if (streamRunRef.current === runId && !isStreamingRef.current) setAgentState('idle');
          }, 4000);
        } else {
          setAgentState('idle');
        }
      }
    }
  };

  // MessageItem is memoised and skips re-rendering old messages, so it keeps whichever callbacks it was first
  // given. Route them through a ref so an old message always runs the current handler (with current messages,
  // session and model) instead of a stale closure.
  const latestHandlersRef = useRef({ handleSendMessage, handleEditPrompt, handleBookmarkToggle });
  latestHandlersRef.current = { handleSendMessage, handleEditPrompt, handleBookmarkToggle };
  const stableSendMessage = useCallback((text: string, images?: string[]) => latestHandlersRef.current.handleSendMessage(text, images), []);
  const stableEditPrompt = useCallback((id: string, content: string) => latestHandlersRef.current.handleEditPrompt(id, content), []);
  const stableBookmarkToggle = useCallback((id: string) => latestHandlersRef.current.handleBookmarkToggle(id), []);

  const activePersona = personas.find(p => p.id === selectedPersonaId);
  const recentComputerActions = mode === 'computer'
    ? messages.flatMap(m => m.tool_calls || []).slice(-20)
    : [];

  return (
    <div className="relative w-screen h-screen overflow-hidden flex bg-[#111113] text-zinc-100 font-['Inter',sans-serif]">
      {/* Full-viewport animated collaboration aura while Agent controls the computer */}
      {mode === 'computer' && isStreaming && (
        <div className="fixed inset-0 z-50 pointer-events-none computer-active-frame overflow-hidden">
          <div className="absolute inset-x-0 top-0 h-24 bg-gradient-to-b from-cyan-400/15 to-transparent computer-scan-beam" />
          <div className="absolute top-3 left-1/2 -translate-x-1/2 px-3.5 py-1.5 rounded-full bg-[#0B0B10]/90 border border-cyan-400/45 shadow-[0_0_24px_rgba(34,211,238,0.28)] backdrop-blur-md flex items-center gap-2 text-[11px] font-semibold text-cyan-100 pointer-events-auto">
            <span className="w-2 h-2 rounded-full bg-cyan-400 animate-ping" />
            <span>{t('computer_fullscreen_banner', '✦ Aether 正在協作操控電腦 · 滑鼠移至左上角 (0,0) 或點擊急停可隨時中止')}</span>
            <button
              type="button"
              onClick={handleEmergencyStop}
              className="ml-1 px-2 py-0.5 rounded-full bg-rose-500/25 hover:bg-rose-500/40 border border-rose-400/50 text-rose-200 text-[10px] transition-colors"
            >
              {t('computer_emergency_stop_short', '緊急停止')}
            </button>
          </div>
        </div>
      )}

      {/* Background hook (no-op in Obsidian Studio) */}
      <LiquidBackground state={agentState} />

      {/* Sidebar */}
      <Sidebar
        sessions={sessions}
        activeSessionId={activeSessionId}
        onSelectSession={handleSelectSession}
        onNewSession={handleNewSession}
        onDeleteSession={handleDeleteSession}
        personas={personas}
        selectedPersonaId={selectedPersonaId}
        onSelectPersona={handleSelectPersona}
        onDeletePersona={handleDeletePersona}
        onOpenNewPersona={() => setIsPersonaModalOpen(true)}
        onOpenSettings={() => handleOpenSettings('model')}
        isOpen={isSidebarOpen}
        onToggle={() => setIsSidebarOpen(!isSidebarOpen)}
        bookmarkVersion={bookmarkVersion}
        onSelectBookmark={handleSelectBookmark}
        onBookmarkToggle={handleBookmarkToggle}
        onUpdateSessionTitle={(id, title) => {
          setSessions(prev => prev.map(s => s.id === id ? { ...s, title } : s));
        }}
        mode={mode}
        onToggleMode={handleToggleMode}
        projects={projects}
        activeProject={activeProject}
        onSelectProject={async (p) => {
          try {
            await fetch('/api/projects/select', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ name: p })
            });
            setActiveProject(p);
            fetchProjects();
          } catch (err) {
            console.error('Failed to select project:', err);
          }
        }}
        onOpenNewProject={() => setIsNewProjectModalOpen(true)}
        codeExecutionMode={codeExecutionMode}
        onCodeExecutionModeChange={handleSetCodeExecutionMode}
        isTerminalOpen={isTerminalOpen}
        onToggleTerminal={() => setIsTerminalOpen(prev => !prev)}
        computerExecutionMode={computerExecutionMode}
        onComputerExecutionModeChange={handleSetComputerExecutionMode}
        isComputerMonitorOpen={isComputerMonitorOpen}
        onToggleComputerMonitor={() => setIsComputerMonitorOpen(prev => !prev)}
        isStreaming={isStreaming}
        onEmergencyStop={handleEmergencyStop}
        onOpenSecuritySettings={() => handleOpenSettings('security')}
      />

      {/* Main Chat Workspace Area */}
      <div className="flex-1 flex flex-col h-full relative z-10 overflow-hidden min-w-0">
        {/* Header */}
        <Header
          onToggleSidebar={() => setIsSidebarOpen(!isSidebarOpen)}
          isSidebarOpen={isSidebarOpen}
          modelConfig={modelConfig}
          agentState={agentState}
          tools={tools}
          onToggleTool={handleToggleTool}
          onOpenSettings={handleOpenSettings}
          onExportSession={handleExportSession}
          onOpenWorkspace={() => setIsWorkspaceDrawerOpen(true)}
          onOpenSwarm={() => setIsSwarmModalOpen(true)}
          onOpenMedia={() => setIsMediaStudioOpen(true)}
          activePersona={activePersona}
          availableModels={availableModels}
          isProbingModels={isProbingModels}
          onSelectModel={handleQuickSelectModel}
          onRefreshModels={() => probeAvailableModels(modelConfig)}
          mode={mode}
          onToggleMode={handleToggleMode}
          projects={projects}
          activeProject={activeProject}
          codeExecutionMode={codeExecutionMode}
          onCodeExecutionModeChange={handleSetCodeExecutionMode}
          onSelectProject={async (p) => {
            try {
              await fetch('/api/projects/select', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: p })
              });
              setActiveProject(p);
              fetchProjects();
            } catch (err) {
              console.error('Failed to select project:', err);
            }
          }}
          onOpenNewProject={() => setIsNewProjectModalOpen(true)}
          isTerminalOpen={isTerminalOpen}
          onToggleTerminal={() => setIsTerminalOpen(prev => !prev)}
          computerExecutionMode={computerExecutionMode}
          isComputerMonitorOpen={isComputerMonitorOpen}
          onToggleComputerMonitor={() => setIsComputerMonitorOpen(prev => !prev)}
          isStreaming={isStreaming}
          onEmergencyStop={handleEmergencyStop}
          isOverviewOpen={isOverviewOpen}
          onToggleOverview={() => setIsOverviewOpen(prev => !prev)}
        />

        <div className="flex-1 flex min-h-0 overflow-hidden">
          {/* Framed Inset Obsidian Chat Canvas */}
          <div className="flex-1 flex flex-col min-w-0 min-h-0 bg-[#070709] md:rounded-xl md:border md:border-white/[0.08] md:mr-2 md:mb-2 overflow-hidden relative">
            <ChatView
              messages={messages}
              agentState={agentState}
              onSendMessage={stableSendMessage}
              onStopGeneration={handleStopGeneration}
              isStreaming={isStreaming}
              streamingMessageId={streamingMessageId}
              onBookmarkToggle={stableBookmarkToggle}
              onEditPrompt={stableEditPrompt}
              temperature={modelConfig.temperature}
              onTemperatureChange={handleTemperatureChange}
              personas={personas}
              activePersona={activePersona}
              mode={mode}
              activeProject={activeProject}
              codeExecutionMode={codeExecutionMode}
              onCodeExecutionModeChange={handleSetCodeExecutionMode}
              onToggleMode={handleToggleMode}
              onOpenNewProject={() => setIsNewProjectModalOpen(true)}
              isTerminalOpen={isTerminalOpen}
              onToggleTerminal={() => setIsTerminalOpen(prev => !prev)}
              computerExecutionMode={computerExecutionMode}
              onComputerExecutionModeChange={handleSetComputerExecutionMode}
              isComputerMonitorOpen={isComputerMonitorOpen}
              onToggleComputerMonitor={() => setIsComputerMonitorOpen(prev => !prev)}
              onEmergencyStop={handleEmergencyStop}
              modelConfig={modelConfig}
              availableModels={availableModels}
              isProbingModels={isProbingModels}
              onSelectModel={handleQuickSelectModel}
              onRefreshModels={() => probeAvailableModels(modelConfig)}
              onOpenSettings={handleOpenSettings}
              enableThinking={enableThinking}
              onToggleThinking={handleToggleThinking}
              speedBoost={speedBoost}
              onToggleSpeedBoost={handleToggleSpeedBoost}
              topNotice={modelConfig.provider === 'ollama' && ollamaSetup ? (
                <OllamaSetupCard
                  setup={ollamaSetup}
                  pull={ollamaPull}
                  onRecheck={() => fetchOllamaStatus(false)}
                  onPull={handlePullOllamaModel}
                  onOpenLogs={() => openTerminalTab('ollama')}
                  onDismiss={() => setOllamaSetup(null)}
                />
              ) : null}
            />
          </div>

          <ComputerMonitorPanel
            isOpen={isComputerMonitorOpen && mode === 'computer'}
            onClose={() => setIsComputerMonitorOpen(false)}
            screenState={computerScreen}
            onScreenStateChange={setComputerScreen}
            executionMode={computerExecutionMode}
            onExecutionModeChange={handleSetComputerExecutionMode}
            isStreaming={isStreaming}
            onEmergencyStop={handleEmergencyStop}
            recentActions={recentComputerActions}
            onOpenSecuritySettings={() => handleOpenSettings('security')}
          />

          <WorkspaceOverview
            isOpen={isOverviewOpen}
            onClose={() => setIsOverviewOpen(false)}
            activeProject={mode === 'code' ? activeProject : null}
            enabledToolCount={tools.filter(tl => tl.enabled).length}
            totalToolCount={tools.length}
            onOpenFiles={() => setIsWorkspaceDrawerOpen(true)}
            onOpenTerminal={openTerminalTab}
            onOpenToolsSettings={() => handleOpenSettings('tools')}
            onOpenReview={(tab) => setReviewModalTab(tab)}
          />
        </div>
      </div>

      <ReviewModal
        isOpen={reviewModalTab !== null}
        initialTab={reviewModalTab || 'local'}
        onClose={() => setReviewModalTab(null)}
        activeProject={mode === 'code' ? activeProject : null}
      />

      {/* Settings & Model Hub Modal */}
      <SettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
        config={modelConfig}
        onSaveConfig={handleSaveModelConfig}
        onModelsDetected={setAvailableModels}
        tools={tools}
        onToggleTool={handleToggleTool}
        onRefreshTools={fetchTools}
        initialTab={settingsTab}
      />

      {/* Custom Persona Builder Modal */}
      <PersonaModal
        isOpen={isPersonaModalOpen}
        onClose={() => setIsPersonaModalOpen(false)}
        onSavePersona={handleSavePersona}
        onDeletePersona={handleDeletePersona}
        personas={personas}
        availableTools={tools}
      />

      {/* Workspace File Explorer Drawer */}
      <WorkspaceDrawer
        isOpen={isWorkspaceDrawerOpen}
        onClose={() => setIsWorkspaceDrawerOpen(false)}
        onAskAgent={handleAskAgent}
        activeProject={activeProject}
      />

      {/* Multi-Agent Swarm Roundtable Modal */}
      <MediaStudioModal
        isOpen={isMediaStudioOpen}
        onClose={() => setIsMediaStudioOpen(false)}
      />

      <SwarmModal
        isOpen={isSwarmModalOpen}
        onClose={() => setIsSwarmModalOpen(false)}
        personas={personas}
        onApplyToChat={handleApplySwarm}
        modelConfig={modelConfig}
      />

      {/* Code Mode Interactive Terminal */}
      <InteractiveTerminal
        isOpen={isTerminalOpen}
        onClose={() => setIsTerminalOpen(false)}
        activeProject={activeProject}
        projects={projects}
        onSelectProject={(p) => {
          setActiveProject(p);
          fetchProjects();
        }}
        initialTab={terminalTab}
        onTabChange={setTerminalTab}
        pendingCommand={pendingTerminalCommand}
        onPendingCommandConsumed={() => setPendingTerminalCommand(null)}
        onAutoFix={(cmd, err) => {
          const autoPrompt = t('prompt_autofix', '【🚨 終端指令執行失敗，請自主分析報錯並自動修復代碼】：\n\n執行指令: {cmd}\n\n錯誤 Traceback:\n{err}\n\n請自主檢查專案代碼、定位問題、修改檔案並重新執行測試驗證！', { cmd, err });
          handleSendMessage(autoPrompt);
        }}
      />

      {/* Outer Web Access PIN Protection Modal */}
      <PinLockModal
        isOpen={isPinModalOpen}
        setupRequired={remoteSetupRequired}
        onSuccess={() => {
          // Initial data requests were rejected before unlocking; reload them with the token
          setIsPinModalOpen(false);
          window.location.reload();
        }}
      />

      {/* New Project Modal */}
      <ProjectModal
        isOpen={isNewProjectModalOpen}
        onClose={() => setIsNewProjectModalOpen(false)}
        projects={projects}
        activeProject={activeProject}
        codeExecutionMode={codeExecutionMode}
        onSelectExecutionMode={handleSetCodeExecutionMode}
        onProjectRemoved={(name) => {
          if (activeProject === name) setActiveProject(null);
          fetchProjects();
        }}
        onProjectCreated={(name, execM) => {
          setActiveProject(name);
          if (execM) handleSetCodeExecutionMode(execM);
          setMode('code');
          fetchProjects();
          setIsTerminalOpen(true);
          try {
            localStorage.setItem('aether_mode', 'code');
          } catch {}
        }}
        onSelectProject={(name) => {
          setActiveProject(name);
          setMode('code');
          fetchProjects();
          setIsTerminalOpen(true);
          try {
            localStorage.setItem('aether_mode', 'code');
          } catch {}
        }}
      />
    </div>
  );
};
export default App;
