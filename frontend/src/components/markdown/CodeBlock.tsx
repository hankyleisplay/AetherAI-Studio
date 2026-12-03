import { useI18n } from '../../i18n/I18nContext';
import React, { useState } from 'react';
import {
  Copy,
  Check,
  Download,
  ChevronDown,
  ChevronUp,
  Terminal,
  Sparkles
} from 'lucide-react';
import { highlightLine, normalizeLanguage } from './syntaxHighlighter';
import { MermaidRenderer } from './MermaidRenderer';
import { CanvasPreviewModal } from '../CanvasPreviewModal';
import { copyText } from '../../utils/clipboard';

const SHELL_LANGS = new Set([
  'powershell',
  'ps1',
  'pwsh',
  'bash',
  'sh',
  'shell',
  'zsh',
  'cmd',
  'bat',
  'batch',
  'dos',
  'console',
  'terminal'
]);

const PS_LANGS = new Set(['powershell', 'ps1', 'pwsh']);

function extractRunnableCommand(rawCode: string, langKey: string): string {
  const isPs = PS_LANGS.has(langKey);
  const rawLines = rawCode.replace(/\r\n/g, '\n').split('\n');
  const cleaned: string[] = [];

  for (const line of rawLines) {
    let trimmed = line.trim();
    if (!trimmed) continue;
    // Drop standalone comments when preparing runnable command
    if (isPs || ['bash', 'sh', 'shell', 'zsh'].includes(langKey)) {
      if (trimmed.startsWith('#')) continue;
    } else if (['cmd', 'bat', 'batch', 'dos'].includes(langKey)) {
      if (/^(rem\s|::)/i.test(trimmed)) continue;
    }
    // Strip interactive prompt prefixes like "$ ", "PS> ", "PS C:\...> ", "> "
    trimmed = trimmed
      .replace(/^PS(?:\s+[^>\r\n]+)?\s*>\s*/i, '')
      .replace(/^\$\s+/, '')
      .replace(/^>\s+/, '')
      .trim();
    if (trimmed) {
      cleaned.push(trimmed);
    }
  }

  if (cleaned.length === 0) return rawCode.trim();
  return isPs ? cleaned.join('\n') : cleaned.join(' && ');
}

interface CodeBlockProps {
  lang: string;
  code: string;
  isStreaming?: boolean;
}

