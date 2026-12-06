"""Universal game-<title> extractor (`Info · Checklists · Mods`).

Reads:
  1. One or more `.xlsx` / `.xlsm` spreadsheets (stdlib `zipfile` + `xml.etree.ElementTree`,
     no third-party packages required) — defaults to scanning
     `C:\\Users\\Stuart\\OneDrive\\8) Hobbies & Games` for matching workbooks.
  2. Optional `datamined.json` containing official game IDs / UUIDs / internal asset keys
     and formula constants extracted from the game's data files.
  3. Optional `mods.json` (or mod sheets) describing active mod loadouts, save-sync targets,
     and UI/INI profile files.

Emits:
  `site/db/gamedata.json` — canonical schema consumed by `build.py`.
"""

from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

DEFAULT_ONEDRIVE_DIR = Path(r"C:\Users\Stuart\OneDrive\8) Hobbies & Games")

INFO_KINDS = (
    "characters",
    "abilities",
    "items",
    "quests",
    "locations",
    "achievements",
    "formulas",
)

ID_COLUMN_ALIASES = {
    "id",
    "official_id",
    "officialid",
    "game_id",
    "gameid",
    "internal_id",
    "internalid",
    "asset_id",
    "assetid",
    "uuid",
    "guid",
    "template_id",
    "templateid",
    "def_id",
    "defid",
    "code",
    "hash",
    "raw_id",
}

NAME_COLUMN_ALIASES = {
    "name",
    "title",
    "item",
    "ability",
    "skill",
    "spell",
    "character",
    "unit",
    "ship",
    "hero",
    "class",
    "quest",
    "mission",
    "location",
    "zone",
    "area",
    "achievement",
    "trophy",
    "research",
    "tech",
    "perk",
    "talent",
    "weapon",
    "armor",
    "recipe",
    "formula",
    "constant",
    "mod",
}

CHECK_COLUMN_ALIASES = {
    "done",
    "check",
    "checked",
    "complete",
    "completed",
    "got",
    "have",
    "acquired",
    "collected",
    "unlocked",
    "finished",
}


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")
    return s or "row"


def norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(text or "").strip().lower())


def _col_index(cell_ref: str) -> int:
    letters = ""
    for ch in cell_ref:
        if ch.isalpha():
            letters += ch.upper()
        else:
            break
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(idx - 1, 0)


def _format_cell_value(raw: str | None) -> str:
    if raw is None:
        return ""
    text = str(raw).strip()
    if not text:
        return ""
    if re.fullmatch(r"-?\d+\.\d+", text):
        try:
            val = float(text)
            if val.is_integer():
                return str(int(val))
            return f"{round(val, 4):g}"
        except ValueError:
            return text
    return text


