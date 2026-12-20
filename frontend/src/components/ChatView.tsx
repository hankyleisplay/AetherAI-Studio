import React, { useState, useRef, useEffect } from 'react';
import {
  ArrowUp,
  Square,
  Sparkles,
  Search,
  Code2,
  FolderPlus,
  ArrowDown,
  Plus,
  UploadCloud,
  FileText,
  Loader2,
  X,
  EyeOff,
  Mic,
  MicOff,
  Image as ImageIcon,
  Terminal,
  FolderGit2,
  ChevronDown,
  Check,
  RefreshCw,
  Cpu,
  Settings2,
  MessageSquare,
  BrainCircuit,
  Zap,
  Monitor,
  ShieldCheck,
  Eye,
  OctagonAlert,
  AppWindow,
  HardDrive,
  Activity
} from 'lucide-react';
import { Message, AgentState, Persona, ModelConfig, CodeExecutionMode, AppMode, ComputerExecutionMode } from '../types';
import { MessageItem } from './MessageItem';
import { useI18n } from '../i18n/I18nContext';
import { Tooltip } from './Tooltip';

export interface AttachedImage {
  id: string;
  name: string;
  dataUrl: string;
  base64: string;
  size: number;
}

interface ChatViewProps {
  messages: Message[];
  agentState: AgentState;
  onSendMessage: (text: string, images?: string[]) => void;
  onStopGeneration: () => void;
  isStreaming: boolean;
  /** Message the running stream writes to; absent means "the last assistant message". */
  streamingMessageId?: string | null;
  onBookmarkToggle?: (messageId: string) => void;
  onEditPrompt?: (messageId: string, newContent: string) => void;
  temperature?: number;
  onTemperatureChange?: (temp: number) => void;
  personas?: Persona[];
  activePersona?: Persona;
  mode?: AppMode;
  onToggleMode?: (m: AppMode) => void;
  activeProject?: string | null;
  codeExecutionMode?: CodeExecutionMode;
  onCodeExecutionModeChange?: (mode: CodeExecutionMode) => void;
  onOpenNewProject?: () => void;
  isTerminalOpen?: boolean;
  onToggleTerminal?: () => void;
  computerExecutionMode?: ComputerExecutionMode;
  onComputerExecutionModeChange?: (mode: ComputerExecutionMode) => void;
  isComputerMonitorOpen?: boolean;
  onToggleComputerMonitor?: () => void;
  onEmergencyStop?: () => void;
  modelConfig?: ModelConfig;
  availableModels?: string[];
  isProbingModels?: boolean;
  onSelectModel?: (model: string) => void;
  onRefreshModels?: () => void;
  onOpenSettings?: (tab?: 'model' | 'telegram' | 'tools' | 'security') => void;
  enableThinking?: boolean;
  onToggleThinking?: () => void;
  speedBoost?: boolean;
  onToggleSpeedBoost?: () => void;
  /** Shown above the input, e.g. the local Ollama setup card */
  topNotice?: React.ReactNode;
}

