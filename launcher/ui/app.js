// Aether AI Studio - Tauri launcher logic: custom controls, eco mode, self-update and i18n

const I18N = {
  "zh-TW": {
    app_subtitle: "桌面代理運行環境 • Tauri + Rust",
    update_checking_title: "自動更新檢查中...",
    update_checking_desc: "正在向官方 GitHub 驗證最新發行版本與倉庫狀態",
    update_latest_title: "已是最新正式版 v{version}",
    update_latest_desc: "GitHub 遠端發行與本地版本一致，無需更新",
    btn_recheck: "重新檢查",
    update_available_title: "發現新版本 v{version}",
    btn_update_now: "立即更新專案",
    btn_update_full: "一鍵全面更新 (專案與啟動器)",
    btn_updating: "正在更新中...",
    btn_update_launcher: "更新啟動器",
    btn_updating_launcher: "正在下載並更換啟動器...",
    launcher_update_success: "啟動器已更新完畢，即將自動重新啟動。",
    launcher_update_fail: "啟動器更新失敗: ",
    update_success_title: "已成功更新至最新版",
    update_failed: "更新失敗: ",
    update_error_title: "離線或更新檢查略過",
    install_tag: "Setup Wizard",
    install_title: "一鍵自動安裝 Aether AI Studio",
    install_desc: "尚未偵測到核心系統。點擊按鈕將自動從官方 GitHub 下載核心檔案、配置 Python 相依套件並建立桌面捷徑。",
    btn_install_now: "一鍵自動安裝與配置",
    btn_installing: "正在自動下載核心檔案與安裝依賴套件 (請稍候)...",
    install_success: "Aether AI Studio 核心檔案與相依套件已自動安裝完成。",
    install_failed: "安裝失敗: ",
    confirm_install: "尚未安裝 Aether AI Studio 核心檔案，是否立即執行一鍵自動安裝？",
    btn_retry: "重試",
    env_project_dir: "專案目錄",
    env_python: "Python",
    env_detecting: "偵測中...",
    env_project_not_found: "未找到專案目錄",
    env_python_ready: "已就緒 (Python 3)",
    env_python_not_found: "未偵測到 Python",
    env_port: "監聽埠號 (Port)",
    env_core_ready: "核心環境就緒",
    env_core_missing: "環境缺失",
    stepper_up_title: "增加埠號 (+1)",
    stepper_down_title: "減少埠號 (-1)",
    section_mode_title: "啟動模式",
    tag_recommend: "推薦",
    tag_cli: "即時日誌",
    desktop_title: "獨立原生桌面版",
    desktop_desc: "獨立原生視窗應用 • 沉浸專注無干擾 • 實時推論 HUD 與即時畫布",
    desktop_btn: "啟動桌面版",
    desktop_launching: "正在啟動原生獨立桌面版...",
    desktop_success: "原生獨立桌面視窗已開啟",
    cli_title: "終端命令列版",
    cli_desc: "在獨立終端視窗運行伺服器 • 實時監控 22 大工具調用日誌與推理進度",
    cli_btn: "啟動終端版",
    cli_launching: "正在開啟獨立終端命令列視窗...",
    cli_success: "終端視窗已啟動，實時日誌監控中",
    browser_title: "一般網頁瀏覽器版",
    browser_desc: "啟動本地後端伺服器，並自動在預設瀏覽器分頁開啟使用",
    browser_btn: "開啟瀏覽器",
    browser_launching: "正在啟動伺服器並開啟瀏覽器...",
    browser_success: "伺服器就緒，已開啟瀏覽器",
    btn_launching: "啟動中...",
    footer_shortcut: "建立桌面捷徑",
    footer_open_folder: "開啟專案目錄",
    footer_update_launcher: "更新啟動器",
    footer_health_check: "環境健康檢查",
    footer_reinstall: "重新安裝/修復核心",
    confirm_reinstall: "是否重新安裝/修復 Aether AI Studio 核心檔案與相依套件？",
    footer_status_standby: "Aether AI Studio v{version} • 狀態：待命中",
    shortcut_success: "已成功在您的 Windows 桌面建立「Aether AI Studio」捷徑。",
    shortcut_fail: "建立捷徑失敗: ",
    open_folder_fail: "開啟目錄失敗: ",
    health_check_fail: "啟動診斷失敗: ",
    launch_error: "啟動出錯: ",
    btn_close_all_clients: "一鍵關閉所有客戶端",
    btn_closing_clients: "正在終止客戶端與伺服器進程...",
    close_all_success: "已成功終止 {count} 個相關客戶端與背景進程。",
    close_all_none: "目前沒有檢測到正在運行的相關客戶端或背景進程。",
    close_all_fail: "終止進程失敗: ",
    btn_confirm: "確定",
    btn_cancel: "取消",
    update_launcher_step_failed: "專案已更新完成，但啟動器更新失敗: ",
    toast_dismiss: "關閉",
    ollama_autostart_title: "自動開啟本機 Ollama 引擎",
    ollama_autostart_badge: "整合最完整 · 推薦",
    ollama_autostart_desc: "Ollama 與 Aether 的整合最完整（背景自動啟動、模型預熱秒回、一鍵下載與即時日誌）；若改用 LM Studio 或雲端 API，可關閉此項以免背景佔用記憶體。"
  },
  "zh-CN": {
    app_subtitle: "桌面代理运行环境 • Tauri + Rust",
    update_checking_title: "自动更新检查中...",
    update_checking_desc: "正在向官方 GitHub 验证最新发行版本与仓库状态",
    update_latest_title: "已是最新正式版 v{version}",
    update_latest_desc: "GitHub 远端发行与本地版本一致，无需更新",
    btn_recheck: "重新检查",
    update_available_title: "发现新版本 v{version}",
    btn_update_now: "立即更新项目",
    btn_update_full: "一键全面更新 (项目与启动器)",
    btn_updating: "正在更新中...",
    btn_update_launcher: "更新启动器",
    btn_updating_launcher: "正在下载并更换启动器...",
    launcher_update_success: "启动器已更新完毕，即将自动重新启动。",
    launcher_update_fail: "启动器更新失败: ",
    update_success_title: "已成功更新至最新版",
    update_failed: "更新失败: ",
    update_error_title: "离线或更新检查略过",
    install_tag: "Setup Wizard",
    install_title: "一键自动安装 Aether AI Studio",
    install_desc: "尚未检测到核心系统。点击按钮将自动从官方 GitHub 下载核心文件、配置 Python 依赖并创建桌面快捷方式。",
    btn_install_now: "一键自动安装与配置",
    btn_installing: "正在自动下载核心文件与安装依赖包 (请稍候)...",
    install_success: "Aether AI Studio 核心文件与依赖包已自动安装完成。",
    install_failed: "安装失败: ",
    confirm_install: "尚未安装 Aether AI Studio 核心文件，是否立即执行一键自动安装？",
    btn_retry: "重试",
    env_project_dir: "项目目录",
    env_python: "Python",
    env_detecting: "检测中...",
    env_project_not_found: "未找到项目目录",
    env_python_ready: "已就绪 (Python 3)",
    env_python_not_found: "未检测到 Python",
    env_port: "监听端口 (Port)",
    env_core_ready: "核心环境就绪",
    env_core_missing: "环境缺失",
    stepper_up_title: "增加端口号 (+1)",
    stepper_down_title: "减少端口号 (-1)",
    section_mode_title: "启动模式",
    tag_recommend: "推荐",
    tag_cli: "实时日志",
    desktop_title: "独立原生桌面版",
    desktop_desc: "独立原生窗口应用 • 沉浸专注无干扰 • 实时推理 HUD 与即时画布",
    desktop_btn: "启动桌面版",
    desktop_launching: "正在启动原生独立桌面版...",
    desktop_success: "原生独立桌面窗口已开启",
    cli_title: "终端命令行版",
    cli_desc: "在独立终端窗口运行服务器 • 实时监控 22 大工具调用日志与推理进度",
    cli_btn: "启动终端版",
    cli_launching: "正在开启独立终端命令行窗口...",
    cli_success: "终端窗口已启动，实时日志监控中",
    browser_title: "一般网页浏览器版",
    browser_desc: "启动本地后端服务器，并自动在默认浏览器标签页打开使用",
    browser_btn: "开启浏览器",
    browser_launching: "正在启动服务器并开启浏览器...",
    browser_success: "服务器就绪，已开启浏览器",
    btn_launching: "启动中...",
    footer_shortcut: "创建桌面快捷方式",
    footer_open_folder: "打开项目目录",
    footer_update_launcher: "更新启动器",
    footer_health_check: "环境健康检查",
    footer_reinstall: "重新安装/修复核心",
    confirm_reinstall: "是否重新安装/修复 Aether AI Studio 核心文件与依赖包？",
    footer_status_standby: "Aether AI Studio v{version} • 状态：待命中",
    shortcut_success: "已成功在您的 Windows 桌面创建「Aether AI Studio」快捷方式。",
    shortcut_fail: "创建快捷方式失败: ",
    open_folder_fail: "打开目录失败: ",
    health_check_fail: "启动诊断失败: ",
    launch_error: "启动出错: ",
    btn_close_all_clients: "一键关闭所有客户端",
    btn_closing_clients: "正在终止客户端与服务器进程...",
    close_all_success: "已成功终止 {count} 个相关客户端与后台进程。",
    close_all_none: "目前没有检测到正在运行的相关客户端或后台进程。",
    close_all_fail: "终止进程失败: ",
    btn_confirm: "确定",
    btn_cancel: "取消",
    update_launcher_step_failed: "项目已更新完成，但启动器更新失败: ",
    toast_dismiss: "关闭",
    ollama_autostart_title: "自动开启本地 Ollama 引擎",
    ollama_autostart_badge: "整合最完整 · 推荐",
    ollama_autostart_desc: "Ollama 与 Aether 的整合最完整（后台自动启动、模型预热秒回、一键下载与实时日志）；若改用 LM Studio 或云端 API，可关闭此项以免后台占用内存。"
  },
  "en": {
    app_subtitle: "Desktop Agent Runtime • Tauri + Rust",
    update_checking_title: "Checking for updates...",
    update_checking_desc: "Verifying latest release and repository status on GitHub",
    update_latest_title: "Up to date (v{version})",
    update_latest_desc: "Remote GitHub release matches local version, no update needed",
    btn_recheck: "Recheck",
    update_available_title: "New Version Available: v{version}",
    btn_update_now: "Update Project",
    btn_update_full: "One-Click Full Update (App & Launcher)",
    btn_updating: "Updating...",
    btn_update_launcher: "Update Launcher",
    btn_updating_launcher: "Downloading new launcher...",
    launcher_update_success: "Launcher updated, restarting now.",
    launcher_update_fail: "Launcher update failed: ",
    update_success_title: "Successfully updated to latest version",
    update_failed: "Update failed: ",
    update_error_title: "Offline or update check skipped",
    install_tag: "Setup Wizard",
    install_title: "One-Click Install Aether AI Studio",
    install_desc: "Core system not detected. Click below to download core files from GitHub, configure Python dependencies, and create a desktop shortcut.",
    btn_install_now: "One-Click Auto Install",
    btn_installing: "Downloading core files & installing dependencies...",
    install_success: "Aether AI Studio core files and dependencies installed successfully.",
    install_failed: "Installation failed: ",
    confirm_install: "Core files not found. Would you like to run one-click auto installation now?",
    btn_retry: "Retry",
    env_project_dir: "Project Dir",
    env_python: "Python",
    env_detecting: "Detecting...",
    env_project_not_found: "Project directory not found",
    env_python_ready: "Ready (Python 3)",
    env_python_not_found: "Python not found",
    env_port: "Port",
    env_core_ready: "Core Environment Ready",
    env_core_missing: "Environment Missing",
    stepper_up_title: "Increase Port (+1)",
    stepper_down_title: "Decrease Port (-1)",
    section_mode_title: "Launch Mode",
    tag_recommend: "Recommended",
    tag_cli: "Live Logs",
    desktop_title: "Standalone Desktop App",
    desktop_desc: "Dedicated native window • Distraction-free workspace • Real-time HUD & live canvas",
    desktop_btn: "Launch Desktop",
    desktop_launching: "Launching standalone desktop app...",
    desktop_success: "Native desktop window opened",
    cli_title: "Terminal CLI Mode",
    cli_desc: "Runs server in a dedicated console window • Real-time logs for all 22 tools & reasoning",
    cli_btn: "Launch CLI",
    cli_launching: "Opening dedicated terminal window...",
    cli_success: "Terminal launched, monitoring live logs",
    browser_title: "Web Browser Mode",
    browser_desc: "Starts local backend server and automatically opens your default web browser",
    browser_btn: "Launch Browser",
    browser_launching: "Starting server and opening browser...",
    browser_success: "Server ready, browser opened",
    btn_launching: "Launching...",
    footer_shortcut: "Create Shortcut",
    footer_open_folder: "Open Folder",
    footer_update_launcher: "Update Launcher",
    footer_health_check: "Health Check",
    footer_reinstall: "Reinstall / Repair",
    confirm_reinstall: "Reinstall / repair the Aether AI Studio core files and dependencies?",
    footer_status_standby: "Aether AI Studio v{version} • Status: Standby",
    shortcut_success: "Created 'Aether AI Studio' shortcut on Desktop.",
    shortcut_fail: "Failed to create shortcut: ",
    open_folder_fail: "Failed to open folder: ",
    health_check_fail: "Failed to launch health check: ",
    launch_error: "Launch error: ",
    btn_close_all_clients: "Close All Clients",
    btn_closing_clients: "Terminating client & server processes...",
    close_all_success: "Terminated {count} client & background processes.",
    close_all_none: "No active client or background processes detected.",
    close_all_fail: "Failed to terminate processes: ",
    btn_confirm: "OK",
    btn_cancel: "Cancel",
    update_launcher_step_failed: "The project was updated, but the launcher update failed: ",
    toast_dismiss: "Dismiss",
    ollama_autostart_title: "Auto-start Local Ollama Engine",
    ollama_autostart_badge: "Best Integration · Recommended",
    ollama_autostart_desc: "Ollama has the deepest integration with Aether (auto-start, instant warmup, 1-click download & live logs). Turn off if you use LM Studio or cloud APIs."
  },
  "ja": {
    app_subtitle: "デスクトップエージェント環境 • Tauri + Rust",
    update_checking_title: "アップデートを確認中...",
    update_checking_desc: "公式 GitHub で最新リリースとリポジトリの状態を確認しています",
    update_latest_title: "最新バージョンです (v{version})",
    update_latest_desc: "リモートのリリースとローカルのバージョンは一致しています",
    btn_recheck: "再確認",
    update_available_title: "新バージョン v{version} が利用可能",
    btn_update_now: "プロジェクト更新",
    btn_updating: "更新中...",
    btn_update_full: "ワンクリック一括更新 (アプリ & 起動ツール)",
    btn_update_launcher: "起動ツール更新",
    btn_updating_launcher: "新しい起動ツールをダウンロード中...",
    launcher_update_success: "起動ツールが更新されました。再起動中...",
    launcher_update_fail: "起動ツールの更新に失敗しました: ",
    update_success_title: "最新バージョンへの更新が完了しました",
    update_failed: "更新失敗: ",
    update_error_title: "オフラインまたは更新チェックをスキップ",
    install_tag: "Setup Wizard",
    install_title: "Aether AI Studio ワンクリック自動インストール",
    install_desc: "コアシステムが検出されません。ボタンをクリックするとGitHubから自動ダウンロードし、Python環境とショートカットを設定します。",
    btn_install_now: "ワンクリック自動インストール",
    btn_installing: "コアファイルをダウンロードし依存関係をインストール中...",
    install_success: "Aether AI Studio のインストールが完了しました。",
    install_failed: "インストール失敗: ",
    confirm_install: "コアファイルが見つかりません。今すぐワンクリック自動インストールを実行しますか？",
    btn_retry: "再試行",
    env_project_dir: "プロジェクト",
    env_python: "Python",
    env_detecting: "検出中...",
    env_project_not_found: "プロジェクトが見つかりません",
    env_python_ready: "準備完了 (Python 3)",
    env_python_not_found: "Pythonが見つかりません",
    env_port: "ポート (Port)",
    env_core_ready: "コア環境準備完了",
    env_core_missing: "環境が不足しています",
    stepper_up_title: "ポート番号を増やす (+1)",
    stepper_down_title: "ポート番号を減らす (-1)",
    section_mode_title: "起動モード",
    tag_recommend: "おすすめ",
    tag_cli: "ライブログ",
    desktop_title: "独立デスクトップ版",
    desktop_desc: "独立したネイティブウィンドウ • 没入感のある作業空間 • リアルタイムHUD＆キャンバス",
    desktop_btn: "デスクトップ版を起動",
    desktop_launching: "独立デスクトップ版を起動しています...",
    desktop_success: "デスクトップウィンドウが開きました",
    cli_title: "ターミナルCLI版",
    cli_desc: "専用ターミナルでサーバーを実行 • 22種類のツール実行と推論ログをリアルタイム監視",
    cli_btn: "CLI版を起動",
    cli_launching: "専用ターミナルウィンドウを開いています...",
    cli_success: "ターミナルでサーバーが起動しました",
    browser_title: "Webブラウザ版",
    browser_desc: "ローカルサーバーを起動し、デフォルトのブラウザで自動的に開きます",
    browser_btn: "ブラウザを起動",
    browser_launching: "サーバーを起動しブラウザを開いています...",
    browser_success: "サーバー準備完了、ブラウザを開きました",
    btn_launching: "起動中...",
    footer_shortcut: "ショートカット作成",
    footer_open_folder: "フォルダを開く",
    footer_reinstall: "コアを再インストール/修復",
    confirm_reinstall: "Aether AI Studio のコアファイルと依存関係を再インストール/修復しますか？",
    footer_update_launcher: "起動ツール更新",
    footer_health_check: "システム健全性診断",
    footer_status_standby: "Aether AI Studio v{version} • 状態：待機中",
    shortcut_success: "デスクトップに「Aether AI Studio」ショートカットを作成しました。",
    shortcut_fail: "ショートカット作成失敗: ",
    open_folder_fail: "フォルダを開けませんでした: ",
    health_check_fail: "診断の起動に失敗しました: ",
    launch_error: "起動エラー: ",
    btn_close_all_clients: "全クライアントを一括終了",
    btn_closing_clients: "クライアントとサーバープロセスを終了中...",
    close_all_success: "{count} 個の関連クライアントおよびバックグラウンドプロセスを終了しました。",
    close_all_none: "実行中のクライアントまたはバックグラウンドプロセスは検出されませんでした。",
    close_all_fail: "プロセスの終了に失敗しました: ",
    btn_confirm: "OK",
    btn_cancel: "キャンセル",
    update_launcher_step_failed: "プロジェクトは更新されましたが、起動ツールの更新に失敗しました: ",
    toast_dismiss: "閉じる",
    ollama_autostart_title: "ローカル Ollama エンジンを自動起動",
    ollama_autostart_badge: "統合が最も充実 · 推奨",
    ollama_autostart_desc: "Ollama は Aether との統合が最も充実しています（自動起動・モデル事前ロード・ワンクリック取得・ライブログ）。LM Studio やクラウド API を使う場合はオフにできます。"
  }
};

