import React, { useState, useEffect, useCallback } from 'react';
import {
  Monitor,
  Camera,
  RefreshCw,
  X,
  OctagonAlert,
  ShieldCheck,
  Zap,
  Eye,
  Maximize2,
  MousePointer2,
  AppWindow,
  Settings2,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  Wrench,
  Sparkles,
  ChevronDown,
  ChevronUp,
  Info,
  Loader2
} from 'lucide-react';
import {
  ComputerCapabilities,
  ComputerControlConfig,
  ComputerExecutionMode,
  ComputerRepairResult,
  ComputerScreenState,
  ToolCall
} from '../types';
import { useI18n } from '../i18n/I18nContext';
import { Tooltip } from './Tooltip';

interface ComputerMonitorPanelProps {
  isOpen: boolean;
  onClose: () => void;
  screenState: ComputerScreenState | null;
  onScreenStateChange: (state: ComputerScreenState | null) => void;
  executionMode: ComputerExecutionMode;
  onExecutionModeChange: (mode: ComputerExecutionMode) => void;
  isStreaming: boolean;
  onEmergencyStop: () => void;
  recentActions: ToolCall[];
  onOpenSecuritySettings: () => void;
}

export const ComputerMonitorPanel: React.FC<ComputerMonitorPanelProps> = ({
  isOpen,
  onClose,
  screenState,
  onScreenStateChange,
  executionMode,
  onExecutionModeChange,
  isStreaming,
  onEmergencyStop,
  recentActions,
  onOpenSecuritySettings
}) => {
  const { t } = useI18n();
  const [isCapturing, setIsCapturing] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [isLightboxOpen, setIsLightboxOpen] = useState(false);
  const [caps, setCaps] = useState<ComputerCapabilities | null>(null);
  const [cfg, setCfg] = useState<ComputerControlConfig | null>(null);
  const [showModeCompare, setShowModeCompare] = useState(false);
  const [isRepairing, setIsRepairing] = useState(false);
  const [repairResult, setRepairResult] = useState<ComputerRepairResult | null>(null);

  const capturePreview = useCallback(async () => {
    setIsCapturing(true);
    try {
      const res = await fetch('/api/computer/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ monitor: 0 })
      });
      if (res.ok) {
        const data = await res.json();
        onScreenStateChange({
          screenshot_url: data.screenshot_url || null,
          capture_id: data.capture_id,
          image_width: data.image_width,
          image_height: data.image_height,
          screen_width: data.screen_width,
          screen_height: data.screen_height,
          cursor_x: data.cursor_x,
          cursor_y: data.cursor_y,
          active_window: data.active_window,
          display_available: data.display_available,
          error: data.error,
          error_code: data.error_code,
          repairable: data.repairable,
          updated_at: new Date().toLocaleTimeString()
        });
      }
    } catch (e: any) {
      onScreenStateChange({
        screenshot_url: screenState?.screenshot_url || null,
        display_available: false,
        error_code: 'capture_failed',
        repairable: true,
        error: e?.message || 'Preview request failed'
      });
    } finally {
      setIsCapturing(false);
    }
  }, [onScreenStateChange, screenState?.screenshot_url]);

  const handleRepair = useCallback(async () => {
    setIsRepairing(true);
    setRepairResult(null);
    try {
      const res = await fetch('/api/computer/repair', { method: 'POST' });
      if (res.ok) {
        const data: ComputerRepairResult = await res.json();
        setRepairResult(data);
        if (data.capabilities) {
          setCaps(data.capabilities);
          setCfg(data.capabilities.config);
        }
        if (data.preview && data.preview.success) {
          onScreenStateChange({
            screenshot_url: data.preview.screenshot_url || null,
            capture_id: data.preview.capture_id,
            image_width: data.preview.image_width,
            image_height: data.preview.image_height,
            screen_width: data.preview.screen_width,
            screen_height: data.preview.screen_height,
            cursor_x: data.preview.cursor_x,
            cursor_y: data.preview.cursor_y,
            active_window: data.preview.active_window,
            display_available: true,
            updated_at: new Date().toLocaleTimeString()
          });
        }
      }
    } catch (e: any) {
      setRepairResult({
        success: false,
        fixed: false,
        steps: [{ step: 'network', ok: false, detail: e?.message || 'Repair request failed' }],
        diagnosis: {
          ok: false,
          display_available: false,
          os: caps?.os || '',
          checks: [],
          can_auto_repair: true,
          summary: ''
        },
        capabilities: caps as ComputerCapabilities
      });
    } finally {
      setIsRepairing(false);
    }
  }, [caps, onScreenStateChange]);

  const updateQuickConfig = useCallback(async (patch: Partial<ComputerControlConfig>) => {
    try {
      const res = await fetch('/api/computer/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch)
      });
      if (res.ok) {
        const updated = await res.json();
        setCfg(updated);
      }
    } catch {}
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    fetch('/api/computer/capabilities')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          setCaps(d);
          if (d.config) setCfg(d.config);
        }
      })
      .catch(() => {});
    if (!screenState) {
      capturePreview();
    }
  }, [isOpen, screenState, capturePreview]);

  useEffect(() => {
    if (!isOpen || !autoRefresh || isStreaming) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) {
        capturePreview();
      }
    }, 3000);
    return () => window.clearInterval(timer);
  }, [isOpen, autoRefresh, isStreaming, capturePreview]);

  if (!isOpen) return null;

  const marker = screenState?.marker;
  const imgW = screenState?.image_width || 1280;
  const imgH = screenState?.image_height || 720;
  const agentCurX = screenState?.agent_cursor_x ?? marker?.x;
  const agentCurY = screenState?.agent_cursor_y ?? marker?.y;

  const isTrueHeadless = screenState?.display_available === false && screenState?.error_code === 'display_unavailable';
  const isAmsiBlocked = screenState?.error_code === 'amsi_blocked';
  const hasRecoverableError = Boolean(screenState?.error) && !isTrueHeadless;

  const modeMeta: Record<ComputerExecutionMode, {
    label: string;
    badge: string;
    tone: 'amber' | 'emerald' | 'sky';
    tip: string;
    detail: string;
    boxClass: string;
    btnActiveClass: string;
    icon: React.ReactNode;
  }> = {
    confirm: {
      label: t('computer_mode_confirm', '確認'),
      badge: t('computer_mode_confirm_badge', '推薦'),
      tone: 'amber',
      tip: t('computer_mode_confirm_tip', '只讀截圖與系統檢視自動執行；任何會移動滑鼠、輸入文字、開啟程式或修改檔案的動作，都會先於畫面標記目標並顯示懸浮確認列等待你核准。'),
      detail: t('computer_mode_confirm_desc', '最安全：唯讀檢視自動執行，每次操控動作前都會跳出預覽與桌面懸浮確認列（不會關閉主視窗），核准後才執行。'),
      boxClass: 'bg-amber-500/[0.08] border-amber-500/25 text-amber-100/90',
      btnActiveClass: 'bg-amber-500/15 text-amber-200 border-amber-500/40',
      icon: <ShieldCheck className="w-3 h-3 shrink-0" />
    },
    auto: {
      label: t('computer_mode_auto', '自動'),
      badge: t('computer_mode_auto_badge', '高效'),
      tone: 'emerald',
      tip: t('computer_mode_auto_tip', '一般滑鼠點擊、打字、視窗切換與開啟程式會由 Agent 自主連續執行；唯有刪除檔案、強制結束程序、毀滅性指令或鎖定螢幕等高風險動作才會暫停請求確認。'),
      detail: t('computer_mode_auto_desc', '最流暢：一般操作由 Agent 自主連續執行並即時播放協作動畫；遇到刪除檔案、強制終止程序等高風險操作仍會暫停詢問。'),
      boxClass: 'bg-emerald-500/[0.08] border-emerald-500/25 text-emerald-100/90',
      btnActiveClass: 'bg-emerald-500/15 text-emerald-200 border-emerald-500/40',
      icon: <Zap className="w-3 h-3 shrink-0" />
    },
    observe: {
      label: t('computer_mode_observe', '觀察'),
      badge: t('computer_mode_observe_badge', '唯讀'),
      tone: 'sky',
      tip: t('computer_mode_observe_tip', '嚴格禁止任何會改變電腦狀態的操作（包含點擊、鍵盤輸入、啟動程式與修改檔案）。AI 僅能截圖、查看視窗與系統狀態，並為你提供操作指引。'),
      detail: t('computer_mode_observe_desc', '純檢視：只允許截圖、讀取視窗／UI 與系統狀態，完全禁止點擊、打字或修改任何檔案，適合教學引導或安全稽核。'),
      boxClass: 'bg-sky-500/[0.08] border-sky-500/25 text-sky-100/90',
      btnActiveClass: 'bg-sky-500/15 text-sky-200 border-sky-500/40',
      icon: <Eye className="w-3 h-3 shrink-0" />
    }
  };

  return (
    <>
      <aside className="fixed inset-y-0 right-0 sm:relative z-40 w-80 lg:w-96 bg-[#0B0B0D] border-l border-white/[0.08] flex flex-col shrink-0 animate-slide-left">
        {/* Header */}
        <div className="h-12 px-3.5 flex items-center justify-between border-b border-white/[0.07] shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <Monitor className={`w-4 h-4 shrink-0 ${isStreaming ? 'text-cyan-400 animate-pulse' : 'text-violet-400'}`} />
            <span className="text-[13px] font-semibold text-zinc-100 truncate">
              {t('computer_monitor_title', '即時桌面監看')}
            </span>
            {isStreaming && (
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
            )}
          </div>

          <div className="flex items-center gap-1">
            <Tooltip
              title={t('computer_auto_refresh_title', '自動更新桌面預覽')}
              badge="3s"
              badgeTone={autoRefresh ? 'emerald' : 'zinc'}
              placement="bottom"
              content={t(
                'computer_auto_refresh_desc',
                '開啟後，當 Agent 待機且分頁在前景時，會每 3 秒自動重新擷取桌面畫面；Agent 執行操控期間會直接推送即時截圖並暫停定時輪詢，避免重複擷取耗費效能。'
              )}
            >
              <button
                type="button"
                onClick={() => setAutoRefresh((v) => !v)}
                className={`px-2 py-1 rounded-md text-[11px] font-medium border transition-colors flex items-center gap-1 ${
                  autoRefresh
                    ? 'bg-emerald-500/15 text-emerald-200 border-emerald-500/35'
                    : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] border-transparent'
                }`}
              >
                {autoRefresh && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />}
                <span>{t('computer_auto_refresh_short', '自動更新')}</span>
              </button>
            </Tooltip>

            <Tooltip
              title={t('computer_capture_now', '立即截圖')}
              placement="bottom"
              content={t('computer_capture_now_tip', '馬上擷取一張最新桌面畫面並更新滑鼠座標與作用中視窗資訊。')}
            >
              <button
                type="button"
                onClick={capturePreview}
                disabled={isCapturing}
                className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors disabled:opacity-50"
              >
                <Camera className={`w-3.5 h-3.5 ${isCapturing ? 'animate-pulse text-violet-400' : ''}`} />
              </button>
            </Tooltip>

            <Tooltip
              title={t('computer_security_settings', '安全與權限設定')}
              placement="bottom"
              content={t('computer_security_settings_tip', '開啟「設定 → 外網與操控安全」調整全域開關、步驟上限、協作滑鼠與一鍵環境診斷。')}
            >
              <button
                type="button"
                onClick={onOpenSecuritySettings}
                className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
              >
                <Settings2 className="w-3.5 h-3.5" />
              </button>
            </Tooltip>

            <Tooltip
              title={t('close', '關閉')}
              placement="bottom"
              content={t('computer_monitor_close_tip', '收合右側桌面監看面板（不影響背景操控任務）。')}
            >
              <button
                type="button"
                onClick={onClose}
                className="p-1.5 rounded-md text-zinc-500 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </Tooltip>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-3">
          {/* Emergency Stop CTA */}
          <Tooltip
            title={t('computer_emergency_stop', '緊急停止所有操控')}
            badge="E-Stop"
            badgeTone="rose"
            placement="left"
            className="flex w-full"
            content={t('computer_emergency_stop_tip', '立即終止所有進行中的電腦操控回合、取消待核准動作並關閉螢幕光暈動畫。')}
          >
            <button
              type="button"
              onClick={onEmergencyStop}
              className={`w-full py-2 px-3 rounded-xl font-semibold text-xs flex items-center justify-center gap-2 border transition-all ${
                isStreaming
                  ? 'bg-rose-500/20 hover:bg-rose-500/30 border-rose-500/45 text-rose-200 shadow-[0_0_16px_rgba(244,63,94,0.2)] animate-pulse'
                  : 'bg-[#141418] hover:bg-rose-500/15 border-white/[0.09] hover:border-rose-500/35 text-zinc-300 hover:text-rose-200'
              }`}
            >
              <OctagonAlert className="w-4 h-4 text-rose-400 shrink-0" />
              <span>{t('computer_emergency_stop', '緊急停止所有操控')}</span>
            </button>
          </Tooltip>

          {/* Safety Execution Mode Switcher + Always-Visible Explanation */}
          <div className="p-2.5 rounded-xl bg-[#121216] border border-white/[0.07] space-y-2">
            <div className="flex items-center justify-between text-[11px] text-zinc-400">
              <span>{t('computer_exec_mode_label', '操控安全模式')}</span>
              <Tooltip
                title={t('computer_failsafe_title', '左上角實體緊急停止')}
                badge="(0, 0)"
                badgeTone="rose"
                placement="left"
                content={t('computer_failsafe_hint', '提示：隨時將實體滑鼠移至螢幕最左上角 (0, 0) 即可立即強制中止自動化。')}
              >
                <span className="text-[10px] text-zinc-500 hover:text-zinc-300 font-mono cursor-help underline decoration-dotted underline-offset-2">
                  Failsafe: (0,0)
                </span>
              </Tooltip>
            </div>

            <div className="grid grid-cols-3 gap-1">
              {(['confirm', 'auto', 'observe'] as ComputerExecutionMode[]).map((m) => {
                const info = modeMeta[m];
                const active = executionMode === m;
                return (
                  <Tooltip
                    key={m}
                    title={info.label}
                    badge={info.badge}
                    badgeTone={info.tone}
                    placement="top"
                    className="flex w-full"
                    content={info.tip}
                  >
                    <button
                      type="button"
                      onClick={() => onExecutionModeChange(m)}
                      className={`w-full py-1.5 px-2 rounded-lg text-[11px] font-medium flex items-center justify-center gap-1 border transition-colors ${
                        active
                          ? info.btnActiveClass
                          : 'bg-[#18181D] text-zinc-400 hover:text-zinc-200 border-transparent'
                      }`}
                    >
                      {info.icon}
                      <span>{info.label}</span>
                    </button>
                  </Tooltip>
                );
              })}
            </div>

            {/* Active Mode Inline Explanation Box */}
            <div className={`px-2.5 py-2 rounded-lg border text-[11px] leading-relaxed flex items-start gap-2 ${modeMeta[executionMode].boxClass}`}>
              <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 opacity-80" />
              <div className="min-w-0 flex-1 space-y-1">
                <div>{modeMeta[executionMode].detail}</div>
                <button
                  type="button"
                  onClick={() => setShowModeCompare((v) => !v)}
                  className="inline-flex items-center gap-1 text-[10px] font-medium text-zinc-300/80 hover:text-white transition-colors"
                >
                  <span>{showModeCompare ? t('computer_hide_mode_compare', '收合三模式說明') : t('computer_show_mode_compare', '查看三種模式比較')}</span>
                  {showModeCompare ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                </button>
              </div>
            </div>

            {showModeCompare && (
              <div className="space-y-1.5 pt-0.5 animate-in fade-in duration-150">
                {(['confirm', 'auto', 'observe'] as ComputerExecutionMode[]).map((m) => (
                  <div
                    key={m}
                    onClick={() => onExecutionModeChange(m)}
                    className={`p-2 rounded-lg border text-[10px] leading-relaxed cursor-pointer transition-colors ${
                      executionMode === m
                        ? modeMeta[m].boxClass
                        : 'bg-[#17171C] border-white/[0.06] text-zinc-400 hover:border-white/[0.15]'
                    }`}
                  >
                    <div className="flex items-center justify-between font-semibold mb-0.5">
                      <span className="flex items-center gap-1">
                        {modeMeta[m].icon}
                        <span>{modeMeta[m].label}</span>
                      </span>
                      <span className="opacity-75">{modeMeta[m].badge}</span>
                    </div>
                    <p className="opacity-90">{modeMeta[m].detail}</p>
                  </div>
                ))}
              </div>
            )}

            {/* Quick Collaboration Feature Toggles */}
            {cfg && (
              <div className="grid grid-cols-2 gap-1 pt-1 border-t border-white/[0.06]">
                <Tooltip
                  title={t('computer_coop_cursor_label', '獨立協作滑鼠')}
                  badge={cfg.virtual_cursor_coop !== false ? 'ON' : 'OFF'}
                  badgeTone={cfg.virtual_cursor_coop !== false ? 'violet' : 'zinc'}
                  placement="top"
                  className="flex w-full"
                  content={t('computer_coop_cursor_tip', 'Agent 使用專屬的紫色虛擬游標（✦ Aether）滑動點擊，並在每次操作後自動將實體滑鼠歸還給你原本的位置，避免搶滑鼠。')}
                >
                  <button
                    type="button"
                    onClick={() => updateQuickConfig({ virtual_cursor_coop: !(cfg.virtual_cursor_coop !== false) })}
                    className={`w-full py-1 px-2 rounded-md text-[10px] font-medium flex items-center justify-center gap-1 border transition-colors ${
                      cfg.virtual_cursor_coop !== false
                        ? 'bg-violet-500/15 text-violet-200 border-violet-500/35'
                        : 'bg-[#18181D] text-zinc-500 border-transparent hover:text-zinc-300'
                    }`}
                  >
                    <MousePointer2 className="w-3 h-3 shrink-0" />
                    <span className="truncate">{t('computer_coop_cursor_short', '協作滑鼠')}</span>
                  </button>
                </Tooltip>

                <Tooltip
                  title={t('computer_overlay_anim_label', '全螢幕操控動畫')}
                  badge={cfg.screen_overlay_animation !== false ? 'ON' : 'OFF'}
                  badgeTone={cfg.screen_overlay_animation !== false ? 'violet' : 'zinc'}
                  placement="top"
                  className="flex w-full"
                  content={t('computer_overlay_anim_tip', '操控時在全螢幕邊緣顯示流動光暈、掃描線、點擊波紋與按鍵提示膠囊（完全穿透滑鼠且自動從 AI 截圖中隱藏）。')}
                >
                  <button
                    type="button"
                    onClick={() => updateQuickConfig({ screen_overlay_animation: !(cfg.screen_overlay_animation !== false) })}
                    className={`w-full py-1 px-2 rounded-md text-[10px] font-medium flex items-center justify-center gap-1 border transition-colors ${
                      cfg.screen_overlay_animation !== false
                        ? 'bg-cyan-500/15 text-cyan-200 border-cyan-500/35'
                        : 'bg-[#18181D] text-zinc-500 border-transparent hover:text-zinc-300'
                    }`}
                  >
                    <Sparkles className="w-3 h-3 shrink-0" />
                    <span className="truncate">{t('computer_overlay_anim_short', '螢幕動畫')}</span>
                  </button>
                </Tooltip>
              </div>
            )}
          </div>

          {/* Live Desktop Viewport */}
          <div className={`rounded-xl bg-[#121216] border overflow-hidden transition-all ${
            isStreaming ? 'border-cyan-400/50 computer-active-frame' : 'border-white/[0.08]'
          }`}>
            <div className="px-2.5 py-1.5 border-b border-white/[0.06] flex items-center justify-between text-[11px] text-zinc-400 gap-1">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className="font-mono truncate">
                  {screenState?.screen_width && screenState?.screen_height
                    ? `${screenState.screen_width}×${screenState.screen_height}`
                    : t('computer_screen_preview', '螢幕畫面')}
                </span>
                {autoRefresh && (
                  <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/25 text-[9px] whitespace-nowrap shrink-0">
                    {isStreaming
                      ? t('computer_auto_refresh_paused_live', '即時同步中')
                      : t('computer_auto_refresh_active', '每 3 秒更新')}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {screenState?.updated_at && (
                  <span className="text-[10px] text-zinc-500 font-mono">{screenState.updated_at}</span>
                )}
                {screenState?.screenshot_url && (
                  <Tooltip title={t('computer_zoom_in', '放大檢視')} placement="left" content={t('computer_zoom_in_tip', '以全螢幕燈箱檢視桌面截圖細節。')}>
                    <button
                      type="button"
                      onClick={() => setIsLightboxOpen(true)}
                      className="p-1 rounded hover:bg-white/[0.07] text-zinc-400 hover:text-white"
                    >
                      <Maximize2 className="w-3 h-3" />
                    </button>
                  </Tooltip>
                )}
              </div>
            </div>

            {screenState?.screenshot_url ? (
              <div
                onClick={() => setIsLightboxOpen(true)}
                className="relative bg-black cursor-zoom-in group overflow-hidden"
              >
                <img
                  src={screenState.screenshot_url}
                  alt="Desktop Screenshot"
                  className="w-full h-auto block object-contain"
                />
                {isStreaming && (
                  <div className="absolute top-2 left-2 px-2 py-0.5 rounded-full bg-[#0B0B10]/85 border border-cyan-400/50 text-[10px] font-semibold text-cyan-200 flex items-center gap-1.5 backdrop-blur-sm pointer-events-none">
                    <Sparkles className="w-3 h-3 text-cyan-300 animate-pulse" />
                    <span>{t('computer_collab_active_badge', 'Aether 協作操控中')}</span>
                  </div>
                )}
                {(marker || (agentCurX !== null && agentCurX !== undefined && agentCurY !== null && agentCurY !== undefined)) && (
                  <svg
                    viewBox={`0 0 ${imgW} ${imgH}`}
                    className="absolute inset-0 w-full h-full pointer-events-none"
                  >
                    {marker && marker.x !== undefined && marker.y !== undefined && (
                      <>
                        <circle
                          cx={marker.x}
                          cy={marker.y}
                          r={16}
                          fill="rgba(34,211,238,0.18)"
                          stroke="#22d3ee"
                          strokeWidth={3}
                          className="animate-cursor-ripple"
                        />
                        <circle cx={marker.x} cy={marker.y} r={5} fill="#f43f5e" />
                        {marker.to_x !== undefined && marker.to_y !== undefined && (
                          <>
                            <line
                              x1={marker.x}
                              y1={marker.y}
                              x2={marker.to_x}
                              y2={marker.to_y}
                              stroke="#22d3ee"
                              strokeWidth={3}
                              strokeDasharray="6 4"
                            />
                            <circle
                              cx={marker.to_x}
                              cy={marker.to_y}
                              r={9}
                              fill="rgba(16,185,129,0.28)"
                              stroke="#34d399"
                              strokeWidth={2.5}
                            />
                          </>
                        )}
                      </>
                    )}
                    {agentCurX !== null && agentCurX !== undefined && agentCurY !== null && agentCurY !== undefined && (
                      <g transform={`translate(${agentCurX}, ${agentCurY})`}>
                        <polygon
                          points="0,0 0,28 8,21 15,34 20,31 13,18 24,17"
                          fill="#7c3aed"
                          stroke="#22d3ee"
                          strokeWidth="2.5"
                        />
                        <rect x="22" y="20" width="94" height="22" rx="6" fill="#0d0d12" stroke="#8b5cf6" strokeWidth="1.5" />
                        <text x="30" y="35" fill="#f4f4f5" fontSize="13" fontWeight="bold" fontFamily="sans-serif">
                          ✦ Aether
                        </text>
                      </g>
                    )}
                  </svg>
                )}
              </div>
            ) : (
              <div className="p-4 text-center space-y-2.5">
                {hasRecoverableError || isAmsiBlocked ? (
                  <>
                    <AlertTriangle className="w-6 h-6 text-amber-400 mx-auto" />
                    <p className="text-xs text-amber-200 font-semibold">
                      {isAmsiBlocked
                        ? t('computer_amsi_blocked_title', '偵測到 Windows Defender (AMSI) 攔截舊版腳本')
                        : t('computer_capture_error_title', '畫面擷取異常（可嘗試一鍵修復）')}
                    </p>
                    <p className="text-[11px] text-zinc-400 leading-relaxed break-words text-left bg-black/35 p-2 rounded-lg border border-white/[0.06] max-h-28 overflow-y-auto">
                      {isAmsiBlocked
                        ? t('computer_amsi_blocked_desc', '新版已改用純 Python Win32/GDI 原生截圖引擎（完全不依賴 PowerShell），點擊下方「一鍵修復」即可安裝加速套件並立即恢復畫面預覽。')
                        : screenState?.error}
                    </p>
                    <div className="flex items-center justify-center gap-2">
                      <button
                        type="button"
                        onClick={handleRepair}
                        disabled={isRepairing}
                        className="px-3 py-1.5 rounded-lg bg-violet-500/25 hover:bg-violet-500/35 border border-violet-500/45 text-xs font-semibold text-violet-100 inline-flex items-center gap-1.5 transition-colors disabled:opacity-50"
                      >
                        {isRepairing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wrench className="w-3.5 h-3.5" />}
                        <span>{isRepairing ? t('computer_repairing', '修復中...') : t('computer_one_click_repair', '一鍵修復')}</span>
                      </button>
                      <button
                        type="button"
                        onClick={capturePreview}
                        disabled={isCapturing}
                        className="px-2.5 py-1.5 rounded-lg bg-white/[0.07] hover:bg-white/[0.12] text-xs text-zinc-200 inline-flex items-center gap-1 transition-colors"
                      >
                        <RefreshCw className={`w-3 h-3 ${isCapturing ? 'animate-spin' : ''}`} />
                        <span>{t('retry', '重試')}</span>
                      </button>
                    </div>
                  </>
                ) : isTrueHeadless ? (
                  <>
                    <AlertTriangle className="w-6 h-6 text-amber-400/80 mx-auto" />
                    <p className="text-xs text-zinc-200 font-medium">
                      {t('computer_no_display', '目前為無頭 / 無桌面顯示器環境')}
                    </p>
                    <p className="text-[11px] text-zinc-400 leading-relaxed">
                      {screenState?.error || t('computer_headless_desc', '仍可使用 host_shell、host_file、process_manage 與 system_control 操控整台主機。')}
                    </p>
                    <button
                      type="button"
                      onClick={handleRepair}
                      disabled={isRepairing}
                      className="px-3 py-1.5 rounded-lg bg-violet-500/20 hover:bg-violet-500/30 border border-violet-500/40 text-xs font-medium text-violet-100 inline-flex items-center gap-1.5 transition-colors disabled:opacity-50"
                    >
                      {isRepairing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wrench className="w-3.5 h-3.5" />}
                      <span>{isRepairing ? t('computer_repairing', '檢測修復中...') : t('computer_one_click_repair', '一鍵檢測修復')}</span>
                    </button>
                  </>
                ) : (
                  <>
                    <Monitor className="w-6 h-6 text-zinc-500 mx-auto" />
                    <p className="text-xs text-zinc-400">
                      {t('computer_no_screenshot_yet', '點擊上方相機圖示擷取目前桌面畫面')}
                    </p>
                    <button
                      type="button"
                      onClick={capturePreview}
                      disabled={isCapturing}
                      className="px-3 py-1.5 rounded-lg bg-white/[0.08] hover:bg-white/[0.12] text-xs text-zinc-200 inline-flex items-center gap-1.5 transition-colors"
                    >
                      <RefreshCw className={`w-3 h-3 ${isCapturing ? 'animate-spin' : ''}`} />
                      <span>{t('computer_capture_now', '立即截圖')}</span>
                    </button>
                  </>
                )}

                {repairResult && repairResult.steps && repairResult.steps.length > 0 && (
                  <div className="mt-2 p-2 rounded-lg bg-black/45 border border-white/[0.08] text-left space-y-1 text-[10px]">
                    {repairResult.steps.map((s, idx) => (
                      <div key={idx} className={`flex items-start gap-1.5 ${s.ok ? 'text-emerald-300' : 'text-amber-300'}`}>
                        {s.ok ? <CheckCircle2 className="w-3 h-3 shrink-0 mt-0.5" /> : <AlertTriangle className="w-3 h-3 shrink-0 mt-0.5" />}
                        <span className="break-words">{s.detail}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Host Telemetry */}
          <div className="p-2.5 rounded-xl bg-[#121216] border border-white/[0.07] space-y-1.5 text-[11px]">
            <div className="flex items-center justify-between text-zinc-400 gap-2">
              <span className="flex items-center gap-1.5 shrink-0">
                <AppWindow className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                <span>{t('computer_active_window', '作用中視窗')}</span>
              </span>
              <Tooltip
                content={screenState?.active_window?.title || t('computer_no_active_window', '尚未偵測到作用中視窗')}
                placement="left"
                disabled={!screenState?.active_window?.title}
              >
                <span className="text-zinc-200 font-mono truncate max-w-[165px]">
                  {screenState?.active_window?.title || '—'}
                </span>
              </Tooltip>
            </div>
            <div className="flex items-center justify-between text-zinc-400">
              <span className="flex items-center gap-1.5">
                <MousePointer2 className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                <span>{t('computer_cursor_pos', '實體滑鼠座標')}</span>
              </span>
              <span className="text-zinc-300 font-mono">
                {screenState?.cursor_x !== null && screenState?.cursor_x !== undefined
                  ? `(${screenState.cursor_x}, ${screenState.cursor_y})`
                  : '—'}
              </span>
            </div>
            {agentCurX !== null && agentCurX !== undefined && agentCurY !== null && agentCurY !== undefined && (
              <div className="flex items-center justify-between text-zinc-400">
                <span className="flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-violet-400 shrink-0" />
                  <span>{t('computer_agent_cursor_pos', 'Aether 游標')}</span>
                </span>
                <span className="text-violet-300 font-mono">
                  ({Math.round(agentCurX)}, {Math.round(agentCurY)})
                </span>
              </div>
            )}
            {caps && (
              <div className="flex items-center justify-between text-zinc-400">
                <span>{t('computer_host_os', '主機系統')}</span>
                <span className="text-zinc-300 font-mono truncate max-w-[165px]">
                  {caps.os} · {caps.username}
                </span>
              </div>
            )}
          </div>

          {/* Recent Computer Actions */}
          <div className="space-y-1.5">
            <div className="text-[11px] font-medium text-zinc-500 px-1">
              {t('computer_recent_actions', '近期操控紀錄')} ({recentActions.length})
            </div>
            {recentActions.length === 0 ? (
              <div className="p-3 rounded-xl bg-[#121216] border border-white/[0.06] text-[11px] text-zinc-500 text-center">
                {t('computer_no_actions_yet', '尚無電腦操控紀錄')}
              </div>
            ) : (
              <div className="space-y-1 max-h-56 overflow-y-auto pr-0.5">
                {recentActions.slice(-15).reverse().map((act, idx) => (
                  <div
                    key={act.id || idx}
                    className="px-2.5 py-1.5 rounded-lg bg-[#121216] border border-white/[0.06] text-[11px] flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0 flex items-center gap-1.5">
                      {act.success === false ? (
                        <XCircle className="w-3 h-3 text-rose-400 shrink-0" />
                      ) : act.success ? (
                        <CheckCircle2 className="w-3 h-3 text-emerald-400 shrink-0" />
                      ) : (
                        <RefreshCw className="w-3 h-3 text-zinc-400 animate-spin shrink-0" />
                      )}
                      <span className="font-mono text-zinc-200 truncate">{act.name}</span>
                    </div>
                    <span className="text-[10px] font-mono text-zinc-500 truncate max-w-[110px]">
                      {act.args?.action || act.args?.command || act.args?.path || ''}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* Lightbox Modal */}
      {isLightboxOpen && screenState?.screenshot_url && (
        <div
          onClick={() => setIsLightboxOpen(false)}
          className="fixed inset-0 z-50 bg-black/85 backdrop-blur-sm flex items-center justify-center p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative max-w-6xl max-h-[92vh] rounded-xl overflow-hidden border border-white/15 bg-[#09090B]"
          >
            <button
              type="button"
              onClick={() => setIsLightboxOpen(false)}
              className="absolute top-3 right-3 z-10 p-2 rounded-lg bg-black/70 hover:bg-black text-white border border-white/15"
            >
              <X className="w-4 h-4" />
            </button>
            <img
              src={screenState.screenshot_url}
              alt="Full Desktop Preview"
              className="max-w-full max-h-[90vh] object-contain"
            />
          </div>
        </div>
      )}
    </>
  );
};

export default ComputerMonitorPanel;