def read_xlsx(path: Path) -> list[dict]:
    """Parse an `.xlsx` or `.xlsm` workbook using Python stdlib only.

    Returns a list of `{"name": sheet_name, "headers": [...], "rows": [[...], ...], "formulas": [...]}`.
    """
    sheets_out: list[dict] = []
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        if "xl/workbook.xml" not in names:
            return sheets_out

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [
                        t.text or ""
                        for t in si.iter()
                        if t.tag.endswith("}t") or t.tag == "t"
                    ]
                    shared_strings.append("".join(parts))

        rels_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root.iter():
                if rel.tag.endswith("}Relationship") or rel.tag == "Relationship":
                    rid = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "").lstrip("/")
                    if not target.startswith("xl/"):
                        target = f"xl/{target}"
                    rels_map[rid] = target

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        sheet_specs: list[tuple[str, str]] = []
        for idx, el in enumerate(wb_root.iter(), start=1):
            if el.tag.endswith("}sheet") or el.tag == "sheet":
                sname = el.attrib.get("name", f"Sheet{idx}")
                rid = ""
                for k, v in el.attrib.items():
                    if k.endswith("}id") or k == "r:id" or k == "id":
                        rid = v
                        break
                target = rels_map.get(rid, f"xl/worksheets/sheet{idx}.xml")
                sheet_specs.append((sname, target))

        for sname, target in sheet_specs:
            if target not in names:
                continue
            ws_root = ET.fromstring(zf.read(target))
            raw_rows: list[list[str]] = []
            sheet_formulas: list[dict[str, str]] = []
            max_cols = 0

            for row_el in ws_root.iter():
                if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                    continue
                row_cells: dict[int, str] = {}
                for c_el in row_el:
                    if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                        continue
                    ref = c_el.attrib.get("r", "")
                    c_idx = _col_index(ref) if ref else (max(row_cells.keys(), default=-1) + 1)
                    c_type = c_el.attrib.get("t", "")
                    v_text: str | None = None
                    f_text: str | None = None

                    for child in c_el:
                        if child.tag.endswith("}v") or child.tag == "v":
                            v_text = child.text
                        elif child.tag.endswith("}f") or child.tag == "f":
                            f_text = child.text
                        elif child.tag.endswith("}is") or child.tag == "is":
                            t_parts = [
                                t.text or ""
                                for t in child.iter()
                                if t.tag.endswith("}t") or t.tag == "t"
                            ]
                            v_text = "".join(t_parts)

                    val = ""
                    if c_type == "s" and v_text is not None:
                        try:
                            s_idx = int(v_text)
                            val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                        except ValueError:
                            val = v_text
                    elif c_type == "b" and v_text is not None:
                        val = "true" if v_text == "1" else "false"
                    elif c_type in ("inlineStr", "str", "e"):
                        val = (v_text or "").strip()
                    else:
                        val = _format_cell_value(v_text)

                    if f_text and f_text.strip():
                        sheet_formulas.append(
                            {
                                "sheet": sname,
                                "cell": ref,
                                "formula": f"={f_text.strip()}",
                                "value": val,
                            }
                        )
                    if val != "":
                        row_cells[c_idx] = val

                if row_cells:
                    width = min(max(row_cells.keys()) + 1, 64)
                    max_cols = max(max_cols, width)
                    row_list = [row_cells.get(i, "") for i in range(width)]
                    if any(cell.strip() for cell in row_list):
                        raw_rows.append(row_list)

            if not raw_rows or max_cols == 0:
                continue

            # Pad rows to uniform width
            padded = [r + [""] * (max_cols - len(r)) for r in raw_rows]

            # Choose header row among first 5 rows (highest non-empty text cell count)
            best_h_idx = 0
            best_score = -1
            for idx in range(min(5, len(padded))):
                cand = padded[idx]
                non_empty = [c for c in cand if c.strip()]
                text_cells = [
                    c for c in non_empty if not re.fullmatch(r"-?\d+(\.\d+)?", c.strip())
                ]
                score = len(text_cells) * 2 + len(non_empty)
                if score > best_score:
                    best_score = score
                    best_h_idx = idx

            raw_headers = padded[best_h_idx]
            data_rows = padded[best_h_idx + 1 :]

            # Find active column indices (either header or at least one data row has content)
            active_cols = [
                col_i
                for col_i in range(max_cols)
                if raw_headers[col_i].strip()
                or any(r[col_i].strip() for r in data_rows)
            ]
            if not active_cols:
                continue

            headers: list[str] = []
            seen_h: dict[str, int] = {}
            for pos, col_i in enumerate(active_cols, start=1):
                h = raw_headers[col_i].strip() or f"col_{pos}"
                base = h
                if base.lower() in seen_h:
                    seen_h[base.lower()] += 1
                    h = f"{base}_{seen_h[base.lower()]}"
                else:
                    seen_h[base.lower()] = 1
                headers.append(h)

            cleaned_rows = []
            for r in data_rows:
                projected = [r[col_i].strip() for col_i in active_cols]
                if any(projected):
                    cleaned_rows.append(projected)

            sheets_out.append(
                {
                    "name": sname,
                    "headers": headers,
                    "rows": cleaned_rows,
                    "formulas": sheet_formulas,
                }
            )
    return sheets_out