const LANG_META = {
  "zh-TW": { label: "繁體中文" },
  "zh-CN": { label: "简体中文" },
  "en": { label: "English" },
  "ja": { label: "日本語" }
};

const SVG_ICONS = {
  check: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
  warn: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
  error: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>',
  info: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>',
  spinner: '<svg class="icon-svg spin" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-6.219-8.56"/></svg>',
  download: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
  arrow: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>',
  stop: '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>'
};

const PORT_MIN = 1024;
const PORT_MAX = 65535;
const PORT_DEFAULT = 8000;

let currentLang = "zh-TW";

function getSavedLang() {
  let saved = null;
  try {
    saved = localStorage.getItem("aether_language");
  } catch {
    // storage unavailable
  }
  if (saved && I18N[saved]) return saved;

  const nav = (navigator.language || "").toLowerCase();
  if (nav.includes("cn") || nav.includes("hans")) return "zh-CN";
  if (nav.includes("ja")) return "ja";
  if (nav.includes("en")) return "en";
  return "zh-TW";
}

function savePref(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // preferences are optional
  }
}

function t(key, vars = {}) {
  const dict = I18N[currentLang] || I18N["zh-TW"];
  let str = dict[key] || I18N["zh-TW"][key] || key;
  for (const [k, v] of Object.entries(vars)) {
    str = str.split(`{${k}}`).join(String(v));
  }
  return str;
}

