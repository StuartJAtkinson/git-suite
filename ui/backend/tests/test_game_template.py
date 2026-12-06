"""Tests for the universal `game-<title>` template (`Info · Checklists · Mods`)."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_DIR = ROOT / "tools" / "game_template"
if str(TEMPLATE_DIR) not in sys.path:
    sys.path.insert(0, str(TEMPLATE_DIR))

import build as gt_build  # noqa: E402
import extract as gt_extract  # noqa: E402
import syncmods as gt_syncmods  # noqa: E402


def _make_sample_xlsx(path: Path) -> Path:
    workbook_xml = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets>
    <sheet name="Ships" sheetId="1" r:id="rId1"/>
    <sheet name="Research" sheetId="2" r:id="rId2"/>
    <sheet name="Checklist" sheetId="3" r:id="rId3"/>
    <sheet name="Mods" sheetId="4" r:id="rId4"/>
  </sheets>
</workbook>"""

    rels_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Target="worksheets/sheet2.xml"/>
  <Relationship Id="rId3" Target="worksheets/sheet3.xml"/>
  <Relationship Id="rId4" Target="worksheets/sheet4.xml"/>
</Relationships>"""

    shared_strings_xml = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="10" uniqueCount="10">
  <si><t>Name</t></si>
  <si><t>Hull</t></si>
  <si><t>Kol Battleship</t></si>
  <si><t>official_id</t></si>
  <si><t>Tech</t></si>
  <si><t>TECH_GAUSS_1</t></si>
  <si><t>Gauss Defense</t></si>
  <si><t>Task</t></si>
  <si><t>Done</t></si>
  <si><t>Defeat Vasari Rebel Titan</t></si>
</sst>"""

    sheet1_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>0</v></c>
      <c r="B1" t="s"><v>1</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>2</v></c>
      <c r="B2"><f>1500*2</f><v>3000.0</v></c>
    </row>
  </sheetData>
</worksheet>"""

    sheet2_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>3</v></c>
      <c r="B1" t="s"><v>4</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>5</v></c>
      <c r="B2" t="s"><v>6</v></c>
    </row>
  </sheetData>
</worksheet>"""

    sheet3_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="s"><v>7</v></c>
      <c r="B1" t="s"><v>8</v></c>
    </row>
    <row r="2">
      <c r="A2" t="s"><v>9</v></c>
      <c r="B2" t="b"><v>1</v></c>
    </row>
  </sheetData>
</worksheet>"""

    sheet4_xml = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1">
      <c r="A1" t="inlineStr"><is><t>Mod</t></is></c>
      <c r="B1" t="inlineStr"><is><t>Version</t></is></c>
    </row>
    <row r="2">
      <c r="A2" t="inlineStr"><is><t>Sins Remastered UI</t></is></c>
      <c r="B2" t="inlineStr"><is><t>1.4.0</t></is></c>
    </row>
  </sheetData>
</worksheet>"""

    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/sharedStrings.xml", shared_strings_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1_xml)
        zf.writestr("xl/worksheets/sheet2.xml", sheet2_xml)
        zf.writestr("xl/worksheets/sheet3.xml", sheet3_xml)
        zf.writestr("xl/worksheets/sheet4.xml", sheet4_xml)
    return path


def test_classify_sheet_covers_all_pillars_and_kinds():
    assert gt_extract.classify_sheet("Ships", ["Name", "Hull"]) == ("info", "characters")
    assert gt_extract.classify_sheet("Research", ["Tech", "Tier"]) == ("info", "abilities")
    assert gt_extract.classify_sheet("Weapons", ["Item", "Damage"]) == ("info", "items")
    assert gt_extract.classify_sheet("Main Quests", ["Quest", "Act"]) == ("info", "quests")
    assert gt_extract.classify_sheet("Star Bases", ["Zone", "Cost"]) == ("info", "locations")
    assert gt_extract.classify_sheet("Trophies", ["Achievement", "Points"]) == ("info", "achievements")
    assert gt_extract.classify_sheet("Chance to Hit", ["Formula", "Ratio"]) == ("info", "formulas")
    assert gt_extract.classify_sheet("100% Checklist", ["Task", "Done"]) == ("checklists", "completionist")
    assert gt_extract.classify_sheet("Missables Walkthrough", ["Task", "Done"]) == ("checklists", "extras")
    assert gt_extract.classify_sheet("Mod Loadout", ["Mod", "Order"]) == ("mods", "mods")


def test_extract_joins_datamined_official_ids_and_builds_html(tmp_path: Path):
    xlsx_path = _make_sample_xlsx(tmp_path / "SampleGame.xlsx")
    datamined = {
        "ids": {
            "UNIT_TEC_KOL_BATTLESHIP": {"name": "Kol Battleship", "Faction": "TEC"},
        },
        "hltb": {"main_hours": 24, "extras_hours": 45, "completionist_hours": 90},
    }

    data = gt_extract.build_gamedata("Sample Game", [xlsx_path], datamined=datamined)

    # 1. Characters sheet joined with datamined official ID
    chars = data["info"]["characters"]
    assert len(chars) == 1
    assert chars[0]["id"] == "UNIT_TEC_KOL_BATTLESHIP"
    assert chars[0]["id_source"] == "datamined"
    assert chars[0]["fields"]["Hull"] == "3000"
    assert chars[0]["fields"]["Faction"] == "TEC"

    # 2. Research sheet uses explicit official_id column from sheet
    abilities = data["info"]["abilities"]
    assert len(abilities) == 1
    assert abilities[0]["id"] == "TECH_GAUSS_1"
    assert abilities[0]["id_source"] == "sheet"

    # 3. Embedded cell formula captured into formulas bucket
    formulas = data["info"]["formulas"]
    assert len(formulas) == 1
    assert formulas[0]["fields"]["Formula"] == "=1500*2"

    # 4. Checklist and Mods populated
    assert len(data["checklists"]) == 1
    assert data["checklists"][0]["default_checked"] is True
    assert len(data["mods"]["items"]) == 1
    assert data["mods"]["items"][0]["name"] == "Sins Remastered UI"

    # 5. HTML builder embeds canonical JSON and CSS design tokens
    html = gt_build.build_html(data)
    assert "Sample Game — Info · Checklists · Mods" in html
    assert "--chip-characters" in html
    assert "UNIT_TEC_KOL_BATTLESHIP" in html


def test_syncmods_dry_run_and_write_backup(tmp_path: Path):
    save_path = tmp_path / "save_mods.json"
    active_path = tmp_path / "modsettings.json"

    save_mods = [{"id": "mod_a", "name": "Mod A"}, {"id": "mod_b", "name": "Mod B"}]
    active_mods = [{"id": "mod_b", "name": "Mod B"}, {"id": "mod_c", "name": "Mod C"}]
    save_path.write_text(json.dumps({"mods": save_mods}), encoding="utf-8")
    active_path.write_text(json.dumps({"mods": active_mods}), encoding="utf-8")

    dry = gt_syncmods.sync_mod_manifest(save_path, active_path, write=False)
    assert dry["written"] is False
    assert dry["missing_from_active"] == ["mod_a"]
    assert dry["extra_in_active"] == ["mod_c"]
    assert dry["order_matches"] is False

    written = gt_syncmods.sync_mod_manifest(save_path, active_path, write=True)
    assert written["written"] is True
    assert Path(written["backup"]).exists()
    synced = json.loads(active_path.read_text(encoding="utf-8"))
    assert [m["id"] for m in synced["mods"]] == ["mod_a", "mod_b"]