def classify_sheet(sheet_name: str, headers: list[str]) -> tuple[str, str]:
    """Classify a worksheet into `(section, kind)`.

    Sections:
      - `info`: `kind` in `INFO_KINDS` (`characters`, `abilities`, `items`, `quests`,
        `locations`, `achievements`, `formulas`)
      - `checklists`: `kind` in `("main", "extras", "completionist")`
      - `mods`: `kind` in `("mods",)`
    """
    s = sheet_name.strip().lower()
    h_tokens = {h.strip().lower() for h in headers}

    if any(k in s for k in ("unfinished", "scratch", "temp", "old", " copy")):
        if not headers:
            return ("info", "formulas")

    # 1. Mods
    if any(
        k in s
        for k in ("modlist", "mods", "loadout", "load order", "plugin", "ini", "config", "profile")
    ):
        return ("mods", "mods")

    # 2. Explicit checklists
    if any(
        k in s
        for k in (
            "checklist",
            "to-do",
            "todo",
            "to do",
            "walkthrough",
            "playthrough",
            "missable",
            "100%",
            "completion",
            "progress",
            "tracker",
            "route",
        )
    ):
        if "missable" in s or "extra" in s or "side" in s:
            return ("checklists", "extras")
        if "100%" in s or "completion" in s or "all" in s:
            return ("checklists", "completionist")
        return ("checklists", "main")

    # 3. Info entity kinds
    if any(
        k in s
        for k in ("achievement", "trophy", "trophies", "badge", "milestone", "challenge", "unlock")
    ):
        return ("info", "achievements")

    if any(
        k in s
        for k in (
            "quest",
            "mission",
            "campaign",
            "story",
            "chapter",
            "act ",
            "contract",
            "bounty",
            "errand",
            "event",
        )
    ):
        return ("info", "quests")

    if any(
        k in s
        for k in (
            "location",
            "map",
            "zone",
            "region",
            "area",
            "world",
            "planet",
            "dungeon",
            "biome",
            "city",
            "town",
            "sector",
            "waypoint",
            "star base",
            "starbase",
            "building",
            "room",
            "bonfire",
            "grace",
        )
    ):
        return ("info", "locations")

    if any(
        k in s
        for k in (
            "abilit",
            "skill",
            "spell",
            "perk",
            "talent",
            "tech",
            "research",
            "trait",
            "passive",
            "magic",
            "power",
            "mastery",
            "mutation",
            "upgrade",
            "card",
            "deck",
            "combo",
            "tactical",
            "miracle",
            "pyromanc",
            "sorcer",
            "incantation",
        )
    ):
        return ("info", "abilities")

    if any(
        k in s
        for k in (
            "char",
            "hero",
            "unit",
            "class",
            "npc",
            "enemy",
            "enemies",
            "boss",
            "monster",
            "creature",
            "companion",
            "merc",
            "faction",
            "race",
            "ship",
            "fleet",
            "survivor",
            "build",
            "party",
            "pet",
            "mount",
            "person",
            "lord",
            "commander",
        )
    ):
        return ("info", "characters")

    if any(
        k in s
        for k in (
            "formula",
            "calc",
            "constant",
            "multiplier",
            "scaling",
            "math",
            "chance",
            "vs data",
            "vs ",
            "stat",
            "table",
            "curve",
            "dps",
            "damage",
            "ratio",
            "mechanic",
            "rule",
            "speed",
            "xp",
            "level",
        )
    ):
        return ("info", "formulas")

    if any(
        k in s
        for k in (
            "item",
            "weapon",
            "armor",
            "armour",
            "gear",
            "equip",
            "loot",
            "consumable",
            "material",
            "resource",
            "craft",
            "recipe",
            "potion",
            "ring",
            "amulet",
            "trinket",
            "relic",
            "artifact",
            "ammo",
            "augment",
            "gem",
            "rune",
            "food",
            "ingredient",
            "shop",
            "inventory",
            "gun",
            "sword",
            "shield",
            "talisman",
            "ash",
            "flask",
            "implant",
            "rig",
            "component",
        )
    ):
        return ("info", "items")

    # Fallback by header inspection
    if h_tokens & {"quest", "giver", "reward", "prerequisite"}:
        return ("info", "quests")
    if h_tokens & {"cost", "cooldown", "mana", "tier", "prereq", "research"}:
        return ("info", "abilities")
    if h_tokens & {"hp", "health", "hull", "shields", "faction", "class", "npc"}:
        return ("info", "characters")
    if h_tokens & {"zone", "region", "planet", "coordinates", "biome"}:
        return ("info", "locations")
    if h_tokens & {"formula", "multiplier", "constant", "chance"}:
        return ("info", "formulas")

    return ("info", "items")