// -------------------------------------------------------------
// Resilient Tauri IPC Resolver
// -------------------------------------------------------------
let _invokeFn = null;

async function getInvokeFn(maxRetries = 60, intervalMs = 50) {
  if (_invokeFn) return _invokeFn;

  for (let i = 0; i < maxRetries; i++) {
    if (window.__TAURI__?.core?.invoke) {
      _invokeFn = window.__TAURI__.core.invoke;
      return _invokeFn;
    }
    if (window.__TAURI__?.invoke) {
      _invokeFn = window.__TAURI__.invoke;
      return _invokeFn;
    }
    if (window.__TAURI_INTERNALS__?.invoke) {
      _invokeFn = window.__TAURI_INTERNALS__.invoke;
      return _invokeFn;
    }
    await new Promise((r) => setTimeout(r, intervalMs));
  }
  return null;
}

const invoke = async (cmd, args = {}) => {
  const fn = await getInvokeFn();
  if (fn) {
    return fn(cmd, args);
  }
  throw new Error("Tauri API is not available in standard browser environment.");
};

// -------------------------------------------------------------
// UI State & Elements
// -------------------------------------------------------------
let lastSystemInfo = null;
let lastUpdateResult = null;
let lastUpdateError = null;
let isSystemReady = false;

const launcherContainer = document.getElementById("launcher-container");
const projectPathEl = document.getElementById("project-path-display");
const pythonStatusEl = document.getElementById("python-status-display");
const systemReadyDot = document.getElementById("system-ready-dot");
const systemReadyText = document.getElementById("system-ready-text");
const serverPortInput = document.getElementById("server-port");

