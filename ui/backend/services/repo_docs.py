"""Local project documentation used as evidence for consideration matches.

Indexes the markdown of every git checkout under the repos root, not just the
hubs, so a proposal matches work that was folded into a hub rather than only a
hub's own notes.

Nothing here assumes what a project calls its docs: a folder that holds a
README is a project of its own, and its markdown is filed under that project's
name. Folders holding more markdown than a project needs — a vault of notes, a
generated report tree — are left out.
"""
import os
import re
from collections import Counter
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "target", "dist", "build",
             "site", "coverage", "__pycache__", "out", "vendor"}
CHECKOUT_DEPTH = 4   # folders below the repos root that are searched for checkouts
DOC_DEPTH = 2        # folders below a checkout whose markdown is indexed
BULK_MD = 25         # more markdown than this in a folder is content, not docs
LIMIT = 100_000

_ORIGIN = re.compile(r'\[remote "origin"\](.*?)(?=\n\[|\Z)', re.S)
_URL = re.compile(r"^\s*url\s*=\s*(\S+)", re.M)


def _canonical(checkout: Path) -> str:
    """Repo name from the origin remote, so a renamed folder resolves to the
    repo it actually is."""
    try:
        text = (checkout / ".git" / "config").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return checkout.name
    section = _ORIGIN.search(text)
    url = _URL.search(section.group(1)) if section else None
    if not url:
        return checkout.name
    return url.group(1).removesuffix(".git").rsplit("/", 1)[-1]


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:LIMIT]
    except OSError:
        return ""


def _subdirs(folder: Path):
    return [d for d in sorted(folder.iterdir())
            if d.is_dir() and d.name not in SKIP_DIRS and not d.name.startswith(".")]


def _md_files(folder: Path, depth: int) -> list[Path]:
    """Every markdown file under a folder, to a bounded depth."""
    found = [p for p in sorted(folder.glob("*.md")) if p.is_file()]
    if depth <= 0:
        return found
    for sub in _subdirs(folder):
        found.extend(_md_files(sub, depth - 1))
    return found


def _checkouts(root: Path):
    """Every git checkout at or below root, to a bounded depth."""
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        if len(here.relative_to(root).parts) > CHECKOUT_DEPTH:
            dirnames[:] = []
            continue
        if ".git" in dirnames or ".git" in filenames:
            yield here
            dirnames[:] = []  # don't walk into a checkout's own tree
            continue
        dirnames[:] = [d for d in dirnames if d != ".git" and not d.startswith(".")]


def _project_of(path: Path, checkout: Path, projects: set[Path]) -> str:
    """The project a file belongs to: the nearest folder holding a README.
    The checkout itself is the project when nothing nearer holds one."""
    parts = path.relative_to(checkout).parts
    for i in range(len(parts) - 1, 0, -1):
        candidate = checkout.joinpath(*parts[:i])
        if candidate in projects:
            return candidate.name
    return ""


def collect(root) -> list[tuple[str, str, str, str]]:
    """(target, path, content, owner) for the docs of every local checkout."""
    root = Path(root)
    sources: list[tuple[str, str, str, str]] = []
    if not root.is_dir():
        return sources
    for checkout in _checkouts(root):
        repo = _canonical(checkout)
        files = _md_files(checkout, DOC_DEPTH)
        if not files:
            continue
        # a folder holding a lot of markdown is content, not documentation
        counts = Counter(f.relative_to(checkout).parts[0] for f in files
                         if len(f.relative_to(checkout).parts) > 1)
        files = [f for f in files
                 if len(f.relative_to(checkout).parts) == 1
                 or counts[f.relative_to(checkout).parts[0]] <= BULK_MD]
        projects = {f.parent for f in files if f.name.lower() == "readme.md"}
        for path in files:
            project = _project_of(path, checkout, projects)
            target = project or repo
            sources.append((target, path.relative_to(root).as_posix(), _read(path), repo))
    return sources