def _detect_column(headers: list[str], aliases: set[str]) -> str | None:
    for h in headers:
        if h.strip().lower() in aliases:
            return h
    for h in headers:
        norm = re.sub(r"[^a-z0-9_]+", "", h.strip().lower())
        if norm in aliases:
            return h
    return None


def _pick_name_column(headers: list[str], id_col: str | None) -> str:
    cand = _detect_column(headers, NAME_COLUMN_ALIASES)
    if cand and cand != id_col:
        return cand
    for h in headers:
        if h != id_col and not h.lower().startswith("col_"):
            return h
    return headers[0] if headers else "name"


def build_gamedata(
    game_title: str,
    xlsx_paths: list[Path],
    datamined: dict | None = None,
    mods_manifest: dict | None = None,
) -> dict:
    """Convert one or more `.xlsx` workbooks + optional `datamined.json` into canonical `gamedata.json`."""
    datamined = datamined or {}
    dm_entities: dict[str, dict] = {}
    for entry in datamined.get("entities", []):
        if isinstance(entry, dict):
            key = norm_key(entry.get("name") or entry.get("id") or "")
            if key:
                dm_entities[key] = entry
    for raw_id, val in datamined.get("ids", {}).items():
        if isinstance(val, str):
            dm_entities[norm_key(val)] = {"id": raw_id, "name": val}
        elif isinstance(val, dict):
            name_val = val.get("name") or raw_id
            dm_entities[norm_key(name_val)] = {"id": raw_id, **val}

    info_buckets: dict[str, list[dict]] = {k: [] for k in INFO_KINDS}
    checklist_items: list[dict] = []
    mod_items: list[dict] = list((mods_manifest or {}).get("mods", []))
    sheets_summary: list[dict] = []
    seen_ids: set[str] = set()

    for path in xlsx_paths:
        parsed_sheets = read_xlsx(path)
        for sheet in parsed_sheets:
            sname = sheet["name"]
            if sname.strip().upper().startswith("UNFINISHED"):
                continue
            headers: list[str] = sheet["headers"]
            rows: list[list[str]] = sheet["rows"]
            section, kind = classify_sheet(sname, headers)

            id_col = _detect_column(headers, ID_COLUMN_ALIASES)
            name_col = _pick_name_column(headers, id_col)
            check_col = _detect_column(headers, CHECK_COLUMN_ALIASES)

            sheets_summary.append(
                {
                    "workbook": path.name,
                    "sheet": sname,
                    "section": section,
                    "kind": kind,
                    "rows": len(rows),
                    "columns": headers,
                }
            )

            for r_idx, row_vals in enumerate(rows, start=1):
                fields = {headers[i]: row_vals[i] for i in range(len(headers)) if row_vals[i] != ""}
                if not fields:
                    continue

                primary_name = (
                    fields.get(name_col)
                    or next((v for v in row_vals if v.strip()), "")
                    or f"{sname} #{r_idx}"
                )
                raw_sheet_id = fields.get(id_col, "").strip() if id_col else ""
                dm_match = dm_entities.get(norm_key(primary_name)) or (
                    dm_entities.get(norm_key(raw_sheet_id)) if raw_sheet_id else None
                )

                if raw_sheet_id:
                    official_id = raw_sheet_id
                    id_source = "sheet"
                elif dm_match and dm_match.get("id"):
                    official_id = str(dm_match["id"])
                    id_source = "datamined"
                else:
                    official_id = f"{slugify(sname)}:{slugify(primary_name)}"
                    id_source = "slug"

                # Deduplicate IDs within a build
                base_id = official_id
                suffix = 2
                while official_id in seen_ids:
                    official_id = f"{base_id}-{suffix}"
                    suffix += 1
                seen_ids.add(official_id)

                if dm_match:
                    for k, v in dm_match.items():
                        if k not in ("id", "name") and k not in fields and v is not None:
                            fields[k] = str(v)

                record = {
                    "id": official_id,
                    "id_source": id_source,
                    "name": primary_name,
                    "sheet": sname,
                    "workbook": path.name,
                    "kind": kind,
                    "fields": fields,
                }

                if section == "mods":
                    mod_items.append(record)
                elif section == "checklists":
                    checked_val = fields.get(check_col, "").lower() if check_col else ""
                    is_done = checked_val in ("true", "1", "yes", "y", "x", "done", "✓", "✔")
                    checklist_items.append(
                        {
                            "id": official_id,
                            "id_source": id_source,
                            "name": primary_name,
                            "tier": kind,
                            "category": sname,
                            "sheet": sname,
                            "default_checked": is_done,
                            "linked_info_id": None,
                            "fields": fields,
                        }
                    )
                else:
                    info_buckets[kind].append(record)
                    # If an info sheet has an explicit check column or belongs to quests/achievements,
                    # also surface it in Checklists linked to the Info record.
                    if check_col or kind in ("quests", "achievements"):
                        checked_val = fields.get(check_col, "").lower() if check_col else ""
                        is_done = checked_val in ("true", "1", "yes", "y", "x", "done", "✓", "✔")
                        tier = (
                            "main"
                            if kind == "quests"
                            else ("completionist" if kind == "achievements" else "extras")
                        )
                        checklist_items.append(
                            {
                                "id": f"chk:{official_id}",
                                "id_source": id_source,
                                "name": primary_name,
                                "tier": tier,
                                "category": f"{sname} ({kind})",
                                "sheet": sname,
                                "default_checked": is_done,
                                "linked_info_id": official_id,
                                "fields": fields,
                            }
                        )

            # Also capture embedded Excel cell formulas if this sheet had any and didn't already go to formulas
            if sheet["formulas"] and kind != "formulas":
                for f_item in sheet["formulas"][:50]:
                    f_id = f"{slugify(sname)}:formula:{f_item['cell'].lower()}"
                    if f_id not in seen_ids:
                        seen_ids.add(f_id)
                        info_buckets["formulas"].append(
                            {
                                "id": f_id,
                                "id_source": "sheet_formula",
                                "name": f"{sname}!{f_item['cell']}",
                                "sheet": sname,
                                "workbook": path.name,
                                "kind": "formulas",
                                "fields": {
                                    "Cell": f_item["cell"],
                                    "Formula": f_item["formula"],
                                    "Cached Value": f_item["value"],
                                    "Sheet": sname,
                                },
                            }
                        )

    # If no explicit checklist items were created yet (e.g. a pure tactical/stats workbook like Sins of a Solar Empire),
    # seed a clean completionist mastery checklist from top-level research/ships/items so the Checklists tab is immediately usable.
    if not checklist_items:
        for seed_kind, tier_name in (
            ("characters", "main"),
            ("abilities", "extras"),
            ("items", "completionist"),
            ("locations", "extras"),
        ):
            for rec in info_buckets.get(seed_kind, [])[:40]:
                checklist_items.append(
                    {
                        "id": f"chk:{rec['id']}",
                        "id_source": rec["id_source"],
                        "name": rec["name"],
                        "tier": tier_name,
                        "category": f"{rec['sheet']} ({seed_kind})",
                        "sheet": rec["sheet"],
                        "default_checked": False,
                        "linked_info_id": rec["id"],
                        "fields": rec["fields"],
                    }
                )

    total_info = sum(len(v) for v in info_buckets.values())
    return {
        "schema_version": 1,
        "game": {
            "title": game_title,
            "slug": slugify(game_title),
            "workbooks": [p.name for p in xlsx_paths],
            "hltb": datamined.get(
                "hltb",
                {
                    "main_hours": None,
                    "extras_hours": None,
                    "completionist_hours": None,
                    "playnite_id": None,
                },
            ),
        },
        "stats": {
            "total_info_records": total_info,
            "info_counts": {k: len(v) for k, v in info_buckets.items()},
            "total_checklists": len(checklist_items),
            "total_mods": len(mod_items),
            "sheets_parsed": len(sheets_summary),
        },
        "sheets": sheets_summary,
        "info": info_buckets,
        "checklists": checklist_items,
        "mods": {
            "sync_command": "python syncmods.py --save <savefile> --modsettings <modsettings> --write",
            "profiles": (mods_manifest or {}).get("profiles", []),
            "items": mod_items,
        },
    }


