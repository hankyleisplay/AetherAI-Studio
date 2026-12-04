"""Local workspace change tracker & diff generator (independent of Git).

Tracks real local disk modifications, creations, and deletions relative to a session/project
baseline so Review reflects exact local + Agent changes immediately — even for non-Git folders —
while keeping Git/GitHub operations strictly separate.
"""
import difflib
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SKIP_DIRS: Set[str] = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env",
    "target", "dist", "build", "out", ".next", ".nuxt", ".cache", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "coverage", ".idea", ".vscode", "vendor", "bin", "obj",
}

BINARY_EXTS: Set[str] = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".pdf", ".zip", ".gz", ".tar", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".pyc", ".class", ".jar", ".woff", ".woff2", ".ttf",
    ".otf", ".mp3", ".mp4", ".wav", ".mov", ".sqlite", ".sqlite3", ".db", ".db-journal", ".lock",
}

MAX_TRACKED_FILES = 3000
MAX_FILE_BYTES = 512 * 1024
MAX_BASELINE_TOTAL_BYTES = 24 * 1024 * 1024
SCAN_TIME_BUDGET_S = 0.25
MAX_DIFF_CHARS = 200_000


@dataclass
class _BaselineFile:
    mtime_ns: int
    size: int
    text: str


@dataclass
class _CachedDelta:
    mtime_ns: int
    size: int
    status: str
    added: int
    removed: int


@dataclass
class _ProjectTracker:
    root_str: str
    baseline: Dict[str, _BaselineFile] = field(default_factory=dict)
    baseline_bytes: int = 0
    agent_edited: Dict[str, Tuple[str, float]] = field(default_factory=dict)  # rel -> (status, ts)
    delta_cache: Dict[str, _CachedDelta] = field(default_factory=dict)
    last_turn: str = ""
    initialized: bool = False
    truncated: bool = False


_LOCK = threading.Lock()
_TRACKERS: Dict[str, _ProjectTracker] = {}


def _is_ignored_rel(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.split("/") if p]
    if any(p in SKIP_DIRS or p.startswith(".") for p in parts[:-1]):
        return True
    name = parts[-1] if parts else ""
    if name.startswith("."):
        return True
    ext = Path(name).suffix.lower()
    return ext in BINARY_EXTS


def _line_delta(old_text: str, new_text: str) -> Tuple[int, int]:
    """Count exact added and removed lines via unified diff."""
    if old_text == new_text:
        return 0, 0
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    if not old_lines:
        return len(new_lines), 0
    if not new_lines:
        return 0, len(old_lines)
    added = 0
    removed = 0
    for ln in difflib.unified_diff(old_lines, new_lines, n=0, lineterm=""):
        if ln.startswith("+++") or ln.startswith("---") or ln.startswith("@@"):
            continue
        if ln.startswith("+"):
            added += 1
        elif ln.startswith("-"):
            removed += 1
    return added, removed


def _build_unified_diff(rel_path: str, old_text: str, new_text: str, status: str) -> str:
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    if status == "created" and not old_lines:
        lines = [f"--- /dev/null", f"+++ b/{rel_path}", f"@@ -0,0 +1,{len(new_lines)} @@"]
        lines.extend("+" + l for l in new_lines)
        return "\n".join(lines)
    if status == "deleted" and not new_lines:
        lines = [f"--- a/{rel_path}", "+++ /dev/null", f"@@ -1,{len(old_lines)} +0,0 @@"]
        lines.extend("-" + l for l in old_lines)
        return "\n".join(lines)
    return "\n".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            n=3,
            lineterm="",
        )
    )


def _snapshot_directory(root: Path) -> Tuple[Dict[str, _BaselineFile], int, bool]:
    snap: Dict[str, _BaselineFile] = {}
    total_bytes = 0
    truncated = False
    deadline = time.monotonic() + SCAN_TIME_BUDGET_S

    if not root.exists() or not root.is_dir():
        return snap, 0, False

    try:
        for dirpath, dirnames, filenames in os.walk(str(root)):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fname in filenames:
                if fname.startswith("."):
                    continue
                if Path(fname).suffix.lower() in BINARY_EXTS:
                    continue
                full = Path(dirpath) / fname
                try:
                    st = full.stat()
                except OSError:
                    continue
                if st.st_size > MAX_FILE_BYTES or total_bytes + st.st_size > MAX_BASELINE_TOTAL_BYTES:
                    continue
                rel = full.relative_to(root).as_posix()
                try:
                    raw = full.read_bytes()
                    if b"\x00" in raw[:4096]:
                        continue
                    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
                except OSError:
                    continue
                snap[rel] = _BaselineFile(
                    mtime_ns=getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)),
                    size=int(st.st_size),
                    text=text,
                )
                total_bytes += int(st.st_size)
                if len(snap) >= MAX_TRACKED_FILES:
                    truncated = True
                    return snap, total_bytes, True
            if time.monotonic() > deadline:
                truncated = True
                break
    except Exception:
        pass
    return snap, total_bytes, truncated