export const CodeBlock: React.FC<CodeBlockProps> = ({ lang, code, isStreaming = false }) => {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const [isCanvasOpen, setIsCanvasOpen] = useState(false);

  const rawLangLower = (lang || '').trim().toLowerCase();
  const normLang = normalizeLanguage(lang);

  // If this is a Mermaid diagram, render the Mermaid interactive viewer!
  if (normLang === 'mermaid') {
    return <MermaidRenderer code={code} />;
  }

  const lines = code.split('\n');
  const lineCount = lines.length;
  // Keep code expanded while streaming or if code is under 60 lines
  const isLongCode = lineCount > 60 && !isStreaming;
  const displayedLines = isLongCode && !isExpanded ? lines.slice(0, 45) : lines;

  const isRunnableTerminal =
    !isStreaming &&
    code.trim().length > 0 &&
    (SHELL_LANGS.has(rawLangLower) || SHELL_LANGS.has(normLang));

  const isCanvasCompatible = React.useMemo(() => {
    const trimmed = code.trim();
    return (
      normLang === 'html' || 
      normLang === 'svg' || 
      normLang === 'xml' ||
      trimmed.startsWith('<svg') ||
      trimmed.startsWith('<!DOCTYPE') ||
      trimmed.startsWith('<html') ||
      (normLang === 'javascript' && (trimmed.includes('document.createElement') || trimmed.includes('getContext(')))
    );
  }, [normLang, code]);

  const handleCopy = () => {
    copyText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRunInTerminal = () => {
    const effectiveLang = SHELL_LANGS.has(rawLangLower) ? rawLangLower : normLang;
    const command = extractRunnableCommand(code, effectiveLang);
    if (!command) return;
    window.dispatchEvent(
      new CustomEvent('aether:run-terminal', {
        detail: {
          command,
          shell: PS_LANGS.has(effectiveLang) ? 'powershell' : undefined
        }
      })
    );
  };

  const handleDownload = () => {
    const extensions: Record<string, string> = {
      python: 'py',
      javascript: 'js',
      typescript: 'ts',
      bash: 'sh',
      sql: 'sql',
      rust: 'rs',
      go: 'go',
      json: 'json',
      yaml: 'yaml',
      html: 'html',
      css: 'css',
      markdown: 'md'
    };
    const ext = extensions[normLang] || 'txt';
    const blob = new Blob([code], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `code-${Date.now()}.${ext}`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const getLanguageBadgeColor = (l: string) => {
    switch (l) {
      case 'python':
        return 'bg-amber-500/20 text-amber-300 border-amber-500/30';
      case 'javascript':
      case 'typescript':
        return 'bg-blue-500/20 text-blue-300 border-blue-500/30';
      case 'bash':
        return 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30';
      case 'sql':
        return 'bg-purple-500/20 text-purple-300 border-purple-500/30';
      case 'rust':
        return 'bg-rose-500/20 text-rose-300 border-rose-500/30';
      case 'go':
        return 'bg-cyan-500/20 text-cyan-300 border-cyan-500/30';
      case 'json':
      case 'yaml':
        return 'bg-pink-500/20 text-pink-300 border-pink-500/30';
      default:
        return 'bg-white/[0.08] text-slate-300 border-white/10';
    }
  };

  return (
    <div className="my-3.5 rounded-xl overflow-hidden bg-[#111113] border border-white/[0.09]">
      {/* Code Header Bar */}
      <div className="px-3.5 py-2 bg-[#161619] border-b border-white/[0.07] flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className={`px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold uppercase tracking-wider border ${getLanguageBadgeColor(normLang)}`}>
            {normLang || 'CODE'}
          </span>
          <span className="text-[11px] font-mono text-zinc-500">
            {t('code_stats', '{lines} 行 • {chars} 字元').replace('{lines}', String(lineCount)).replace('{chars}', String(code.length))}
          </span>
        </div>

        {/* Action Controls */}
        <div className="flex items-center gap-1.5">
          {isRunnableTerminal && (
            <button
              type="button"
              onClick={handleRunInTerminal}
              className="px-2.5 py-1 rounded-md bg-white/[0.08] hover:bg-white/[0.14] border border-white/[0.12] text-zinc-200 hover:text-white transition-colors flex items-center gap-1.5"
              title={t('run_in_terminal_tooltip', '自動開啟終端機並執行此指令')}
            >
              <Terminal className="w-3.5 h-3.5 text-emerald-400" />
              <span className="text-[11px] font-medium">{t('run_in_terminal', '在終端機執行')}</span>
            </button>
          )}
          {isCanvasCompatible && (
            <button
              onClick={() => setIsCanvasOpen(true)}
              className="px-2.5 py-1 rounded-md bg-white/[0.08] hover:bg-white/[0.14] border border-white/[0.12] text-zinc-200 hover:text-white transition-colors flex items-center gap-1.5"
              title={t('live_canvas_tooltip', '在安全沙盒中即時預覽互動畫布與組件')}
            >
              <Sparkles className="w-3.5 h-3.5 text-zinc-300" />
              <span className="text-[11px] font-medium">{t('live_canvas', '即時畫布')}</span>
            </button>
          )}
          <button
            onClick={handleDownload}
            className="p-1.5 rounded-md glass-button text-zinc-400 hover:text-zinc-100 transition-colors"
            title={t('download_code', '下載代碼檔案')}
          >
            <Download className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={handleCopy}
            className="px-2.5 py-1 rounded-md glass-button text-xs font-medium text-zinc-300 hover:text-zinc-100 transition-colors flex items-center gap-1.5"
            title={t('copy_code', '複製程式碼')}
          >
            {copied ? (
              <>
                <Check className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-[11px] text-emerald-300">{t('copied', '已複製')}</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" />
                <span className="text-[11px]">{t('copy_code_btn', '複製代碼')}</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Code Body with Gutter */}
      <div className="overflow-x-auto p-3.5 bg-black/45 font-mono text-xs leading-relaxed selection:bg-cyan-500/30">
        <table className="w-full border-collapse">
          <tbody>
            {displayedLines.map((line, idx) => {
              const highlightedSpans = highlightLine(line, normLang);
              return (
                <tr key={idx} className="hover:bg-white/[0.03] transition-colors">
                  {/* Line Number Gutter */}
                  <td className="select-none text-right pr-4 text-slate-600 font-mono text-[11px] w-8 align-top">
                    {idx + 1}
                  </td>
                  {/* Code Line */}
                  <td className="whitespace-pre">
                    {highlightedSpans.map((span, sIdx) => (
                      <span key={sIdx} className={span.className}>
                        {span.text}
                      </span>
                    ))}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {/* Truncation Fade & Expand Bar for long snippets */}
        {isLongCode && (
          <div className="mt-2 pt-2 border-t border-white/[0.08] flex items-center justify-center">
            <button
              onClick={() => setIsExpanded(!isExpanded)}
              className="px-3.5 py-1 rounded-xl glass-button text-xs text-cyan-300 hover:text-white flex items-center gap-1.5 transition-all"
            >
              {isExpanded ? (
                <>
                  <ChevronUp className="w-3.5 h-3.5" />
                  <span>{t('collapse_code', '收合代碼區塊')}</span>
                </>
              ) : (
                <>
                  <ChevronDown className="w-3.5 h-3.5" />
                  <span>{t('expand_code_all', '展開全部 {lines} 行代碼').replace('{lines}', String(lineCount))}</span>
                </>
              )}
            </button>
          </div>
        )}
      </div>

      {isCanvasCompatible && (
        <CanvasPreviewModal
          isOpen={isCanvasOpen}
          onClose={() => setIsCanvasOpen(false)}
          code={code}
          lang={normLang}
        />
      )}
    </div>
  );
};