const updateBanner = document.getElementById("update-banner");
const updateIcon = document.getElementById("update-icon");
const updateTitle = document.getElementById("update-title");
const updateDesc = document.getElementById("update-desc");
const updateAction = document.getElementById("update-action");
const footerStatusBar = document.getElementById("footer-status-bar");

const btnLaunchDesktop = document.getElementById("btn-launch-desktop");
const btnLaunchCli = document.getElementById("btn-launch-cli");
const btnLaunchBrowser = document.getElementById("btn-launch-browser");

const btnCreateShortcut = document.getElementById("btn-create-shortcut");
const btnOpenFolder = document.getElementById("btn-open-folder");
const btnReinstallCore = document.getElementById("btn-reinstall-core");
const btnSelfUpdateLauncher = document.getElementById("btn-self-update-launcher");
const btnHealthCheck = document.getElementById("btn-health-check");
const btnCloseAll = document.getElementById("btn-close-all");
const installBanner = document.getElementById("install-banner");
const btnInstallCore = document.getElementById("btn-install-core");
const installBtnText = document.getElementById("install-btn-text");

const TONE_CLASSES = ["tone-ok", "tone-warn", "tone-err", "tone-info"];

function setTone(el, tone) {
  if (!el) return;
  el.classList.remove(...TONE_CLASSES);
  if (tone) el.classList.add(`tone-${tone}`);
}

