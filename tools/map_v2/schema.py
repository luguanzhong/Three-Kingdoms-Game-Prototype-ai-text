# -*- coding: utf-8 -*-
"""《九州经略》Layer 1 净室历史考据库 Schema 与许可白名单定义（v1.0）。

纯 Python 标准库，完全确定性，零随机。
"""
import hashlib
import json
import sqlite3

CONTRACT_VERSION = "map_v2_contract/1.0"
LAYER1_SCHEMA_VERSION = "layer1_history_core/1.0"
LAYER2_BUNDLE_SCHEMA_VERSION = "layer2_runtime_bundle/1.0"

# ── 规范 3-4：允许进入商用发行链的五类许可枚举 ──
ALLOWED_LICENSES = frozenset({
    "Public_Domain",
    "CC0",
    "CC_BY_4_0",
    "Copernicus_Open",
    "Original",
})

# ── 规范 3-4：硬拦截的禁用许可与受限来源枚举 ──
BLOCKED_LICENSES = frozenset({
    "LGPL",
    "GPL",
    "AGPL",
    "ODbL",
    "NC",
    "CC_BY_NC",
    "CC_BY_NC_SA",
    "CC_BY_SA",
    "Restricted",
    "Proprietary",
    "Unknown",
    "CHGIS",
    "TGAZ",
    "HydroSHEDS",
    "Official_Controlled",
    "Inherited_Mixed_Legacy",
})

# ── 证据等级枚举 ──
VALID_LAYER2_GRADES = frozenset({"A", "B", "C", "D"})
VALID_ZONE_BANDS = frozenset({
    "core_commandery",
    "frontier_interaction",
    "outer_background",
})
VALID_COVERAGE_STATES = frozenset({
    "present",
    "known_absent",
    "missing",
    "outside",
    "review",
})

# ── Layer 1 建表 DDL（9 张核心标准表 + 2 张辅助关联/溯源表）──
LAYER1_DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    evidence_type TEXT NOT NULL,
    citation TEXT NOT NULL,
    locator TEXT,
    license_class TEXT NOT NULL,
    clean_room_ok INTEGER NOT NULL CHECK (clean_room_ok IN (0, 1)),
    use_condition TEXT,
    audit_note TEXT,
    legacy_ref TEXT
);

CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT PRIMARY KEY,
    level TEXT NOT NULL CHECK (level IN ('province', 'commandery', 'county', 'pass', 'ford', 'tribe', 'region')),
    kind TEXT,
    display_name TEXT,
    traditional_name TEXT,
    origin_key TEXT,
    review_status TEXT,
    legacy_ref TEXT
);

CREATE TABLE IF NOT EXISTS name_versions (
    version_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    period TEXT,
    display TEXT NOT NULL,
    traditional TEXT,
    valid_from TEXT,
    valid_to TEXT,
    certainty TEXT,
    source_id TEXT,
    role TEXT,
    legacy_ref TEXT,
    FOREIGN KEY (entity_id) REFERENCES entities(entity_id)
);

CREATE TABLE IF NOT EXISTS affiliations (
    affiliation_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    parent_id TEXT,
    period TEXT,
    valid_from TEXT,
    valid_to TEXT,
    grade TEXT NOT NULL CHECK (grade IN ('A', 'B', 'unknown')),
    status TEXT,
    scenario_month_direct INTEGER NOT NULL DEFAULT 0 CHECK (scenario_month_direct IN (0, 1)),
    opposing_note TEXT,
    source_ids TEXT,
    legacy_ref TEXT,
    FOREIGN KEY (entity_id) REFERENCES entities(entity_id)
);

CREATE TABLE IF NOT EXISTS locators (
    locator_id TEXT PRIMARY KEY,
    entity_id TEXT NOT NULL,
    lon REAL,
    lat REAL,
    radius_km REAL,
    precision TEXT NOT NULL CHECK (precision IN ('exact', 'approx', 'unlocated')),
    modern_place TEXT,
    origin_type TEXT NOT NULL,
    clean_room_status TEXT NOT NULL CHECK (clean_room_status IN ('clean', 'review_needed', 'quarantine')),
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    valid_from TEXT,
    valid_to TEXT,
    note TEXT,
    source_ids TEXT,
    legacy_ref TEXT,
    FOREIGN KEY (entity_id) REFERENCES entities(entity_id)
);

CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY,
    entity_id TEXT,
    topic TEXT,
    evidence_period TEXT,
    valid_from TEXT,
    valid_to TEXT,
    grade TEXT,
    claim_text TEXT NOT NULL,
    counter_text TEXT,
    scenario_month_direct INTEGER NOT NULL DEFAULT 0 CHECK (scenario_month_direct IN (0, 1)),
    legacy_ref TEXT
);

CREATE TABLE IF NOT EXISTS claim_sources (
    claim_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    detail TEXT,
    PRIMARY KEY (claim_id, source_id),
    FOREIGN KEY (claim_id) REFERENCES claims(claim_id),
    FOREIGN KEY (source_id) REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS transport_corridors (
    corridor_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT,
    period TEXT,
    study_scope TEXT,
    geography TEXT,
    relation TEXT,
    limitation TEXT,
    place_keys TEXT,
    source_ids TEXT,
    legacy_ref TEXT
);

CREATE TABLE IF NOT EXISTS disputes_and_issues (
    issue_id TEXT PRIMARY KEY,
    entity_id TEXT,
    name TEXT,
    category TEXT NOT NULL,
    priority TEXT,
    status TEXT,
    lon REAL,
    lat REAL,
    historical_basis TEXT,
    geometry_basis TEXT,
    adjudication TEXT,
    owner_required INTEGER NOT NULL DEFAULT 0 CHECK (owner_required IN (0, 1)),
    source_ids TEXT,
    legacy_ref TEXT
);

CREATE TABLE IF NOT EXISTS cross_sea_whitelist (
    rule_id TEXT PRIMARY KEY,
    entity_id TEXT,
    target_band TEXT NOT NULL CHECK (target_band IN ('core_commandery', 'frontier_interaction')),
    region_name TEXT NOT NULL,
    basis TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'pending_owner_review',
    source_ids TEXT
);

CREATE TABLE IF NOT EXISTS etl_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_locators_entity ON locators(entity_id);
CREATE INDEX IF NOT EXISTS idx_locators_clean ON locators(clean_room_status);
CREATE INDEX IF NOT EXISTS idx_affiliations_entity ON affiliations(entity_id);
CREATE INDEX IF NOT EXISTS idx_claims_entity ON claims(entity_id);
CREATE INDEX IF NOT EXISTS idx_disputes_entity ON disputes_and_issues(entity_id);
"""


def init_layer1_db(db_path):
    """在指定路径初始化标准 Layer 1 SQLite 数据库。"""
    con = sqlite3.connect(db_path)
    con.executescript(LAYER1_DDL)
    con.commit()
    return con


def sha256_file(path):
    """计算文件 SHA-256 十六进制摘要。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def canonical_json_bytes(obj):
    """确定性 JSON 序列化（sort_keys=True，固定分隔符，UTF-8）。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_json(obj):
    """计算 JSON 对象的确定性 SHA-256。"""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


def classify_source_license(evidence_type, citation, locator, use_condition):
    """按规范 3-4 对来源记录判定许可分类与净室状态。

    返回: (license_class, clean_room_ok: int, audit_note: str)
    规则宁严勿宽：凡命中受限/混合旧期/非白名单许可关键字，均标记 clean_room_ok=0。
    """
    text = " ".join(
        str(x or "") for x in (evidence_type, citation, locator, use_condition)
    ).lower()

    # 1. 强拦截：CHGIS / TGAZ / 受控官方底图 / GSHHG / LGPL / HydroSHEDS / ODbL
    if "chgis" in text or "tgaz" in text:
        return ("CHGIS", 0, "命中 CHGIS/TGAZ（CC BY-NC-SA 限非商用），严禁坐标或几何入发行链")
    if "gs(2024)" in text or "h49.gdb" in text or "受控" in text or "标准地图" in text:
        return ("Official_Controlled", 0, "命中受控官方地图参考，仅限本机离线质检")
    if "gshhg" in text or "lgpl" in text:
        return ("LGPL", 0, "命中 GSHHG/LGPL 许可，商用发行链已淘汰")
    if "hydrosheds" in text or "hydrorivers" in text:
        return ("HydroSHEDS", 0, "命中 HydroSHEDS/HydroRIVERS 非商用限制，商用发行链已淘汰")
    if "odbl" in text or "openstreetmap" in text:
        return ("ODbL", 0, "命中 ODbL 强传染许可，禁止打包进商用发行链")

    # 2. 旧期混合研究派生（P1/P2/P3/R1 继承旧期许可限制的内部自引）
    if (
        "继承p2许可限制" in text
        or "继承各输入许可限制" in text
        or "保留上期实例" in text
        or ("现代底板" in str(evidence_type or "") and "公有领域" not in text)
        or ("现代自然地理" in str(evidence_type or "") and "许可限制" in text)
    ):
        return ("Inherited_Mixed_Legacy", 0, "引用旧研究期（R1/P1/P2/P3）混合产物，需在 M0.5-B 替换为商用白名单源")

    # 3. CC BY-SA 网页（如维基百科页面：非白名单，虽标注仅取粗化事实，仍标为需净室复核）
    if "cc by-sa" in text or "cc-by-sa" in text or "wikipedia.org" in text:
        return ("CC_BY_SA", 0, "引用 CC BY-SA 页面；虽仅作事实参考，仍标记隔离复核以防混入派生文本/坐标")

    # 4. 明确公有领域（Natural Earth / 古籍原典 / 维基文库古籍 / ctext）
    if "natural earth" in text or "原始 ne " in text or "公有领域" in text:
        return ("Public_Domain", 1, "明确公有领域（Natural Earth 或公开声明）")

    # 5. 古籍原典与公有领域史书（二十四史、水经注、元和郡县图志、华阳国志等）
    ancient_keywords = (
        "wikisource.org", "ctext.org", "古籍", "原典", "一手史籍",
        "史籍", "史书", "后世史籍", "后世地理著作", "漢書", "汉书",
        "後漢書", "后汉书", "三國志", "三国志", "晉書", "晋书",
        "華陽國志", "华阳国志", "水經注", "水经注", "元和郡縣圖志", "史記", "史记",
    )
    if any(k in text for k in ancient_keywords):
        return ("Public_Domain", 1, "古籍原典与公有领域历史文献事实摘录")

    # 6. 公开考古、地方志、地方政府/文物机构公开地理事实（事实本身不受版权保护，净室独立标定）
    factual_types = (
        "史料或地望", "历史指引", "原典或原始调查", "地方志", "地方政府",
        "地方公开资料", "地方文物机构", "地方文保", "文物名录", "文物局",
        "考古与遗产", "考古地望", "考古机构", "地方史迹", "地方志研究",
        "地方史地", "地方历史",
        "地方政府史迹", "地方政府所载研究", "地方档案研究", "地方沿革",
        "地方研究", "地方规划", "地名及考古", "现代历史地理",
        "现代历史地理研究", "现代史地研究", "现代地名辅助", "现代地形方志",
        "现代地形说明", "现代地理参考", "现代田野访问", "算法推断",
    )
    if str(evidence_type or "") in factual_types:
        # 若说明中明确提到"不作历史边线"或"事实索引"，归为公有领域事实/原创考释
        if "算法推断" in str(evidence_type or ""):
            return ("Original", 1, "本项目自研算法工作记录（仅限研究参考，不冒充史料）")
        return ("Public_Domain", 1, "公开史地/考古/方志事实索引与自撰释义（不拷贝原图与原文）")

    # 7. 未识别类型：默认严拦截，交人工复核
    return ("Unknown", 0, "未识别许可/来源类型，默认拦截待人工复核")
