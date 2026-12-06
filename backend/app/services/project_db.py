"""
Project-local SQLite database helper service shared between the UI Services panel and the Coding Agent.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "target",
    "dist",
    "build",
    ".next",
    ".cache",
}
DB_EXTENSIONS = {".db", ".sqlite", ".sqlite3"}


def _resolve_db_path(project_dir: Path, rel_path: str) -> Path:
    root = Path(project_dir).resolve()
    raw = (rel_path or "").strip()
    if not raw:
        raise ValueError("Database path cannot be empty.")
    cand = Path(raw)
    target = (cand if cand.is_absolute() else (root / cand)).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        raise ValueError(f"Database path '{rel_path}' escapes project root.")
    return target


def list_databases(project_dir: Path) -> List[Dict[str, Any]]:
    """List SQLite database files inside `project_dir` with basic metadata."""
    root = Path(project_dir).resolve()
    results: List[Dict[str, Any]] = []
    if not root.exists():
        return results

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fname in sorted(filenames):
            ext = os.path.splitext(fname)[1].lower()
            if ext not in DB_EXTENSIONS:
                continue
            fpath = Path(dirpath) / fname
            try:
                rel = fpath.relative_to(root).as_posix()
                st = fpath.stat()
            except OSError:
                continue
            table_count = 0
            try:
                with sqlite3.connect(str(fpath), timeout=2.0) as conn:
                    row = conn.execute(
                        "SELECT COUNT(*) FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'"
                    ).fetchone()
                    table_count = int(row[0]) if row else 0
            except Exception:
                pass
            results.append({
                "path": rel,
                "name": fname,
                "size": st.st_size,
                "mtime": st.st_mtime,
                "table_count": table_count,
            })
            if len(results) >= 60:
                return results
    return results


def create_database(project_dir: Path, name: str, init_sql: str = "") -> Dict[str, Any]:
    """Create a new SQLite database file inside `project_dir` and optionally run init_sql."""
    clean = (name or "").strip()
    if not clean:
        raise ValueError("Database name is required.")
    if not any(clean.lower().endswith(ext) for ext in DB_EXTENSIONS):
        clean += ".db"
    target = _resolve_db_path(project_dir, clean)
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(target), timeout=10.0) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        if init_sql and init_sql.strip():
            conn.executescript(init_sql)
        conn.commit()
    rel = target.relative_to(Path(project_dir).resolve()).as_posix()
    info = inspect_database(project_dir, rel)
    info["created"] = True
    return info


def inspect_database(project_dir: Path, rel_path: str) -> Dict[str, Any]:
    """Inspect tables, columns, row counts, and indexes of a project SQLite database."""
    root = Path(project_dir).resolve()
    target = _resolve_db_path(root, rel_path)
    if not target.is_file():
        raise FileNotFoundError(f"Database '{rel_path}' does not exist.")
    rel = target.relative_to(root).as_posix()

    tables: List[Dict[str, Any]] = []
    with sqlite3.connect(str(target), timeout=5.0) as conn:
        conn.row_factory = sqlite3.Row
        tbl_rows = conn.execute(
            "SELECT name, type, sql FROM sqlite_master "
            "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for tr in tbl_rows:
            tname = tr["name"]
            safe_ident = tname.replace('"', '""')
            cols = []
            try:
                col_rows = conn.execute(f'PRAGMA table_info("{safe_ident}")').fetchall()
                cols = [
                    {
                        "name": c["name"],
                        "type": c["type"] or "",
                        "notnull": bool(c["notnull"]),
                        "pk": bool(c["pk"]),
                        "default": c["dflt_value"],
                    }
                    for c in col_rows
                ]
            except Exception:
                pass
            row_count = 0
            try:
                cnt_row = conn.execute(f'SELECT COUNT(*) FROM "{safe_ident}"').fetchone()
                row_count = int(cnt_row[0]) if cnt_row else 0
            except Exception:
                pass
            tables.append({
                "name": tname,
                "kind": tr["type"],
                "row_count": row_count,
                "columns": cols,
                "sql": tr["sql"] or "",
            })

    return {
        "path": rel,
        "name": target.name,
        "size": target.stat().st_size,
        "tables": tables,
    }


def _json_cell(val: Any) -> Any:
    if val is None or isinstance(val, (int, float, bool, str)):
        return val
    if isinstance(val, bytes):
        return f"<{len(val)} bytes>"
    return str(val)


def query_database(project_dir: Path, rel_path: str, sql: str, max_rows: int = 100) -> Dict[str, Any]:
    """Execute SQL against a project SQLite database and return structured rows or affected count."""
    root = Path(project_dir).resolve()
    target = _resolve_db_path(root, rel_path)
    if not target.is_file():
        raise FileNotFoundError(f"Database '{rel_path}' does not exist.")
    clean_sql = (sql or "").strip()
    if not clean_sql:
        raise ValueError("SQL query cannot be empty.")

    cap = max(1, min(int(max_rows or 100), 500))
    rel = target.relative_to(root).as_posix()
    t0 = time.monotonic()

    # Multi-statement DDL/DML detection (strip trailing semicolon only check)
    body_no_trail = clean_sql.rstrip(";").strip()
    is_multi_stmt = ";" in body_no_trail and not re.match(r"^(SELECT|PRAGMA|WITH|EXPLAIN)\b", body_no_trail, re.I)

    with sqlite3.connect(str(target), timeout=10.0) as conn:
        if is_multi_stmt:
            conn.executescript(clean_sql)
            conn.commit()
            return {
                "path": rel,
                "columns": [],
                "rows": [],
                "row_count": 0,
                "truncated": False,
                "rows_affected": conn.total_changes,
                "duration_ms": round((time.monotonic() - t0) * 1000, 1),
            }

        cur = conn.cursor()
        cur.execute(clean_sql)
        if cur.description:
            columns = [d[0] for d in cur.description]
            fetched = cur.fetchmany(cap + 1)
            truncated = len(fetched) > cap
            rows = [[_json_cell(cell) for cell in r] for r in fetched[:cap]]
            return {
                "path": rel,
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "truncated": truncated,
                "rows_affected": 0,
                "duration_ms": round((time.monotonic() - t0) * 1000, 1),
            }

        conn.commit()
        return {
            "path": rel,
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "rows_affected": cur.rowcount if cur.rowcount is not None else 0,
            "duration_ms": round((time.monotonic() - t0) * 1000, 1),
        }
