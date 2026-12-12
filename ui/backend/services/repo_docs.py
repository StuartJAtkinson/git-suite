"""Local project documentation used as evidence for consideration matches.

Indexes every git checkout under the repos root, not just the hubs, and
includes the retired repos staged under reference/ and campaigns/ — a proposal
should match work that was folded into a hub, not only a hub's own notes.

A renamed folder resolves to the repo it actually is, via its origin remote.
"""
import os
import re
from pathlib import Path

DOCS = ("README.md", "ROADMAP.md", "ISSUES.md", "ISSUES-ARCHIVE.md")
STAGED = ("reference", "campaigns")
MAX_DEPTH = 3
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


def _checkouts(root: Path):
    """Every git checkout at or below root, to a bounded depth."""
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        if len(here.relative_to(root).parts) > MAX_DEPTH:
            dirnames[:] = []
            continue
        if ".git" in dirnames or ".git" in filenames:
            yield here
            dirnames[:] = []  # don't walk into a checkout's own tree
            continue
        dirnames[:] = [d for d in dirnames if d != ".git" and not d.startswith(".")]


def collect(root) -> list[tuple[str, str, str, str]]:
    """(target, path, content, owner) for the docs of every local checkout.

    The owner is the repo the doc belongs to; for a retired repo staged under
    reference/ or campaigns/ the target is that repo and the owner is the hub
    holding it.
    """
    root = Path(root)
    sources: list[tuple[str, str, str, str]] = []
    if not root.is_dir():
        return sources
    for checkout in _checkouts(root):
        rel = checkout.relative_to(root).as_posix()
        repo = _canonical(checkout)
        for name in DOCS:
            path = checkout / name
            if path.is_file():
                sources.append((repo, f"{rel}/{name}", _read(path), repo))
        docs = checkout / "docs"
        if docs.is_dir():
            for path in sorted(docs.glob("*.md")):
                sources.append((repo, f"{rel}/docs/{path.name}", _read(path), repo))
        for sub in STAGED:
            base = checkout / sub
            if not base.is_dir():
                continue
            for staged in sorted(base.iterdir()):
                if not staged.is_dir():
                    continue
                for name in DOCS:
                    path = staged / name
                    if path.is_file():
                        sources.append((staged.name, f"{rel}/{sub}/{staged.name}/{name}", _read(path), repo))
    return sources
