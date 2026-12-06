"""Universal `syncmods.py` — sync active mod list to match a save file's mod dependencies.

Default mode is dry-run diff; pass `--write` to back up the target config as `.bak`
and write the synchronized mod list.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path


def diff_modlists(save_mods: list[dict], active_mods: list[dict]) -> dict:
    save_ids = [m.get("id") or m.get("uuid") or m.get("name") for m in save_mods]
    active_ids = [m.get("id") or m.get("uuid") or m.get("name") for m in active_mods]
    save_set = set(save_ids)
    active_set = set(active_ids)
    return {
        "missing_from_active": [m for m in save_Ids_ordered(save_ids, active_set, True)],
        "extra_in_active": [m for m in save_Ids_ordered(active_ids, save_set, True)],
        "order_matches": save_ids == active_ids,
        "target_order": save_mods,
    }


def save_Ids_ordered(seq: list, other: set, missing: bool) -> list:
    return [x for x in seq if (x not in other if missing else x in other)]


def sync_mod_manifest(save_manifest_path: Path, modsettings_path: Path, write: bool = False) -> dict:
    save_data = json.loads(save_manifest_path.read_text(encoding="utf-8"))
    active_data = (
        json.loads(modsettings_path.read_text(encoding="utf-8"))
        if modsettings_path.exists()
        else {"mods": []}
    )
    save_mods = save_data.get("mods", save_data if isinstance(save_data, list) else [])
    active_mods = active_data.get("mods", active_data if isinstance(active_data, list) else [])

    report = diff_modlists(save_mods, active_mods)
    if write:
        if modsettings_path.exists():
            bak = modsettings_path.with_suffix(modsettings_path.suffix + ".bak")
            shutil.copy2(modsettings_path, bak)
            report["backup"] = str(bak)
        modsettings_path.write_text(
            json.dumps({"mods": save_mods}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        report["written"] = True
    else:
        report["written"] = False
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync active mod settings to a save file's mod list")
    parser.add_argument("--save", required=True, help="Path to save mod manifest JSON")
    parser.add_argument("--modsettings", required=True, help="Path to active modsettings JSON")
    parser.add_argument("--write", action="store_true", help="Write changes (creates .bak backup first)")
    args = parser.parse_args()

    result = sync_mod_manifest(Path(args.save), Path(args.modsettings), write=args.write)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
