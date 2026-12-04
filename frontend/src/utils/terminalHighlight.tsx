import React from 'react';

export type ShellTokenKind =
  | 'cmdlet'
  | 'command'
  | 'subcommand'
  | 'flag'
  | 'string'
  | 'variable'
  | 'operator'
  | 'path'
  | 'number'
  | 'comment'
  | 'arg'
  | 'ws';

export interface ShellToken {
  kind: ShellTokenKind;
  text: string;
}

const TOKEN_CLASSES: Record<ShellTokenKind, string> = {
  cmdlet: 'text-cyan-300',
  command: 'text-amber-300',
  subcommand: 'text-sky-300',
  flag: 'text-violet-300',
  string: 'text-emerald-300',
  variable: 'text-cyan-200',
  operator: 'text-rose-400',
  path: 'text-teal-200',
  number: 'text-orange-300',
  comment: 'text-zinc-500',
  arg: 'text-zinc-100',
  ws: 'text-zinc-100',
};

const KNOWN_SUBCMD_TOOLS = new Set([
  'git',
  'npm',
  'pnpm',
  'yarn',
  'pip',
  'pip3',
  'uv',
  'cargo',
  'docker',
  'ollama',
  'gh',
]);

const KNOWN_SUBCMDS = new Set([
  'status', 'diff', 'add', 'commit', 'push', 'pull', 'fetch', 'checkout', 'switch', 'branch',
  'log', 'merge', 'rebase', 'stash', 'reset', 'restore', 'clone', 'remote', 'tag', 'show', 'cherry-pick',
  'install', 'run', 'test', 'build', 'dev', 'start', 'ci', 'audit', 'outdated', 'update', 'uninstall',
  'init', 'exec', 'publish', 'list', 'freeze', 'check', 'sync', 'venv', 'remove', 'lock', 'clippy',
  'fmt', 'clean', 'doc', 'ps', 'images', 'logs', 'stop', 'rm', 'rmi', 'compose', 'serve', 'pr',
  'issue', 'release', 'repo', 'workflow', 'auth', 'api', 'cache',
]);

const CMDLET_RE = /^[A-Za-z]+-[A-Za-z0-9-]+$/;

/**
 * Character-preserving PowerShell lexer.
 * Concatenating all token.text values is guaranteed to equal `input`.
 */