def _get_or_init_tracker(root: Path) -> _ProjectTracker:
    resolved = root.resolve()
    key = str(resolved)
    with _LOCK:
        tr = _TRACKERS.get(key)
        if tr and tr.initialized:
            return tr

    snap, total_bytes, truncated = _snapshot_directory(resolved)
    with _LOCK:
        tr = _TRACKERS.get(key)
        if tr is None:
            tr = _ProjectTracker(root_str=key)
            _TRACKERS[key] = tr
        if not tr.initialized:
            # Preserve any baseline entries already captured by record_agent_edit
            for rel, bf in snap.items():
                tr.baseline.setdefault(rel, bf)
            tr.baseline_bytes = total_bytes
            tr.truncated = truncated
            tr.initialized = True
        return tr


def ensure_baseline(root: Path) -> None:
    _get_or_init_tracker(root)


def set_turn_label(root: Path, prompt: str) -> None:
    clean = " ".join((prompt or "").strip().split())
    if len(clean) > 120:
        clean = clean[:117] + "..."
    tr = _get_or_init_tracker(root)
    with _LOCK:
        if clean:
            tr.last_turn = clean


def record_agent_edit(
    root: Path,
    rel_path: str,
    before_text: Optional[str],
    after_text: Optional[str] = None,
    status: str = "modified",
) -> None:
    """Record a file edit/create/delete so cumulative local review reflects original baseline -> current."""
    rel = (rel_path or "").replace("\\", "/").lstrip("./")
    if not rel or _is_ignored_rel(rel):
        return
    tr = _get_or_init_tracker(root)
    norm_before = (before_text or "").replace("\r\n", "\n") if before_text is not None else ""
    with _LOCK:
        if rel not in tr.baseline and status != "created":
            tr.baseline[rel] = _BaselineFile(mtime_ns=0, size=len(norm_before), text=norm_before)
        tr.agent_edited[rel] = (status, time.time())
        tr.delta_cache.pop(rel, None)


def reset_baseline(root: Path) -> Dict[str, Any]:
    resolved = root.resolve()
    key = str(resolved)
    snap, total_bytes, truncated = _snapshot_directory(resolved)
    with _LOCK:
        tr = _ProjectTracker(
            root_str=key,
            baseline=snap,
            baseline_bytes=total_bytes,
            initialized=True,
            truncated=truncated,
        )
        _TRACKERS[key] = tr
    return {
        "status": "reset",
        "tracked_files": len(snap),
        "truncated": truncated,
        "additions": 0,
        "deletions": 0,
        "total_files": 0,
        "files": [],
    }


def _file_record(rel: str, status: str, added: int, removed: int, agent_edited: bool, mtime: int) -> Dict[str, Any]:
    parts = rel.rsplit("/", 1)
    name = parts[-1]
    parent = parts[0] if len(parts) == 2 else "."
    return {
        "path": rel,
        "name": name,
        "dir": parent,
        "status": status,
        "added": int(added),
        "removed": int(removed),
        "agent_edited": bool(agent_edited),
        "mtime": int(mtime),
    }


