"""
Terminal environment, Oh My Posh-style prompt context, and Tab autocomplete service.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_VERSION_CACHE: Dict[str, Tuple[float, Optional[str]]] = {}
_VERSION_TTL = 60.0

_PATH_EXES_CACHE: Tuple[str, float, List[str]] = ("", 0.0, [])
_PATH_EXES_TTL = 60.0

_PS_CMDLETS: List[Tuple[str, str]] = [
    ("Get-ChildItem", "List directory contents (ls/dir)"),
    ("Set-Location", "Change working directory (cd)"),
    ("Get-Location", "Print current directory (pwd)"),
    ("Push-Location", "Push current location onto stack"),
    ("Pop-Location", "Pop location from stack"),
    ("Get-Content", "Read file contents (cat)"),
    ("Set-Content", "Write or replace file contents"),
    ("Add-Content", "Append content to a file"),
    ("Select-String", "Search text patterns in files (grep)"),
    ("Select-Object", "Select properties or first/last items"),
    ("Where-Object", "Filter pipeline objects"),
    ("ForEach-Object", "Iterate over pipeline objects"),
    ("Sort-Object", "Sort pipeline objects"),
    ("Group-Object", "Group objects by property"),
    ("Measure-Object", "Calculate count, sum, avg, min, max"),
    ("Format-Table", "Format output as a table"),
    ("Format-List", "Format output as a property list"),
    ("Out-File", "Redirect output to a file"),
    ("Out-String", "Convert objects to strings"),
    ("Get-Process", "List running processes (ps)"),
    ("Stop-Process", "Terminate running process (kill)"),
    ("Get-Service", "List system services"),
    ("Start-Process", "Start a new process"),
    ("Test-Path", "Check whether file or folder exists"),
    ("New-Item", "Create a new file or directory"),
    ("Remove-Item", "Delete files or directories (rm)"),
    ("Copy-Item", "Copy files or directories (cp)"),
    ("Move-Item", "Move or rename items (mv)"),
    ("Rename-Item", "Rename a file or directory"),
    ("Resolve-Path", "Resolve wildcard or relative paths"),
    ("Split-Path", "Extract parent or leaf from path"),
    ("Join-Path", "Combine path segments"),
    ("Invoke-RestMethod", "Send HTTP/REST API request"),
    ("Invoke-WebRequest", "Fetch URL or web resource (curl)"),
    ("Get-Command", "Locate cmdlet, function, or exe"),
    ("Get-Help", "Show PowerShell help for a command"),
    ("Get-History", "List command history"),
    ("Clear-Host", "Clear terminal output (cls/clear)"),
    ("Write-Host", "Write formatted text to host"),
    ("Write-Output", "Write objects to pipeline"),
    ("Import-Module", "Load a PowerShell module"),
    ("Get-Module", "List loaded/available modules"),
    ("Test-NetConnection", "Diagnose network port and DNS"),
    ("Expand-Archive", "Extract a .zip archive"),
    ("Compress-Archive", "Create a .zip archive"),
    ("ConvertFrom-Json", "Parse JSON string into objects"),
    ("ConvertTo-Json", "Serialize object to JSON"),
    ("Get-Date", "Get current date and time"),
    ("Get-FileHash", "Compute SHA256/MD5 hash of file"),
    ("ls", "Alias for Get-ChildItem"),
    ("dir", "Alias for Get-ChildItem"),
    ("cd", "Alias for Set-Location"),
    ("pwd", "Alias for Get-Location"),
    ("cat", "Alias for Get-Content"),
    ("rm", "Alias for Remove-Item"),
    ("cp", "Alias for Copy-Item"),
    ("mv", "Alias for Move-Item"),
    ("mkdir", "Create a directory"),
    ("cls", "Alias for Clear-Host"),
    ("clear", "Alias for Clear-Host"),
    ("echo", "Alias for Write-Output"),
    ("where.exe", "Locate executable on PATH"),
]

_SUBCOMMANDS: Dict[str, List[Tuple[str, str]]] = {
    "git": [
        ("status", "Show working tree status"),
        ("diff", "Show changes between commits/working tree"),
        ("add", "Add file contents to staging index"),
        ("commit", "Record changes to repository"),
        ("push", "Update remote refs along with objects"),
        ("pull", "Fetch and integrate remote changes"),
        ("fetch", "Download objects and refs from remote"),
        ("checkout", "Switch branches or restore files"),
        ("switch", "Switch branches"),
        ("branch", "List, create, or delete branches"),
        ("log", "Show commit logs"),
        ("merge", "Join development histories"),
        ("rebase", "Reapply commits on top of another base"),
        ("stash", "Stash dirty working directory"),
        ("reset", "Reset current HEAD to specified state"),
        ("restore", "Restore working tree files"),
        ("clone", "Clone a repository into a new directory"),
        ("remote", "Manage tracked repositories"),
        ("tag", "Create, list, delete or verify tags"),
        ("show", "Show commit/object details"),
        ("cherry-pick", "Apply changes introduced by commits"),
    ],
    "npm": [
        ("install", "Install package dependencies"),
        ("run", "Run a script from package.json"),
        ("test", "Run package tests"),
        ("build", "Build project"),
        ("dev", "Start development server"),
        ("start", "Start application"),
        ("ci", "Clean install from lockfile"),
        ("audit", "Run security vulnerability audit"),
        ("outdated", "Check for outdated packages"),
        ("update", "Update packages"),
        ("uninstall", "Remove a package"),
        ("init", "Create a package.json file"),
        ("exec", "Run a command from local/remote pkg"),
        ("publish", "Publish package to registry"),
    ],
    "pnpm": [
        ("install", "Install dependencies"),
        ("run", "Run a script from package.json"),
        ("dev", "Start dev server"),
        ("build", "Build project"),
        ("test", "Run tests"),
        ("add", "Add a dependency"),
        ("remove", "Remove a dependency"),
        ("update", "Update dependencies"),
        ("exec", "Execute a shell command in scope"),
    ],
    "yarn": [
        ("install", "Install dependencies"),
        ("run", "Run a defined package script"),
        ("dev", "Start dev server"),
        ("build", "Build project"),
        ("test", "Run tests"),
        ("add", "Add a package"),
        ("remove", "Remove a package"),
    ],
    "pip": [
        ("install", "Install packages"),
        ("uninstall", "Uninstall packages"),
        ("list", "List installed packages"),
        ("freeze", "Output installed packages in requirements format"),
        ("show", "Show information about installed packages"),
        ("check", "Verify installed packages have compatible deps"),
        ("cache", "Inspect and manage pip cache"),
    ],
    "pip3": [
        ("install", "Install packages"),
        ("uninstall", "Uninstall packages"),
        ("list", "List installed packages"),
        ("freeze", "Output installed packages"),
        ("show", "Show package metadata"),
    ],
    "uv": [
        ("pip", "Manage Python packages (uv pip)"),
        ("run", "Run a command or script"),
        ("sync", "Sync environment with lockfile"),
        ("venv", "Create a virtual environment"),
        ("add", "Add dependencies to project"),
        ("remove", "Remove dependencies from project"),
        ("lock", "Update project lockfile"),
    ],
    "cargo": [
        ("build", "Compile current package"),
        ("run", "Run a binary or example"),
        ("test", "Execute unit and integration tests"),
        ("check", "Analyze package without codegen"),
        ("clippy", "Catch common mistakes with Clippy lints"),
        ("fmt", "Format Rust source files"),
        ("clean", "Remove target directory"),
        ("add", "Add dependencies to Cargo.toml"),
        ("update", "Update Cargo.lock dependencies"),
        ("doc", "Build package documentation"),
        ("publish", "Upload package to crates.io"),
    ],
    "docker": [
        ("ps", "List containers"),
        ("images", "List images"),
        ("build", "Build an image from Dockerfile"),
        ("run", "Create and run a new container"),
        ("exec", "Execute command in running container"),
        ("logs", "Fetch logs of a container"),
        ("stop", "Stop running containers"),
        ("rm", "Remove containers"),
        ("rmi", "Remove images"),
        ("compose", "Docker Compose commands"),
        ("pull", "Download an image from registry"),
        ("push", "Upload an image to registry"),
    ],
    "ollama": [
        ("list", "List local models"),
        ("ps", "List running models"),
        ("run", "Run a model interactively"),
        ("pull", "Pull a model from registry"),
        ("push", "Push a model to registry"),
        ("rm", "Remove a model"),
        ("show", "Show model info"),
        ("serve", "Start Ollama server"),
        ("stop", "Stop a running model"),
    ],
    "gh": [
        ("pr", "Manage pull requests"),
        ("issue", "Manage issues"),
        ("release", "Manage GitHub releases"),
        ("repo", "Manage repositories"),
        ("run", "View GitHub Actions runs"),
        ("workflow", "Manage workflows"),
        ("auth", "Authenticate gh CLI"),
        ("api", "Make authenticated GitHub API request"),
    ],
    "python": [
        ("-m", "Run library module as script"),
        ("-c", "Execute inline Python statement"),
        ("-V", "Print Python version"),
        ("--version", "Print Python version"),
    ],
    "py": [
        ("-m", "Run library module as script"),
        ("-c", "Execute inline Python statement"),
        ("-3", "Launch latest Python 3"),
        ("--list", "List installed Pythons"),
    ],
}

_COMMON_FLAGS: List[Tuple[str, str]] = [
    ("-Path", "Target path parameter"),
    ("-LiteralPath", "Literal path without wildcards"),
    ("-Recurse", "Recurse into subdirectories"),
    ("-Force", "Force operation / show hidden items"),
    ("-Filter", "Provider-level filter expression"),
    ("-Name", "Return names or match by name"),
    ("-Depth", "Maximum recursion depth"),
    ("-ErrorAction", "SilentlyContinue / Stop / Continue"),
    ("-NoNewline", "Omit trailing newline"),
    ("-Encoding", "Specify character encoding (utf8)"),
    ("--help", "Display help message"),
    ("--version", "Display version"),
    ("--all", "Include all entries"),
    ("--force", "Force operation"),
    ("--verbose", "Verbose output"),
    ("--watch", "Watch mode"),
]


def resolve_powershell_exe(env: Dict[str, str]) -> Tuple[str, str]:
    """Return (executable_path, shell_label) preferring pwsh (PowerShell 7+) when available."""
    search_path = env.get("PATH") or env.get("Path") or os.environ.get("PATH", "")
    pwsh = shutil.which("pwsh", path=search_path)
    if pwsh:
        return pwsh, "pwsh"
    ps = shutil.which("powershell", path=search_path) or "powershell"
    return ps, "powershell"


def _run_quick(args: List[str], cwd: Optional[Path], env: Dict[str, str], timeout: float = 1.5) -> Optional[str]:
    try:
        res = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
        )
        if res.returncode == 0:
            return (res.stdout or res.stderr or "").strip()
    except Exception:
        pass
    return None


def _cached_version(key: str, args: List[str], env: Dict[str, str]) -> Optional[str]:
    now = time.time()
    hit = _VERSION_CACHE.get(key)
    if hit and (now - hit[0]) < _VERSION_TTL:
        return hit[1]
    raw = _run_quick(args, None, env, timeout=1.8)
    ver: Optional[str] = None
    if raw:
        m = re.search(r"(\d+\.\d+(?:\.\d+)?)", raw)
        ver = m.group(1) if m else raw.splitlines()[0][:24]
    _VERSION_CACHE[key] = (now, ver)
    return ver


def get_terminal_context(target_cwd: Path, env: Dict[str, str]) -> Dict[str, Any]:
    """Return fast Oh My Posh-style metadata for the active working directory."""
    cwd_path = Path(target_cwd).resolve()
    search_path = env.get("PATH") or os.environ.get("PATH", "")

    if os.name == "nt":
        ps_exe, shell_label = resolve_powershell_exe(env)
        ver_flag = "$PSVersionTable.PSVersion.ToString()"
        shell_ver = _cached_version(
            f"shell:{ps_exe}",
            [ps_exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", ver_flag],
            env,
        )
    else:
        shell_exe = env.get("SHELL") or shutil.which("bash") or "sh"
        shell_label = os.path.basename(shell_exe)
        shell_ver = _cached_version(f"shell:{shell_exe}", [shell_exe, "--version"], env)

    git_branch: Optional[str] = None
    git_dirty = False
    git_modified = 0
    git_untracked = 0
    git_exe = shutil.which("git", path=search_path)
    if git_exe:
        branch_out = _run_quick([git_exe, "rev-parse", "--abbrev-ref", "HEAD"], cwd_path, env, timeout=1.5)
        if branch_out:
            git_branch = branch_out
            status_out = _run_quick([git_exe, "status", "--porcelain", "-uno"], cwd_path, env, timeout=1.5)
            # Check untracked too, fast with -uall? default is fast in typical repos; stick to --porcelain
            full_status = _run_quick([git_exe, "status", "--porcelain"], cwd_path, env, timeout=1.5)
            check_text = full_status if full_status is not None else status_out
            if check_text:
                lines = [ln for ln in check_text.splitlines() if ln.strip()]
                git_untracked = sum(1 for ln in lines if ln.startswith("??"))
                git_modified = len(lines) - git_untracked
                git_dirty = len(lines) > 0

    venv_name: Optional[str] = None
    if env.get("VIRTUAL_ENV"):
        venv_name = os.path.basename(env["VIRTUAL_ENV"].rstrip("\\/")) or ".venv"
    else:
        for cand in (".venv", "venv"):
            if (cwd_path / cand).is_dir():
                venv_name = cand
                break

    py_exe = shutil.which("python", path=search_path) or shutil.which("python3", path=search_path)
    py_ver = _cached_version(f"py:{py_exe}", [py_exe, "--version"], env) if py_exe else None

    node_exe = shutil.which("node", path=search_path)
    node_ver = _cached_version(f"node:{node_exe}", [node_exe, "--version"], env) if node_exe else None

    return {
        "cwd": str(cwd_path),
        "cwd_name": cwd_path.name or str(cwd_path),
        "shell": shell_label,
        "shell_version": shell_ver,
        "git_branch": git_branch,
        "git_dirty": git_dirty,
        "git_modified": git_modified,
        "git_untracked": git_untracked,
        "venv": venv_name,
        "python_version": py_ver,
        "node_version": node_ver,
    }


def _list_path_executables(env: Dict[str, str]) -> List[str]:
    global _PATH_EXES_CACHE
    path_str = env.get("PATH") or ""
    path_hash = hashlib.md5(path_str.encode("utf-8", errors="ignore")).hexdigest()
    now = time.time()
    if _PATH_EXES_CACHE[0] == path_hash and (now - _PATH_EXES_CACHE[1]) < _PATH_EXES_TTL:
        return _PATH_EXES_CACHE[2]

    is_win = os.name == "nt"
    win_exts = {".exe", ".cmd", ".bat", ".ps1", ".com"}
    found: List[str] = []
    seen = set()

    for directory in path_str.split(os.pathsep):
        d = directory.strip().strip('"')
        if not d or not os.path.isdir(d):
            continue
        try:
            with os.scandir(d) as it:
                for entry in it:
                    name = entry.name
                    if is_win:
                        stem, ext = os.path.splitext(name)
                        if ext.lower() not in win_exts:
                            continue
                        cmd_name = stem if ext.lower() == ".exe" else name
                    else:
                        if name.startswith("."):
                            continue
                        cmd_name = name
                    key = cmd_name.lower()
                    if key not in seen:
                        seen.add(key)
                        found.append(cmd_name)
                        if len(found) >= 1200:
                            break
        except OSError:
            continue
        if len(found) >= 1200:
            break

    found.sort(key=str.lower)
    _PATH_EXES_CACHE = (path_hash, now, found)
    return found


def _read_package_scripts(cwd: Path) -> Dict[str, str]:
    pkg_file = cwd / "package.json"
    if not pkg_file.is_file():
        return {}
    try:
        data = json.loads(pkg_file.read_text(encoding="utf-8"))
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            return {str(k): str(v) for k, v in scripts.items()}
    except Exception:
        pass
    return {}


def _split_last_segment(line: str) -> Tuple[int, str]:
    """Return (segment_start_index, segment_text) splitting on unquoted | ; && ||."""
    quote: Optional[str] = None
    last_sep_end = 0
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if quote:
            if ch == quote and (i == 0 or line[i - 1] != "`"):
                quote = None
            i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            i += 1
            continue
        if ch == ";" or ch == "|":
            if ch == "|" and i + 1 < n and line[i + 1] == "|":
                i += 2
            else:
                i += 1
            last_sep_end = i
            continue
        if ch == "&" and i + 1 < n and line[i + 1] == "&":
            i += 2
            last_sep_end = i
            continue
        i += 1
    return last_sep_end, line[last_sep_end:]


def _tokenize_segment(segment: str) -> List[Tuple[int, int, str]]:
    """Return list of (start_in_segment, end_in_segment, raw_token) preserving quotes."""
    tokens: List[Tuple[int, int, str]] = []
    i = 0
    n = len(segment)
    while i < n:
        while i < n and segment[i].isspace():
            i += 1
        if i >= n:
            break
        start = i
        quote: Optional[str] = None
        while i < n:
            ch = segment[i]
            if quote:
                if ch == quote and (i == start or segment[i - 1] != "`"):
                    quote = None
                i += 1
            elif ch in ('"', "'"):
                quote = ch
                i += 1
            elif ch.isspace():
                break
            else:
                i += 1
        tokens.append((start, i, segment[start:i]))
    return tokens


def _complete_paths(prefix: str, target_cwd: Path, dirs_only: bool = False) -> List[Dict[str, str]]:
    was_quoted = prefix.startswith('"') or prefix.startswith("'")
    quote_char = prefix[0] if was_quoted else '"'
    raw = prefix[1:] if was_quoted else prefix
    if raw.endswith(quote_char) and len(raw) > 0:
        raw = raw[:-1]

    sep = "/" if "/" in raw and "\\" not in raw else os.sep

    if not raw:
        search_dir = target_cwd
        dir_prefix = ""
        name_prefix = ""
    elif raw.endswith(("/", "\\")):
        dir_prefix = raw
        name_prefix = ""
        cand_dir = Path(raw)
        search_dir = cand_dir if cand_dir.is_absolute() else (target_cwd / raw)
    else:
        last_slash = max(raw.rfind("/"), raw.rfind("\\"))
        if last_slash >= 0:
            dir_prefix = raw[: last_slash + 1]
            name_prefix = raw[last_slash + 1 :]
            cand_dir = Path(dir_prefix)
            search_dir = cand_dir if cand_dir.is_absolute() else (target_cwd / dir_prefix)
        else:
            dir_prefix = ""
            name_prefix = raw
            search_dir = target_cwd

    if not search_dir.is_dir():
        return []

    name_lower = name_prefix.lower()
    dirs: List[Dict[str, str]] = []
    files: List[Dict[str, str]] = []
    scanned = 0

    try:
        with os.scandir(search_dir) as it:
            for entry in it:
                scanned += 1
                if scanned > 250:
                    break
                ename = entry.name
                if not name_lower and ename.startswith(".") and name_prefix == "":
                    # Still allow dotfiles unless excessive, keep all matches sorted
                    pass
                if name_lower and not ename.lower().startswith(name_lower):
                    continue
                try:
                    is_dir = entry.is_dir()
                except OSError:
                    continue
                if dirs_only and not is_dir:
                    continue
                joined = f"{dir_prefix}{ename}{sep if is_dir else ''}"
                needs_quote = was_quoted or (" " in joined)
                value = f"{quote_char}{joined}{quote_char if (needs_quote and not is_dir) else ''}" if needs_quote else joined
                item = {
                    "value": value,
                    "display": f"{ename}{'/' if is_dir else ''}",
                    "kind": "dir" if is_dir else "file",
                    "desc": "Directory" if is_dir else "File",
                }
                if is_dir:
                    dirs.append(item)
                else:
                    files.append(item)
    except OSError:
        return []

    dirs.sort(key=lambda x: x["display"].lower())
    files.sort(key=lambda x: x["display"].lower())
    return dirs + files


def get_terminal_completions(line: str, target_cwd: Path, env: Dict[str, str]) -> Dict[str, Any]:
    """Compute contextual Tab completion candidates for a PowerShell command line."""
    seg_offset, segment = _split_last_segment(line)
    tokens = _tokenize_segment(segment)
    trailing_space = len(segment) == 0 or segment[-1].isspace()

    if not tokens:
        token_index = 0
        prefix = ""
        replace_start = len(line)
    elif trailing_space:
        token_index = len(tokens)
        prefix = ""
        replace_start = len(line)
    else:
        token_index = len(tokens) - 1
        t_start, _, t_text = tokens[-1]
        prefix = t_text
        replace_start = seg_offset + t_start

    replace_end = len(line)
    prefix_lower = prefix.lower()
    candidates: List[Dict[str, str]] = []
    seen_vals = set()

    def _add(value: str, kind: str, desc: str = "", display: Optional[str] = None) -> None:
        key = value.lower()
        if key in seen_vals:
            return
        seen_vals.add(key)
        candidates.append({
            "value": value,
            "display": display or value,
            "kind": kind,
            "desc": desc,
        })

    if token_index == 0:
        # Path-like executable invocation (.\script.ps1, ./build.sh, etc.)
        if prefix.startswith((".", "~", '"', "'")) or "/" in prefix or "\\" in prefix:
            for item in _complete_paths(prefix, target_cwd):
                _add(item["value"], item["kind"], item["desc"], item["display"])
        else:
            # 1) PowerShell cmdlets & aliases
            for name, desc in _PS_CMDLETS:
                if not prefix_lower or name.lower().startswith(prefix_lower):
                    _add(name, "cmdlet", desc)
            # 2) PATH executables
            for exe_name in _list_path_executables(env):
                if not prefix_lower or exe_name.lower().startswith(prefix_lower):
                    _add(exe_name, "exe", "Executable on PATH")
                    if len(candidates) >= 35:
                        break
    else:
        cmd_word = tokens[0][2].strip("\"'").lower()
        cmd_stem = os.path.splitext(os.path.basename(cmd_word))[0].lower()

        # Package.json script completion for npm run / pnpm run / yarn
        if (
            (cmd_stem in ("npm", "pnpm") and token_index == 2 and tokens[1][2].lower() == "run")
            or (cmd_stem == "yarn" and token_index == 1)
        ):
            for s_name, s_cmd in _read_package_scripts(target_cwd).items():
                if not prefix_lower or s_name.lower().startswith(prefix_lower):
                    _add(s_name, "script", s_cmd[:56])

        # Known CLI subcommands at token_index == 1
        if token_index == 1 and cmd_stem in _SUBCOMMANDS and not prefix.startswith("-"):
            for sub, desc in _SUBCOMMANDS[cmd_stem]:
                if not prefix_lower or sub.lower().startswith(prefix_lower):
                    _add(sub, "subcmd", desc)

        # Flags when typing - or --
        if prefix.startswith("-"):
            for flag, desc in _COMMON_FLAGS:
                if flag.lower().startswith(prefix_lower):
                    _add(flag, "flag", desc)

        # Path/file completions in cwd
        dirs_only = cmd_stem in ("cd", "set-location", "sl", "pushd", "push-location", "mkdir", "rmdir")
        for item in _complete_paths(prefix, target_cwd, dirs_only=dirs_only):
            _add(item["value"], item["kind"], item["desc"], item["display"])

    return {
        "prefix": prefix,
        "replace_start": replace_start,
        "replace_end": replace_end,
        "candidates": candidates[:30],
    }