export function tokenizeShellCommand(input: string): ShellToken[] {
  const tokens: ShellToken[] = [];
  const n = input.length;
  let i = 0;
  let expectCommand = true;
  let currentCmdBase = '';
  let argIndex = 0;

  while (i < n) {
    const ch = input[i];

    // Whitespace
    if (/\s/.test(ch)) {
      let end = i + 1;
      while (end < n && /\s/.test(input[end])) end++;
      tokens.push({ kind: 'ws', text: input.slice(i, end) });
      i = end;
      continue;
    }

    // Comment (# ...) — only treat as comment at start of token
    if (ch === '#') {
      tokens.push({ kind: 'comment', text: input.slice(i) });
      break;
    }

    // Quoted strings (handles unclosed while typing)
    if (ch === '"' || ch === "'") {
      const q = ch;
      let end = i + 1;
      while (end < n) {
        if (input[end] === q && input[end - 1] !== '`') {
          end++;
          break;
        }
        end++;
      }
      tokens.push({ kind: 'string', text: input.slice(i, end) });
      expectCommand = false;
      argIndex++;
      i = end;
      continue;
    }

    // Multi-char & single-char operators
    if (
      input.startsWith('2>&1', i) ||
      input.startsWith('&&', i) ||
      input.startsWith('||', i) ||
      input.startsWith('>>', i)
    ) {
      const len = input.startsWith('2>&1', i) ? 4 : 2;
      const opText = input.slice(i, i + len);
      tokens.push({ kind: 'operator', text: opText });
      if (opText === '&&' || opText === '||') {
        expectCommand = true;
        currentCmdBase = '';
        argIndex = 0;
      }
      i += len;
      continue;
    }

    if (ch === '|' || ch === ';' || ch === '>' || ch === '<' || ch === '=') {
      tokens.push({ kind: 'operator', text: ch });
      if (ch === '|' || ch === ';') {
        expectCommand = true;
        currentCmdBase = '';
        argIndex = 0;
      }
      i++;
      continue;
    }

    // Variables: $var, $env:PATH, ${foo}
    if (ch === '$') {
      let end = i + 1;
      if (end < n && input[end] === '{') {
        end++;
        while (end < n && input[end] !== '}') end++;
        if (end < n) end++;
      } else {
        while (end < n && /[A-Za-z0-9_:]/.test(input[end])) end++;
      }
      tokens.push({ kind: 'variable', text: input.slice(i, end) });
      expectCommand = false;
      argIndex++;
      i = end;
      continue;
    }

    // Bare word / flag / path / command
    let end = i + 1;
    while (end < n && !/[\s"'|;><=]/.test(input[end])) {
      if (input.startsWith('&&', end) || input.startsWith('||', end)) break;
      end++;
    }
    const word = input.slice(i, end);
    let kind: ShellTokenKind = 'arg';

    if (expectCommand) {
      if (word.includes('/') || word.includes('\\') || word.startsWith('.')) {
        kind = 'path';
      } else if (CMDLET_RE.test(word)) {
        kind = 'cmdlet';
      } else {
        kind = 'command';
      }
      currentCmdBase = word.replace(/\.(exe|cmd|bat|ps1)$/i, '').toLowerCase();
      expectCommand = false;
      argIndex = 0;
    } else if (word.startsWith('-') && word.length > 1) {
      kind = 'flag';
      argIndex++;
    } else if (
      argIndex === 0 &&
      KNOWN_SUBCMD_TOOLS.has(currentCmdBase) &&
      KNOWN_SUBCMDS.has(word.toLowerCase())
    ) {
      kind = 'subcommand';
      argIndex++;
    } else if (
      word.includes('/') ||
      word.includes('\\') ||
      word.startsWith('./') ||
      word.startsWith('.\\') ||
      word.startsWith('..') ||
      word.startsWith('~')
    ) {
      kind = 'path';
      argIndex++;
    } else if (/^\d+(?:\.\d+)?$/.test(word)) {
      kind = 'number';
      argIndex++;
    } else {
      kind = 'arg';
      argIndex++;
    }

    tokens.push({ kind, text: word });
    i = end;
  }

  return tokens;
}

export function renderHighlightedCommand(input: string): React.ReactNode {
  if (!input) return null;
  const tokens = tokenizeShellCommand(input);
  return tokens.map((tok, idx) => (
    <span key={idx} className={TOKEN_CLASSES[tok.kind]}>
      {tok.text}
    </span>
  ));
}

interface AnsiStyle {
  fg?: string;
  bg?: string;
  bold?: boolean;
  dim?: boolean;
  italic?: boolean;
  underline?: boolean;
}

const ANSI_16: Record<number, string> = {
  30: '#52525b',
  31: '#f87171',
  32: '#4ade80',
  33: '#facc15',
  34: '#60a5fa',
  35: '#e879f9',
  36: '#22d3ee',
  37: '#e4e4e7',
  90: '#71717a',
  91: '#fca5a5',
  92: '#86efac',
  93: '#fde047',
  94: '#93c5fd',
  95: '#f0abfc',
  96: '#67e8f9',
  97: '#ffffff',
};

const ANSI_16_LIST = [
  '#52525b', '#f87171', '#4ade80', '#facc15', '#60a5fa', '#e879f9', '#22d3ee', '#e4e4e7',
  '#71717a', '#fca5a5', '#86efac', '#fde047', '#93c5fd', '#f0abfc', '#67e8f9', '#ffffff',
];

function color256ToCss(n: number): string | undefined {
  if (n < 0 || n > 255) return undefined;
  if (n < 16) return ANSI_16_LIST[n];
  if (n >= 232) {
    const v = 8 + (n - 232) * 10;
    return `rgb(${v},${v},${v})`;
  }
  const idx = n - 16;
  const r = Math.floor(idx / 36);
  const g = Math.floor((idx % 36) / 6);
  const b = idx % 6;
  const step = (c: number) => (c === 0 ? 0 : 55 + c * 40);
  return `rgb(${step(r)},${step(g)},${step(b)})`;
}

// Match SGR (\x1b[...m), non-SGR CSI (\x1b[...letter), and OSC (\x1b]...\x07 or ST)
const ANSI_TOKEN_RE = /\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[([0-9;]*)m|\x1b\[[0-9;?]*[A-LN-Za-ln-z]/g;

export function renderAnsiOutput(text: string): React.ReactNode {
  if (!text || !text.includes('\x1b')) {
    return text;
  }

  const nodes: React.ReactNode[] = [];
  let style: AnsiStyle = {};
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let keyIdx = 0;

  ANSI_TOKEN_RE.lastIndex = 0;
  while ((match = ANSI_TOKEN_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      const chunk = text.slice(lastIndex, match.index);
      if (chunk) {
        const hasStyle = style.fg || style.bg || style.bold || style.dim || style.italic || style.underline;
        if (!hasStyle) {
          nodes.push(chunk);
        } else {
          nodes.push(
            <span
              key={keyIdx++}
              style={{
                color: style.fg,
                backgroundColor: style.bg,
                fontWeight: style.bold ? 600 : undefined,
                opacity: style.dim ? 0.65 : undefined,
                fontStyle: style.italic ? 'italic' : undefined,
                textDecoration: style.underline ? 'underline' : undefined,
              }}
            >
              {chunk}
            </span>
          );
        }
      }
    }

    if (match[1] !== undefined) {
      const codes = match[1] === '' ? [0] : match[1].split(';').map((s) => parseInt(s || '0', 10));
      let ci = 0;
      while (ci < codes.length) {
        const code = codes[ci];
        if (code === 0) {
          style = {};
        } else if (code === 1) {
          style = { ...style, bold: true };
        } else if (code === 2) {
          style = { ...style, dim: true };
        } else if (code === 3) {
          style = { ...style, italic: true };
        } else if (code === 4) {
          style = { ...style, underline: true };
        } else if (code === 22) {
          style = { ...style, bold: false, dim: false };
        } else if (code === 23) {
          style = { ...style, italic: false };
        } else if (code === 24) {
          style = { ...style, underline: false };
        } else if (code === 39) {
          style = { ...style, fg: undefined };
        } else if (code === 49) {
          style = { ...style, bg: undefined };
        } else if (ANSI_16[code]) {
          style = { ...style, fg: ANSI_16[code] };
        } else if ((code >= 40 && code <= 47) || (code >= 100 && code <= 107)) {
          style = { ...style, bg: ANSI_16[code - 10] };
        } else if (code === 38 || code === 48) {
          const isFg = code === 38;
          const mode = codes[ci + 1];
          if (mode === 5 && ci + 2 < codes.length) {
            const col = color256ToCss(codes[ci + 2]);
            style = isFg ? { ...style, fg: col } : { ...style, bg: col };
            ci += 2;
          } else if (mode === 2 && ci + 4 < codes.length) {
            const col = `rgb(${codes[ci + 2]},${codes[ci + 3]},${codes[ci + 4]})`;
            style = isFg ? { ...style, fg: col } : { ...style, bg: col };
            ci += 4;
          }
        }
        ci++;
      }
    }

    lastIndex = ANSI_TOKEN_RE.lastIndex;
  }

  if (lastIndex < text.length) {
    const tail = text.slice(lastIndex);
    const hasStyle = style.fg || style.bg || style.bold || style.dim || style.italic || style.underline;
    if (!hasStyle) {
      nodes.push(tail);
    } else {
      nodes.push(
        <span
          key={keyIdx++}
          style={{
            color: style.fg,
            backgroundColor: style.bg,
            fontWeight: style.bold ? 600 : undefined,
            opacity: style.dim ? 0.65 : undefined,
            fontStyle: style.italic ? 'italic' : undefined,
            textDecoration: style.underline ? 'underline' : undefined,
          }}
        >
          {tail}
        </span>
      );
    }
  }

  return nodes;
}