function knownVersion() {
  return lastSystemInfo?.current_version || lastUpdateResult?.current_version || "";
}

// -------------------------------------------------------------
// Footer status line
// -------------------------------------------------------------
let footerStatus = { key: "footer_status_standby", vars: null, text: null, tone: null };

function renderFooterStatus() {
  if (!footerStatusBar) return;
  let text = footerStatus.text;
  if (footerStatus.key) {
    const vars = { version: knownVersion(), ...(footerStatus.vars || {}) };
    text = t(footerStatus.key, vars);
    if (!vars.version) text = text.replace(/\s*v(?=\s)/, "");
  }
  footerStatusBar.textContent = text || "";
  footerStatusBar.title = text || "";
  setTone(footerStatusBar, footerStatus.tone);
}

function setStatusKey(key, vars = null, tone = null) {
  footerStatus = { key, vars, text: null, tone };
  renderFooterStatus();
}

function setStatusText(text, tone = null) {
  footerStatus = { key: null, vars: null, text: String(text), tone };
  renderFooterStatus();
}

// -------------------------------------------------------------
// Toasts and confirm dialog (static SVG icons + strict textContent for messages)
// -------------------------------------------------------------
const TOAST_SVG = { ok: SVG_ICONS.check, warn: SVG_ICONS.warn, err: SVG_ICONS.error, info: SVG_ICONS.info };
let toastStack = null;

function showToast(message, tone = "info", durationMs = 0) {
  if (!toastStack) {
    toastStack = document.createElement("div");
    toastStack.className = "toast-stack";
    toastStack.setAttribute("role", "status");
    toastStack.setAttribute("aria-live", "polite");
    document.body.appendChild(toastStack);
  }
  const toast = document.createElement("div");
  toast.className = `toast lg-surface-thick tone-${tone}-border`;

  const icon = document.createElement("span");
  icon.className = "toast-icon";
  icon.setAttribute("aria-hidden", "true");
  icon.innerHTML = TOAST_SVG[tone] || TOAST_SVG.info;

  const text = document.createElement("div");
  text.className = "toast-text";
  text.textContent = String(message);

  const close = document.createElement("button");
  close.type = "button";
  close.className = "toast-close";
  close.textContent = "✕";
  close.title = t("toast_dismiss");
  close.setAttribute("aria-label", t("toast_dismiss"));

  let removed = false;
  const dismiss = () => {
    if (removed) return;
    removed = true;
    toast.classList.add("leaving");
    setTimeout(() => toast.remove(), 220);
  };
  close.addEventListener("click", dismiss);

  toast.append(icon, text, close);
  toastStack.appendChild(toast);
  while (toastStack.children.length > 3) toastStack.firstElementChild.remove();

  const ttl = durationMs || (tone === "err" ? 0 : 5200);
  if (ttl > 0) setTimeout(dismiss, ttl);
  return dismiss;
}

function confirmDialog(message) {
  return new Promise((resolve) => {
    const scrim = document.createElement("div");
    scrim.className = "dialog-scrim lg-scrim";

    const dialog = document.createElement("div");
    dialog.className = "dialog lg-surface-thick";
    dialog.setAttribute("role", "alertdialog");
    dialog.setAttribute("aria-modal", "true");

    const text = document.createElement("div");
    text.className = "dialog-message";
    text.textContent = String(message);

    const actions = document.createElement("div");
    actions.className = "dialog-actions";

    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "lg-control";
    cancel.textContent = t("btn_cancel");

    const ok = document.createElement("button");
    ok.type = "button";
    ok.className = "lg-control-primary";
    ok.textContent = t("btn_confirm");

    const previousFocus = document.activeElement;
    const finish = (value) => {
      document.removeEventListener("keydown", onKey, true);
      scrim.remove();
      if (previousFocus && typeof previousFocus.focus === "function") previousFocus.focus();
      resolve(value);
    };
    const onKey = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        finish(false);
      } else if (e.key === "Tab") {
        e.preventDefault();
        (document.activeElement === ok ? cancel : ok).focus();
      }
    };

    cancel.addEventListener("click", () => finish(false));
    ok.addEventListener("click", () => finish(true));
    scrim.addEventListener("mousedown", (e) => {
      if (e.target === scrim) finish(false);
    });
    document.addEventListener("keydown", onKey, true);

    actions.append(cancel, ok);
    dialog.append(text, actions);
    scrim.appendChild(dialog);
    document.body.appendChild(scrim);
    ok.focus();
  });
}

