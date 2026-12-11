# -*- coding: utf-8 -*-
"""将 M0.4-P6-R1 历史资料增量研究.sqlite（49 张阶段表）无损迁移至 Layer 1 标准 9 表，
并输出完整的净室合规体检报告（JSON + Markdown）。

原则：
1. 对源数据库严格只读打开（mode=ro），绝不修改任何旧研究基线。
2. 完全确定性、零随机，重跑产出内容一致。
3. 严守规范 3-4：自动识别并隔离任何命中非白名单许可/受限来源的条目与地望锚点。
"""
import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime, timezone

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from tools.map_v2.schema import (  # noqa: E402
    ALLOWED_LICENSES,
    CONTRACT_VERSION,
    LAYER1_SCHEMA_VERSION,
    classify_source_license,
    init_layer1_db,
    sha256_file,
)

DEFAULT_SOURCE_DB = (
    r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0"
    r"\outputs\M04-P6-R1\历史资料增量研究.sqlite"
)
DEFAULT_OUT_DIR = (
    r"C:\Users\20874\Documents\Codex\2026-11-30\files-pasted-by-the-user-0"
    r"\outputs\M05-A"
)

LEVEL_MAP = {
    1: "province",
    2: "commandery",
    3: "county",
    "1": "province",
    "2": "commandery",
    "3": "county",
    "province": "province",
    "commandery": "commandery",
    "county": "county",
}


def _norm_grade(raw):
    text = str(raw or "").strip()
    if text in ("A", "直接确认", "目标时间直接确认", "明确有效年代支持", "well_attested_core"):
        return "A"
    if "连续性" in text or text in ("B", "attested_in_source", "inferred"):
        return "B"
    return "unknown"


def _fmt_date(year, month=None):
    if year is None or str(year).strip() == "":
        return None
    y = str(year).strip()
    if month is not None and str(month).strip() != "":
        try:
            return f"{int(y):04d}-{int(month):02d}"
        except ValueError:
            return f"{y}-{month}"
    return y


def _table_exists(con, name):
    row = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def _split_source_refs(raw):
    if not raw:
        return []
    parts = [p.strip() for p in re.split(r"[\s,;]+", str(raw).strip()) if p.strip()]
    return sorted(set(parts))


