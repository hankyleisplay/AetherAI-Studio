export type AgentState = 'idle' | 'thinking' | 'calling_tool' | 'generating' | 'error';
export type AppMode = 'chat' | 'code' | 'computer';
export type CodeExecutionMode = 'auto' | 'accept_edit' | 'turbo';
export type ComputerExecutionMode = 'confirm' | 'auto' | 'observe';

export interface ToolCall {
  id: string;
  name: string;
  args: Record<string, any>;
  output?: string;
  success?: boolean;
  duration?: number;
  isRunning?: boolean;
  // Code & Computer agents: structured result (diff / command / computer) and approval state
  display?: ToolDisplay;
  approval?: ToolApproval;
}

export interface ToolDisplay {
  kind?: 'diff' | 'command' | 'todos' | 'action' | 'computer';
  text?: string;
  path?: string;
  diff?: string;
  added?: number;
  removed?: number;
  created?: boolean;
  command?: string;
  cwd?: string;
  exit_code?: number | null;
  timed_out?: boolean;
  duration?: number;
  todos?: TodoItem[];
  screenshot_url?: string;
  image_width?: number;
  image_height?: number;
  screen_width?: number;
  screen_height?: number;
  marker?: { x?: number; y?: number; to_x?: number; to_y?: number } | null;
  action?: string;
  high_risk?: boolean;
}

export interface MediaItem {
  id: string;
  kind: 'image' | 'video';
  prompt: string;
  provider: string;
  model?: string;
  status: 'pending' | 'running' | 'done' | 'failed';
  error?: string;
  created_at?: string;
  url: string | null;
  meta?: { aspect?: string; progress?: number; [key: string]: any };
}

export interface MediaConfig {
  image_provider: string;
  video_provider: string;
  openai_api_key?: string;
  gemini_api_key?: string;
  has_openai_api_key?: boolean;
  has_gemini_api_key?: boolean;
  sd_base_url: string;
  openai_image_model: string;
  gemini_image_model: string;
  veo_model: string;
  sora_model: string;
  image_providers?: string[];
  video_providers?: string[];
}

export interface CodeToolInfo {
  name: string;
  description: string;
  parameters: string[];
  required: string[];
  mutating: boolean;
  enabled: boolean;
}

export interface ComputerToolInfo {
  name: string;
  description: string;
  parameters: string[];
  required: string[];
  mutating_mode: 'read_only' | 'mutating' | 'mixed';
  mutating: boolean;
  enabled: boolean;
}

export interface ComputerControlConfig {
  enabled: boolean;
  allow_remote: boolean;
  default_execution_mode: ComputerExecutionMode;
  corner_failsafe: boolean;
  auto_screenshot_after_action: boolean;
  show_coordinate_grid: boolean;
  virtual_cursor_coop?: boolean;
  screen_overlay_animation?: boolean;
  floating_approval_hud?: boolean;
  max_steps: number;
  screenshot_max_width: number;
  is_local?: boolean;
}

export interface ComputerDiagnoseCheck {
  id: string;
  label: string;
  status: 'ok' | 'warn' | 'error';
  detail: string;
  fixable: boolean;
}

export interface ComputerDiagnoseResult {
  ok: boolean;
  display_available: boolean;
  os: string;
  checks: ComputerDiagnoseCheck[];
  can_auto_repair: boolean;
  summary: string;
}

export interface ComputerRepairResult {
  success: boolean;
  fixed: boolean;
  steps: Array<{ step: string; ok: boolean; detail: string }>;
  diagnosis: ComputerDiagnoseResult;
  capabilities: ComputerCapabilities;
  preview?: {
    success: boolean;
    display_available: boolean;
    screenshot_url?: string;
    capture_id?: string;
    image_width?: number;
    image_height?: number;
    screen_width?: number;
    screen_height?: number;
    cursor_x?: number | null;
    cursor_y?: number | null;
    active_window?: { title?: string; process?: string } | null;
  } | null;
}