// -------------------------------------------------------------
// Language
// -------------------------------------------------------------
function applyLanguage(lang) {
  if (!I18N[lang]) lang = "zh-TW";
  currentLang = lang;
  savePref("aether_language", lang);
  document.documentElement.lang = lang;

  const meta = LANG_META[lang] || LANG_META["zh-TW"];
  const flagEl = document.getElementById("dropdown-current-flag");
  if (flagEl) flagEl.textContent = meta.flag || "";
  const labelEl = document.getElementById("dropdown-current-label");
  if (labelEl) labelEl.textContent = meta.label;

  document.querySelectorAll(".dropdown-item").forEach((item) => {
    const active = item.getAttribute("data-lang") === lang;
    item.classList.toggle("active", active);
    item.setAttribute("aria-selected", String(active));
  });

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (key) {
      el.textContent = t(key);
    }
  });

  const btnUp = document.getElementById("btn-port-up");
  const btnDown = document.getElementById("btn-port-down");
  if (btnUp) btnUp.title = t("stepper_up_title");
  if (btnDown) btnDown.title = t("stepper_down_title");
  if (btnCloseAll) btnCloseAll.title = t("btn_close_all_clients");

  if (lastSystemInfo) {
    updateSystemDisplay(lastSystemInfo);
  }
  if (lastUpdateError) {
    renderUpdateError(lastUpdateError);
  } else if (lastUpdateResult) {
    renderUpdateResult(lastUpdateResult);
  }
  renderFooterStatus();
}

// -------------------------------------------------------------
// Logic: Custom Dropdown Menu for Language
// -------------------------------------------------------------
const langDropdown = document.getElementById("lang-dropdown");
const langDropdownTrigger = document.getElementById("lang-dropdown-trigger");
const langItems = Array.from(document.querySelectorAll(".dropdown-item"));

function setLangMenuOpen(open) {
  langDropdown.classList.toggle("open", open);
  langDropdownTrigger.setAttribute("aria-expanded", String(open));
  if (open) {
    (langItems.find((i) => i.classList.contains("active")) || langItems[0])?.focus();
  }
}

langDropdownTrigger.addEventListener("click", (e) => {
  e.stopPropagation();
  setLangMenuOpen(!langDropdown.classList.contains("open"));
});

langItems.forEach((item, index) => {
  const choose = () => {
    applyLanguage(item.getAttribute("data-lang"));
    setLangMenuOpen(false);
    langDropdownTrigger.focus();
  };
  item.addEventListener("click", choose);
  item.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      choose();
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : -1;
      langItems[(index + step + langItems.length) % langItems.length].focus();
    }
  });
});

document.addEventListener("click", (e) => {
  if (!langDropdown.contains(e.target)) {
    setLangMenuOpen(false);
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && langDropdown.classList.contains("open")) {
    setLangMenuOpen(false);
    langDropdownTrigger.focus();
  }
});

// -------------------------------------------------------------
// Logic: Custom Stepper (Up/Down) Buttons for Port
// -------------------------------------------------------------
const btnPortUp = document.getElementById("btn-port-up");
const btnPortDown = document.getElementById("btn-port-down");

function clampPort(value) {
  const n = parseInt(value, 10);
  if (!Number.isFinite(n)) return PORT_DEFAULT;
  return Math.max(PORT_MIN, Math.min(PORT_MAX, n));
}

function readPort() {
  const port = clampPort(serverPortInput.value);
  if (String(port) !== serverPortInput.value) serverPortInput.value = port;
  return port;
}

function adjustPort(delta) {
  serverPortInput.value = clampPort(clampPort(serverPortInput.value) + delta);
}

serverPortInput.addEventListener("change", readPort);
serverPortInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") serverPortInput.blur();
});

function setupStepper(btn, delta) {
  let timer = null;
  let interval = null;

  const stop = () => {
    clearTimeout(timer);
    clearInterval(interval);
    timer = interval = null;
  };

  btn.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    stop();
    adjustPort(delta);
    timer = setTimeout(() => {
      interval = setInterval(() => adjustPort(delta), 80);
    }, 350);
  });
  ["pointerup", "pointerleave", "pointercancel", "blur"].forEach((type) => btn.addEventListener(type, stop));

  btn.addEventListener("click", (e) => {
    if (e.detail === 0) adjustPort(delta);
  });
}

setupStepper(btnPortUp, 1);
setupStepper(btnPortDown, -1);

// -------------------------------------------------------------
// Logic: One-Click Core Installation & Dependency Setup
// -------------------------------------------------------------
let isInstalling = false;

async function runInstall() {
  if (isInstalling) return;
  isInstalling = true;
  if (btnInstallCore) btnInstallCore.disabled = true;
  if (btnReinstallCore) btnReinstallCore.disabled = true;
  if (installBtnText) installBtnText.textContent = t("btn_installing");
  setStatusKey("btn_installing", null, "info");

  try {
    const msg = await invoke("install_or_repair_core");
    setStatusKey("install_success", null, "ok");
    showToast(msg || t("install_success"), "ok");
    await loadSystemInfo();
    await doCheckUpdate();
  } catch (err) {
    setStatusText(t("install_failed") + err, "err");
    showToast(t("install_failed") + err, "err");
  } finally {
    isInstalling = false;
    if (btnInstallCore) btnInstallCore.disabled = false;
    if (btnReinstallCore) btnReinstallCore.disabled = false;
    if (installBtnText) installBtnText.textContent = t("btn_install_now");
  }
}

if (btnInstallCore) {
  btnInstallCore.addEventListener("click", runInstall);
}

