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
  XCircle
} from 'lucide-react';
import {
  ComputerCapabilities,
  ComputerExecutionMode,
  ComputerScreenState,
  ToolCall
} from '../types';
import { useI18n } from '../i18n/I18nContext';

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
          updated_at: new Date().toLocaleTimeString()
        });
      }
    } catch (e: any) {
      onScreenStateChange({
        screenshot_url: screenState?.screenshot_url || null,
        display_available: false,
        error: e?.message || 'Preview request failed'
      });
    } finally {
      setIsCapturing(false);
    }
  }, [onScreenStateChange, screenState?.screenshot_url]);

  useEffect(() => {
    if (!isOpen) return;
    fetch('/api/computer/capabilities')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setCaps(d);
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

  return (
    <>
      <aside className="fixed inset-y-0 right-0 sm:relative z-40 w-80 lg:w-96 bg-[#0B0B0D] border-l border-white/[0.08] flex flex-col shrink-0 animate-slide-left">
        {/* Header */}
        <div className="h-12 px-3.5 flex items-center justify-between border-b border-white/[0.07] shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <Monitor className="w-4 h-4 text-violet-400 shrink-0" />
            <span className="text-[13px] font-semibold text-zinc-100 truncate">
              {t('computer_monitor_title', '即時桌面監看')}
            </span>
            {isStreaming && (
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse shrink-0" />
            )}
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setAutoRefresh((v) => !v)}
              className={`px-2 py-1 rounded-md text-[11px] font-medium border transition-colors ${
                autoRefresh
                  ? 'bg-violet-500/15 text-violet-300 border-violet-500/30'
                  : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] border-transparent'
              }`}
              title={t('computer_auto_refresh', '每 3 秒自動截圖')}
            >
              {t('computer_auto_refresh_short', '自動更新')}
            </button>
            <button
              type="button"
              onClick={capturePreview}
              disabled={isCapturing}
              className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
              title={t('computer_capture_now', '立即截圖')}
            >
              <Camera className={`w-3.5 h-3.5 ${isCapturing ? 'animate-pulse text-violet-400' : ''}`} />
            </button>
            <button
              type="button"
              onClick={onOpenSecuritySettings}
              className="p-1.5 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
              title={t('computer_security_settings', '安全與權限設定')}
            >
              <Settings2 className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-md text-zinc-500 hover:text-zinc-100 hover:bg-white/[0.06] transition-colors"
              title={t('close', '關閉')}
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-3">
          {/* Emergency Stop CTA */}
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

          {/* Safety Execution Mode Switcher */}
          <div className="p-2.5 rounded-xl bg-[#121216] border border-white/[0.07] space-y-2">
            <div className="flex items-center justify-between text-[11px] text-zinc-400">
              <span>{t('computer_exec_mode_label', '操控安全模式')}</span>
              <span className="text-[10px] text-zinc-500 font-mono">Failsafe: (0,0)</span>
            </div>
            <div className="grid grid-cols-3 gap-1">
              <button
                type="button"
                onClick={() => onExecutionModeChange('confirm')}
                className={`py-1.5 px-2 rounded-lg text-[11px] font-medium flex items-center justify-center gap-1 border transition-colors ${
                  executionMode === 'confirm'
                    ? 'bg-amber-500/15 text-amber-200 border-amber-500/35'
                    : 'bg-[#18181D] text-zinc-400 hover:text-zinc-200 border-transparent'
                }`}
                title={t('computer_mode_confirm_tip', '每次變更操作前先呈現預覽並等待確認')}
              >
                <ShieldCheck className="w-3 h-3" />
                <span>{t('computer_mode_confirm', '確認')}</span>
              </button>
              <button
                type="button"
                onClick={() => onExecutionModeChange('auto')}
                className={`py-1.5 px-2 rounded-lg text-[11px] font-medium flex items-center justify-center gap-1 border transition-colors ${
                  executionMode === 'auto'
                    ? 'bg-emerald-500/15 text-emerald-200 border-emerald-500/35'
                    : 'bg-[#18181D] text-zinc-400 hover:text-zinc-200 border-transparent'
                }`}
                title={t('computer_mode_auto_tip', '自動執行一般操作，高風險指令仍需確認')}
              >
                <Zap className="w-3 h-3" />
                <span>{t('computer_mode_auto', '自動')}</span>
              </button>
              <button
                type="button"
                onClick={() => onExecutionModeChange('observe')}
                className={`py-1.5 px-2 rounded-lg text-[11px] font-medium flex items-center justify-center gap-1 border transition-colors ${
                  executionMode === 'observe'
                    ? 'bg-sky-500/15 text-sky-200 border-sky-500/35'
                    : 'bg-[#18181D] text-zinc-400 hover:text-zinc-200 border-transparent'
                }`}
                title={t('computer_mode_observe_tip', '僅允許唯讀截圖與系統檢視，禁止任何操作')}
              >
                <Eye className="w-3 h-3" />
                <span>{t('computer_mode_observe', '觀察')}</span>
              </button>
            </div>
            <p className="text-[10px] text-zinc-500 leading-relaxed">
              {t('computer_failsafe_hint', '提示：將實體滑鼠移至螢幕最左上角 (0,0) 可隨時強制中止自動化。')}
            </p>
          </div>

          {/* Live Desktop Viewport */}
          <div className="rounded-xl bg-[#121216] border border-white/[0.08] overflow-hidden">
            <div className="px-2.5 py-1.5 border-b border-white/[0.06] flex items-center justify-between text-[11px] text-zinc-400">
              <span className="font-mono">
                {screenState?.screen_width && screenState?.screen_height
                  ? `${screenState.screen_width}×${screenState.screen_height}`
                  : t('computer_screen_preview', '螢幕畫面')}
              </span>
              <div className="flex items-center gap-1.5">
                {screenState?.updated_at && (
                  <span className="text-[10px] text-zinc-500 font-mono">{screenState.updated_at}</span>
                )}
                {screenState?.screenshot_url && (
                  <button
                    type="button"
                    onClick={() => setIsLightboxOpen(true)}
                    className="p-1 rounded hover:bg-white/[0.07] text-zinc-400 hover:text-white"
                    title={t('computer_zoom_in', '放大檢視')}
                  >
                    <Maximize2 className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>

            {screenState?.screenshot_url ? (
              <div
                onClick={() => setIsLightboxOpen(true)}
                className="relative bg-black cursor-zoom-in group"
              >
                <img
                  src={screenState.screenshot_url}
                  alt="Desktop Screenshot"
                  className="w-full h-auto block object-contain"
                />
                {marker && marker.x !== undefined && marker.y !== undefined && (
                  <svg
                    viewBox={`0 0 ${imgW} ${imgH}`}
                    className="absolute inset-0 w-full h-full pointer-events-none"
                  >
                    <circle
                      cx={marker.x}
                      cy={marker.y}
                      r={14}
                      fill="rgba(244,63,94,0.22)"
                      stroke="#fb7185"
                      strokeWidth={3}
                    />
                    <circle cx={marker.x} cy={marker.y} r={4} fill="#f43f5e" />
                    {marker.to_x !== undefined && marker.to_y !== undefined && (
                      <>
                        <line
                          x1={marker.x}
                          y1={marker.y}
                          x2={marker.to_x}
                          y2={marker.to_y}
                          stroke="#fb7185"
                          strokeWidth={3}
                          strokeDasharray="6 4"
                        />
                        <circle
                          cx={marker.to_x}
                          cy={marker.to_y}
                          r={8}
                          fill="rgba(16,185,129,0.25)"
                          stroke="#34d399"
                          strokeWidth={2.5}
                        />
                      </>
                    )}
                  </svg>
                )}
              </div>
            ) : (
              <div className="p-5 text-center space-y-2">
                {screenState?.display_available === false ? (
                  <>
                    <AlertTriangle className="w-6 h-6 text-amber-400/80 mx-auto" />
                    <p className="text-xs text-zinc-300 font-medium">
                      {t('computer_no_display', '目前為無頭 / 無桌面顯示器環境')}
                    </p>
                    <p className="text-[11px] text-zinc-500 leading-relaxed">
                      {screenState.error || t('computer_headless_desc', '仍可使用 host_shell、host_file、process_manage 與 system_control 操控整台主機。')}
                    </p>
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
              </div>
            )}
          </div>

          {/* Host Telemetry */}
          <div className="p-2.5 rounded-xl bg-[#121216] border border-white/[0.07] space-y-1.5 text-[11px]">
            <div className="flex items-center justify-between text-zinc-400">
              <span className="flex items-center gap-1.5">
                <AppWindow className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                <span>{t('computer_active_window', '作用中視窗')}</span>
              </span>
              <span className="text-zinc-200 font-mono truncate max-w-[165px]" title={screenState?.active_window?.title || ''}>
                {screenState?.active_window?.title || '—'}
              </span>
            </div>
            <div className="flex items-center justify-between text-zinc-400">
              <span className="flex items-center gap-1.5">
                <MousePointer2 className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                <span>{t('computer_cursor_pos', '滑鼠座標')}</span>
              </span>
              <span className="text-zinc-300 font-mono">
                {screenState?.cursor_x !== null && screenState?.cursor_x !== undefined
                  ? `(${screenState.cursor_x}, ${screenState.cursor_y})`
                  : '—'}
              </span>
            </div>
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
