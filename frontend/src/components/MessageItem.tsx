import React, { useState, useEffect } from 'react';
import {
  User,
  BrainCircuit,
  ChevronDown,
  ChevronRight,
  Copy,
  Check,
  Sparkles,
  Volume2,
  VolumeX,
  Download,
  FileText,
  Star,
  Code2,
  Search,
  Terminal,
  ShieldCheck,
  Cpu,
  Loader2,
  Zap,
  Pencil,
  ArrowDownToLine
} from 'lucide-react';
import { Message, Persona, AgentState } from '../types';
import { ToolCallCard } from './ToolCallCard';
import { ChartWidget, ChartData } from './ChartWidget';
import { MediaWidget } from './MediaWidget';
import { MarkdownRenderer } from './markdown/MarkdownRenderer';
import { useI18n } from '../i18n/I18nContext';
import { copyText } from '../utils/clipboard';

interface MessageItemProps {
  message: Message;
  isStreaming?: boolean;
  onBookmarkToggle?: (messageId: string) => void;
  onEditPrompt?: (messageId: string, newContent: string) => void;
  onLoadToInput?: (content: string) => void;
  persona?: Persona;
  agentState?: AgentState;
}

const MessageItemComponent: React.FC<MessageItemProps> = ({
  message,
  isStreaming,
  onBookmarkToggle,
  onEditPrompt,
  onLoadToInput,
  persona
}) => {
  const { t, currentLang } = useI18n();
  const [isThoughtOpen, setIsThoughtOpen] = useState(true);
  const [copiedAnswer, setCopiedAnswer] = useState(false);
  const [copiedMarkdown, setCopiedMarkdown] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [sloganIdx, setSloganIdx] = useState(0);
  const [isEditing, setIsEditing] = useState(false);
  const [editContent, setEditContent] = useState(message.content);

  useEffect(() => {
    setEditContent(message.content);
  }, [message.content]);

  const isUser = message.role === 'user';
  const isBookmarked = Boolean(message.is_bookmarked);

  const cyclingSlogans = [
    t('slogan_thinking', '正在深度推理與分析問題架構...'),
    t('slogan_researching', '正在跨領域檢索知識與驗證邏輯...'),
    t('slogan_synthesizing', '正在綜合推論架構並構思解答...'),
    t('slogan_finalizing', '即將完成回答，正在組織精準文字...')
  ];

  useEffect(() => {
    if (!isStreaming) return;
    const timer = setInterval(() => {
      setSloganIdx((prev) => (prev + 1) % cyclingSlogans.length);
    }, 2600);
    return () => clearInterval(timer);
  }, [isStreaming, cyclingSlogans.length]);

  useEffect(() => {
    if (isStreaming && message.thought && !message.content) {
      setIsThoughtOpen(true);
    }
  }, [isStreaming, message.thought, message.content]);

  const handleCopyAnswer = () => {
    copyText(message.content);
    setCopiedAnswer(true);
    setTimeout(() => setCopiedAnswer(false), 2000);
  };

  const handleCopyMarkdown = () => {
    copyText(message.content);
    setCopiedMarkdown(true);
    setTimeout(() => setCopiedMarkdown(false), 2000);
  };

  const handleDownloadMarkdown = () => {
    const blob = new Blob([message.content], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `aether-response-${Date.now()}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleSpeak = () => {
    if (!('speechSynthesis' in window)) {
      alert(t('speak_not_supported', '您的瀏覽器不支援語音朗讀功能'));
      return;
    }

    if (isSpeaking) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
      return;
    }

    const cleanText = message.content
      .replace(/```[\s\S]*?```/g, t('tts_code_placeholder', '如程式碼所示'))
      .replace(/[#*`_~[\]]/g, '')
      .trim();

    if (!cleanText) return;

    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(cleanText);
    const langMap: Record<string, string> = {
      'zh-TW': 'zh-TW',
      'zh-CN': 'zh-CN',
      'en': 'en-US',
      'ja': 'ja-JP'
    };
    utterance.lang = langMap[currentLang] || 'zh-TW';
    utterance.rate = 1.05;

    utterance.onend = () => setIsSpeaking(false);
    utterance.onerror = () => setIsSpeaking(false);

    setIsSpeaking(true);
    window.speechSynthesis.speak(utterance);
  };

  const getPersonaIcon = (iconName?: string) => {
    switch (iconName?.toLowerCase()) {
      case 'code2':
      case 'code':
        return <Code2 className="w-3.5 h-3.5 text-zinc-300 shrink-0" />;
      case 'search':
        return <Search className="w-3.5 h-3.5 text-zinc-300 shrink-0" />;
      case 'terminal':
        return <Terminal className="w-3.5 h-3.5 text-zinc-300 shrink-0" />;
      case 'shieldcheck':
        return <ShieldCheck className="w-3.5 h-3.5 text-zinc-300 shrink-0" />;
      case 'cpu':
        return <Cpu className="w-3.5 h-3.5 text-zinc-300 shrink-0" />;
      case 'sparkles':
      default:
        return <Sparkles className="w-3.5 h-3.5 text-zinc-300 shrink-0" />;
    }
  };

  const personaDisplayName = persona
    ? t(`persona_${persona.id}_name`, persona.name)
    : t('default_agent_name', 'Aether 核心架構系統');

  const currentSlogan = cyclingSlogans[sloganIdx];

  const getLocalizedStatus = (rawStatus?: string): string => {
    if (!rawStatus) return currentSlogan;
    if (rawStatus.includes('深度推理與檢索知識庫') || rawStatus.includes('深度推理与检索知识库') || rawStatus.includes('querying knowledge base')) {
      return t('status_deep_reasoning_retrieval', '正在深度推理與檢索知識庫...');
    }
    if (rawStatus.includes('視覺特徵已結構化提取完成') || rawStatus.includes('视觉特征已结构化提取完成')) {
      return t('status_vision_reasoning', '視覺特徵已結構化提取完成，正在結合問題進行深度推論...');
    }
    if (rawStatus.startsWith('調用工具中...') || rawStatus.startsWith('调用工具中...') || rawStatus.startsWith('Calling tool') || rawStatus.startsWith('ツール呼出中')) {
      const toolPart = rawStatus.split(':')[1]?.trim() || '';
      return `${t('status_calling_tool', '調用工具中...')}: ${toolPart}`;
    }
    return rawStatus;
  };

  const displayStatus = getLocalizedStatus(message.status_text);
  const planTodos =
    message.todos ??
    [...(message.tool_calls || [])].reverse().find((tc) => tc.name === 'todo_write' && tc.display?.todos)?.display?.todos;
  const isAwaitingContent = isStreaming && (!message.content || !message.content.trim());

  return (
    <div
      id={`msg-${message.id}`}
      className={`flex gap-3 py-3.5 px-1 md:px-2 transition-colors rounded-xl ${isUser ? 'justify-end' : 'justify-start'}`}
    >
      {/* Assistant Avatar */}
      {!isUser && (
        <div className="flex flex-col items-center shrink-0 pt-0.5">
          <div
            className={`w-7 h-7 rounded-lg bg-[#161619] border flex items-center justify-center transition-colors ${
              isStreaming ? 'border-white/25' : 'border-white/[0.08]'
            }`}
            title={personaDisplayName}
          >
            {getPersonaIcon(persona?.icon)}
          </div>
          {isStreaming && <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 mt-1.5 animate-pulse" />}
        </div>
      )}

      {/* Message Body */}
      <div className={`max-w-[92%] md:max-w-[85%] flex flex-col ${isUser ? 'items-end' : 'items-start flex-1'} min-w-0`}>
        {isUser ? (
          <div className="flex flex-col items-end group max-w-full">
            {message.images && message.images.length > 0 && (
              <div className="flex flex-wrap gap-2 mb-2 justify-end max-w-full">
                {message.images.map((img, idx) => {
                  const src = img.startsWith('data:image') ? img : `data:image/jpeg;base64,${img}`;
                  return (
                    <a
                      key={idx}
                      href={src}
                      target="_blank"
                      rel="noreferrer"
                      className="block overflow-hidden rounded-xl border border-white/[0.12] hover:border-white/25 transition-colors max-w-[240px] max-h-[200px] bg-black/40"
                    >
                      <img src={src} alt="Uploaded visual attachment" className="object-cover w-full h-full" />
                    </a>
                  );
                })}
              </div>
            )}

            {isEditing ? (
              <div className="w-full space-y-2 animate-in fade-in duration-150">
                <textarea
                  value={editContent}
                  onChange={(e) => setEditContent(e.target.value)}
                  rows={Math.min(10, Math.max(2, editContent.split('\n').length))}
                  className="w-full p-3 rounded-xl bg-[#111113] border border-white/[0.14] focus:border-white/30 focus:outline-none text-zinc-100 text-sm font-sans leading-relaxed resize-y"
                  autoFocus
                  onKeyDown={(e) => {
                    if (e.nativeEvent.isComposing || (e as any).keyCode === 229) return;
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      if (editContent.trim() && onEditPrompt) {
                        onEditPrompt(message.id, editContent.trim());
                        setIsEditing(false);
                      }
                    } else if (e.key === 'Escape') {
                      setIsEditing(false);
                      setEditContent(message.content);
                    }
                  }}
                />
                <div className="flex items-center justify-end gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      setIsEditing(false);
                      setEditContent(message.content);
                    }}
                    className="px-3 py-1.5 rounded-lg glass-button text-zinc-300"
                  >
                    {t('cancel_edit', '取消')}
                  </button>
                  <button
                    type="button"
                    disabled={!editContent.trim()}
                    onClick={() => {
                      if (editContent.trim() && onEditPrompt) {
                        onEditPrompt(message.id, editContent.trim());
                        setIsEditing(false);
                      }
                    }}
                    className="px-3.5 py-1.5 rounded-lg glass-button-primary flex items-center gap-1.5 cursor-pointer"
                  >
                    <Zap className="w-3.5 h-3.5" />
                    <span>{t('save_and_resend', '儲存並重新發送')}</span>
                  </button>
                </div>
              </div>
            ) : (
              <div className="px-4 py-2.5 rounded-2xl rounded-br-md bg-[#1C1C20] border border-white/[0.08] text-zinc-100 text-sm leading-relaxed">
                <p className="whitespace-pre-wrap break-words">{message.content}</p>
              </div>
            )}

            {/* User Message Actions */}
            <div className="mt-1.5 flex items-center gap-1 text-xs text-zinc-500">
              <span className="text-[11px] font-mono mr-1">
                {message.created_at ? new Date(message.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
              </span>

              {onEditPrompt && !isStreaming && !isEditing && (
                <button
                  onClick={() => {
                    setIsEditing(true);
                    setEditContent(message.content);
                  }}
                  className="px-1.5 py-0.5 rounded-md hover:bg-white/[0.06] flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-200 opacity-80 sm:opacity-0 group-hover:opacity-100 transition-opacity"
                  title={t('edit_prompt', '更改提示詞')}
                >
                  <Pencil className="w-3 h-3" />
                  <span className="hidden sm:inline">{t('edit_prompt', '編輯')}</span>
                </button>
              )}

              {onLoadToInput && !isEditing && (
                <button
                  onClick={() => onLoadToInput(message.content)}
                  className="px-1.5 py-0.5 rounded-md hover:bg-white/[0.06] flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-200 opacity-80 sm:opacity-0 group-hover:opacity-100 transition-opacity"
                  title={t('load_to_input', '填入輸入框編輯')}
                >
                  <ArrowDownToLine className="w-3 h-3" />
                  <span className="hidden sm:inline">{t('load_to_input', '填入')}</span>
                </button>
              )}

              {onBookmarkToggle && (
                <button
                  onClick={() => onBookmarkToggle(message.id)}
                  className={`px-1.5 py-0.5 rounded-md hover:bg-white/[0.06] flex items-center gap-1 text-[11px] transition-opacity whitespace-nowrap ${
                    isBookmarked
                      ? 'text-amber-400 opacity-100'
                      : 'text-zinc-500 hover:text-amber-400 opacity-80 sm:opacity-0 group-hover:opacity-100'
                  }`}
                  title={isBookmarked ? t('unbookmark_message', '取消收藏') : t('bookmark_message', '收藏此訊息')}
                >
                  <Star className={`w-3 h-3 ${isBookmarked ? 'fill-amber-400 text-amber-400' : ''}`} />
                  <span className="hidden sm:inline">{isBookmarked ? t('bookmarked', '已收藏') : t('bookmark', '收藏')}</span>
                </button>
              )}

              <button
                onClick={handleCopyAnswer}
                className="px-1.5 py-0.5 rounded-md hover:bg-white/[0.06] flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-200 opacity-80 sm:opacity-0 group-hover:opacity-100 transition-opacity"
                title={t('copy', '複製')}
              >
                {copiedAnswer ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                <span className="hidden sm:inline">{copiedAnswer ? t('copied', '已複製') : t('copy', '複製')}</span>
              </button>
            </div>
          </div>
        ) : (
          /* Assistant Message Card */
          <div className="w-full rounded-xl bg-[#0D0D10] border border-white/[0.06] p-4 md:p-5 group">
            {/* Header Bar */}
            <div className="flex items-center justify-between gap-2 mb-3 pb-2 border-b border-white/[0.06]">
              <div className="flex items-center gap-2 min-w-0">
                <span className="text-xs font-medium text-zinc-200 truncate">
                  {personaDisplayName}
                </span>
                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-white/[0.04] border border-white/[0.07] text-zinc-500 whitespace-nowrap shrink-0">
                  {t('ai_agent_tag', 'Agent')}
                </span>
              </div>

              {isStreaming && (
                <div className="flex items-center gap-1.5 text-[11px] text-zinc-400 font-mono whitespace-nowrap shrink-0">
                  <Loader2 className="w-3 h-3 animate-spin text-zinc-300" />
                  <span>{t('status_generating', '生成中')}</span>
                </div>
              )}
            </div>

            {/* Quiet Reasoning Banner */}
            {isAwaitingContent && (
              <div className="px-3.5 py-2.5 my-2 rounded-lg bg-[#111113] border border-white/[0.08] flex items-center justify-between gap-3 animate-fade-in">
                <div className="flex items-center gap-2.5 min-w-0">
                  <Loader2 className="w-4 h-4 animate-spin text-zinc-400 shrink-0" />
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-zinc-200 truncate">{displayStatus}</p>
                    <p className="text-[10px] text-zinc-500 mt-0.5 font-mono truncate">
                      Aether Reasoning Engine
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Thought / Thinking Chain */}
            {message.thought && (
              <div className="mb-3.5 rounded-lg border border-white/[0.07] bg-[#111113] overflow-hidden">
                <button
                  onClick={() => setIsThoughtOpen(!isThoughtOpen)}
                  className="w-full px-3 py-2 flex items-center justify-between text-xs font-medium text-zinc-400 hover:text-zinc-200 hover:bg-white/[0.03] transition-colors"
                >
                  <div className="flex items-center gap-2">
                    <BrainCircuit className={`w-3.5 h-3.5 text-zinc-400 ${isStreaming ? 'animate-pulse' : ''}`} />
                    <span>
                      {isStreaming && !message.content
                        ? t('thinking_active', '思考中...')
                        : isThoughtOpen
                          ? t('thinking_expanded', '思考過程')
                          : t('thinking_collapsed', '已深度思考 (點擊展開)')}
                    </span>
                  </div>
                  <div className="text-zinc-500">
                    {isThoughtOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                  </div>
                </button>

                {isThoughtOpen && (
                  <div className="px-3.5 pb-3 pt-2 border-t border-white/[0.06] text-xs text-zinc-400 whitespace-pre-wrap leading-relaxed max-h-60 overflow-y-auto font-sans">
                    {message.thought}
                    {isStreaming && !message.content && (
                      <span className="inline-block w-1.5 h-3.5 ml-1 bg-zinc-400 animate-pulse align-middle" />
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Code Agent Plan */}
            {planTodos && planTodos.length > 0 && (
              <div className="mb-3 p-3 rounded-lg border border-white/[0.08] bg-[#111113]">
                <div className="flex items-center justify-between mb-1.5">
                  <span className="text-[11px] font-medium text-zinc-300 tracking-wide">
                    {t('code_plan_title', '執行計畫')}
                  </span>
                  <span className="text-[10px] font-mono text-zinc-500">
                    {planTodos.filter((td) => td.status === 'completed').length}/{planTodos.length}
                  </span>
                </div>
                <ul className="space-y-1">
                  {planTodos.map((td, idx) => (
                    <li key={idx} className="flex items-start gap-2 text-xs">
                      <span
                        className={`mt-[3px] w-3 h-3 rounded-full border shrink-0 flex items-center justify-center ${
                          td.status === 'completed'
                            ? 'bg-emerald-500/80 border-emerald-400'
                            : td.status === 'in_progress'
                              ? 'border-zinc-200 animate-pulse'
                              : 'border-zinc-600'
                        }`}
                      >
                        {td.status === 'completed' && <span className="text-[8px] leading-none text-zinc-950 font-bold">✓</span>}
                      </span>
                      <span
                        className={
                          td.status === 'completed'
                            ? 'text-zinc-500 line-through'
                            : td.status === 'in_progress'
                              ? 'text-zinc-100 font-medium'
                              : 'text-zinc-400'
                        }
                      >
                        {td.content}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Tool Calls Sequence */}
            {message.tool_calls && message.tool_calls.length > 0 && (
              <div className="mb-3.5 space-y-2">
                <div className="text-[11px] font-medium text-zinc-500 flex items-center gap-1.5">
                  <span>{t('tool_execution_sequence', '工具調用紀錄')}</span>
                </div>
                {message.tool_calls
                  .filter((tc) => tc.name !== 'todo_write')
                  .map((tc, idx) => (
                    <React.Fragment key={tc.id || idx}>
                      <ToolCallCard tool={tc} />
                      {(tc.name === 'generate_image' || tc.name === 'generate_video') &&
                        tc.output &&
                        (() => {
                          try {
                            const parsed = JSON.parse(tc.output);
                            return parsed.is_media ? <MediaWidget initial={parsed} /> : null;
                          } catch {
                            return null;
                          }
                        })()}
                      {tc.name === 'generate_chart' &&
                        tc.output &&
                        (() => {
                          try {
                            const parsed = JSON.parse(tc.output);
                            if (parsed.is_chart) {
                              return <ChartWidget data={parsed as ChartData} />;
                            }
                          } catch {
                            return null;
                          }
                          return null;
                        })()}
                    </React.Fragment>
                  ))}
              </div>
            )}

            {/* Markdown Output */}
            {message.content ? (
              <div className="relative text-zinc-100 text-sm md:text-[15px] leading-relaxed">
                <MarkdownRenderer content={message.content} isStreaming={isStreaming} />
                {isStreaming && (
                  <span className="inline-block w-1.5 h-4 ml-1 bg-zinc-300 animate-pulse align-middle" />
                )}
              </div>
            ) : !isStreaming && !isAwaitingContent ? (
              <div className="text-xs text-zinc-500 italic py-1.5 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-zinc-500" />
                <span>
                  {message.thought
                    ? t('thought_only_notice', '（已完成深度思維推論，請展開上方思維鏈查看推理過程）')
                    : t('no_content_notice', '（未返回正文內容）')}
                </span>
              </div>
            ) : null}

            {/* Clean Monochrome Telemetry Bar */}
            {message.telemetry && (message.telemetry.tokens || 0) > 0 && (
              <div className="mt-3.5 inline-flex flex-wrap items-center gap-2 px-2.5 py-1 rounded-lg bg-[#111113] border border-white/[0.07] text-[11px] font-mono text-zinc-400">
                <span className="text-zinc-200 font-medium">
                  {message.telemetry.tokens_per_second ? `${message.telemetry.tokens_per_second.toFixed(1)} tok/s` : '0.0 tok/s'}
                </span>
                <span className="text-zinc-700">·</span>
                <span title={t('hud_total_time', '總生成時間')}>
                  {message.telemetry.duration_s ? `${message.telemetry.duration_s.toFixed(2)}s` : '0.00s'}
                </span>
                <span className="text-zinc-700">·</span>
                <span title={t('hud_total_tokens', '生成 Token 總數')}>
                  {message.telemetry.tokens || 0} tokens
                </span>
                {message.telemetry.ttft_ms !== undefined && message.telemetry.ttft_ms > 0 && (
                  <>
                    <span className="text-zinc-700">·</span>
                    <span title={t('hud_ttft', '首字延遲 (Time To First Token)')}>
                      TTFT {message.telemetry.ttft_ms}ms
                    </span>
                  </>
                )}
                {message.telemetry.temperature !== undefined && (
                  <>
                    <span className="text-zinc-700">·</span>
                    <span className="text-zinc-400" title={t('hud_temp_mode', '推論採樣溫度與認知指令模式')}>
                      temp {message.telemetry.temperature}
                    </span>
                  </>
                )}
              </div>
            )}

            {/* Action Footer */}
            <div className="mt-3.5 pt-2.5 border-t border-white/[0.06] flex items-center justify-between text-xs text-zinc-500">
              <span className="text-[11px] font-mono">
                {message.created_at ? new Date(message.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
              </span>

              <div className="flex items-center gap-1 opacity-90 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity">
                {onBookmarkToggle && (
                  <button
                    onClick={() => onBookmarkToggle(message.id)}
                    className={`px-2 py-1 rounded-md hover:bg-white/[0.06] flex items-center gap-1 text-[11px] transition-colors whitespace-nowrap ${
                      isBookmarked ? 'text-amber-400' : 'text-zinc-400 hover:text-amber-400'
                    }`}
                    title={isBookmarked ? t('unbookmark_message', '取消收藏') : t('bookmark_message', '收藏此訊息')}
                  >
                    <Star className={`w-3.5 h-3.5 ${isBookmarked ? 'fill-amber-400 text-amber-400' : ''}`} />
                    <span className="hidden sm:inline">{isBookmarked ? t('bookmarked', '已收藏') : t('bookmark', '收藏')}</span>
                  </button>
                )}

                {message.content && (
                  <button
                    onClick={handleSpeak}
                    className={`px-2 py-1 rounded-md hover:bg-white/[0.06] flex items-center gap-1 text-[11px] transition-colors whitespace-nowrap ${
                      isSpeaking ? 'text-zinc-100 bg-white/[0.06]' : 'text-zinc-400 hover:text-zinc-100'
                    }`}
                    title={isSpeaking ? t('stop_speaking', '停止朗讀') : t('speak_answer', '語音朗讀此回答')}
                  >
                    {isSpeaking ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
                    <span className="hidden sm:inline">{isSpeaking ? t('speaking', '朗讀中') : t('speak_answer', '朗讀')}</span>
                  </button>
                )}

                {message.content && (
                  <button
                    onClick={handleCopyMarkdown}
                    className="px-2 py-1 rounded-md hover:bg-white/[0.06] text-zinc-400 hover:text-zinc-100 transition-colors flex items-center gap-1 text-[11px] whitespace-nowrap"
                    title={t('copy_markdown', '複製 Markdown 原始碼')}
                  >
                    {copiedMarkdown ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <FileText className="w-3.5 h-3.5" />}
                    <span className="hidden sm:inline">{copiedMarkdown ? t('copied_md', '已複製 MD') : 'Markdown'}</span>
                  </button>
                )}

                {message.content && (
                  <button
                    onClick={handleDownloadMarkdown}
                    className="px-2 py-1 rounded-md hover:bg-white/[0.06] text-zinc-400 hover:text-zinc-100 transition-colors flex items-center gap-1 text-[11px] whitespace-nowrap"
                    title={t('export_md', '匯出此回答為 .md 檔案')}
                  >
                    <Download className="w-3.5 h-3.5" />
                    <span className="hidden sm:inline">.md</span>
                  </button>
                )}

                {message.content && (
                  <button
                    onClick={handleCopyAnswer}
                    className="px-2 py-1 rounded-md hover:bg-white/[0.06] text-zinc-400 hover:text-zinc-100 transition-colors flex items-center gap-1 text-[11px] whitespace-nowrap"
                    title={t('copy_answer', '複製回答')}
                  >
                    {copiedAnswer ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedAnswer ? t('copied', '已複製') : t('copy', '複製')}</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* User Avatar */}
      {isUser && (
        <div className="w-7 h-7 rounded-lg bg-[#1A1A1E] border border-white/[0.08] flex items-center justify-center shrink-0 mt-0.5">
          <User className="w-3.5 h-3.5 text-zinc-400" />
        </div>
      )}
    </div>
  );
};

export const MessageItem = React.memo<MessageItemProps>(
  MessageItemComponent,
  (prev, next) => {
    if (prev.isStreaming !== next.isStreaming) return false;
    if (prev.agentState !== next.agentState) return false;

    if (prev.message.id !== next.message.id) return false;
    if (prev.message.content !== next.message.content) return false;
    if (prev.message.thought !== next.message.thought) return false;
    if (prev.message.status_text !== next.message.status_text) return false;
    if (prev.message.telemetry?.tokens !== next.message.telemetry?.tokens) return false;
    if (prev.message.telemetry?.tokens_per_second !== next.message.telemetry?.tokens_per_second) return false;

    if (Boolean(prev.message.is_bookmarked) !== Boolean(next.message.is_bookmarked)) return false;
    if (prev.persona?.id !== next.persona?.id) return false;

    const prevTc = prev.message.tool_calls || [];
    const nextTc = next.message.tool_calls || [];
    if (prevTc.length !== nextTc.length) return false;
    if (prev.message.todos !== next.message.todos) return false;
    for (let i = 0; i < prevTc.length; i++) {
      if (prevTc[i].approval?.status !== nextTc[i].approval?.status) return false;
      if (prevTc[i].display !== nextTc[i].display) return false;
      if (prevTc[i].isRunning !== nextTc[i].isRunning) return false;
      if (prevTc[i].output !== nextTc[i].output) return false;
      if (prevTc[i].success !== nextTc[i].success) return false;
    }

    return true;
  }
);

export default MessageItem;