// -------------------------------------------------------------
// Logic: System Info
// -------------------------------------------------------------
function updateSystemDisplay(info) {
  if (info.is_installed) {
    if (installBanner) installBanner.style.display = "none";
    projectPathEl.textContent = info.project_path;
    projectPathEl.title = info.project_path;
    setTone(projectPathEl, null);
  } else {
    if (installBanner) installBanner.style.display = "block";
    projectPathEl.textContent = t("env_project_not_found");
    projectPathEl.title = "";
    setTone(projectPathEl, "err");
  }

  if (info.python_path) {
    pythonStatusEl.textContent = t("env_python_ready");
    pythonStatusEl.title = info.python_path;
    setTone(pythonStatusEl, "ok");
  } else {
    pythonStatusEl.textContent = t("env_python_not_found");
    pythonStatusEl.title = "";
    setTone(pythonStatusEl, "err");
  }

  isSystemReady = info.is_ready;
  systemReadyDot.className = isSystemReady ? "dot green" : "dot red";
  systemReadyText.textContent = t(isSystemReady ? "env_core_ready" : "env_core_missing");
  setTone(systemReadyText, isSystemReady ? "ok" : "err");

  const toggleAutoOllamaEl = document.getElementById("toggle-auto-ollama");
  if (toggleAutoOllamaEl) {
    toggleAutoOllamaEl.checked = info.auto_start_ollama !== false;
  }

  const versionBadge = document.getElementById("app-version-badge");
  if (versionBadge && info.current_version) {
    versionBadge.textContent = `v${info.current_version}`;
  }
  renderFooterStatus();
}

async function loadSystemInfo() {
  try {
    const info = await invoke("get_system_info");
    lastSystemInfo = info;
    updateSystemDisplay(info);
  } catch (err) {
    console.error("Failed to load system info:", err);
    projectPathEl.textContent = t("env_project_not_found");
    setTone(projectPathEl, "err");
    pythonStatusEl.textContent = t("env_python_not_found");
    setTone(pythonStatusEl, "err");
    systemReadyDot.className = "dot red";
    systemReadyText.textContent = t("env_core_missing");
    setTone(systemReadyText, "err");
  }
}

// -------------------------------------------------------------
// Logic: Launcher Self-Update
// -------------------------------------------------------------
let isSelfUpdating = false;

async function doSelfUpdateLauncher(url = null) {
  if (isSelfUpdating) return;
  isSelfUpdating = true;
  const label = btnSelfUpdateLauncher.querySelector("span");
  btnSelfUpdateLauncher.disabled = true;
  if (label) label.textContent = t("btn_updating_launcher");
  setStatusKey("btn_updating_launcher", null, "warn");

  try {
    const msg = await invoke("self_update_launcher", { downloadUrl: url });
    setStatusText(msg || t("launcher_update_success"), "ok");
  } catch (err) {
    showToast(t("launcher_update_fail") + err, "err");
    setStatusText(t("launcher_update_fail") + err, "err");
    btnSelfUpdateLauncher.disabled = false;
    if (label) label.textContent = t("footer_update_launcher");
    isSelfUpdating = false;
  }
}

btnSelfUpdateLauncher.addEventListener("click", () => {
  doSelfUpdateLauncher(lastUpdateResult?.launcher_download_url || null);
});

// -------------------------------------------------------------
// Logic: Update Check & Apply
// -------------------------------------------------------------
const BANNER_STATES = ["state-checking", "state-latest", "state-update-available", "state-error"];

function setBannerState(state) {
  updateBanner.classList.remove(...BANNER_STATES);
  updateBanner.classList.add(state);
}

function makeBannerButton(className, text, onClick) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = className;
  btn.textContent = text;
  btn.addEventListener("click", onClick);
  return btn;
}

function renderUpdateError(message) {
  setBannerState("state-error");
  updateIcon.innerHTML = SVG_ICONS.warn;
  updateTitle.textContent = t("update_error_title");
  updateDesc.textContent = String(message);
  updateDesc.title = String(message);
  updateAction.replaceChildren(makeBannerButton("btn-ghost lg-control", t("btn_retry"), doCheckUpdate));
}

function renderUpdateResult(res) {
  updateAction.replaceChildren();
  updateDesc.title = "";

  if (res && res.has_update) {
    setBannerState("state-update-available");
    updateIcon.innerHTML = SVG_ICONS.download;
    updateTitle.textContent = t("update_available_title", { version: res.latest_version });
    updateDesc.textContent = res.release_name || res.published_at || "";

    const fullLabel = () => (res.launcher_download_url ? t("btn_update_full") : t("btn_update_now"));
    const btnUpdateProject = makeBannerButton("btn-update-now", fullLabel(), async () => {
      btnUpdateProject.disabled = true;
      btnUpdateProject.textContent = t("btn_updating");
      let pullMsg;
      try {
        pullMsg = await invoke("apply_update");
      } catch (e) {
        showToast(t("update_failed") + e, "err");
        btnUpdateProject.disabled = false;
        btnUpdateProject.textContent = fullLabel();
        return;
      }

      const launcherUrl = res.launcher_download_url;
      lastUpdateResult = { ...res, has_update: false, current_version: res.latest_version || res.current_version };
      await loadSystemInfo();

      if (launcherUrl) {
        btnUpdateProject.textContent = t("btn_updating_launcher");
        try {
          await invoke("self_update_launcher", { downloadUrl: launcherUrl });
          return;
        } catch (e) {
          lastUpdateResult = { ...lastUpdateResult, has_update: true };
          showToast(t("update_launcher_step_failed") + e, "warn");
          renderUpdateResult(lastUpdateResult);
          return;
        }
      }

      setBannerState("state-latest");
      updateIcon.innerHTML = SVG_ICONS.check;
      updateTitle.textContent = t("update_success_title");
      updateDesc.textContent = pullMsg;
      btnUpdateProject.remove();
    });
    updateAction.appendChild(btnUpdateProject);

    if (res.launcher_download_url) {
      updateAction.appendChild(
        makeBannerButton("btn-ghost lg-control accent", t("btn_update_launcher"), () => doSelfUpdateLauncher(res.launcher_download_url))
      );
    }
  } else {
    setBannerState("state-latest");
    updateIcon.innerHTML = SVG_ICONS.check;
    const curVer = res?.current_version || knownVersion();
    updateTitle.textContent = t("update_latest_title", { version: curVer });
    updateDesc.textContent = t("update_latest_desc");
    updateAction.appendChild(makeBannerButton("btn-ghost lg-control", t("btn_recheck"), doCheckUpdate));
  }
}