export interface ComputerCapabilities {
  os: string;
  os_release: string;
  machine: string;
  hostname: string;
  username: string;
  home_dir: string;
  folders: Record<string, string>;
  display_available: boolean;
  monitors: Array<{ index: number; left: number; top: number; width: number; height: number; primary: boolean }>;
  screen_width?: number | null;
  screen_height?: number | null;
  optional_libs: Record<string, boolean>;
  native_tools: Record<string, boolean>;
  warnings: string[];
  config: ComputerControlConfig;
  active_sessions: string[];
  is_local: boolean;
}

export interface ComputerScreenState {
  screenshot_url: string | null;
  capture_id?: string;
  image_width?: number;
  image_height?: number;
  screen_width?: number;
  screen_height?: number;
  cursor_x?: number | null;
  cursor_y?: number | null;
  agent_cursor_x?: number | null;
  agent_cursor_y?: number | null;
  active_window?: { title?: string; process?: string } | null;
  marker?: { x?: number; y?: number; to_x?: number; to_y?: number } | null;
  display_available?: boolean;
  error?: string;
  error_code?: string;
  repairable?: boolean;
  updated_at?: string;
}

export interface ToolApproval {
  request_id: string;
  status: 'pending' | 'approved' | 'rejected';
  preview?: ToolDisplay;
  endpoint?: 'code' | 'computer';
  high_risk?: boolean;
}

export interface TodoItem {
  content: string;
  status: 'pending' | 'in_progress' | 'completed';
}

export interface MessageTelemetry {
  tokens?: number;
  duration_s?: number;
  tokens_per_second?: number;
  ttft_ms?: number;
  temperature?: number;
  model?: string;
}

export interface Message {
  id: string;
  session_id?: string;
  session_title?: string;
  role: 'user' | 'assistant' | 'system' | 'tool';
  content: string;
  thought?: string;
  tool_calls?: ToolCall[];
  created_at?: string;
  is_bookmarked?: boolean | number;
  persona_id?: string;
  status_text?: string;
  images?: string[];
  telemetry?: MessageTelemetry;
  todos?: TodoItem[];
}

export interface WorkspaceFile {
  name: string;
  path: string;
  size: number;
  is_dir: boolean;
  mtime: number;
  extension: string;
}

export interface SwarmPersona {
  id: string;
  name: string;
  icon: string;
}

export interface SwarmTurn {
  round: number;
  persona_id: string;
  persona_name: string;
  persona_icon?: string;
  content: string;
}

export interface Session {
  id: string;
  title: string;
  persona_id: string;
  mode?: AppMode;
  project?: string;
  created_at: string;
  updated_at: string;
}

export interface Persona {
  id: string;
  name: string;
  description: string;
  icon: string;
  system_prompt: string;
  enabled_tools: string[];
}

export interface ModelConfig {
  provider: 'ollama' | 'openai_compatible' | 'lm_studio' | 'anthropic' | 'gemini' | 'deepseek' | 'groq' | 'openai';
  base_url: string;
  api_key?: string;
  model: string;
  temperature: number;
  max_tokens: number;
  context_window?: number;
  think?: boolean;
  speed_boost?: boolean;
}

export interface HardwareIssue {
  code: string;
  level: 'info' | 'warn' | 'danger';
  params: Record<string, any>;
}

export interface HardwareCheckResult {
  provider: string;
  model: string;
  local: boolean;
  verdict: 'ok' | 'warn' | 'danger' | 'cloud' | 'unknown';
  hardware: {
    gpu_detected: boolean;
    gpu_name: string | null;
    vram_total_gb: number;
    vram_used_gb: number;
    unified_memory: boolean;
    ram_total_gb: number;
    ram_available_gb: number;
  } | null;
  model_info: {
    params_b: number | null;
    weights_gb: number | null;
    native_context: number | null;
    source: 'ollama' | 'estimated' | 'unknown';
  } | null;
  estimate: {
    weights_gb: number;
    kv_cache_gb: number;
    overhead_gb: number;
    total_gb: number;
    gpu_fit_pct?: number;
    vram_free_gb?: number;
  } | null;
  issues: HardwareIssue[];
  recommended: { context_window: number; max_tokens: number } | null;
}

export interface ToolDefinition {
  name: string;
  description: string;
  parameters: Record<string, any>;
  required: string[];
  enabled: boolean;
}
