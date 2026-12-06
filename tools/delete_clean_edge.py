#!/usr/bin/env python3
"""
delete_clean_edge.py — Final step of the 2026-12-06 clean-edge GitHub pass.

Deletes:
  1. All public forks on `StuartJAtkinson` (`fork == True`, including the 4
     `--oldfork` forks whose history was already detached into private owned repos:
     `timelinize--oldfork`, `EldenRingMap--oldfork`, `rood-boi--oldfork`,
     `rood-reverse--oldfork`).
  2. The 8 retired `2026-05-25` empty umbrella stubs (`work-hub`, `homelab-core`,
     `map-suite`, `code-suite`, `game-hub`, `media-hub`, `ontology-align`,
     `personal-ai-os`), whose roadmaps were folded into their live Atelier targets.

Safety invariants:
  - Default mode is `--dry-run` (prints every candidate, deletes nothing).
  - Never touches a non-fork repository unless its exact name is in `RETIRED_STUBS`
    and its size is <= 20 KB (protects the new private owned `timelinize`,
    `EldenRingMap`, `rood-boi`, `rood-reverse`, and all real projects).
  - Verifies `delete_repo` scope upfront; if missing, prints:
      gh auth refresh -h github.com -s delete_repo
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

OWNER = "StuartJAtkinson"

RETIRED_STUBS = frozenset({
    "work-hub",
    "homelab-core",
    "map-suite",
    "code-suite",
    "game-hub",
    "media-hub",
    "ontology-align",
    "personal-ai-os",
})

PROTECTED_OWNED = frozenset({
    "timelinize",
    "EldenRingMap",
    "rood-boi",
    "rood-reverse",
    "bloop",
    "BlossomsPokemonGoManager",
    "crewAI-examples",
    "FreshView",
    "headless-recorder",
    "Pokedex-RL",
    "PokeManager",
    "portia",
    "XIVSlothCombo",
    "foundry-mcp-bridge",
    "foundry-vtt-ddb-bridge",
    "d4lf-personal",
    "git-suite",
    "Atelier-Harness",
    "Atelier-Synthesis",
    "place-time",
    "map-merch",
    "guided-tickets",
    "homelab-designer",
    "multitudes",
    "ontology-marvel",
    "traintenance",
    "travel-planner",
    "video-autoeditor",
    "yamtrack",
})


def gh_api(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", "api", *args], capture_output=True, text=True, encoding="utf-8")


def has_delete_scope() -> bool:
    st = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, encoding="utf-8")
    combined = (st.stdout or "") + "\n" + (st.stderr or "")
    return "delete_repo" in combined


def fetch_all_repos() -> list[dict]:
    out = subprocess.run(
        [
            "gh", "repo", "list", OWNER, "--limit", "400",
            "--json", "name,isFork,isPrivate,diskUsage",
        ],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    return json.loads(out.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description="Delete all GitHub forks and the 8 retired 2026-05-25 stubs.")
    parser.add_argument("--execute", action="store_true", help="Actually issue DELETE calls (default is dry-run).")
    args = parser.parse_args()

    repos = fetch_all_repos()
    forks_to_delete: list[str] = []
    stubs_to_delete: list[str] = []

    for r in sorted(repos, key=lambda x: x["name"].lower()):
        name = r["name"]
        if r["isFork"]:
            assert name not in PROTECTED_OWNED, f"Refusing: {name} is in PROTECTED_OWNED!"
            forks_to_delete.append(name)
        elif name in RETIRED_STUBS:
            size_kb = r.get("diskUsage") or 0
            if size_kb > 20:
                print(f"SKIP stub {name}: diskUsage={size_kb} KB > 20 KB safety cap", file=sys.stderr)
                continue
            stubs_to_delete.append(name)

    print(f"Live repos scanned: {len(repos)}")
    print(f"Forks queued for deletion ({len(forks_to_delete)}): {', '.join(forks_to_delete[:12])}{' ...' if len(forks_to_delete) > 12 else ''}")
    print(f"Retired 2026-05-25 stubs queued for deletion ({len(stubs_to_delete)}): {', '.join(stubs_to_delete)}")
    print(f"Remaining clean-edge owned repos after deletion: {len(repos) - len(forks_to_delete) - len(stubs_to_delete)}")

    if not args.execute:
        print("\n[DRY RUN] Nothing deleted. Re-run with `--execute` after granting `delete_repo`:")
        print("  gh auth refresh -h github.com -s delete_repo")
        print("  python tools/delete_clean_edge.py --execute")
        return 0

    if not has_delete_scope():
        print("\nERROR: `gh` token lacks `delete_repo` scope. Run this once in your terminal:", file=sys.stderr)
        print("  gh auth refresh -h github.com -s delete_repo", file=sys.stderr)
        return 1

    targets = [("fork", n) for n in forks_to_delete] + [("stub", n) for n in stubs_to_delete]
    deleted, failed = 0, []
    for kind, name in targets:
        res = gh_api(["-X", "DELETE", f"repos/{OWNER}/{name}"])
        if res.returncode == 0:
            deleted += 1
            print(f"  DELETED [{kind}] {OWNER}/{name}")
        else:
            msg = (res.stderr or res.stdout or "").strip()[:160]
            failed.append((name, msg))
            print(f"  FAILED  [{kind}] {OWNER}/{name}: {msg}", file=sys.stderr)

    print(f"\nDone: {deleted}/{len(targets)} deleted, {len(failed)} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
