import React, { useEffect, useState, useRef } from 'react';
import { Cpu, Download, ExternalLink, Loader2, RefreshCw, AlertTriangle, Sparkles, Terminal, X } from 'lucide-react';
import { useI18n } from '../i18n/I18nContext';

export interface OllamaModelChoice {
  name: string;
  label: string;
  size_gb: number;
}

export interface OllamaSetupState {
  status: 'checking' | 'running' | 'started' | 'starting' | 'not_installed' | 'remote' | 'disabled' | 'failed';
  base_url?: string;
  error?: string;
  download_url?: string;
  models?: string[];
  recommended?: OllamaModelChoice & { basis: 'gpu' | 'cpu'; memory_gb: number };
  choices?: OllamaModelChoice[];
}

export interface OllamaPullState {
  model: string;
  percent: number | null;
  status: string;
  error?: string;
}

interface OllamaSetupCardProps {
  setup: OllamaSetupState;
  pull: OllamaPullState | null;
  onRecheck: () => void;
  onPull: (model: string) => void;
  onOpenLogs?: () => void;
  onDismiss?: () => void;
}

export const OllamaSetupCard: React.FC<OllamaSetupCardProps> = ({
  setup,
  pull,
  onRecheck,
  onPull,
  onOpenLogs,
  onDismiss
}) => {
  const { t, currentLang } = useI18n();
  const pulling = Boolean(pull && !pull.error);
  const [liveLines, setLiveLines] = useState<string[]>([]);
  const logBoxRef = useRef<HTMLDivElement>(null);
  const lastRecheckAtRef = useRef<number>(0);

  const isBooting = setup.status === 'checking' || setup.status === 'starting';

  useEffect(() => {
    if (!isBooting) return;
    const ctrl = new AbortController();
    let active = true;
    let delayedTimer: number | null = null;
    setLiveLines([]);

    const triggerRecheck = () => {
      const now = Date.now();
      if (now - lastRecheckAtRef.current < 1800) return;
      lastRecheckAtRef.current = now;
      onRecheck();
    };

    (async () => {
      try {
        const res = await fetch(`/api/ollama/logs/stream?lang=${encodeURIComponent(currentLang)}`, { signal: ctrl.signal });
        if (!res.ok || !res.body) return;
        const reader = res.body.getReader();
        const dec = new TextDecoder('utf-8');
        let buf = '';
        let currentEvent = 'message';
        while (active) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          const lines = buf.split('\n');
          buf = lines.pop() || '';
          for (const raw of lines) {
            const trimmed = raw.trim();
            if (!trimmed) {
              currentEvent = 'message';
              continue;
            }
            if (trimmed.startsWith('event:')) {
              currentEvent = trimmed.slice(6).trim();
              continue;
            }
            if (!trimmed.startsWith('data:')) continue;
            try {
              const parsed = JSON.parse(trimmed.slice(5).trim());
              if (currentEvent === 'status') {
                if (parsed.running && !parsed.warming_up) {
                  triggerRecheck();
                }
              } else if (parsed.text) {
                setLiveLines((prev) => [...prev.slice(-30), parsed.text]);
                if (
                  parsed.key === 'warmup_done' ||
                  parsed.key === 'ready' ||
                  String(parsed.text).includes('預熱完成') ||
                  String(parsed.text).includes('已就緒於')
                ) {
                  if (delayedTimer) window.clearTimeout(delayedTimer);
                  delayedTimer = window.setTimeout(triggerRecheck, 400);
                }
              }
            } catch {}
          }
        }
      } catch {
        // aborted or disconnected
      }
    })();

    return () => {
      active = false;
      if (delayedTimer) window.clearTimeout(delayedTimer);
      ctrl.abort();
    };
  }, [isBooting, currentLang]);

  useEffect(() => {
    if (logBoxRef.current) {
      logBoxRef.current.scrollTop = logBoxRef.current.scrollHeight;
    }
  }, [liveLines]);

  if (isBooting) {
    return (
      <div className="bg-[#141416] border border-white/[0.09] rounded-xl p-3 space-y-2 animate-in fade-in">
        <div className="flex items-center justify-between gap-2 text-xs text-zinc-200">
          <div className="flex items-center gap-2 min-w-0">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-zinc-300 shrink-0" />
            <span className="font-medium truncate">{t('ollama_checking', '正在啟動本機 Ollama 引擎並預熱模型…')}</span>
          </div>
          <div className="flex items-center gap-1 shrink-0">
            {onOpenLogs && (
              <button
                type="button"
                onClick={onOpenLogs}
                className="px-2 py-0.5 rounded-md bg-white/[0.06] hover:bg-white/[0.12] text-[11px] font-mono text-zinc-300 flex items-center gap-1 transition-colors"
              >
                <Terminal className="w-3 h-3" />
                <span>{t('ollama_view_logs', '查看終端')}</span>
              </button>
            )}
            {onDismiss && (
              <button
                type="button"
                onClick={onDismiss}
                className="p-1 rounded-md text-zinc-500 hover:text-zinc-200 hover:bg-white/[0.08] transition-colors"
                title={t('close', '關閉')}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
        {liveLines.length > 0 && (
          <div
            ref={logBoxRef}
            className="rounded-lg bg-[#070709] border border-white/[0.07] px-2.5 py-2 font-mono text-[11px] text-zinc-400 max-h-24 overflow-y-auto space-y-0.5"
          >
            {liveLines.slice(-6).map((ln, idx) => (
              <div key={idx} className="truncate">
                {ln}
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (setup.status === 'not_installed') {
    return (
      <div className="bg-[#141416] border border-white/[0.09] rounded-xl p-4 animate-in fade-in zoom-in-95">
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-lg bg-[#1B1B1F] border border-white/[0.08] flex items-center justify-center shrink-0">
            <Cpu className="w-4 h-4 text-zinc-300" />
          </div>
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-medium text-zinc-100">{t('ollama_not_installed_title', '這台電腦還沒有安裝 Ollama')}</h3>
            <p className="text-xs text-zinc-400 mt-1 leading-relaxed">
              {t('ollama_not_installed_desc', 'Ollama 是在本機執行 AI 模型的免費程式。安裝完成後按「重新偵測」，Aether 會自動在背景啟動它。')}
            </p>
            <div className="flex flex-wrap gap-2 mt-3">
              <a
                href={setup.download_url || 'https://ollama.com/download'}
                target="_blank"
                rel="noopener noreferrer"
                className="px-3.5 py-1.5 rounded-lg glass-button-primary text-xs flex items-center gap-1.5"
              >
                <ExternalLink className="w-3.5 h-3.5" />
                {t('ollama_download_app', '下載 Ollama')}
              </a>
              <button type="button" onClick={onRecheck} className="px-3.5 py-1.5 rounded-lg glass-button text-xs font-medium flex items-center gap-1.5">
                <RefreshCw className="w-3.5 h-3.5" />
                {t('ollama_recheck', '重新偵測')}
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (setup.status === 'disabled') {
    return null;
  }

  if (setup.status === 'failed' || setup.status === 'remote') {
    return (
      <div className="bg-[#141416] border border-amber-400/30 rounded-xl p-4 animate-in fade-in">
        <div className="flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-medium text-zinc-100">{t('ollama_failed_title', 'Ollama 無法啟動')}</h3>
            {setup.error && (
              <p className="text-xs text-zinc-400 mt-1 whitespace-pre-wrap break-words leading-relaxed">{setup.error}</p>
            )}
            <div className="mt-3 flex items-center gap-2">
              <button type="button" onClick={onRecheck} className="px-3.5 py-1.5 rounded-lg glass-button text-xs font-medium flex items-center gap-1.5">
                <RefreshCw className="w-3.5 h-3.5" />
                {t('ollama_retry', '重試')}
              </button>
              {onOpenLogs && (
                <button type="button" onClick={onOpenLogs} className="px-3 py-1.5 rounded-lg glass-button text-xs font-mono text-zinc-300 flex items-center gap-1.5">
                  <Terminal className="w-3.5 h-3.5" />
                  <span>{t('ollama_view_logs', '查看啟動日誌')}</span>
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    );
  }

  const rec = setup.recommended;
  const others = (setup.choices || []).filter((c) => c.name !== rec?.name);
  const reason = rec
    ? rec.basis === 'gpu'
      ? t('ollama_reason_gpu', '依你的顯示卡記憶體（{gb} GB）挑選', { gb: rec.memory_gb })
      : t('ollama_reason_cpu', '沒有偵測到獨立顯示卡（系統記憶體 {gb} GB），選擇較小的模型', { gb: rec.memory_gb })
    : '';

  return (
    <div className="bg-[#141416] border border-white/[0.09] rounded-xl p-4 animate-in fade-in zoom-in-95">
      <div className="flex items-start gap-3">
        <div className="w-9 h-9 rounded-lg bg-[#1B1B1F] border border-white/[0.08] flex items-center justify-center shrink-0">
          <Sparkles className="w-4 h-4 text-zinc-300" />
        </div>
        <div className="min-w-0 flex-1">
          <h3 className="text-sm font-medium text-zinc-100">{t('ollama_no_models_title', 'Ollama 已就緒，下載一個模型就能開始對話')}</h3>
          {rec && <p className="text-xs text-zinc-400 mt-1">{reason}</p>}

          {pull && !pull.error ? (
            <div className="mt-3">
              <div className="flex items-center justify-between text-xs text-zinc-300 mb-1.5">
                <span className="flex items-center gap-1.5">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-zinc-300" />
                  {t('ollama_downloading', '正在下載 {model}…', { model: pull.model })}
                </span>
                <span className="font-mono">{pull.percent !== null ? `${pull.percent.toFixed(0)}%` : ''}</span>
              </div>
              <div className="h-1.5 rounded-full bg-white/[0.08] overflow-hidden">
                <div
                  className="h-full rounded-full bg-zinc-100 transition-[width] duration-300"
                  style={{ width: `${pull.percent ?? 4}%` }}
                />
              </div>
              <p className="text-[11px] text-zinc-500 mt-1 font-mono truncate">{pull.status}</p>
            </div>
          ) : (
            <>
              {pull?.error && (
                <p className="text-xs text-red-400 mt-2 whitespace-pre-wrap break-words">
                  {t('ollama_pull_failed', '下載失敗：{error}', { error: pull.error })}
                </p>
              )}
              <div className="flex flex-wrap gap-2 mt-3">
                {rec && (
                  <button
                    type="button"
                    disabled={pulling}
                    onClick={() => onPull(rec.name)}
                    className="px-3.5 py-1.5 rounded-lg glass-button-primary text-xs flex items-center gap-1.5"
                  >
                    <Download className="w-3.5 h-3.5" />
                    {t('ollama_download_model', '下載 {label}（{size} GB）', { label: rec.label, size: rec.size_gb })}
                    <span className="ml-1 px-1.5 py-0.5 rounded bg-black/10 text-[10px] font-medium">{t('ollama_recommended', '推薦')}</span>
                  </button>
                )}
              </div>
              {others.length > 0 && (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  <span className="text-[11px] text-zinc-500 mr-1">{t('ollama_other_models', '其他選擇')}</span>
                  {others.map((c) => (
                    <button
                      key={c.name}
                      type="button"
                      disabled={pulling}
                      onClick={() => onPull(c.name)}
                      className="px-2.5 py-1 rounded-md glass-button text-[11px]"
                    >
                      {c.label} · {c.size_gb} GB
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default OllamaSetupCard;