def _iter_openxml_workbooks(source_dir: Path):
    for p in sorted(source_dir.iterdir()):
        if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() in (".xlsx", ".xlsm"):
            yield p


def find_workbooks_for_game(source_dir: Path, query: str) -> list[Path]:
    q = norm_key(query)
    return [p for p in _iter_openxml_workbooks(source_dir) if q in norm_key(p.stem)]


def scan_all_workbooks(source_dir: Path) -> list[dict]:
    """Summarize all `.xlsx` / `.xlsm` workbooks in `source_dir`."""
    report = []
    for p in _iter_openxml_workbooks(source_dir):
        try:
            sheets = read_xlsx(p)
            classified = []
            total_rows = 0
            for s in sheets:
                sec, kind = classify_sheet(s["name"], s["headers"])
                total_rows += len(s["rows"])
                classified.append(
                    {
                        "sheet": s["name"],
                        "section": sec,
                        "kind": kind,
                        "rows": len(s["rows"]),
                    }
                )
            report.append(
                {
                    "workbook": p.name,
                    "sheets": len(sheets),
                    "total_rows": total_rows,
                    "classified": classified,
                }
            )
        except Exception as exc:
            report.append({"workbook": p.name, "error": str(exc)})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract game spreadsheets + official datamined IDs into gamedata.json")
    parser.add_argument("--game", help="Game title or substring to match in OneDrive folder")
    parser.add_argument("--xlsx", nargs="*", help="Explicit .xlsx/.xlsm file paths")
    parser.add_argument("--source-dir", default=str(DEFAULT_ONEDRIVE_DIR), help="Directory of game spreadsheets")
    parser.add_argument("--datamined", help="Optional path to datamined.json with official IDs")
    parser.add_argument("--mods", help="Optional path to mods.json")
    parser.add_argument("--out", default="site/db/gamedata.json", help="Output canonical JSON path")
    parser.add_argument("--scan-all", action="store_true", help="Scan and classify all workbooks in --source-dir")
    args = parser.parse_args()

    source_dir = Path(args.source_dir)
    if args.scan_all:
        summary = scan_all_workbooks(source_dir)
        print(json.dumps({"total_workbooks": len(summary), "workbooks": summary}, indent=2))
        return 0

    xlsx_paths: list[Path] = []
    if args.xlsx:
        xlsx_paths = [Path(p) for p in args.xlsx]
    elif args.game:
        xlsx_paths = find_workbooks_for_game(source_dir, args.game)

    if not xlsx_paths:
        raise SystemExit(f"No workbooks found for game={args.game!r} in {source_dir}")

    title = args.game or xlsx_paths[0].stem
    dm = json.loads(Path(args.datamined).read_text(encoding="utf-8")) if args.datamined and Path(args.datamined).exists() else None
    mm = json.loads(Path(args.mods).read_text(encoding="utf-8")) if args.mods and Path(args.mods).exists() else None

    data = build_gamedata(title, xlsx_paths, datamined=dm, mods_manifest=mm)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"Wrote {out_path} ({data['stats']['total_info_records']} info records, "
        f"{data['stats']['total_checklists']} checklist items, {data['stats']['total_mods']} mods)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
