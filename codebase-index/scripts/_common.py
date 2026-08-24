"""Shared helpers for the codebase-index scripts. Stdlib only, no network."""

import fnmatch
import os
import subprocess
import shutil
from pathlib import Path

# Extension -> language label. Extend this dict to add languages.
LANGS = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php",
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".scala": "scala",
    ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp",
    ".cs": "csharp", ".swift": "swift", ".m": "objc", ".mm": "objc",
    ".sh": "shell", ".bash": "shell", ".zsh": "shell",
    ".sql": "sql", ".r": "r", ".R": "r", ".lua": "lua", ".ex": "elixir", ".exs": "elixir",
    ".vue": "vue", ".svelte": "svelte",
    ".md": "markdown", ".rst": "markdown", ".txt": "text",
    ".json": "config", ".yaml": "config", ".yml": "config", ".toml": "config",
    ".ini": "config", ".cfg": "config", ".xml": "config",
    ".html": "web", ".css": "web", ".scss": "web", ".less": "web",
}

CODE_LANGS = {
    "python", "javascript", "typescript", "go", "rust", "ruby", "php", "java",
    "kotlin", "scala", "c", "cpp", "csharp", "swift", "objc", "shell", "sql",
    "r", "lua", "elixir", "vue", "svelte",
}

# Directories never worth indexing even when git-tracked.
SKIP_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", "env",
    "dist", "build", "target", "out", ".next", ".nuxt", "vendor",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", "coverage",
    ".idea", ".vscode", "site-packages", ".terraform", "Pods",
}

BINARY_HINT = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".pdf", ".zip",
    ".tar", ".gz", ".bz2", ".7z", ".mp4", ".mp3", ".wav", ".woff", ".woff2",
    ".ttf", ".eot", ".so", ".dylib", ".dll", ".exe", ".bin", ".pyc", ".class",
    ".jar", ".wasm", ".lock", ".pack", ".idx",
}


def lang_of(path):
    return LANGS.get(Path(path).suffix, "other")


def is_code(path):
    return lang_of(path) in CODE_LANGS


def est_tokens(n_chars):
    """Rough token estimate. ~4 chars/token is the standard approximation;
    code skews slightly denser. Treat as +/- 20%, not exact."""
    return max(1, round(n_chars / 4))


def have(binary):
    return shutil.which(binary) is not None


def git_root(start="."):
    try:
        out = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return None


IGNORE_FILE = os.path.join(".claude", "codebase-index-ignore")


def load_ignore(root="."):
    """Read per-repo ignore globs from <root>/.claude/codebase-index-ignore.

    Keeps this skill generic: repo-specific rules (vendored trees, deprecated
    modules) live with the repo, not in the shared skill. Missing file -> no
    patterns -> behaviour identical to before.
    """
    path = os.path.join(root, IGNORE_FILE)
    if not os.path.exists(path):
        # Fall back to the repo root, so `--root app/portal` still honours the
        # repo-wide rules the same way git finds .gitignore from any subdir.
        top = git_root(root)
        if top:
            path = os.path.join(top, IGNORE_FILE)
    patterns = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line:
                    patterns.append(line)
    except OSError:
        pass
    return patterns


def is_ignored(rel, patterns):
    """gitignore-lite matching against a repo-relative path.

    Trailing '/' means "this directory and everything under it". Otherwise the
    glob is tried against the full path, the basename, and each parent segment,
    so `*Hippo*` catches a filename anywhere in the tree.
    """
    if not patterns:
        return False
    parts = Path(rel).parts
    if not parts:
        return False
    posix = Path(rel).as_posix()
    base, dirs = parts[-1], parts[:-1]
    for pat in patterns:
        if pat.endswith("/"):
            d = pat.rstrip("/")
            if posix.startswith(d + "/") or fnmatch.fnmatch(posix, d + "/*"):
                return True
            if "/" not in d and any(fnmatch.fnmatch(s, d) for s in dirs):
                return True
            continue
        if fnmatch.fnmatch(posix, pat) or fnmatch.fnmatch(base, pat):
            return True
        if "/" not in pat and any(fnmatch.fnmatch(s, pat) for s in dirs):
            return True
    return False


def list_files(root=".", include_untracked=True):
    """Return repo-relative file paths.

    Prefers `git ls-files` so .gitignore is honoured for free and the listing
    matches what the team actually versions. Falls back to os.walk outside git.
    """
    root = os.path.abspath(root)
    files = []
    if git_root(root):
        cmd = ["git", "-C", root, "ls-files", "--cached"]
        if include_untracked:
            cmd += ["--others", "--exclude-standard"]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if out.returncode == 0:
                files = [f for f in out.stdout.splitlines() if f]
        except Exception:
            files = []
    if not files:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                files.append(os.path.relpath(full, root))

    ignore = load_ignore(root)
    keep = []
    for f in files:
        parts = Path(f).parts
        if any(p in SKIP_DIRS for p in parts):
            continue
        if Path(f).suffix.lower() in BINARY_HINT:
            continue
        if is_ignored(f, ignore):
            continue
        keep.append(f)
    return sorted(keep)


def read_text(path, max_bytes=2_000_000):
    """Read a file as text, or return None if binary/unreadable/oversized."""
    try:
        if os.path.getsize(path) > max_bytes:
            return None
        with open(path, "rb") as fh:
            raw = fh.read()
        if b"\x00" in raw[:8192]:
            return None
        return raw.decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return None


def human(n):
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}k"
    return str(n)