def migrate_p6r1_to_layer1(source_db_path, out_dir, build_timestamp=None):
    """执行只读无损迁移并生成净室合规体检报告。返回统计字典。"""
    source_db_path = os.path.abspath(source_db_path)
    out_dir = os.path.abspath(out_dir)
    if not os.path.isfile(source_db_path):
        raise FileNotFoundError(f"源数据库不存在：{source_db_path}")

    os.makedirs(out_dir, exist_ok=True)
    target_db_path = os.path.join(out_dir, "history_core.sqlite")
    if os.path.exists(target_db_path):
        os.remove(target_db_path)

    source_sha = sha256_file(source_db_path)
    # 严格只读打开源库
    src = sqlite3.connect(f"file:{source_db_path}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    dst = init_layer1_db(target_db_path)

    src_tables = sorted(
        r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    )

    stats = {
        "contract_version": CONTRACT_VERSION,
        "layer1_schema_version": LAYER1_SCHEMA_VERSION,
        "source_db": source_db_path,
        "source_sha256": source_sha,
        "source_table_count": len(src_tables),
        "target_db": target_db_path,
        "migrated_counts": {},
        "source_license_breakdown": {},
        "blocked_sources": [],
        "locator_clean_room_breakdown": {},
        "quarantined_locators": [],
        "review_needed_locators_sample": [],
        "entities_by_level": {},
        "unlocated_entities_count": 0,
        "located_unique_entities_count": 0,
    }

    # ── 1. sources ──
    source_clean_map = {}
    license_counter = Counter()
    blocked_sources = []
    if _table_exists(src, "source"):
        rows = src.execute("SELECT * FROM source ORDER BY id").fetchall()
        for r in rows:
            lic, ok, note = classify_source_license(
                r["evidence_type"], r["citation"], r["locator"], r["use_condition"]
            )
            source_clean_map[r["id"]] = (lic, ok)
            license_counter[lic] += 1
            if ok == 0:
                blocked_sources.append({
                    "source_id": r["id"],
                    "evidence_type": r["evidence_type"],
                    "citation": r["citation"],
                    "license_class": lic,
                    "use_condition": r["use_condition"],
                    "audit_note": note,
                })
            dst.execute(
                """INSERT INTO sources
                   (source_id, evidence_type, citation, locator, license_class, clean_room_ok, use_condition, audit_note, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    r["id"],
                    r["evidence_type"] or "未标注",
                    r["citation"] or "",
                    r["locator"],
                    lic,
                    ok,
                    r["use_condition"],
                    note,
                    f"source:{r['id']}",
                ),
            )
    stats["migrated_counts"]["sources"] = len(source_clean_map)
    stats["source_license_breakdown"] = dict(sorted(license_counter.items()))
    stats["blocked_sources"] = blocked_sources

    # ── 2. entities + 主显示名预处理 ──
    name_lookup = {}
    if _table_exists(src, "name_version"):
        for r in src.execute(
            "SELECT entity, display, traditional FROM name_version ORDER BY entity, period, display"
        ).fetchall():
            if r["entity"] not in name_lookup:
                name_lookup[r["entity"]] = (r["display"], r["traditional"])

    entity_ids = set()
    level_counter = Counter()
    if _table_exists(src, "entity"):
        for r in src.execute("SELECT * FROM entity ORDER BY id").fetchall():
            lvl = LEVEL_MAP.get(r["level"], "region")
            disp, trad = name_lookup.get(r["id"], (None, None))
            entity_ids.add(r["id"])
            level_counter[lvl] += 1
            dst.execute(
                """INSERT INTO entities
                   (entity_id, level, kind, display_name, traditional_name, origin_key, review_status, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    r["id"],
                    lvl,
                    r["kind"],
                    disp,
                    trad,
                    r["origin_key"],
                    r["review"],
                    f"entity:{r['id']}",
                ),
            )
    stats["migrated_counts"]["entities"] = len(entity_ids)
    stats["entities_by_level"] = dict(sorted(level_counter.items()))

    # ── 3. name_versions (name_version + alternate_name) ──
    nv_count = 0
    if _table_exists(src, "name_version"):
        for idx, r in enumerate(
            src.execute("SELECT * FROM name_version ORDER BY entity, period, display").fetchall(), 1
        ):
            if r["entity"] not in entity_ids:
                continue
            dst.execute(
                """INSERT INTO name_versions
                   (version_id, entity_id, period, display, traditional, valid_from, valid_to, certainty, source_id, role, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"nv-{idx:05d}",
                    r["entity"],
                    r["period"],
                    r["display"] or "",
                    r["traditional"],
                    r["valid_from"],
                    r["valid_to"],
                    r["certainty"],
                    r["source"],
                    "primary_version",
                    f"name_version:{idx}",
                ),
            )
            nv_count += 1
    if _table_exists(src, "alternate_name"):
        for idx, r in enumerate(
            src.execute("SELECT * FROM alternate_name ORDER BY entity, name").fetchall(), 1
        ):
            if r["entity"] not in entity_ids:
                continue
            dst.execute(
                """INSERT INTO name_versions
                   (version_id, entity_id, period, display, traditional, valid_from, valid_to, certainty, source_id, role, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"alt-{idx:05d}",
                    r["entity"],
                    None,
                    r["name"] or "",
                    None,
                    None,
                    None,
                    None,
                    None,
                    r["role"] or "alternate",
                    f"alternate_name:{idx}",
                ),
            )
            nv_count += 1
    stats["migrated_counts"]["name_versions"] = nv_count

    # ── 4. affiliations (affiliation + p2_time_evidence) ──
    aff_count = 0
    if _table_exists(src, "affiliation"):
        for idx, r in enumerate(
            src.execute("SELECT * FROM affiliation ORDER BY entity, period, parent").fetchall(), 1
        ):
            if r["entity"] not in entity_ids:
                continue
            dst.execute(
                """INSERT INTO affiliations
                   (affiliation_id, entity_id, parent_id, period, valid_from, valid_to, grade, status,
                    scenario_month_direct, opposing_note, source_ids, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"aff-{idx:05d}",
                    r["entity"],
                    r["parent"],
                    r["period"],
                    r["valid_from"],
                    r["valid_to"],
                    _norm_grade(r["status"]),
                    r["status"],
                    0,
                    None,
                    json.dumps([r["source"]] if r["source"] else [], ensure_ascii=False),
                    f"affiliation:{idx}",
                ),
            )
            aff_count += 1
    if _table_exists(src, "p2_time_evidence"):
        for idx, r in enumerate(
            src.execute("SELECT * FROM p2_time_evidence ORDER BY county, proposed_parent").fetchall(), 1
        ):
            if r["county"] not in entity_ids:
                continue
            dst.execute(
                """INSERT INTO affiliations
                   (affiliation_id, entity_id, parent_id, period, valid_from, valid_to, grade, status,
                    scenario_month_direct, opposing_note, source_ids, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"aff-p2-{idx:05d}",
                    r["county"],
                    r["proposed_parent"],
                    r["time_label"],
                    None,
                    None,
                    "A" if r["direct_month_verified"] else "B",
                    r["time_label"],
                    1 if r["direct_month_verified"] else 0,
                    r["reason"],
                    "[]",
                    f"p2_time_evidence:{idx}",
                ),
            )
            aff_count += 1
    stats["migrated_counts"]["affiliations"] = aff_count

    # ── 5. locators（归一 7 张分散地望表并执行净室分级）──
    # 先收集各表的关联 source_id 以便精准判断是否关联被拦截来源
    seat_src_map = {}
    if _table_exists(src, "seat_source"):
        for r in src.execute("SELECT entity, candidate, source FROM seat_source ORDER BY entity, candidate, source"):
            seat_src_map.setdefault((r["entity"], r["candidate"]), []).append(r["source"])
    p2_county_src_map = {}
    if _table_exists(src, "p2_county_source"):
        for r in src.execute("SELECT county, source FROM p2_county_source ORDER BY county, source"):
            p2_county_src_map.setdefault(r["county"], []).append(r["source"])
    r1_loc_src_map = {}
    if _table_exists(src, "r1_location_source"):
        for r in src.execute("SELECT location, source FROM r1_location_source ORDER BY location, source"):
            r1_loc_src_map.setdefault(r["location"], []).append(r["source"])

    # 收集存在争议/未排除异常的实体，辅助识别 review_needed
    disputed_entities = set()
    if _table_exists(src, "p6_disputes"):
        for r in src.execute("SELECT entity FROM p6_disputes"):
            if r["entity"]:
                disputed_entities.add(r["entity"])
    if _table_exists(src, "r1_anomaly_audit"):
        for r in src.execute("SELECT entity, new_status FROM r1_anomaly_audit"):
            if r["entity"] and r["new_status"] != "已排除层级误报":
                disputed_entities.add(r["entity"])

    def _eval_locator_clean_room(entity_id, lon, lat, src_ids, origin_type, note_text, held_flag=False):
        """判定单条 locator 的净室状态：clean / review_needed / quarantine。"""
        combined = f"{origin_type or ''} {note_text or ''}".lower()
        # 任何关联 blocked_source 或显式命中 CHGIS/受控/LGPL/HydroSHEDS 的坐标均隔离
        if any(k in combined for k in ("chgis", "tgaz", "gs(2024)", "h49.gdb", "受控", "gshhg")):
            return "quarantine"
        for sid in src_ids:
            if sid in source_clean_map and source_clean_map[sid][1] == 0:
                return "quarantine"
        if lon is None or lat is None:
            return "review_needed"
        if held_flag or entity_id in disputed_entities:
            return "review_needed"
        return "clean"

    loc_rows = []

    def _add_loc(loc_id, eid, lon, lat, rad, modern, origin, src_ids, note, valid_from, valid_to, legacy_ref, held=False, priority_rank=5):
        if eid not in entity_ids:
            return
        prec = "unlocated" if (lon is None or lat is None) else ("exact" if (rad is not None and rad <= 3.0) else "approx")
        cr_status = _eval_locator_clean_room(eid, lon, lat, src_ids, origin, note, held_flag=held)
        loc_rows.append({
            "locator_id": loc_id,
            "entity_id": eid,
            "lon": float(lon) if lon is not None else None,
            "lat": float(lat) if lat is not None else None,
            "radius_km": float(rad) if rad is not None else None,
            "precision": prec,
            "modern_place": modern,
            "origin_type": origin,
            "clean_room_status": cr_status,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "note": note,
            "source_ids": sorted(set(src_ids)),
            "legacy_ref": legacy_ref,
            "_priority": priority_rank,
        })

    # 按来源阶段与可信顺序收集（越新人工核查阶段 priority_rank 越小、越优先选为主定位）
    if _table_exists(src, "p6_anchor_review"):
        for idx, r in enumerate(src.execute("SELECT * FROM p6_anchor_review ORDER BY entity").fetchall(), 1):
            held = str(r["disposition"] or "") != "生成"
            _add_loc(
                f"loc-p6-{idx:04d}", r["entity"], r["longitude"], r["latitude"],
                r["window_km"], r["name"], f"p6_anchor_review:{r['disposition']}",
                [], r["notes"], "208-09", "208-09", f"p6_anchor_review:{r['entity']}",
                held=held, priority_rank=1,
            )
    if _table_exists(src, "r1_location_hypothesis"):
        for idx, r in enumerate(src.execute("SELECT * FROM r1_location_hypothesis ORDER BY id").fetchall(), 1):
            held = str(r["status"] or "") == "competing_location"
            sids = r1_loc_src_map.get(r["id"], []) + _split_source_refs(r["provenance"])
            _add_loc(
                f"loc-r1-{idx:04d}", r["county"], r["longitude"], r["latitude"],
                r["archaeology_screen_km"], r["label"], f"r1_hypothesis:{r['status']}",
                sids, r["note"], "208-09", "208-09", f"r1_location_hypothesis:{r['id']}",
                held=held, priority_rank=2,
            )
    if _table_exists(src, "seat"):
        for idx, r in enumerate(src.execute("SELECT * FROM seat ORDER BY entity, candidate").fetchall(), 1):
            sids = seat_src_map.get((r["entity"], r["candidate"]), [])
            _add_loc(
                f"loc-p1-{idx:04d}", r["entity"], r["longitude"], r["latitude"],
                r["estimated_radius_km"], r["modern_place"], f"p1_seat:{r['status']}",
                sids, r["migration_note"], r["valid_from"], r["valid_to"], f"seat:{r['entity']}:{r['candidate']}",
                held=False, priority_rank=2,
            )
    if _table_exists(src, "p2_county_seat"):
        for idx, r in enumerate(src.execute("SELECT * FROM p2_county_seat ORDER BY id").fetchall(), 1):
            sids = p2_county_src_map.get(r["id"], [])
            _add_loc(
                f"loc-p2-{idx:04d}", r["id"], r["lon"], r["lat"],
                r["approx_km"], r["site_label"], f"p2_county_seat:{r['qualifier']}",
                sids, r["comment"], r["date_label"], r["date_label"], f"p2_county_seat:{r['id']}",
                held=False, priority_rank=3,
            )
    if _table_exists(src, "p3_reviewed_county"):
        for idx, r in enumerate(src.execute("SELECT * FROM p3_reviewed_county ORDER BY id").fetchall(), 1):
            _add_loc(
                f"loc-p3-{idx:04d}", r["id"], r["longitude"], r["latitude"],
                None, r["site_note"], f"p3_reviewed:{r['anchor_status']}",
                [], r["site_note"], r["target_label"], r["target_label"], f"p3_reviewed_county:{r['id']}",
                held=False, priority_rank=3,
            )
    if _table_exists(src, "p4_county"):
        for idx, r in enumerate(src.execute("SELECT * FROM p4_county ORDER BY id").fetchall(), 1):
            held = bool(r["held_reason"])
            _add_loc(
                f"loc-p4-{idx:04d}", r["id"], r["lon"], r["lat"],
                None, r["position"], f"p4_county:{r['locator_class']}",
                [], r["held_reason"] or r["position"], "208-09", "208-09", f"p4_county:{r['id']}",
                held=held, priority_rank=3,
            )
    if _table_exists(src, "p5_review"):
        for idx, r in enumerate(src.execute("SELECT * FROM p5_review ORDER BY id").fetchall(), 1):
            held = bool(r["held"])
            _add_loc(
                f"loc-p5-{idx:04d}", r["id"], r["longitude"], r["latitude"],
                None, r["context"], "p5_review",
                [], r["held"] or r["context"], "208-09", "208-09", f"p5_review:{r['id']}",
                held=held, priority_rank=4,
            )

    # 选出每个实体的唯一主定位（优先有坐标、clean_room_status 非 quarantine、优先级高）
    primary_picked = {}
    status_rank = {"clean": 0, "review_needed": 1, "quarantine": 2}
    for row in sorted(
        loc_rows,
        key=lambda x: (
            x["entity_id"],
            0 if (x["lon"] is not None and x["lat"] is not None) else 1,
            status_rank[x["clean_room_status"]],
            x["_priority"],
            x["locator_id"],
        ),
    ):
        eid = row["entity_id"]
        if eid not in primary_picked and row["lon"] is not None and row["lat"] is not None:
            primary_picked[eid] = row["locator_id"]

    loc_status_counter = Counter()
    quarantined_locators = []
    review_locators_sample = []
    located_entities = set()
    for row in sorted(loc_rows, key=lambda x: x["locator_id"]):
        is_prim = 1 if primary_picked.get(row["entity_id"]) == row["locator_id"] else 0
        loc_status_counter[row["clean_room_status"]] += 1
        if row["lon"] is not None and row["lat"] is not None:
            located_entities.add(row["entity_id"])
        if row["clean_room_status"] == "quarantine":
            quarantined_locators.append({
                "locator_id": row["locator_id"],
                "entity_id": row["entity_id"],
                "modern_place": row["modern_place"],
                "origin_type": row["origin_type"],
                "source_ids": row["source_ids"],
                "legacy_ref": row["legacy_ref"],
            })
        elif row["clean_room_status"] == "review_needed" and len(review_locators_sample) < 25:
            review_locators_sample.append({
                "locator_id": row["locator_id"],
                "entity_id": row["entity_id"],
                "modern_place": row["modern_place"],
                "precision": row["precision"],
                "legacy_ref": row["legacy_ref"],
            })
        dst.execute(
            """INSERT INTO locators
               (locator_id, entity_id, lon, lat, radius_km, precision, modern_place, origin_type,
                clean_room_status, is_primary, valid_from, valid_to, note, source_ids, legacy_ref)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row["locator_id"],
                row["entity_id"],
                row["lon"],
                row["lat"],
                row["radius_km"],
                row["precision"],
                row["modern_place"],
                row["origin_type"],
                row["clean_room_status"],
                is_prim,
                row["valid_from"],
                row["valid_to"],
                row["note"],
                json.dumps(row["source_ids"], ensure_ascii=False),
                row["legacy_ref"],
            ),
        )
    stats["migrated_counts"]["locators"] = len(loc_rows)
    stats["locator_clean_room_breakdown"] = dict(sorted(loc_status_counter.items()))
    stats["quarantined_locators"] = quarantined_locators
    stats["review_needed_locators_sample"] = review_locators_sample
    stats["located_unique_entities_count"] = len(located_entities)
    stats["unlocated_entities_count"] = len(entity_ids - located_entities)

    # ── 6. claims + claim_sources（归一 6 张证据/判断表 + 6 张关联表）──
    claim_ids = set()
    cs_pairs = set()

    def _insert_claim(cid, eid, topic, period, vf, vt, grade, text, counter, direct, legacy_ref):
        if cid in claim_ids:
            return
        claim_ids.add(cid)
        dst.execute(
            """INSERT INTO claims
               (claim_id, entity_id, topic, evidence_period, valid_from, valid_to, grade,
                claim_text, counter_text, scenario_month_direct, legacy_ref)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (cid, eid, topic, period, vf, vt, grade, text or "", counter, 1 if direct else 0, legacy_ref),
        )

    def _link_claim_source(cid, sid, detail=None):
        if cid not in claim_ids or sid not in source_clean_map:
            return
        if (cid, sid) in cs_pairs:
            return
        cs_pairs.add((cid, sid))
        dst.execute(
            "INSERT INTO claim_sources (claim_id, source_id, detail) VALUES (?, ?, ?)",
            (cid, sid, detail),
        )

    if _table_exists(src, "claim"):
        for r in src.execute("SELECT * FROM claim ORDER BY id").fetchall():
            cid = f"p1:{r['id']}"
            _insert_claim(cid, r["entity"], r["category"], r["period"], None, None, r["certainty"], r["synopsis"], r["scope"], 0, f"claim:{r['id']}")
        if _table_exists(src, "citation"):
            for r in src.execute("SELECT * FROM citation ORDER BY claim, source").fetchall():
                _link_claim_source(f"p1:{r['claim']}", r["source"], r["detail"])

    if _table_exists(src, "p3_intervals"):
        for r in src.execute("SELECT * FROM p3_intervals ORDER BY evidence_id").fetchall():
            cid = f"p3:{r['evidence_id']}"
            _insert_claim(
                cid, r["entity_id"], r["facet"], r["calendar"],
                _fmt_date(r["start_year"], r["start_month"]),
                _fmt_date(r["end_year"], r["end_month"]),
                r["class"], r["evidence_text"], r["contrary_evidence"],
                r["in_scenario_verified"], f"p3_intervals:{r['evidence_id']}",
            )
        if _table_exists(src, "p3_interval_source"):
            for r in src.execute("SELECT * FROM p3_interval_source ORDER BY evidence_id, source_id").fetchall():
                _link_claim_source(f"p3:{r['evidence_id']}", r["source_id"])

    if _table_exists(src, "p4_evidence"):
        for r in src.execute("SELECT * FROM p4_evidence ORDER BY id").fetchall():
            cid = f"p4:{r['id']}"
            _insert_claim(
                cid, r["entity_id"], r["topic"], r["calendar"],
                _fmt_date(r["from_year"], r["from_month"]),
                _fmt_date(r["until_year"], r["until_month"]),
                r["evidence_class"], r["claim"], r["limitation"],
                0, f"p4_evidence:{r['id']}",
            )
        if _table_exists(src, "p4_evidence_source"):
            for r in src.execute("SELECT * FROM p4_evidence_source ORDER BY evidence_id, source_id").fetchall():
                _link_claim_source(f"p4:{r['evidence_id']}", r["source_id"])

    if _table_exists(src, "p5_claim"):
        for r in src.execute("SELECT * FROM p5_claim ORDER BY id").fetchall():
            cid = f"p5:{r['id']}"
            _insert_claim(
                cid, r["entity"], r["topic"], r["calendar"],
                _fmt_date(r["first_year"], r["month"]),
                _fmt_date(r["last_year"], r["month"]),
                r["classification"], r["content"], r["limitation"],
                0, f"p5_claim:{r['id']}",
            )
        if _table_exists(src, "p5_claim_source"):
            for r in src.execute("SELECT * FROM p5_claim_source ORDER BY claim, source").fetchall():
                _link_claim_source(f"p5:{r['claim']}", r["source"])

    if _table_exists(src, "p6_evidence"):
        for r in src.execute("SELECT * FROM p6_evidence ORDER BY id").fetchall():
            cid = f"p6:{r['id']}"
            _insert_claim(
                cid, r["entity"], r["topic"], r["scope"],
                None, None, r["grade"], r["basis"], r["opposing_evidence"],
                0, f"p6_evidence:{r['id']}",
            )
        if _table_exists(src, "p6_evidence_source"):
            for r in src.execute("SELECT * FROM p6_evidence_source ORDER BY evidence, source").fetchall():
                _link_claim_source(f"p6:{r['evidence']}", r["source"])

    if _table_exists(src, "r1_claim"):
        for r in src.execute("SELECT * FROM r1_claim ORDER BY id").fetchall():
            cid = f"r1:{r['id']}"
            _insert_claim(
                cid, r["entity"], r["topic"], r["evidence_period"],
                None, None, r["grade"], r["claim"], r["counterevidence"],
                r["scenario_month_direct"], f"r1_claim:{r['id']}",
            )
        if _table_exists(src, "r1_claim_source"):
            for r in src.execute("SELECT * FROM r1_claim_source ORDER BY claim, source").fetchall():
                _link_claim_source(f"r1:{r['claim']}", r["source"])

    stats["migrated_counts"]["claims"] = len(claim_ids)
    stats["migrated_counts"]["claim_sources"] = len(cs_pairs)

    # ── 7. transport_corridors (r1_transport) ──
    tr_count = 0
    if _table_exists(src, "r1_transport"):
        for r in src.execute("SELECT * FROM r1_transport ORDER BY id").fetchall():
            dst.execute(
                """INSERT INTO transport_corridors
                   (corridor_id, name, kind, period, study_scope, geography, relation, limitation, place_keys, source_ids, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    r["id"],
                    f"{r['study']}：{r['geography']}",
                    r["evidence_type"],
                    r["period"],
                    r["study"],
                    r["geography"],
                    r["relation"],
                    r["limitation"],
                    r["place_keys"],
                    json.dumps(_split_source_refs(r["source_links"]), ensure_ascii=False),
                    f"r1_transport:{r['id']}",
                ),
            )
            tr_count += 1
    stats["migrated_counts"]["transport_corridors"] = tr_count

    # ── 8. disputes_and_issues (p6_spatial_issues + r1_anomaly_audit + p6_disputes + r1_temporal_disputes) ──
    audit_map = {}
    if _table_exists(src, "r1_anomaly_audit"):
        for r in src.execute("SELECT * FROM r1_anomaly_audit ORDER BY id").fetchall():
            audit_map[r["id"]] = r

    issue_ids = set()
    if _table_exists(src, "p6_spatial_issues"):
        for r in src.execute("SELECT * FROM p6_spatial_issues ORDER BY id").fetchall():
            aud = audit_map.get(r["id"])
            status = aud["new_status"] if aud else r["category"]
            adj = aud["adjudication"] if aud else r["disposition"]
            slinks = _split_source_refs(aud["source_links"]) if aud else []
            iid = f"spatial:{r['id']}"
            issue_ids.add(iid)
            dst.execute(
                """INSERT INTO disputes_and_issues
                   (issue_id, entity_id, name, category, priority, status, lon, lat,
                    historical_basis, geometry_basis, adjudication, owner_required, source_ids, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    iid,
                    r["entity"],
                    r["name"],
                    r["category"] or "空间异常",
                    r["priority"],
                    status,
                    r["lon"],
                    r["lat"],
                    r["historical_basis"],
                    r["geometry_basis"],
                    adj,
                    1 if str(r["owner_required"] or "") in ("是", "1", "true", "True") else 0,
                    json.dumps(slinks, ensure_ascii=False),
                    f"p6_spatial_issues:{r['id']}",
                ),
            )

    if _table_exists(src, "p6_disputes"):
        r1_temp_map = {}
        if _table_exists(src, "r1_temporal_disputes"):
            for r in src.execute("SELECT * FROM r1_temporal_disputes ORDER BY entity, name").fetchall():
                r1_temp_map[(r["entity"], r["name"])] = r
        for idx, r in enumerate(src.execute("SELECT * FROM p6_disputes ORDER BY entity, name").fetchall(), 1):
            t_aud = r1_temp_map.get((r["entity"], r["name"]))
            iid = f"temporal:{idx:03d}:{r['entity']}"
            issue_ids.add(iid)
            dst.execute(
                """INSERT INTO disputes_and_issues
                   (issue_id, entity_id, name, category, priority, status, lon, lat,
                    historical_basis, geometry_basis, adjudication, owner_required, source_ids, legacy_ref)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    iid,
                    r["entity"],
                    r["name"],
                    "年代争议",
                    "P1",
                    t_aud["result"] if t_aud else r["disposition"],
                    None,
                    None,
                    f"{r['period']}｜{r['impact']}",
                    None,
                    t_aud["interpretation"] if t_aud else r["remaining"],
                    1,
                    json.dumps(_split_source_refs(r["sources"]), ensure_ascii=False),
                    f"p6_disputes:{idx}",
                ),
            )
    stats["migrated_counts"]["disputes_and_issues"] = len(issue_ids)

    # ── 9. cross_sea_whitelist（按规范 1-4 预置初始白名单待核条目）──
    initial_cross_sea = [
        (
            "CSW-001",
            None,
            "frontier_interaction",
            "幽州辽东外围—乐浪/玄菟/带方",
            "《后汉书·郡国志》《三国志·乌丸鲜卑东夷传》载汉末辽东公孙氏跨海/陆海经略乐浪、玄菟并析置带方；按规范 1-4 走史料白名单管理，禁止算法跨海自动蔓延。",
            "pending_owner_review",
            '["https://zh.wikisource.org/wiki/後漢書/卷113","https://zh.wikisource.org/wiki/三國志/卷30"]',
        ),
        (
            "CSW-002",
            None,
            "frontier_interaction",
            "海南岛（古珠崖/儋耳区）",
            "《汉书·地理志》《后汉书·郡国志》分列合浦徐闻与珠崖；按规范 1-4 划入边疆交互带单列，严禁徐闻县域算法跨海溢出至海南。",
            "pending_owner_review",
            '["https://zh.wikisource.org/zh-hans/漢書/卷028上","https://zh.wikisource.org/wiki/後漢書/卷113"]',
        ),
    ]
    for row in initial_cross_sea:
        dst.execute(
            """INSERT INTO cross_sea_whitelist
               (rule_id, entity_id, target_band, region_name, basis, review_status, source_ids)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            row,
        )
    stats["migrated_counts"]["cross_sea_whitelist"] = len(initial_cross_sea)

    # ── 10. etl_metadata ──
    ts = build_timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta_rows = [
        ("contract_version", CONTRACT_VERSION),
        ("layer1_schema_version", LAYER1_SCHEMA_VERSION),
        ("built_at_utc", ts),
        ("source_db_path", source_db_path),
        ("source_db_sha256", source_sha),
        ("source_table_count", str(len(src_tables))),
        ("blocked_source_count", str(len(blocked_sources))),
        ("quarantined_locator_count", str(len(quarantined_locators))),
    ]
    dst.executemany("INSERT INTO etl_metadata (key, value) VALUES (?, ?)", meta_rows)

    dst.commit()
    dst.close()
    src.close()

    stats["target_sha256"] = sha256_file(target_db_path)

    # 写出 JSON 与 Markdown 体检报告
    json_report_path = os.path.join(out_dir, "clean_room_audit.json")
    with open(json_report_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2, sort_keys=True)

    md_report_path = os.path.join(out_dir, "净室合规体检报告.md")
    md_lines = [
        "# M0.5-A Layer 1 无损迁移与净室合规体检报告",
        "",
        f"- **契约版本**：`{CONTRACT_VERSION}` / `{LAYER1_SCHEMA_VERSION}`",
        f"- **源库（只读）**：`{source_db_path}`",
        f"- **源库 SHA-256**：`{source_sha}`（共 `{len(src_tables)}` 张旧阶段表）",
        f"- **目标库（标准 9+2 表）**：`{target_db_path}`",
        f"- **目标库 SHA-256**：`{stats['target_sha256']}`",
        "",
        "## 一、数据无损收拢统计",
        "",
        "| 标准表 | 记录数 |",
        "| :--- | ---: |",
    ]
    for tbl, cnt in sorted(stats["migrated_counts"].items()):
        md_lines.append(f"| `{tbl}` | {cnt} |")

    md_lines.extend([
        "",
        f"- **实体层级分布**：`{json.dumps(stats['entities_by_level'], ensure_ascii=False)}`",
        f"- **有坐标实体（去重）**：{stats['located_unique_entities_count']} ｜ **尚无坐标实体**：{stats['unlocated_entities_count']}",
        "",
        "## 二、来源许可分类与净室拦截结果（`sources`）",
        "",
        "| 许可类别 (`license_class`) | 条数 | 是否允许入发行链 |",
        "| :--- | ---: | :--- |",
    ])
    for lic, cnt in sorted(stats["source_license_breakdown"].items()):
        allow = "✅ 白名单放行" if lic in ALLOWED_LICENSES else "🚫 拦截隔离"
        md_lines.append(f"| `{lic}` | {cnt} | {allow} |")

    md_lines.extend([
        "",
        f"### 被拦截来源明细（共 {len(blocked_sources)} 条）",
        "",
    ])
    if blocked_sources:
        md_lines.append("| `source_id` | 类别 | `license_class` | 引用摘要 | 审计说明 |")
        md_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for b in blocked_sources:
            cit = str(b["citation"] or "").replace("|", "｜")
            note = str(b["audit_note"] or "").replace("|", "｜")
            md_lines.append(f"| `{b['source_id']}` | {b['evidence_type']} | `{b['license_class']}` | {cit} | {note} |")
    else:
        md_lines.append("无被拦截来源。")

    md_lines.extend([
        "",
        "## 三、地望锚点净室分级统计（`locators`）",
        "",
        "| 净室状态 (`clean_room_status`) | 条数 | 含义 |",
        "| :--- | ---: | :--- |",
        f"| `clean` | {stats['locator_clean_room_breakdown'].get('clean', 0)} | 可直接作为 Layer 2 候选种子输入 |",
        f"| `review_needed` | {stats['locator_clean_room_breakdown'].get('review_needed', 0)} | 缺坐标、搁置或关联争议项，需经剧本裁决表/人工复核 |",
        f"| `quarantine` | {stats['locator_clean_room_breakdown'].get('quarantine', 0)} | 关联非白名单/受限来源，**严禁入 Layer 2 种子**，须净室重标 |",
        "",
    ])
    if quarantined_locators:
        md_lines.append("### 被隔离地望明细（`quarantine`）")
        md_lines.append("")
        md_lines.append("| `locator_id` | `entity_id` | 现代地望 | 来源表 | 关联 `source_ids` |")
        md_lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for q in quarantined_locators:
            md_lines.append(
                f"| `{q['locator_id']}` | `{q['entity_id']}` | {q['modern_place']} | `{q['legacy_ref']}` | `{','.join(q['source_ids'])}` |"
            )
    else:
        md_lines.append("> 本轮迁移未发现 `quarantine` 级别地望锚点（全部现有锚点均未关联 CHGIS/受控源）。")

    with open(md_report_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md_lines) + "\n")

    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description="《九州经略》M0.5-A：P6-R1 历史库向 Layer 1 标准 9 表无损迁移与净室体检")
    parser.add_argument("--source", default=DEFAULT_SOURCE_DB, help="源 P6-R1 SQLite 路径（只读）")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="输出目录（生成 history_core.sqlite 与体检报告）")
    args = parser.parse_args(argv)
    stats = migrate_p6r1_to_layer1(args.source, args.out_dir)
    print(f"迁移完成：{stats['target_db']}")
    print(f"总表数收拢：{stats['source_table_count']} -> 11（9核心+2辅助）")
    print(f"来源拦截数：{len(stats['blocked_sources'])} ｜ 地望隔离数：{len(stats['quarantined_locators'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
