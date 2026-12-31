import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
WORKSPACE_DIR = BASE_DIR / "workspace"
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "agent_store.sqlite"

_WIN_REG_CACHE: Tuple[float, Dict[str, str], Dict[str, List[str]]] = (0.0, {}, {})
_WIN_REG_TTL = 15.0
_DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC;.CPL"
_WIN_PATH_LIST_KEYS = {"path", "psmodulepath"}


def _expand_win_vars(value: str, env_map: Dict[str, str]) -> str:
    """Expand Windows %VAR% references case-insensitively against env_map."""
    if not value or "%" not in value:
        return value
    lookup = {k.lower(): v for k, v in env_map.items()}
    return re.sub(r"%([^%]+)%", lambda m: lookup.get(m.group(1).lower(), m.group(0)), value)


def _read_win_reg_key(root, subkey: str) -> Dict[str, str]:
    values: Dict[str, str] = {}
    try:
        import winreg
        with winreg.OpenKey(root, subkey) as key:
            idx = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, idx)
                    if name and isinstance(val, str):
                        values[name] = val
                    idx += 1
                except OSError:
                    break
    except Exception:
        pass
    return values


def _load_windows_registry_env() -> Tuple[Dict[str, str], Dict[str, List[str]]]:
    """Read Machine + User env vars from Windows Registry with 15s TTL cache."""
    global _WIN_REG_CACHE
    now = time.time()
    cached_at, cached_vars, cached_lists = _WIN_REG_CACHE
    if now - cached_at < _WIN_REG_TTL and (cached_vars or cached_lists):
        return dict(cached_vars), {k: list(v) for k, v in cached_lists.items()}

    if os.name != "nt":
        return {}, {}

    import winreg
    machine = _read_win_reg_key(
        winreg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
    )
    user = _read_win_reg_key(winreg.HKEY_CURRENT_USER, r"Environment")

    merged_vars: Dict[str, str] = {}
    list_raw: Dict[str, List[str]] = {"path": [], "psmodulepath": []}

    for source in (machine, user):
        for k, v in source.items():
            kl = k.lower()
            if kl in _WIN_PATH_LIST_KEYS:
                list_raw[kl].extend(p.strip() for p in v.split(";") if p.strip())
            else:
                merged_vars[k] = v

    _WIN_REG_CACHE = (now, dict(merged_vars), {k: list(v) for k, v in list_raw.items()})
    return merged_vars, list_raw


def _dedupe_path_entries(entries: List[str], windows_case: bool) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in entries:
        cleaned = raw.strip().strip('"')
        if not cleaned:
            continue
        key = os.path.normcase(os.path.normpath(cleaned)) if windows_case else os.path.normpath(cleaned)
        if key not in seen:
            seen.add(key)
            out.append(cleaned)
    return out


def _has_real_python_on_path(path_entries: List[str], windows_case: bool) -> bool:
    exe_name = "python.exe" if windows_case else "python3"
    for entry in path_entries:
        if windows_case and "windowsapps" in entry.lower():
            continue
        cand = os.path.join(entry, exe_name)
        if os.path.isfile(cand):
            return True
    return False


def get_effective_workspace_dir(project_name: Optional[str] = None) -> Path:
    """
    Returns the active project directory if a project is active or specified;
    otherwise falls back to the default WORKSPACE_DIR.
    """
    try:
        from backend.app.storage.database import db
        target_project = project_name or db.get_setting("active_project")
        if target_project:
            projects_meta = db.get_setting("projects_metadata") or {}
            if target_project in projects_meta:
                cand_str = projects_meta[target_project].get("path", "")
                if cand_str:
                    cand = Path(cand_str).resolve()
                    if cand.exists() and cand.is_dir():
                        return cand
            cand = (WORKSPACE_DIR / "projects" / target_project).resolve()
            if cand.exists() and cand.is_dir():
                return cand
    except Exception:
        pass
    return WORKSPACE_DIR.resolve()


