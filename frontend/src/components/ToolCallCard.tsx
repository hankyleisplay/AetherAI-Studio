import React, { useState } from 'react';
import {
  Terminal,
  Search,
  Code2,
  FolderGit2,
  Cpu,
  Clock,
  Wrench,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  AlertCircle,
  Loader2,
  GitBranch,
  Database,
  FileCode2,
  ShieldCheck,
  Binary,
  Archive,
  Globe,
  FileSearch,
  BarChart3,
  Network,
  FileText,
  FolderTree,
  FilePen,
  FilePlus2,
  ListTodo,
  Check,
  X,
  FileStack,
  Trash2,
  MoveRight,
  ShieldQuestion,
  Link2,
  ImagePlus,
  Film,
  Camera,
  MousePointer2,
  Keyboard,
  AppWindow,
  ScanSearch,
  Rocket,
  Clipboard,
  HardDrive,
  Activity,
  Sliders,
  AlertTriangle
} from 'lucide-react';
import { ToolCall } from '../types';
import { useI18n } from '../i18n/I18nContext';
import { DiffView } from './DiffView';
import { Tooltip } from './Tooltip';

interface ToolCallCardProps {
  tool: ToolCall;
}

export const ToolCallCard: React.FC<ToolCallCardProps> = ({ tool }) => {
  const { t } = useI18n();
  const approvalPending = tool.approval?.status === 'pending';
  const [isOpen, setIsOpen] = useState(false);
  const [isResolving, setIsResolving] = useState(false);
  const [feedback, setFeedback] = useState('');
  const expanded = isOpen || approvalPending;

  const resolveApproval = async (approved: boolean) => {
    if (!tool.approval) return;
    setIsResolving(true);
    const endpoint = tool.approval.endpoint === 'computer' ? '/api/computer/approve' : '/api/code/approve';
    try {
      await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ request_id: tool.approval.request_id, approved, feedback: approved ? '' : feedback.trim() })
      });
    } catch (err) {
      console.error('Failed to send approval:', err);
    } finally {
      setIsResolving(false);
    }
  };

  const summary = (() => {
    const a = tool.args || {};
    const d = tool.display;
    switch (tool.name) {
      case 'read_file':
        return a.offset ? `${a.path} : ${a.offset}+` : a.path;
      case 'edit_file':
      case 'write_file':
      case 'multi_edit':
        return d?.path || a.path;
      case 'delete_path':
      case 'check_syntax':
        return a.path;
      case 'move_path':
        return `${a.source} → ${a.destination}`;
      case 'git':
        return [a.action, a.path].filter(Boolean).join(' ');
      case 'web_fetch':
        return a.url;
      case 'web_search':
        return a.query;
      case 'generate_image':
      case 'generate_video':
        return a.prompt;
      case 'run_command':
      case 'host_shell':
        return a.command;
      case 'screen_capture':
        return a.region ? `region ${JSON.stringify(a.region)}` : `monitor ${a.monitor ?? 0}`;
      case 'mouse_action':
        return a.action === 'drag'
          ? `drag (${a.x},${a.y}) → (${a.to_x},${a.to_y})`
          : `${a.action || 'click'} (${a.x ?? '?'}, ${a.y ?? '?'})`;
      case 'keyboard_action':
        return a.action === 'hotkey'
          ? (Array.isArray(a.keys) ? a.keys.join('+') : a.key || '')
          : a.action === 'type'
            ? String(a.text || '').slice(0, 40)
            : `${a.action || 'press'} ${a.key || ''}`;
      case 'window_manage':
        return [a.action, a.target].filter(Boolean).join(' ');
      case 'ui_inspect':
        return a.window_title || 'active window';
      case 'app_launch':
        return [a.action, a.target].filter(Boolean).join(' ');
      case 'clipboard':
        return a.action || 'read';
      case 'host_file':
        return [a.action, a.path].filter(Boolean).join(' ');
      case 'process_manage':
        return [a.action, a.filter || (a.pid ? `PID ${a.pid}` : '')].filter(Boolean).join(' ');
      case 'system_control':
        return [a.action, a.value ?? a.title ?? ''].filter((x) => x !== '').join(' ');
      case 'wait':
        return `${a.seconds ?? 1.5}s`;
      case 'grep':
        return `/${a.pattern}/${a.include ? ` ${a.include}` : ''}`;
      case 'glob':
        return a.pattern;
      case 'list_dir':
        return a.path || '.';
      default:
        return '';
    }
  })();

  const getToolIcon = (name: string) => {
    const cls = 'w-3.5 h-3.5 text-zinc-400';
    switch (name) {
      case 'web_search':
      case 'glob':
      case 'grep':
        return <Search className={cls} />;
      case 'python_eval':
      case 'regex_pattern_matcher':
        return <Code2 className={cls} />;
      case 'bash_executor':
      case 'run_command':
      case 'host_shell':
        return <Terminal className={cls} />;
      case 'file_system':
        return <FolderGit2 className={cls} />;
      case 'host_file':
        return <HardDrive className={cls} />;
      case 'screen_capture':
        return <Camera className={cls} />;
      case 'mouse_action':
        return <MousePointer2 className={cls} />;
      case 'keyboard_action':
        return <Keyboard className={cls} />;
      case 'window_manage':
        return <AppWindow className={cls} />;
      case 'ui_inspect':
        return <ScanSearch className={cls} />;
      case 'app_launch':
        return <Rocket className={cls} />;
      case 'clipboard':
        return <Clipboard className={cls} />;
      case 'process_manage':
        return <Activity className={cls} />;
      case 'system_control':
        return <Sliders className={cls} />;
      case 'wait':
        return <Clock className={cls} />;
      case 'system_status':
        return <Cpu className={cls} />;
      case 'datetime_calc':
        return <Clock className={cls} />;
      case 'read_url':
      case 'network_dns_whois_lookup':
        return <Globe className={cls} />;
      case 'knowledge_memory':
      case 'database_sqlite_inspector':
        return <Database className={cls} />;
      case 'generate_chart':
      case 'mermaid_generator':
        return <BarChart3 className={cls} />;
      case 'http_request_api':
        return <Network className={cls} />;
      case 'document_text_extractor':
      case 'read_file':
        return <FileText className={cls} />;
      case 'code_linter_analyzer':
        return <FileCode2 className={cls} />;
      case 'ocr_extractor':
      case 'image_to_text':
        return <FileSearch className={cls} />;
      case 'git_version_control':
      case 'git':
        return <GitBranch className={cls} />;
      case 'data_transformer_converter':
        return <Binary className={cls} />;
      case 'hash_crypto_inspector':
        return <ShieldCheck className={cls} />;
      case 'archive_compressor':
        return <Archive className={cls} />;
      case 'list_dir':
        return <FolderTree className={cls} />;
      case 'edit_file':
        return <FilePen className={cls} />;
      case 'write_file':
        return <FilePlus2 className={cls} />;
      case 'todo_write':
        return <ListTodo className={cls} />;
      case 'multi_edit':
        return <FileStack className={cls} />;
      case 'delete_path':
        return <Trash2 className={cls} />;
      case 'move_path':
        return <MoveRight className={cls} />;
      case 'check_syntax':
        return <ShieldQuestion className={cls} />;
      case 'web_fetch':
        return <Link2 className={cls} />;
      case 'generate_image':
        return <ImagePlus className={cls} />;
      case 'generate_video':
        return <Film className={cls} />;
      default:
        return <Wrench className={cls} />;
    }
  };

  const isRunning = !approvalPending && (tool.isRunning || (!tool.output && tool.success === undefined));
  const diffStats =
    tool.display?.kind === 'diff' && tool.success
      ? { added: tool.display.added ?? 0, removed: tool.display.removed ?? 0 }
      : null;
  const exitCode = tool.display?.kind === 'command' ? tool.display.exit_code : undefined;

  return (
    <div
      className={`my-1.5 rounded-xl overflow-hidden bg-[#111113] border transition-colors ${
        approvalPending ? 'border-amber-400/45' : 'border-white/[0.08] hover:border-white/[0.13]'
      }`}
    >
      {/* Tool Header */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full px-3 py-2 flex items-center justify-between text-left hover:bg-white/[0.03] transition-colors"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="p-1.5 rounded-md bg-[#18181B] border border-white/[0.07] shrink-0">
            {getToolIcon(tool.name)}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 min-w-0">
              <span className="text-xs font-medium text-zinc-200 font-mono shrink-0">
                {tool.name}
              </span>
              {summary && (
                <span className="text-[11px] text-zinc-500 font-mono truncate max-w-[16rem] md:max-w-md" title={summary}>
                  {summary}
                </span>
              )}
              {diffStats && (
                <span className="text-[11px] font-mono shrink-0">
                  <span className="text-emerald-400">+{diffStats.added}</span>{' '}
                  <span className="text-rose-400">-{diffStats.removed}</span>
                </span>
              )}
              {exitCode !== undefined && exitCode !== null && (
                <span
                  className={`text-[10px] font-mono px-1.5 py-0.5 rounded shrink-0 ${
                    exitCode === 0 ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'
                  }`}
                >
                  exit {exitCode}
                </span>
              )}
              {approvalPending && (
                <span className="text-[11px] px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-300 border border-amber-500/30 whitespace-nowrap shrink-0">
                  {t('approval_waiting', '等待你的確認')}
                </span>
              )}
              {tool.approval?.status === 'rejected' && (
                <span className="text-[11px] px-2 py-0.5 rounded-md bg-white/[0.06] text-zinc-400 border border-white/[0.10] whitespace-nowrap shrink-0">
                  {t('approval_rejected', '已拒絕')}
                </span>
              )}
              {isRunning && (
                <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-md bg-white/[0.05] text-zinc-300 border border-white/[0.10] whitespace-nowrap">
                  <Loader2 className="w-2.5 h-2.5 animate-spin" />
                  {t('tool_running', '執行中...')}
                </span>
              )}
              {!isRunning && tool.success && (
                <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-400 border border-emerald-500/25 whitespace-nowrap">
                  <CheckCircle2 className="w-2.5 h-2.5" />
                  {t('tool_completed', '已完成')}
                </span>
              )}
              {!isRunning && tool.success === false && (
                <span className="flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-md bg-red-500/10 text-red-400 border border-red-500/25 whitespace-nowrap">
                  <AlertCircle className="w-2.5 h-2.5" />
                  {t('tool_failed', '執行失敗')}
                </span>
              )}
            </div>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs text-zinc-500">
          {tool.duration !== undefined && (
            <span className="text-[11px] font-mono text-zinc-500 bg-white/[0.04] px-1.5 py-0.5 rounded border border-white/[0.06]">
              {tool.duration}s
            </span>
          )}
          {expanded ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
        </div>
      </button>

      {/* Accept Edit / Computer Control Approval */}
      {approvalPending && tool.approval && (
        <div className="px-3.5 pb-3 pt-2 border-t border-amber-400/20 bg-amber-500/[0.03] space-y-2.5">
          {tool.approval.high_risk && (
            <div className="px-2.5 py-1.5 rounded-lg bg-rose-500/15 border border-rose-500/35 text-[11px] text-rose-200 flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
              <span>{t('computer_high_risk_warning', '高風險系統操作：即使在自動模式下仍須由你明確確認')}</span>
            </div>
          )}

          <div className="text-[11px] text-amber-200/90">
            {tool.name === 'run_command' || tool.name === 'host_shell'
              ? t('approval_command_prompt', 'Agent 想要執行這個指令：')
              : tool.approval.preview?.kind === 'action' || tool.approval.preview?.kind === 'computer'
                ? t('approval_action_prompt', 'Agent 想要執行這個操作：')
                : t('approval_edit_prompt', 'Agent 想要修改這個檔案：')}
          </div>

          {tool.approval.preview?.kind === 'computer' ? (
            <div className="space-y-2">
              <pre className="p-2 rounded-lg bg-[#09090B] border border-white/[0.08] text-amber-100 font-mono text-[11px] whitespace-pre-wrap break-all">
                {tool.approval.preview.text}
              </pre>
              {tool.approval.preview.screenshot_url && (
                <div className="relative rounded-lg overflow-hidden border border-white/[0.10] bg-black max-w-md">
                  <img
                    src={tool.approval.preview.screenshot_url}
                    alt="Target Preview"
                    className="w-full h-auto block"
                  />
                  {tool.approval.preview.marker &&
                    tool.approval.preview.marker.x !== undefined &&
                    tool.approval.preview.marker.y !== undefined && (
                      <svg
                        viewBox={`0 0 ${tool.approval.preview.image_width || 1280} ${tool.approval.preview.image_height || 720}`}
                        className="absolute inset-0 w-full h-full pointer-events-none"
                      >
                        <circle
                          cx={tool.approval.preview.marker.x}
                          cy={tool.approval.preview.marker.y}
                          r={16}
                          fill="rgba(244,63,94,0.22)"
                          stroke="#fb7185"
                          strokeWidth={3}
                        />
                        <circle
                          cx={tool.approval.preview.marker.x}
                          cy={tool.approval.preview.marker.y}
                          r={4.5}
                          fill="#f43f5e"
                        />
                        {tool.approval.preview.marker.to_x !== undefined &&
                          tool.approval.preview.marker.to_y !== undefined && (
                            <line
                              x1={tool.approval.preview.marker.x}
                              y1={tool.approval.preview.marker.y}
                              x2={tool.approval.preview.marker.to_x}
                              y2={tool.approval.preview.marker.to_y}
                              stroke="#fb7185"
                              strokeWidth={3}
                              strokeDasharray="6 4"
                            />
                          )}
                      </svg>
                    )}
                </div>
              )}
            </div>
          ) : tool.approval.preview?.kind === 'action' ? (
            <pre className="p-2 rounded-lg bg-[#09090B] border border-white/[0.08] text-amber-100 font-mono text-[11px] whitespace-pre-wrap break-all">
              {tool.approval.preview.text}
            </pre>
          ) : tool.approval.preview?.kind === 'command' ? (
            <pre className="p-2 rounded-lg bg-[#09090B] border border-white/[0.08] text-emerald-300 font-mono text-[11px] whitespace-pre-wrap break-all">
              {'$ ' + (tool.approval.preview.command || '')}
            </pre>
          ) : (
            <>
              <div className="text-[11px] font-mono text-zinc-300">
                {tool.approval.preview?.path}
                {tool.approval.preview?.created && (
                  <span className="ml-2 text-emerald-400">({t('approval_new_file', '新檔案')})</span>
                )}
              </div>
              <DiffView diff={tool.approval.preview?.diff || ''} />
            </>
          )}
          <input
            type="text"
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && feedback.trim()) resolveApproval(false);
            }}
            placeholder={t('approval_feedback_placeholder', '（選填）拒絕時告訴 Agent 應該怎麼做，按 Enter 送出')}
            className="w-full px-2.5 py-1.5 rounded-lg bg-[#09090B] border border-white/[0.09] text-[11px] text-zinc-200 placeholder:text-zinc-500 focus:outline-none focus:border-amber-400/50"
          />
          {tool.approval.endpoint === 'computer' && (
            <div className="text-[10px] text-violet-200/80 bg-violet-500/[0.08] border border-violet-500/20 rounded-md px-2 py-1">
              {t('computer_approval_keep_open_hint', '提示：確認過程中不會關閉或最小化主視窗；你也可以直接點擊桌面底部的懸浮確認列核准或拒絕。')}
            </div>
          )}

          <div className="flex items-center gap-2">
            <Tooltip
              title={t('approval_approve', '允許')}
              badge="Allow"
              badgeTone="emerald"
              placement="top"
              content={t('computer_approve_btn_tip', '核准執行此動作（若為協作滑鼠模式，Aether 會以虛擬游標操作並在完成後歸還你的實體滑鼠）。')}
            >
              <button
                type="button"
                disabled={isResolving}
                onClick={() => resolveApproval(true)}
                className="px-3 py-1.5 rounded-lg text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25 flex items-center gap-1.5 disabled:opacity-50"
              >
                <Check className="w-3.5 h-3.5" />
                {t('approval_approve', '允許')}
              </button>
            </Tooltip>
            <Tooltip
              title={t('approval_reject', '拒絕')}
              badge="Deny"
              badgeTone="rose"
              placement="top"
              content={t('computer_reject_btn_tip', '略過這個動作；若有填寫上方備註，AI 會依照你的回饋調整下一步。')}
            >
              <button
                type="button"
                disabled={isResolving}
                onClick={() => resolveApproval(false)}
                className="px-3 py-1.5 rounded-lg text-[11px] font-medium bg-red-500/15 text-red-300 border border-red-500/30 hover:bg-red-500/25 flex items-center gap-1.5 disabled:opacity-50"
              >
                <X className="w-3.5 h-3.5" />
                {t('approval_reject', '拒絕')}
              </button>
            </Tooltip>
          </div>
        </div>
      )}

      {!approvalPending && tool.display?.screenshot_url && (
        <div className="px-3.5 pb-2.5 pt-2 border-t border-white/[0.06] bg-[#0B0B0D]">
          <a
            href={tool.display.screenshot_url}
            target="_blank"
            rel="noreferrer"
            className="inline-block rounded-lg overflow-hidden border border-white/[0.09] hover:border-white/25 transition-colors max-w-xs bg-black"
          >
            <img
              src={tool.display.screenshot_url}
              alt="Desktop capture"
              className="w-full h-auto block"
            />
          </a>
        </div>
      )}

      {isOpen && !approvalPending && tool.display?.kind === 'diff' && tool.display.diff !== undefined && (
        <div className="px-3.5 pb-3 pt-2 border-t border-white/[0.06] bg-[#0B0B0D]">
          <DiffView diff={tool.display.diff} />
        </div>
      )}

      {isOpen && !approvalPending && tool.display?.kind !== 'diff' && (
        <div className="px-3.5 pb-3 pt-2 border-t border-white/[0.06] bg-[#0B0B0D] text-xs font-mono space-y-2">
          <div>
            <span className="text-[10px] uppercase font-medium text-zinc-500 tracking-wider">
              {t('tool_input_args', '輸入參數')}
            </span>
            <pre className="mt-1 p-2 rounded-lg bg-[#070709] border border-white/[0.06] text-zinc-300 overflow-x-auto whitespace-pre-wrap break-all text-[11px]">
              {JSON.stringify(tool.args, null, 2)}
            </pre>
          </div>

          {tool.output && (
            <div>
              <span className="text-[10px] uppercase font-medium text-zinc-500 tracking-wider">
                {t('tool_output_result', '工具輸出')}
              </span>
              <pre className="mt-1 p-2 rounded-lg bg-[#070709] border border-white/[0.06] text-emerald-300/90 overflow-x-auto whitespace-pre-wrap break-all text-[11px] max-h-52 overflow-y-auto">
                {tool.output}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