export const ChatView: React.FC<ChatViewProps> = ({
  messages,
  agentState,
  onSendMessage,
  onStopGeneration,
  isStreaming,
  streamingMessageId,
  onBookmarkToggle,
  onEditPrompt,
  temperature = 0.7,
  onTemperatureChange,
  personas = [],
  activePersona,
  mode = 'chat',
  onToggleMode,
  activeProject = null,
  codeExecutionMode = 'auto',
  onCodeExecutionModeChange,
  onOpenNewProject,
  isTerminalOpen = false,
  onToggleTerminal,
  computerExecutionMode = 'confirm',
  onComputerExecutionModeChange,
  isComputerMonitorOpen = false,
  onToggleComputerMonitor,
  onEmergencyStop,
  modelConfig,
  availableModels = [],
  isProbingModels = false,
  onSelectModel,
  onRefreshModels,
  onOpenSettings,
  enableThinking = false,
  onToggleThinking,
  speedBoost = false,
  onToggleSpeedBoost,
  topNotice
}) => {
  const { t, currentLang } = useI18n();
  const [inputText, setInputText] = useState('');
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadedFile, setUploadedFile] = useState<{ name: string; path: string } | null>(null);
  const [attachedImages, setAttachedImages] = useState<AttachedImage[]>([]);
  const [isDragging, setIsDragging] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isEnhancing, setIsEnhancing] = useState(false);
  const [prevPromptBeforeEnhance, setPrevPromptBeforeEnhance] = useState<string | null>(null);
  const [isModelMenuOpen, setIsModelMenuOpen] = useState(false);

  const recognitionRef = useRef<any>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const modelMenuRef = useRef<HTMLDivElement>(null);
  const lastPastedRef = useRef<{ time: number; size: number }>({ time: 0, size: 0 });

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target as Node)) {
        setIsModelMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, []);

  const handleEnhancePrompt = async () => {
    if (!inputText.trim() || isEnhancing || isStreaming) return;
    setIsEnhancing(true);
    setPrevPromptBeforeEnhance(inputText);
    try {
      const res = await fetch('/api/prompt/enhance', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: inputText,
          temperature: temperature,
          persona_id: activePersona?.id || 'assistant',
          language: currentLang
        })
      });
      if (res.ok) {
        const data = await res.json();
        if (data.enhanced_prompt) {
          setInputText(data.enhanced_prompt);
        }
      }
    } catch (e) {
      console.error('Failed to enhance prompt:', e);
    } finally {
      setIsEnhancing(false);
    }
  };

  const handleUndoEnhance = () => {
    if (prevPromptBeforeEnhance !== null) {
      setInputText(prevPromptBeforeEnhance);
      setPrevPromptBeforeEnhance(null);
    }
  };

  const toggleListening = () => {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRecognition) {
      alert(t('speak_not_supported', '您的瀏覽器不支援 Web Speech API 語音辨識，建議使用 Chrome、Edge 或 Safari 瀏覽器。'));
      return;
    }

    if (isListening) {
      recognitionRef.current?.stop();
      setIsListening(false);
      return;
    }

    try {
      const recognition = new SpeechRecognition();
      const langMap: Record<string, string> = {
        'zh-TW': 'zh-TW',
        'zh-CN': 'zh-CN',
        'en': 'en-US',
        'ja': 'ja-JP'
      };
      recognition.lang = langMap[currentLang] || 'zh-TW';
      recognition.continuous = false;
      recognition.interimResults = true;

      const baseText = inputText;

      recognition.onstart = () => setIsListening(true);
      recognition.onresult = (event: any) => {
        let finalTranscript = '';
        let interimTranscript = '';
        for (let i = 0; i < event.results.length; ++i) {
          const item = event.results[i];
          if (item.isFinal) finalTranscript += item[0].transcript;
          else interimTranscript += item[0].transcript;
        }
        const spoken = (finalTranscript + interimTranscript).trim();
        if (spoken) {
          setInputText(baseText.trim() ? `${baseText.trim()} ${spoken}` : spoken);
        }
      };
      recognition.onerror = () => setIsListening(false);
      recognition.onend = () => setIsListening(false);

      recognitionRef.current = recognition;
      recognition.start();
    } catch (e) {
      console.error('Speech recognition error:', e);
      setIsListening(false);
    }
  };

  const handleFileUpload = async (file: File) => {
    if (!file) return;
    setIsUploading(true);
    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch('/api/upload', {
        method: 'POST',
        body: formData
      });
      if (res.ok) {
        const data = await res.json();
        setUploadedFile({ name: data.filename, path: data.path });
        const suggestion = t('prompt_analyze_uploaded', '請幫我分析工作區檔案 {path} 的內容與重點摘要。', { path: data.path });
        setInputText((prev) => (prev.trim() ? prev : suggestion));
      }
    } catch (e) {
      console.error('File upload error:', e);
    } finally {
      setIsUploading(false);
    }
  };

  const processImageFile = (file: File, fallbackName?: string) => {
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = reader.result as string;
      const base64 = dataUrl.replace(/^data:image\/[a-zA-Z0-9\+\-\.]+;base64,/, '');
      const newImg: AttachedImage = {
        id: `img_${Date.now()}_${Math.random().toString(36).substring(2, 7)}`,
        name: file.name || fallbackName || 'image.png',
        dataUrl,
        base64,
        size: file.size
      };
      setAttachedImages((prev) => {
        const isDuplicate = prev.some((img) => img.size === newImg.size && img.base64 === newImg.base64);
        if (isDuplicate) return prev;
        return [...prev, newImg];
      });
    };
    reader.readAsDataURL(file);
    handleFileUpload(file);
  };

  const removeAttachedImage = (index: number) => {
    setAttachedImages((prev) => prev.filter((_, i) => i !== index));
  };

  const handleImagePaste = (
    clipboardData: DataTransfer | null,
    e?: { preventDefault: () => void; stopPropagation?: () => void }
  ): boolean => {
    if (!clipboardData) return false;
    const items = clipboardData.items;
    if (!items || items.length === 0) return false;

    for (let i = 0; i < items.length; i++) {
      const item = items[i];
      if (item.kind === 'file' && item.type.startsWith('image/')) {
        const file = item.getAsFile();
        if (file) {
          if (e) {
            e.preventDefault();
            if (e.stopPropagation) e.stopPropagation();
          }

          const now = Date.now();
          if (now - lastPastedRef.current.time < 500 && lastPastedRef.current.size === file.size) {
            return true;
          }
          lastPastedRef.current = { time: now, size: file.size };

          const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
          processImageFile(file, `pasted_image_${timestamp}.png`);
          return true;
        }
      }
    }
    return false;
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    handleImagePaste(e.clipboardData, e);
  };

  useEffect(() => {
    const onGlobalPaste = (e: ClipboardEvent) => {
      const target = e.target as HTMLElement | null;
      const activeEl = document.activeElement as HTMLElement | null;
      const isTextInput = (el: HTMLElement | null) =>
        Boolean(el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable));

      if (isTextInput(target) || isTextInput(activeEl)) return;
      handleImagePaste(e.clipboardData, e);
    };

    window.addEventListener('paste', onGlobalPaste);
    return () => window.removeEventListener('paste', onGlobalPaste);
  }, []);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      for (let i = 0; i < e.dataTransfer.files.length; i++) {
        const file = e.dataTransfer.files[i];
        if (file.type.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name)) {
          processImageFile(file);
        } else {
          handleFileUpload(file);
        }
      }
    }
  };

  const userScrolledUpRef = useRef(false);
  const prevScrollTopRef = useRef(0);
  const isAutoScrollingRef = useRef(false);
  const lastScrollTimeRef = useRef(0);
  const scrollRafRef = useRef<number | null>(null);

  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;

    const onWheel = (e: WheelEvent) => {
      if (e.deltaY < 0) {
        userScrolledUpRef.current = true;
        setShowScrollBottom(true);
      } else if (e.deltaY > 0) {
        const distFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
        if (distFromBottom < 40) {
          userScrolledUpRef.current = false;
          setShowScrollBottom(false);
        }
      }
    };

    const onTouchMove = () => {
      const distFromBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
      if (distFromBottom > 60) {
        userScrolledUpRef.current = true;
        setShowScrollBottom(true);
      } else {
        userScrolledUpRef.current = false;
        setShowScrollBottom(false);
      }
    };

    container.addEventListener('wheel', onWheel, { passive: true });
    container.addEventListener('touchmove', onTouchMove, { passive: true });
    return () => {
      container.removeEventListener('wheel', onWheel);
      container.removeEventListener('touchmove', onTouchMove);
    };
  }, []);

  const scrollToBottom = (smooth = true) => {
    if (!scrollContainerRef.current) return;
    userScrolledUpRef.current = false;
    setShowScrollBottom(false);
    isAutoScrollingRef.current = true;
    if (smooth) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
      setTimeout(() => {
        isAutoScrollingRef.current = false;
      }, 400);
    } else {
      scrollContainerRef.current.scrollTop = scrollContainerRef.current.scrollHeight;
      isAutoScrollingRef.current = false;
    }
  };

  useEffect(() => {
    if (!scrollContainerRef.current) return;

    if (isStreaming) {
      if (userScrolledUpRef.current) return;

      isAutoScrollingRef.current = true;
      const now = performance.now();
      if (now - lastScrollTimeRef.current > 60) {
        lastScrollTimeRef.current = now;
        scrollContainerRef.current.scrollTop = scrollContainerRef.current.scrollHeight;
        isAutoScrollingRef.current = false;
      } else if (!scrollRafRef.current) {
        scrollRafRef.current = requestAnimationFrame(() => {
          scrollRafRef.current = null;
          if (scrollContainerRef.current && !userScrolledUpRef.current) {
            scrollContainerRef.current.scrollTop = scrollContainerRef.current.scrollHeight;
            lastScrollTimeRef.current = performance.now();
          }
          isAutoScrollingRef.current = false;
        });
      }
    } else {
      if (!userScrolledUpRef.current) {
        scrollToBottom(true);
      }
    }

    return () => {
      if (scrollRafRef.current) {
        cancelAnimationFrame(scrollRafRef.current);
        scrollRafRef.current = null;
      }
    };
  }, [messages, isStreaming]);

  const handleScroll = () => {
    if (!scrollContainerRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = scrollContainerRef.current;
    const distFromBottom = scrollHeight - scrollTop - clientHeight;

    if (!isAutoScrollingRef.current) {
      if (scrollTop < prevScrollTopRef.current - 15) {
        userScrolledUpRef.current = true;
      }
    }
    prevScrollTopRef.current = scrollTop;

    if (distFromBottom > 60) {
      setShowScrollBottom(true);
    } else {
      userScrolledUpRef.current = false;
      setShowScrollBottom(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing || (e as any).keyCode === 229) return;
    if (e.key === 'Tab') {
      e.preventDefault();
      const target = e.currentTarget;
      const start = target.selectionStart;
      const end = target.selectionEnd;
      const value = target.value;

      if (start !== end) {
        const before = value.substring(0, start);
        const selected = value.substring(start, end);
        const after = value.substring(end);

        if (e.shiftKey) {
          const lines = selected.split('\n').map((l) => (l.startsWith('  ') ? l.slice(2) : l.startsWith(' ') ? l.slice(1) : l));
          const replaced = lines.join('\n');
          setInputText(before + replaced + after);
          setTimeout(() => {
            target.selectionStart = start;
            target.selectionEnd = start + replaced.length;
          }, 0);
        } else {
          const lines = selected.split('\n').map((l) => '  ' + l);
          const replaced = lines.join('\n');
          setInputText(before + replaced + after);
          setTimeout(() => {
            target.selectionStart = start;
            target.selectionEnd = start + replaced.length;
          }, 0);
        }
      } else {
        setInputText(value.substring(0, start) + '  ' + value.substring(end));
        setTimeout(() => {
          target.selectionStart = target.selectionEnd = start + 2;
        }, 0);
      }
      return;
    }

    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleSubmit = () => {
    if (isStreaming) return;
    userScrolledUpRef.current = false;
    setShowScrollBottom(false);
    setTimeout(() => scrollToBottom(true), 50);
    const trimmedInput = inputText.trim();
    const imagesPayload = attachedImages.map((img) => img.base64);

    if (uploadedFile) {
      let finalMessage = '';
      if (!trimmedInput) {
        finalMessage = t('prompt_analyze_file', '請幫我分析工作區檔案 {path} ({name}) 的內容與重點摘要。')
          .replace('{path}', uploadedFile.path)
          .replace('{name}', uploadedFile.name);
      } else {
        if (!trimmedInput.includes(uploadedFile.path) && !trimmedInput.includes(uploadedFile.name)) {
          finalMessage = `${trimmedInput}\n\n${t('attached_file_tag', '[附加工作區檔案: {path} ({name})]')
            .replace('{path}', uploadedFile.path)
            .replace('{name}', uploadedFile.name)}`;
        } else {
          finalMessage = trimmedInput;
        }
      }
      onSendMessage(finalMessage, imagesPayload.length > 0 ? imagesPayload : undefined);
      setInputText('');
      setUploadedFile(null);
      setAttachedImages([]);
      if (textareaRef.current) {
        textareaRef.current.style.height = 'auto';
      }
      return;
    }

    if (!trimmedInput && imagesPayload.length === 0) return;
    const msgToSend = trimmedInput || (imagesPayload.length > 0 ? t('prompt_analyze_image', '請詳細分析此圖片並說明其內容、文字與關鍵細節。') : '');
    onSendMessage(msgToSend, imagesPayload.length > 0 ? imagesPayload : undefined);
    setInputText('');
    setAttachedImages([]);
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      const newHeight = Math.min(Math.max(textareaRef.current.scrollHeight, 44), 360);
      textareaRef.current.style.height = `${newHeight}px`;
    }
  }, [inputText]);

  const handleInputResize = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInputText(e.target.value);
  };

  const suggestions = [
    {
      icon: <Search className="w-4 h-4 text-zinc-400 group-hover:text-zinc-100 transition-colors" />,
      title: t('sugg_1_title', '全球即時科技情報研析'),
      desc: t('sugg_1_desc', '多來源交叉檢索國際最新開源模型與架構突破'),
      prompt: t('sugg_1_prompt', '請幫我檢索全球最新一週的頂尖 AI 開源模型進展（包含架構變革、推論效能與評測指標），並彙整為結構化技術簡報。')
    },
    {
      icon: <Code2 className="w-4 h-4 text-zinc-400 group-hover:text-zinc-100 transition-colors" />,
      title: t('sugg_2_title', '高階演算法沙盒數值驗證'),
      desc: t('sugg_2_desc', '以 Python 沙盒即時編譯執行工程演算法與數值模型'),
      prompt: t('sugg_2_prompt', '請使用 Python 沙盒撰寫並驗證一個具備自適應權重的高階數值分析或圖論演算法，展示計算結果與執行效能指標。')
    },
    {
      icon: <FolderPlus className="w-4 h-4 text-zinc-400 group-hover:text-zinc-100 transition-colors" />,
      title: t('sugg_3_title', '工作區專案工程架構管理'),
      desc: t('sugg_3_desc', '安全受控沙盒環境下的工程架構建立與檔案 I/O'),
      prompt: t('sugg_3_prompt', '請在 workspace 目錄中建立系統架構藍圖 architecture.md，結構化定義模組規格與資料流模型，並列出目錄檔案驗證。')
    },
    {
      icon: <EyeOff className="w-4 h-4 text-zinc-400 group-hover:text-zinc-100 transition-colors" />,
      title: t('sugg_4_title', '反轉神作劇情解密與趣味防雷'),
      desc: t('sugg_4_desc', '探討經典反轉神作與真相，自動套用 ||黑幕防雷|| 互動解鎖'),
      prompt: t('sugg_4_prompt', '請推薦三部擁有震撼結局的經典反轉神作，並針對核心大結局真相使用 ||黑幕防雷|| 標籤與 <details> 折疊卡片進行隱藏，讓我親自點擊揭曉！')
    }
  ];

  const computerSuggestions = [
    {
      icon: <Monitor className="w-4 h-4 text-violet-400 group-hover:text-violet-200 transition-colors" />,
      title: t('comp_sugg_1_title', '擷取桌面並分析目前視窗'),
      desc: t('comp_sugg_1_desc', '截圖辨識畫面內容、作用中視窗與可點擊的 UI 元件'),
      prompt: t('comp_sugg_1_prompt', '請擷取目前的桌面畫面，並列出作用中視窗與螢幕上可見的主要應用程式和可操作項目。')
    },
    {
      icon: <Activity className="w-4 h-4 text-violet-400 group-hover:text-violet-200 transition-colors" />,
      title: t('comp_sugg_2_title', '系統效能與背景程序健檢'),
      desc: t('comp_sugg_2_desc', '即時檢視 CPU、記憶體、磁碟空間與高耗能程序'),
      prompt: t('comp_sugg_2_prompt', '請檢查我這台電腦目前的 CPU、記憶體、硬碟剩餘空間與記憶體佔用前 10 名的處理程序，給我一份簡明健檢報告。')
    },
    {
      icon: <HardDrive className="w-4 h-4 text-violet-400 group-hover:text-violet-200 transition-colors" />,
      title: t('comp_sugg_3_title', '檢視與整理下載／桌面檔案'),
      desc: t('comp_sugg_3_desc', '安全盤點 Desktop 與 Downloads 檔案分類與空間占用'),
      prompt: t('comp_sugg_3_prompt', '請先幫我列出桌面 (Desktop) 與下載 (Downloads) 資料夾的檔案清單並分類統計，先不要刪除或移動任何檔案，等我確認整理方案。')
    },
    {
      icon: <AppWindow className="w-4 h-4 text-violet-400 group-hover:text-violet-200 transition-colors" />,
      title: t('comp_sugg_4_title', '啟動應用程式或網頁自動化'),
      desc: t('comp_sugg_4_desc', '開啟記事本／瀏覽器並透過視覺與鍵鼠操控協助操作'),
      prompt: t('comp_sugg_4_prompt', '請幫我開啟記事本 (Notepad)，並在裡面輸入今日待辦事項清單範本後截圖確認畫面。')
    }
  ];

  const activeSuggestions = mode === 'computer' ? computerSuggestions : suggestions;
  const canSend = Boolean(inputText.trim() || uploadedFile || attachedImages.length > 0);

  return (
    <div className="flex-1 flex flex-col min-h-0 relative z-10 overflow-hidden">
      {/* Messages Scroll Container */}
      <div
        ref={scrollContainerRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto px-3 md:px-6 py-4 space-y-2"
      >
        {messages.length === 0 ? (
          /* Minimalist Obsidian Welcome Screen */
          <div className="h-full flex flex-col items-center justify-center max-w-2xl mx-auto text-center px-4 py-8">
            <div className={`w-11 h-11 rounded-xl bg-[#111113] border flex items-center justify-center mb-5 ${
              mode === 'computer' ? 'border-violet-500/35' : 'border-white/[0.08]'
            }`}>
              {mode === 'computer' ? (
                <Monitor className="w-6 h-6 text-violet-300" />
              ) : (
                <svg viewBox="0 0 24 24" fill="none" className="w-6 h-6 text-zinc-300" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M4 19L10.2 5.2C10.9 3.6 13.1 3.6 13.8 5.2L20 19" />
                  <path d="M7.5 14.5C9.8 13.2 14.2 13.2 16.5 14.5" />
                </svg>
              )}
            </div>

            <h2 className="text-2xl md:text-[28px] font-medium tracking-tight text-zinc-100 mb-2">
              {mode === 'computer'
                ? t('computer_welcome_title', 'Aether 電腦全域操控')
                : t('brand_name', 'Aether AI Studio')}
            </h2>
            <p className="text-[13px] text-zinc-500 max-w-md mb-5 leading-relaxed">
              {mode === 'computer'
                ? t('computer_welcome_desc', 'AI 可透過螢幕視覺、鍵鼠模擬、視窗管理與主機終端操控整台電腦，並內建操作前預覽確認、角落 Failsafe 與緊急停止保護。')
                : t('system_desc', '已就緒支援 Ollama 本地開源模型與各主流雲端 LLM 引擎。')}
            </p>

            {mode === 'computer' && (
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-violet-500/10 border border-violet-500/25 text-[11px] text-violet-200 mb-6">
                <ShieldCheck className="w-3.5 h-3.5 text-violet-300" />
                <span>
                  {t('computer_welcome_safety_badge', '目前安全模式：{mode} · 滑鼠移至左上角 (0,0) 可隨時緊急中止').replace(
                    '{mode}',
                    computerExecutionMode === 'confirm'
                      ? t('computer_mode_confirm', '確認')
                      : computerExecutionMode === 'auto'
                        ? t('computer_mode_auto', '自動')
                        : t('computer_mode_observe', '觀察')
                  )}
                </span>
              </div>
            )}

            {/* Quick Suggestion Cards */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 w-full text-left">
              {activeSuggestions.map((s, idx) => (
                <button
                  key={idx}
                  onClick={() => onSendMessage(s.prompt)}
                  className="p-3.5 rounded-xl bg-[#111113] hover:bg-[#161619] border border-white/[0.07] hover:border-white/[0.15] text-left transition-colors flex items-start gap-3 group active:scale-[0.99]"
                >
                  <div className="p-2 rounded-lg bg-[#18181B] border border-white/[0.07] shrink-0">
                    {s.icon}
                  </div>
                  <div className="min-w-0">
                    <h4 className="text-xs font-medium text-zinc-200 group-hover:text-white transition-colors">
                      {s.title}
                    </h4>
                    <p className="text-[11px] text-zinc-500 mt-0.5 line-clamp-2 leading-relaxed">
                      {s.desc}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="max-w-3xl mx-auto w-full space-y-1">
            {messages.map((m, idx) => (
              <MessageItem
                key={m.id || idx}
                message={m}
                isStreaming={
                  isStreaming &&
                  (streamingMessageId ? m.id === streamingMessageId : idx === messages.length - 1 && m.role === 'assistant')
                }
                onBookmarkToggle={onBookmarkToggle}
                onEditPrompt={onEditPrompt}
                onLoadToInput={(content) => {
                  setInputText(content);
                  if (textareaRef.current) {
                    textareaRef.current.focus();
                  }
                }}
                persona={personas.find((p) => p.id === m.persona_id) || activePersona}
                agentState={
                  isStreaming && (streamingMessageId ? m.id === streamingMessageId : idx === messages.length - 1)
                    ? agentState
                    : undefined
                }
              />
            ))}
          </div>
        )}
        <div ref={messagesEndRef} className="h-4" />
      </div>

      {/* Floating Scroll-to-Bottom Button */}
      {showScrollBottom && (
        <button
          onClick={() => scrollToBottom(true)}
          className="absolute bottom-36 right-6 md:right-10 px-3 py-1.5 rounded-full bg-[#18181B] border border-white/[0.12] hover:border-white/[0.22] text-zinc-200 hover:text-white transition-all flex items-center gap-1.5 z-30 shadow-lg text-xs font-medium"
          title={t('scroll_to_bottom', '滑至最底部')}
        >
          <ArrowDown className="w-3.5 h-3.5 text-zinc-400" />
          {isStreaming ? (
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse inline-block" />
              <span>{t('streaming_generating', '生成中')}</span>
            </span>
          ) : (
            <span>{t('scroll_to_bottom', '回到底部')}</span>
          )}
        </button>
      )}

      {/* Layered Workstation Composer Dock */}
      <div className="px-3 md:px-6 pb-4 md:pb-5 pt-2 max-w-3xl w-full mx-auto space-y-2">
        {topNotice}

        {/* Outer Tray (#111113) */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`relative rounded-2xl p-1.5 transition-colors border shadow-[0_12px_36px_rgba(0,0,0,0.5)] ${
            isDragging
              ? 'bg-[#16161A] border-white/30'
              : 'bg-[#111113] border-white/[0.09]'
          }`}
        >
          {/* Drag & Drop Visual Overlay */}
          {isDragging && (
            <div className="absolute inset-0 z-20 rounded-2xl bg-[#111113]/95 flex flex-col items-center justify-center border border-dashed border-white/30 text-zinc-200">
              <UploadCloud className="w-7 h-7 mb-1.5 text-zinc-300" />
              <p className="text-xs font-medium">{t('drag_drop_hint', '放開滑鼠即可將檔案上傳至工作區')}</p>
            </div>
          )}

          {/* Top Context Strip inside Outer Tray */}
          <div className="px-2 py-1 flex items-center justify-between gap-2 text-xs text-zinc-400 flex-wrap">
            <div className="flex items-center gap-1.5 min-w-0 flex-wrap">
              {/* Segmented Mode Switcher: Chat | Code | Computer */}
              {onToggleMode ? (
                <div className="flex items-center gap-0.5 bg-[#18181B] border border-white/[0.07] rounded-md p-0.5">
                  <button
                    type="button"
                    onClick={() => onToggleMode('chat')}
                    className={`flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                      mode === 'chat'
                        ? 'bg-white/[0.10] text-zinc-100'
                        : 'text-zinc-500 hover:text-zinc-200'
                    }`}
                  >
                    <MessageSquare className="w-3 h-3" />
                    <span>{t('mode_chat_short', '對話')}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onToggleMode('code')}
                    className={`flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                      mode === 'code'
                        ? 'bg-white/[0.10] text-zinc-100'
                        : 'text-zinc-500 hover:text-zinc-200'
                    }`}
                  >
                    <Terminal className="w-3 h-3" />
                    <span>Code</span>
                  </button>
                  <Tooltip
                    title={t('mode_computer', '電腦操控模式 (Aether Computer)')}
                    badge="PC"
                    badgeTone="violet"
                    placement="top"
                    content={t('computer_welcome_desc', 'AI 可即時檢視桌面畫面、辨識 UI 元件、控制滑鼠與鍵盤、管理視窗、啟動應用程式、執行系統指令、整理檔案與監控背景程序。')}
                  >
                    <button
                      type="button"
                      onClick={() => onToggleMode('computer')}
                      className={`flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                        mode === 'computer'
                          ? 'bg-violet-500/20 text-violet-100 border border-violet-500/30'
                          : 'text-zinc-500 hover:text-zinc-200'
                      }`}
                    >
                      <Monitor className="w-3 h-3" />
                      <span>{t('mode_computer_short', '電腦')}</span>
                    </button>
                  </Tooltip>
                </div>
              ) : (
                <span className="flex items-center gap-1.5 px-2 py-1 text-[11px] text-zinc-400">
                  <MessageSquare className="w-3.5 h-3.5 text-zinc-500" />
                  <span>
                    {mode === 'code'
                      ? t('code_mode', 'Code 模式')
                      : mode === 'computer'
                        ? t('computer_mode_short', '電腦操控')
                        : t('mode_chat_short', '對話')}
                  </span>
                </span>
              )}

              {/* Project Context & Code Execution Controls ONLY in Code Mode */}
              {mode === 'code' && (
                <>
                  <span className="text-zinc-700 select-none">|</span>
                  {onOpenNewProject ? (
                    <button
                      type="button"
                      onClick={onOpenNewProject}
                      className="flex items-center gap-1.5 px-2 py-0.5 rounded-md hover:bg-white/[0.06] text-zinc-300 hover:text-zinc-100 transition-colors min-w-0"
                      title={t('switch_project_tooltip', '點擊切換專案或工作資料夾')}
                    >
                      <FolderGit2 className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                      <span className="text-[11px] font-medium truncate max-w-[140px]">
                        {activeProject || t('root_workspace', 'Root')}
                      </span>
                      <ChevronDown className="w-3 h-3 text-zinc-500 shrink-0" />
                    </button>
                  ) : (
                    <span className="px-2 py-0.5 text-[11px] text-zinc-500 truncate max-w-[140px]">
                      {activeProject || 'Root'}
                    </span>
                  )}

                  <span className="text-zinc-700 select-none">|</span>
                  <div className="flex items-center gap-0.5 bg-[#18181B] border border-white/[0.07] rounded-md p-0.5">
                    {(['auto', 'accept_edit', 'turbo'] as CodeExecutionMode[]).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => onCodeExecutionModeChange?.(m)}
                        className={`px-1.5 py-0.5 rounded text-[10px] font-mono transition-colors ${
                          codeExecutionMode === m
                            ? 'bg-white/[0.10] text-zinc-100 font-medium'
                            : 'text-zinc-500 hover:text-zinc-300'
                        }`}
                      >
                        {m === 'accept_edit' ? 'Accept' : m === 'turbo' ? 'Turbo' : 'Auto'}
                      </button>
                    ))}
                  </div>

                  {onToggleTerminal && (
                    <button
                      type="button"
                      onClick={onToggleTerminal}
                      className={`flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono transition-colors border ${
                        isTerminalOpen
                          ? 'bg-white/[0.09] text-zinc-100 border-white/[0.16]'
                          : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.05] border-transparent'
                      }`}
                    >
                      <Terminal className="w-3 h-3" />
                      <span>{isTerminalOpen ? t('terminal_collapse', '收合終端') : t('terminal_expand', '終端機')}</span>
                    </button>
                  )}
                </>
              )}

              {/* Computer Control Mode Inline Controls */}
              {mode === 'computer' && (
                <>
                  <span className="text-zinc-700 select-none">|</span>
                  <div className="flex items-center gap-0.5 bg-[#18181B] border border-white/[0.07] rounded-md p-0.5">
                    {(['confirm', 'auto', 'observe'] as ComputerExecutionMode[]).map((m) => (
                      <Tooltip
                        key={m}
                        title={
                          m === 'confirm'
                            ? t('computer_mode_confirm', '確認')
                            : m === 'auto'
                              ? t('computer_mode_auto', '自動')
                              : t('computer_mode_observe', '觀察')
                        }
                        badge={
                          m === 'confirm'
                            ? t('computer_mode_confirm_badge', '推薦')
                            : m === 'auto'
                              ? t('computer_mode_auto_badge', '高效')
                              : t('computer_mode_observe_badge', '唯讀')
                        }
                        badgeTone={m === 'confirm' ? 'amber' : m === 'auto' ? 'emerald' : 'sky'}
                        placement="top"
                        content={
                          m === 'confirm'
                            ? t('computer_mode_confirm_tip', '只讀截圖與系統檢視自動執行；任何會移動滑鼠、輸入文字、開啟程式或修改檔案的動作，都會先於畫面標記目標並顯示懸浮確認列等待你核准。')
                            : m === 'auto'
                              ? t('computer_mode_auto_tip', '一般滑鼠點擊、打字、視窗切換與開啟程式會由 Agent 自主連續執行；唯有刪除檔案、強制結束程序、毀滅性指令或鎖定螢幕等高風險動作才會暫停請求確認。')
                              : t('computer_mode_observe_tip', '嚴格禁止任何會改變電腦狀態的操作（包含點擊、鍵盤輸入、啟動程式與修改檔案）。AI 僅能截圖、查看視窗與系統狀態，並為你提供操作指引。')
                        }
                      >
                        <button
                          type="button"
                          onClick={() => onComputerExecutionModeChange?.(m)}
                          className={`px-1.5 py-0.5 rounded text-[10px] font-medium flex items-center gap-1 transition-colors ${
                            computerExecutionMode === m
                              ? m === 'confirm'
                                ? 'bg-amber-500/20 text-amber-200'
                                : m === 'auto'
                                  ? 'bg-emerald-500/20 text-emerald-200'
                                  : 'bg-sky-500/20 text-sky-200'
                              : 'text-zinc-500 hover:text-zinc-300'
                          }`}
                        >
                          {m === 'confirm' ? (
                            <ShieldCheck className="w-2.5 h-2.5" />
                          ) : m === 'auto' ? (
                            <Zap className="w-2.5 h-2.5" />
                          ) : (
                            <Eye className="w-2.5 h-2.5" />
                          )}
                          <span>
                            {m === 'confirm'
                              ? t('computer_mode_confirm', '確認')
                              : m === 'auto'
                                ? t('computer_mode_auto', '自動')
                                : t('computer_mode_observe', '觀察')}
                          </span>
                        </button>
                      </Tooltip>
                    ))}
                  </div>

                  {onToggleComputerMonitor && (
                    <Tooltip
                      title={t('computer_monitor_title', '即時桌面監看')}
                      placement="top"
                      content={t('computer_monitor_toggle_tip', '開啟或收合右側即時桌面預覽、協作滑鼠控制與一鍵修復面板。')}
                    >
                      <button
                        type="button"
                        onClick={onToggleComputerMonitor}
                        className={`flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors border ${
                          isComputerMonitorOpen
                            ? 'bg-violet-500/15 text-violet-200 border-violet-500/35'
                            : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.05] border-transparent'
                        }`}
                      >
                        <Monitor className="w-3 h-3" />
                        <span>{t('computer_monitor_short', '螢幕監看')}</span>
                      </button>
                    </Tooltip>
                  )}

                  {isStreaming && onEmergencyStop && (
                    <Tooltip
                      title={t('computer_emergency_stop', '緊急停止所有操控')}
                      badge="E-Stop"
                      badgeTone="rose"
                      placement="top"
                      content={t('computer_emergency_stop_tip', '立即終止所有進行中的電腦操控回合、取消待核准動作並關閉螢幕光暈動畫。')}
                    >
                      <button
                        type="button"
                        onClick={onEmergencyStop}
                        className="flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/40 animate-pulse"
                      >
                        <OctagonAlert className="w-3 h-3 text-rose-400" />
                        <span>{t('computer_emergency_stop_short', '緊急停止')}</span>
                      </button>
                    </Tooltip>
                  )}
                </>
              )}
            </div>

            {/* Right Strip: 1.5x Speed Boost + Thinking Toggle + Temperature Presets */}
            <div className="flex items-center gap-1.5 shrink-0">
              {onToggleSpeedBoost && (
                <button
                  type="button"
                  onClick={onToggleSpeedBoost}
                  className={`flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] border transition-colors ${
                    speedBoost
                      ? 'bg-amber-500/15 text-amber-300 border-amber-400/35 font-medium'
                      : 'bg-[#18181B] text-zinc-500 hover:text-zinc-300 border-white/[0.07]'
                  }`}
                  title={
                    speedBoost
                      ? t('speed_boost_on_tip', '1.5x 加速模式已開啟：並行讀取工具、HTTP 長連線複用、緊湊上下文與批次推論加速')
                      : t('speed_boost_off_tip', '開啟 1.5x 加速模式（平行執行唯讀工具與精簡推理開銷）')
                  }
                >
                  <Zap className={`w-3 h-3 ${speedBoost ? 'text-amber-400' : ''}`} />
                  <span>{t('speed_boost_label', '1.5x 加速')}</span>
                </button>
              )}

              {onToggleThinking && (
                <button
                  type="button"
                  onClick={onToggleThinking}
                  className={`flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] border transition-colors ${
                    enableThinking
                      ? 'bg-white/[0.10] text-zinc-100 border-white/[0.18] font-medium'
                      : 'bg-[#18181B] text-zinc-500 hover:text-zinc-300 border-white/[0.07]'
                  }`}
                  title={enableThinking ? t('thinking_on_tip', '深度思考已開啟（回覆前先推論）') : t('thinking_off_tip', '極速直答模式（關閉前置思考以獲得秒回體驗）')}
                >
                  <BrainCircuit className="w-3 h-3" />
                  <span>{t('thinking_toggle_label', '思考')}</span>
                </button>
              )}

              {onTemperatureChange && (
                <div className="flex items-center gap-0.5 bg-[#18181B] border border-white/[0.07] rounded-md p-0.5 shrink-0">
                <button
                  type="button"
                  onClick={() => onTemperatureChange(0.2)}
                  className={`px-2 py-0.5 rounded text-[11px] transition-colors ${
                    temperature <= 0.3
                      ? 'bg-white/[0.10] text-zinc-100 font-medium'
                      : 'text-zinc-500 hover:text-zinc-300'
                  }`}
                  title={t('reasoning_precise_desc', '低隨機度 (0.2)，適合代碼架構、數學證明、嚴格邏輯')}
                >
                  {t('reasoning_precise', '精確 (0.2)')}
                </button>
                <button
                  type="button"
                  onClick={() => onTemperatureChange(0.7)}
                  className={`px-2 py-0.5 rounded text-[11px] transition-colors ${
                    temperature > 0.3 && temperature <= 0.8
                      ? 'bg-white/[0.10] text-zinc-100 font-medium'
                      : 'text-zinc-500 hover:text-zinc-300'
                  }`}
                  title={t('reasoning_balanced_desc', '均衡隨機度 (0.7)，適合綜合問答、系統工程、文檔解析')}
                >
                  {t('reasoning_balanced', '標準 (0.7)')}
                </button>
                <button
                  type="button"
                  onClick={() => onTemperatureChange(1.1)}
                  className={`px-2 py-0.5 rounded text-[11px] transition-colors ${
                    temperature > 0.8
                      ? 'bg-white/[0.10] text-zinc-100 font-medium'
                      : 'text-zinc-500 hover:text-zinc-300'
                  }`}
                  title={t('reasoning_creative_desc', '高隨機度 (1.1)，適合頭腦風暴、靈感探索、方案發散')}
                >
                  {t('reasoning_creative', '創意 (1.1)')}
                </button>
              </div>
              )}
            </div>
          </div>

          {/* Inner Input Card (#18181B) */}
          <div className="rounded-xl bg-[#18181B] border border-white/[0.08] focus-within:border-white/[0.18] transition-colors">
            {/* Hidden File Input */}
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept="image/*,.txt,.md,.py,.js,.ts,.json,.csv,.pdf,.html,.css"
              className="hidden"
              onChange={(e) => {
                if (e.target.files && e.target.files.length > 0) {
                  for (let i = 0; i < e.target.files.length; i++) {
                    const file = e.target.files[i];
                    if (file.type.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name)) {
                      processImageFile(file);
                    } else {
                      handleFileUpload(file);
                    }
                  }
                  e.target.value = '';
                }
              }}
            />

            {/* Uploaded File Chip */}
            {uploadedFile && (
              <div className="mx-3 mt-2.5 flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg bg-[#222227] border border-white/[0.09] text-xs text-zinc-200 max-w-md">
                <div className="flex items-center gap-2 overflow-hidden">
                  <div className="w-6 h-6 rounded-md bg-white/[0.07] flex items-center justify-center shrink-0">
                    <FileText className="w-3.5 h-3.5 text-zinc-300" />
                  </div>
                  <div className="flex flex-col min-w-0">
                    <span className="font-medium text-zinc-100 truncate">{uploadedFile.name}</span>
                    <span className="text-[10px] text-zinc-400 font-mono truncate">
                      {uploadedFile.path} ({t('workspace_mounted', '工作區已掛載')})
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setUploadedFile(null)}
                  className="text-zinc-500 hover:text-zinc-100 p-1 rounded hover:bg-white/[0.07] transition-colors shrink-0"
                  title={t('remove_attachment', '移除附加檔案')}
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            {/* Attached Images Thumbnail Preview Dock */}
            {attachedImages.length > 0 && (
              <div className="mx-3 mt-2.5 flex flex-wrap items-center gap-2 p-2 rounded-lg bg-[#222227] border border-white/[0.09]">
                {attachedImages.map((img, idx) => (
                  <div
                    key={img.id}
                    className="relative group rounded-lg overflow-hidden border border-white/[0.12] bg-black/50 w-16 h-16 shrink-0"
                  >
                    <img src={img.dataUrl} alt={img.name} className="w-full h-full object-cover" />
                    <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-transparent flex flex-col justify-between p-1 opacity-90 group-hover:opacity-100 transition-opacity">
                      <button
                        type="button"
                        onClick={() => removeAttachedImage(idx)}
                        className="self-end p-0.5 rounded-full bg-zinc-900/90 hover:bg-red-500 text-white transition-colors"
                        title={t('remove_image', '移除此圖片')}
                      >
                        <X className="w-2.5 h-2.5" />
                      </button>
                      <span className="text-[9px] text-zinc-200 truncate font-mono px-0.5" title={img.name}>
                        {img.name}
                      </span>
                    </div>
                  </div>
                ))}
                <div className="text-[11px] text-zinc-400 flex items-center gap-1.5 px-2 py-1 font-mono">
                  <ImageIcon className="w-3.5 h-3.5 text-zinc-400" />
                  <span>{t('images_loaded', '{count} 張圖片已載入').replace('{count}', String(attachedImages.length))}</span>
                </div>
              </div>
            )}

            <textarea
              ref={textareaRef}
              rows={1}
              value={inputText}
              onChange={handleInputResize}
              onKeyDown={handleKeyDown}
              onPaste={handlePaste}
              placeholder={
                attachedImages.length > 0
                  ? t('placeholder_attached_images', '已附加 {count} 張圖像，按 Enter 發送進行多模態分析...').replace('{count}', String(attachedImages.length))
                  : uploadedFile
                    ? t('placeholder_attached_file', '已附加「{name}」，按 Enter 發送或輸入分析要求...').replace('{name}', uploadedFile.name)
                    : mode === 'computer'
                      ? t('computer_placeholder', '輸入要讓 AI 操控電腦執行的任務，例如：截圖檢查畫面、開啟軟體、整理桌面檔案或執行系統命令...')
                      : t('chat_placeholder', '輸入指令、問題，或貼上截圖 / 拖曳檔案至此...')
              }
              disabled={isStreaming}
              className="w-full bg-transparent px-3.5 pt-3 pb-1.5 text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none resize-none max-h-80 overflow-y-auto leading-relaxed whitespace-pre-wrap selection:bg-white/20"
            />

            {/* Bottom Action Bar inside Inner Card */}
            <div className="px-2 pb-2 pt-1 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1 min-w-0">
                {/* Attach File (+) */}
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isUploading || isStreaming}
                  className="w-7 h-7 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07] transition-colors flex items-center justify-center shrink-0"
                  title={t('upload_file', '上傳檔案')}
                >
                  {isUploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
                </button>

                {/* Inline Model Switcher (mirrors "+ Orchestrator Model v" in the reference) */}
                {modelConfig && (
                  <div className="relative" ref={modelMenuRef}>
                    <button
                      type="button"
                      onClick={() => setIsModelMenuOpen((prev) => !prev)}
                      className="flex items-center gap-1.5 px-2 py-1 rounded-lg text-xs text-zinc-300 hover:text-white hover:bg-white/[0.07] transition-colors max-w-[220px]"
                      title={t('available_models', '切換模型')}
                    >
                      <span
                        className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                          modelConfig.model ? 'bg-emerald-400' : 'bg-amber-400'
                        }`}
                      />
                      <span className="truncate font-medium text-[12px]">
                        {modelConfig.model || t('no_model_selected', '未選取模型')}
                      </span>
                      <ChevronDown className="w-3 h-3 text-zinc-500 shrink-0" />
                    </button>

                    {isModelMenuOpen && (
                      <div className="absolute left-0 bottom-full mb-2 w-64 bg-[#18181B] border border-white/[0.11] rounded-xl shadow-2xl py-1.5 z-50 animate-in fade-in zoom-in-95 duration-150">
                        <div className="px-3 py-1.5 border-b border-white/[0.07] flex items-center justify-between">
                          <span className="text-[11px] font-medium text-zinc-400 flex items-center gap-1.5">
                            <Cpu className="w-3.5 h-3.5 text-zinc-400" />
                            {t('available_models', '可用模型列表')}
                          </span>
                          {onRefreshModels && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onRefreshModels();
                              }}
                              disabled={isProbingModels}
                              className="p-1 rounded-md hover:bg-white/[0.07] text-zinc-400 hover:text-zinc-100 transition-colors"
                              title={t('refresh', '重新整理')}
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${isProbingModels ? 'animate-spin' : ''}`} />
                            </button>
                          )}
                        </div>

                        <div className="max-h-56 overflow-y-auto py-1">
                          {isProbingModels && availableModels.length === 0 ? (
                            <div className="px-3 py-4 text-center text-xs text-zinc-400 flex items-center justify-center gap-2">
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              <span>{t('probing_models', '探測模型中...')}</span>
                            </div>
                          ) : availableModels.length > 0 ? (
                            availableModels.map((m) => {
                              const isCurrent = m === modelConfig.model;
                              return (
                                <button
                                  key={m}
                                  type="button"
                                  onClick={() => {
                                    onSelectModel?.(m);
                                    setIsModelMenuOpen(false);
                                  }}
                                  className={`w-full px-3 py-1.5 text-left text-xs font-mono flex items-center justify-between transition-colors ${
                                    isCurrent
                                      ? 'text-zinc-100 font-medium bg-white/[0.08]'
                                      : 'text-zinc-400 hover:bg-white/[0.05] hover:text-zinc-100'
                                  }`}
                                >
                                  <span className="truncate pr-2">{m}</span>
                                  {isCurrent && <Check className="w-3.5 h-3.5 text-zinc-100 shrink-0" />}
                                </button>
                              );
                            })
                          ) : (
                            <div className="px-3 py-3 text-center text-xs text-zinc-400">
                              {t('no_models_detected', '尚未探測到模型')}
                            </div>
                          )}
                        </div>

                        {onOpenSettings && (
                          <div className="pt-1 mt-1 border-t border-white/[0.07] px-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setIsModelMenuOpen(false);
                                onOpenSettings('model');
                              }}
                              className="w-full px-2.5 py-1.5 rounded-lg text-xs font-medium text-zinc-300 hover:text-white hover:bg-white/[0.06] flex items-center justify-center gap-1.5 transition-colors"
                            >
                              <Settings2 className="w-3.5 h-3.5" />
                              <span>{t('open_model_settings', '端點與引擎設定...')}</span>
                            </button>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {/* Prompt Enhancer */}
                <button
                  type="button"
                  onClick={handleEnhancePrompt}
                  disabled={!inputText.trim() || isEnhancing || isStreaming}
                  className={`px-2 py-1 rounded-lg transition-colors flex items-center gap-1 text-xs shrink-0 ${
                    inputText.trim() && !isStreaming
                      ? 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07]'
                      : 'text-zinc-600 cursor-not-allowed'
                  }`}
                  title={
                    temperature <= 0.3
                      ? t('prompt_enhance_tooltip_precise', '根據精確嚴謹模式深度擴展 Prompt 架構與約束')
                      : temperature >= 0.9
                        ? t('prompt_enhance_tooltip_creative', '根據發散創意模式激發前瞻性創新與靈感')
                        : t('prompt_enhance_tooltip_balanced', '結構化潤色並擴展提示詞')
                  }
                >
                  {isEnhancing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                  <span className="hidden sm:inline text-[11px]">
                    {isEnhancing ? t('enhancing', '優化中...') : t('prompt_enhancer', '優化')}
                  </span>
                </button>

                {prevPromptBeforeEnhance !== null && (
                  <button
                    type="button"
                    onClick={handleUndoEnhance}
                    className="px-2 py-1 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07] text-[11px] flex items-center gap-1 transition-colors"
                    title={t('undo_enhance_tooltip', '復原為優化前的原始提示詞')}
                  >
                    <X className="w-3 h-3" />
                    <span>{t('undo_enhance', '復原')}</span>
                  </button>
                )}
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                {inputText.length > 0 && (
                  <span className="text-[11px] font-mono text-zinc-500 px-1 hidden sm:inline">
                    {inputText.length}
                  </span>
                )}

                {/* Voice Input */}
                <button
                  type="button"
                  onClick={toggleListening}
                  disabled={isStreaming}
                  className={`w-7 h-7 rounded-lg transition-colors flex items-center justify-center ${
                    isListening
                      ? 'bg-red-500/15 text-red-300 border border-red-500/30'
                      : 'text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.07]'
                  }`}
                  title={isListening ? t('voice_listening', '聆聽中...') : t('voice_input', '語音輸入')}
                >
                  {isListening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                </button>

                {/* Primary Circular Send / Stop Button (matches the crisp white circle CTA in reference) */}
                {isStreaming ? (
                  <button
                    type="button"
                    onClick={onStopGeneration}
                    className="w-8 h-8 rounded-full bg-zinc-100 hover:bg-white text-zinc-950 flex items-center justify-center transition-colors active:scale-95"
                    title={t('stop_generation', '停止生成')}
                  >
                    <Square className="w-3.5 h-3.5 fill-current" />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={handleSubmit}
                    disabled={!canSend}
                    className={`w-8 h-8 rounded-full flex items-center justify-center transition-colors ${
                      canSend
                        ? 'bg-zinc-100 hover:bg-white text-zinc-950 active:scale-95'
                        : 'bg-white/[0.08] text-zinc-600 cursor-not-allowed'
                    }`}
                    title={t('send', '發送')}
                  >
                    <ArrowUp className="w-4 h-4 stroke-[2.25]" />
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
export default ChatView;