def child_process_env(project_dir: Optional[Path] = None, **extra: str) -> Dict[str, str]:
    """Environment for commands the app runs for the user (terminal, agent tools).

    Merges Windows System + User Registry environment variables & PATH (so tools installed system-wide
    like Node, Git, Cargo, pwsh, Go, etc. are always inherited even from stripped desktop launchers),
    prepends project-local virtualenvs / node_modules/.bin if present, and guarantees Python fallback.
    """
    is_win = os.name == "nt"
    env: Dict[str, str] = {}
    key_by_lower: Dict[str, str] = {}

    def _set_env(k: str, v: str) -> None:
        if is_win:
            kl = k.lower()
            canonical = "PATH" if kl == "path" else key_by_lower.get(kl, k)
            if canonical != k and k in env:
                env.pop(k, None)
            key_by_lower[kl] = canonical
            env[canonical] = v
        else:
            env[k] = v

    for k, v in os.environ.items():
        if is_win and k.lower() == "path":
            existing = env.get("PATH", "")
            env["PATH"] = f"{existing}{os.pathsep}{v}" if existing and v else (existing or v)
            key_by_lower["path"] = "PATH"
        else:
            _set_env(k, v)

    reg_lists: Dict[str, List[str]] = {}
    if is_win:
        reg_vars, reg_lists = _load_windows_registry_env()
        for k, v in reg_vars.items():
            kl = k.lower()
            existing_key = key_by_lower.get(kl)
            if not existing_key or not env.get(existing_key):
                _set_env(k, v)
        # Expand %VAR% placeholders across registry-inherited non-list values
        snapshot = dict(env)
        for k, v in list(env.items()):
            if k.lower() not in _WIN_PATH_LIST_KEYS and "%" in v:
                env[k] = _expand_win_vars(v, snapshot)
        if not key_by_lower.get("pathext") or not env.get(key_by_lower["pathext"]):
            _set_env("PATHEXT", _DEFAULT_PATHEXT)

    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    # Collect merged PATH entries: [project-local] -> [registry + current PATH]
    current_path_str = env.get("PATH", "")
    proc_path_entries = [p for p in current_path_str.split(os.pathsep) if p.strip()]
    reg_path_entries = [_expand_win_vars(p, env) for p in reg_lists.get("path", [])]

    project_prefix: List[str] = []
    if project_dir is not None:
        pdir = Path(project_dir)
        venv_bin = "Scripts" if is_win else "bin"
        for venv_name in (".venv", "venv"):
            venv_root = pdir / venv_name
            cand_scripts = venv_root / venv_bin
            if cand_scripts.is_dir():
                project_prefix.append(str(cand_scripts))
                env.setdefault("VIRTUAL_ENV", str(venv_root))
                break
        node_bin = pdir / "node_modules" / ".bin"
        if node_bin.is_dir():
            project_prefix.append(str(node_bin))

    # Registry entries + current process entries (preserving active process overrides, adding missing system tools)
    combined_path = _dedupe_path_entries(project_prefix + proc_path_entries + reg_path_entries, is_win)

    interpreter_dir = os.path.dirname(os.path.abspath(sys.executable))
    extra_py_dirs = [interpreter_dir]
    if is_win:
        extra_py_dirs.append(os.path.join(interpreter_dir, "Scripts"))
    aether_py_dirs = [d for d in extra_py_dirs if os.path.isdir(d)]

    if not _has_real_python_on_path(combined_path, is_win):
        combined_path = _dedupe_path_entries(aether_py_dirs + combined_path, is_win)
    else:
        combined_path = _dedupe_path_entries(combined_path + aether_py_dirs, is_win)

    env["PATH"] = os.pathsep.join(combined_path)

    # Merge PSModulePath on Windows if registry had entries
    if is_win:
        ps_mod_key = key_by_lower.get("psmodulepath", "PSModulePath")
        existing_ps = [p for p in env.get(ps_mod_key, "").split(";") if p.strip()]
        reg_ps = [_expand_win_vars(p, env) for p in reg_lists.get("psmodulepath", [])]
        merged_ps = _dedupe_path_entries(existing_ps + reg_ps, True)
        if merged_ps:
            env[ps_mod_key] = ";".join(merged_ps)

    for k, v in extra.items():
        _set_env(k, v)
    return env


def shell_command_in(command: str, cwd: str) -> str:
    r"""A `shell=True` command line that really runs inside `cwd`.

    cmd.exe cannot use a UNC path (\\server\share\...) as its working directory; it silently falls back to
    C:\Windows. That is what a project on a mapped network drive resolves to. `pushd` maps a temporary drive letter.
    """
    if os.name == "nt" and str(cwd).startswith("\\\\"):
        return f'pushd "{cwd}" && {command}'
    return command


class Settings(BaseModel):
    app_name: str = "Aether AI Studio 26.10.28 (AetherAgent)"
    version: str = "26.10.28"
    host: str = "0.0.0.0"
    port: int = 8000
    base_workspace_dir: Path = WORKSPACE_DIR
    data_dir: Path = DATA_DIR
    db_path: Path = DB_PATH
    enable_shell: bool = True  # Can be disabled in config for security

    @property
    def workspace_dir(self) -> Path:
        return get_effective_workspace_dir()

    @workspace_dir.setter
    def workspace_dir(self, val: Path):
        self.base_workspace_dir = Path(val)


settings = Settings()