let isCheckingUpdate = false;

async function doCheckUpdate() {
  if (isCheckingUpdate) return;
  isCheckingUpdate = true;
  setBannerState("state-checking");
  updateIcon.innerHTML = SVG_ICONS.spinner;
  updateTitle.textContent = t("update_checking_title");
  updateDesc.textContent = t("update_checking_desc");
  updateDesc.title = "";
  updateAction.replaceChildren();

  try {
    const res = await invoke("check_update");
    lastUpdateResult = res;
    if (res && res.error && !res.has_update) {
      lastUpdateError = res.error;
      renderUpdateError(res.error);
    } else {
      lastUpdateError = null;
      renderUpdateResult(res);
    }
  } catch (err) {
    console.error("Check update failed:", err);
    lastUpdateError = String(err);
    renderUpdateError(lastUpdateError);
  } finally {
    isCheckingUpdate = false;
  }
}

// -------------------------------------------------------------
// Logic: Launch Modes
// -------------------------------------------------------------
let isLaunching = false;

async function launch(mode, btn) {
  if (isLaunching) return;

  if (!lastSystemInfo || !lastSystemInfo.is_installed) {
    if (await confirmDialog(t("confirm_install"))) {
      runInstall();
    }
    return;
  }

  isLaunching = true;
  const label = btn.querySelector("span[data-i18n]");
  const arrow = btn.querySelector(".arrow");
  btn.disabled = true;
  if (label) label.textContent = t("btn_launching");
  if (arrow) arrow.innerHTML = SVG_ICONS.spinner;

  const port = readPort();
  const lowSpec = false;
  const toggleAutoOllamaEl = document.getElementById("toggle-auto-ollama");
  const autoStartOllama = toggleAutoOllamaEl ? Boolean(toggleAutoOllamaEl.checked) : true;
  setStatusKey(mode === "desktop" ? "desktop_launching" : mode === "cli" ? "cli_launching" : "browser_launching", null, "info");

  try {
    const msg = await invoke("launch_mode", { mode, port, lowSpec, autoStartOllama });
    setStatusText(msg, "info");
    const match = String(msg).match(/(?:切換至連接埠|切換至埠號|Port)\s*(\d+)/i);
    if (match && match[1]) {
      serverPortInput.value = clampPort(match[1]);
    }
  } catch (err) {
    showToast(t("launch_error") + err, "err");
    setStatusText(t("launch_error") + err, "err");
  } finally {
    setTimeout(() => {
      isLaunching = false;
      btn.disabled = false;
      if (label) label.textContent = t(label.getAttribute("data-i18n"));
      if (arrow) arrow.innerHTML = SVG_ICONS.arrow;
    }, 2000);
  }
}

// -------------------------------------------------------------
// Event Listeners
// -------------------------------------------------------------
btnLaunchDesktop.addEventListener("click", () => launch("desktop", btnLaunchDesktop));
btnLaunchCli.addEventListener("click", () => launch("cli", btnLaunchCli));
btnLaunchBrowser.addEventListener("click", () => launch("browser", btnLaunchBrowser));

const toggleAutoOllamaCtrl = document.getElementById("toggle-auto-ollama");
if (toggleAutoOllamaCtrl) {
  toggleAutoOllamaCtrl.addEventListener("change", async () => {
    try {
      await invoke("set_auto_start_ollama", { enabled: Boolean(toggleAutoOllamaCtrl.checked) });
    } catch (err) {
      console.error("Failed to save auto_start_ollama:", err);
    }
  });
}

btnCreateShortcut.addEventListener("click", async () => {
  try {
    const msg = await invoke("create_desktop_shortcut");
    showToast(msg || t("shortcut_success"), "ok");
  } catch (err) {
    showToast(t("shortcut_fail") + err, "err");
  }
});

if (btnReinstallCore) {
  btnReinstallCore.addEventListener("click", async () => {
    if (await confirmDialog(t("confirm_reinstall"))) {
      runInstall();
    }
  });
}

btnOpenFolder.addEventListener("click", async () => {
  try {
    await invoke("open_project_folder");
  } catch (err) {
    showToast(t("open_folder_fail") + err, "err");
  }
});

btnHealthCheck.addEventListener("click", async () => {
  try {
    await invoke("run_health_check");
  } catch (err) {
    showToast(t("health_check_fail") + err, "err");
  }
});

if (btnCloseAll) {
  btnCloseAll.addEventListener("click", async () => {
    const label = btnCloseAll.querySelector("span[data-i18n]");
    const icon = btnCloseAll.querySelector(".close-all-icon");
    btnCloseAll.disabled = true;
    if (label) label.textContent = t("btn_closing_clients");
    if (icon) icon.innerHTML = SVG_ICONS.spinner;
    setStatusKey("btn_closing_clients", null, "warn");

    try {
      const count = await invoke("close_all_instances", { port: readPort() });
      if (count > 0) {
        setStatusKey("close_all_success", { count }, "warn");
        showToast(t("close_all_success", { count }), "ok");
      } else {
        setStatusKey("close_all_none", null, "ok");
        showToast(t("close_all_none"), "info");
      }
      loadSystemInfo();
    } catch (err) {
      showToast(t("close_all_fail") + err, "err");
      setStatusText(t("close_all_fail") + err, "err");
    } finally {
      btnCloseAll.disabled = false;
      if (label) label.textContent = t("btn_close_all_clients");
      if (icon) icon.innerHTML = SVG_ICONS.stop;
    }
  });
}

// Auto-run on startup
window.addEventListener("DOMContentLoaded", async () => {
  applyLanguage(getSavedLang());

  await getInvokeFn();

  loadSystemInfo();
  doCheckUpdate();
});