def scan_changes(root: Path, project_name: Optional[str] = None) -> Dict[str, Any]:
    resolved = root.resolve()
    tr = _get_or_init_tracker(resolved)

    with _LOCK:
        baseline_copy = dict(tr.baseline)
        agent_copy = dict(tr.agent_edited)
        delta_cache_copy = dict(tr.delta_cache)
        last_turn = tr.last_turn
        base_truncated = tr.truncated

    if not resolved.exists() or not resolved.is_dir():
        return {
            "project": project_name,
            "root": str(resolved),
            "additions": 0,
            "deletions": 0,
            "total_files": 0,
            "truncated": False,
            "last_turn": last_turn,
            "files": [],
        }

    disk_entries: Dict[str, Tuple[Path, os.stat_result]] = {}
    scanned = 0
    scan_truncated = False
    deadline = time.monotonic() + SCAN_TIME_BUDGET_S

    try:
        for dirpath, dirnames, filenames in os.walk(str(resolved)):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fname in filenames:
                if fname.startswith(".") or Path(fname).suffix.lower() in BINARY_EXTS:
                    continue
                full = Path(dirpath) / fname
                try:
                    st = full.stat()
                except OSError:
                    continue
                rel = full.relative_to(resolved).as_posix()
                disk_entries[rel] = (full, st)
                scanned += 1
                if scanned >= MAX_TRACKED_FILES:
                    scan_truncated = True
                    break
            if scan_truncated or time.monotonic() > deadline:
                scan_truncated = True
                break
    except Exception:
        pass

    changed_files: List[Dict[str, Any]] = []
    new_cache_updates: Dict[str, _CachedDelta] = {}
    total_added = 0
    total_removed = 0

    # 1. Modified & newly created files on disk
    for rel, (full, st) in disk_entries.items():
        if st.st_size > MAX_FILE_BYTES:
            continue
        mtime_ns = getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))
        size = int(st.st_size)
        base = baseline_copy.get(rel)
        is_agent = rel in agent_copy

        if base is not None and base.mtime_ns == mtime_ns and base.size == size and not is_agent:
            continue

        cached = delta_cache_copy.get(rel)
        if cached and cached.mtime_ns == mtime_ns and cached.size == size:
            if cached.added == 0 and cached.removed == 0 and base is not None:
                continue
            status, added, removed = cached.status, cached.added, cached.removed
        else:
            try:
                raw = full.read_bytes()
                if b"\x00" in raw[:4096]:
                    continue
                cur_text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
            except OSError:
                continue

            if base is None:
                status = "created"
                added = len(cur_text.splitlines())
                removed = 0
            else:
                added, removed = _line_delta(base.text, cur_text)
                if added == 0 and removed == 0:
                    new_cache_updates[rel] = _CachedDelta(mtime_ns, size, "unchanged", 0, 0)
                    continue
                status = "modified"

            new_cache_updates[rel] = _CachedDelta(mtime_ns, size, status, added, removed)

        if status == "unchanged":
            continue
        total_added += added
        total_removed += removed
        changed_files.append(_file_record(rel, status, added, removed, is_agent, int(st.st_mtime)))

    # 2. Deleted files that existed in baseline (only check when scan wasn't cut short prematurely)
    if not scan_truncated:
        for rel, base in baseline_copy.items():
            if rel in disk_entries:
                continue
            full = resolved / rel
            if full.exists():
                continue
            removed = len(base.text.splitlines())
            if removed == 0:
                continue
            total_removed += removed
            changed_files.append(_file_record(rel, "deleted", 0, removed, rel in agent_copy, int(time.time())))

    if new_cache_updates:
        with _LOCK:
            tr.delta_cache.update(new_cache_updates)

    changed_files.sort(key=lambda item: (not item["agent_edited"], -item["mtime"], item["path"].lower()))

    return {
        "project": project_name,
        "root": str(resolved),
        "additions": total_added,
        "deletions": total_removed,
        "total_files": len(changed_files),
        "truncated": bool(base_truncated or scan_truncated),
        "last_turn": last_turn,
        "files": changed_files,
    }


def get_file_diff(root: Path, rel_path: str) -> Dict[str, Any]:
    resolved = root.resolve()
    rel = (rel_path or "").replace("\\", "/").lstrip("./")
    if not rel:
        return {"path": "", "status": "unknown", "diff": "", "added": 0, "removed": 0, "truncated": False}

    target = (resolved / rel).resolve()
    if not target.is_relative_to(resolved):
        raise ValueError("Path escapes workspace root")

    tr = _get_or_init_tracker(resolved)
    with _LOCK:
        base = tr.baseline.get(rel)

    if target.exists() and target.is_file():
        st = target.stat()
        if st.st_size > MAX_FILE_BYTES:
            return {
                "path": rel,
                "status": "modified",
                "diff": f"... [檔案大小 {st.st_size} bytes 超過預覽上限] ...",
                "added": 0,
                "removed": 0,
                "truncated": True,
            }
        raw = target.read_bytes()
        if b"\x00" in raw[:4096]:
            return {"path": rel, "status": "binary", "diff": "(二進位檔案，無文字差異預覽)", "added": 0, "removed": 0, "truncated": False}
        cur_text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
        if base is None:
            status = "created"
            old_text = ""
        else:
            status = "modified"
            old_text = base.text
    else:
        if base is None:
            return {"path": rel, "status": "missing", "diff": "", "added": 0, "removed": 0, "truncated": False}
        status = "deleted"
        old_text = base.text
        cur_text = ""

    diff_text = _build_unified_diff(rel, old_text, cur_text, status)
    if status == "created":
        added, removed = len(cur_text.splitlines()), 0
    elif status == "deleted":
        added, removed = 0, len(old_text.splitlines())
    else:
        added, removed = _line_delta(old_text, cur_text)

    truncated = len(diff_text) > MAX_DIFF_CHARS
    if truncated:
        diff_text = diff_text[:MAX_DIFF_CHARS] + "\n\n... [差異內容已截斷至 200,000 字元] ..."

    return {
        "path": rel,
        "status": status,
        "diff": diff_text,
        "added": added,
        "removed": removed,
        "truncated": truncated,
    }
