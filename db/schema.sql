-- ===========================================================================
-- 派生库 schema（契约 C1，冻结于 D1）
--
-- 设计依据：《工程实训项目设计说明》3.1 的 7 张表，另加 3 张基础设施表：
--   sample_list / runs / meta —— 为满足"可复现"约束（设计说明七），需要把
--   抽样清单、运行参数、原始库校验和落库，否则金标无法回溯。
--   这 3 张表不参与任何指标计算。
--
-- 谁可以改：只有 C（邱润峰）。改一次全员要重跑，必须群里说一声。
-- 其他两位 agent 禁止修改本文件（见 AGENTS.md 铁律 1）。
-- ===========================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- 0. 基础设施
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,          -- 形如 20261203T120000_m1_vocab
    script      TEXT NOT NULL,
    argv        TEXT,
    git_commit  TEXT,
    seed        INTEGER,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    note        TEXT
);

-- ---------------------------------------------------------------------------
-- 1. records：原始库的不可变快照
--    派生控制变量 has_html / is_truncated / has_description 的判定口径
--    必须与 docs/metrics.md 第 4 节一致，由 db/snapshot.py 统一计算。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS records (
    record_id       TEXT PRIMARY KEY,
    title           TEXT,
    description     TEXT,
    keywords_raw    TEXT,                  -- 原始 JSON 字符串，禁止改写
    doi             TEXT,
    data_type       TEXT,
    source_adapter  TEXT NOT NULL,
    spatial_bbox    TEXT,
    temporal_start  TEXT,
    temporal_end    TEXT,
    license         TEXT,
    accessibility   TEXT,
    distributions   TEXT,
    is_deleted      INTEGER NOT NULL DEFAULT 0,
    -- 派生控制变量（不可由下游脚本回写）
    has_description INTEGER NOT NULL DEFAULT 0,
    has_html        INTEGER NOT NULL DEFAULT 0,
    has_newline     INTEGER NOT NULL DEFAULT 0,
    is_truncated    INTEGER NOT NULL DEFAULT 0,
    desc_len        INTEGER,
    title_len       INTEGER,
    n_keywords      INTEGER NOT NULL DEFAULT 0,
    snapshot_sha    TEXT NOT NULL,         -- 原始库 SHA256，全表同值
    CHECK (is_deleted IN (0,1)),
    CHECK (has_description IN (0,1)),
    CHECK (has_html IN (0,1)),
    CHECK (has_newline IN (0,1)),
    CHECK (is_truncated IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_records_src   ON records(source_adapter);
CREATE INDEX IF NOT EXISTS idx_records_type  ON records(data_type);
CREATE INDEX IF NOT EXISTS idx_records_flag  ON records(is_deleted, has_description);

-- ---------------------------------------------------------------------------
-- 2. candidates：三路候选，逐路独立成行
--    关键设计：不做覆盖式更新。消融实验直接按 method 过滤即可复现"移除某路"。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS candidates (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id TEXT NOT NULL REFERENCES records(record_id),
    method    TEXT NOT NULL,
    keyword   TEXT NOT NULL,               -- 候选原文，未做 GCMD 映射
    score     REAL NOT NULL,
    evidence  TEXT,                        -- JSON，结构见 docs/candidate-schema.md
    run_id    TEXT NOT NULL,
    UNIQUE (record_id, method, keyword),
    CHECK (method IN ('M1','M2','M3','M4')),
    CHECK (score >= 0.0)
);
CREATE INDEX IF NOT EXISTS idx_cand_rec    ON candidates(record_id);
CREATE INDEX IF NOT EXISTS idx_cand_method ON candidates(method);

-- ---------------------------------------------------------------------------
-- 3. mapping：自由词 -> GCMD 受控词
--    注意：free_keyword 一律存小写归一形式，查询时必须先归一。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mapping (
    free_keyword TEXT PRIMARY KEY,
    gcmd_term    TEXT NOT NULL,
    relation     TEXT NOT NULL,
    gcmd_level   TEXT NOT NULL,
    gcmd_path    TEXT NOT NULL,
    src_freq     INTEGER NOT NULL DEFAULT 0,
    CHECK (relation IN ('exact','synonym','manual'))
);

-- ---------------------------------------------------------------------------
-- 4. candidates_mapped：合并去重 + 映射后的最终候选
--    keyword_gcmd 为 NULL 表示未映射，但保留自由词（不因强求受控而丢语义）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS candidates_mapped (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id    TEXT NOT NULL REFERENCES records(record_id),
    keyword_raw  TEXT NOT NULL,
    keyword_gcmd TEXT,
    mapped       INTEGER NOT NULL DEFAULT 0,
    best_score   REAL NOT NULL,
    methods      TEXT NOT NULL,            -- JSON 数组，如 ["M1","M3"]
    run_id       TEXT NOT NULL,
    UNIQUE (record_id, keyword_raw),
    CHECK (mapped IN (0,1))
);
CREATE INDEX IF NOT EXISTS idx_cmap_rec ON candidates_mapped(record_id, mapped);

-- ---------------------------------------------------------------------------
-- 5. annotations：按标注人分行，支持重叠子集算 Kappa
--    AI 只允许作为兜底标注者（单人模式遗留 / 附录对照），主口径必须三人真标。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS annotations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id  TEXT NOT NULL REFERENCES records(record_id),
    annotator  TEXT NOT NULL,
    label_json TEXT NOT NULL,              -- 结构见 docs/annotation-guide.md 第 3 节
    seconds    INTEGER,                    -- 标注耗时，用于分析标注成本
    ts         TEXT NOT NULL,
    UNIQUE (record_id, annotator),
    CHECK (annotator IN ('XJH','WWT','QRF','AI'))
);
CREATE INDEX IF NOT EXISTS idx_ann_rec ON annotations(record_id);

-- ---------------------------------------------------------------------------
-- 6. gold：仲裁后的金标。只有 adjudicated=1 才能进评测。
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gold (
    record_id      TEXT PRIMARY KEY REFERENCES records(record_id),
    label_json     TEXT NOT NULL,
    adjudicated    INTEGER NOT NULL DEFAULT 1,
    adjudicated_by TEXT,
    reason         TEXT,                   -- 分歧裁定理由，一行字，必填
    ts             TEXT NOT NULL,
    CHECK (adjudicated IN (0,1))
);

-- ---------------------------------------------------------------------------
-- 7. results：最终补全结果，每条关键词可追溯来源方法
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS results (
    record_id      TEXT PRIMARY KEY REFERENCES records(record_id),
    keywords_final TEXT NOT NULL,          -- JSON 有序数组
    source_methods TEXT NOT NULL,          -- JSON: {"SEA ICE":["M1"],"snow pit":["M3"]}
    n_keywords     INTEGER NOT NULL,
    reviewed       INTEGER NOT NULL DEFAULT 0,
    run_id         TEXT NOT NULL,
    CHECK (reviewed IN (0,1))
);

-- ---------------------------------------------------------------------------
-- 8. audit_stats：审计统计缓存，供报告复现
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_stats (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    dimension    TEXT NOT NULL,            -- overall | source_adapter | data_type
    bucket       TEXT,                     -- 该维度下的取值，overall 时为 NULL
    metric       TEXT NOT NULL,
    value        REAL NOT NULL,
    n            INTEGER,
    generated_at TEXT NOT NULL,
    run_id       TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_dim ON audit_stats(dimension, metric);

-- ---------------------------------------------------------------------------
-- 9. sample_list：300 条标注抽样清单落库，保证金标可复现
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sample_list (
    seq        INTEGER PRIMARY KEY,
    record_id  TEXT NOT NULL REFERENCES records(record_id),
    stratum    TEXT NOT NULL,              -- "source_adapter|data_type|desc0/1"
    annotators TEXT NOT NULL,              -- "XJH+WWT"
    seed       INTEGER NOT NULL
);

-- ---------------------------------------------------------------------------
-- 10. 视图：待标注队列（C 的 Flask 直接查它，不要自己写 SQL）
-- ---------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_pending AS
SELECT s.seq,
       s.record_id,
       s.annotators,
       r.title,
       r.description,
       r.source_adapter,
       r.data_type,
       r.has_description
FROM sample_list s
JOIN records r ON r.record_id = s.record_id
ORDER BY s.seq;

-- ---------------------------------------------------------------------------
-- 11. 视图：单条记录全链路追溯（对应 GET /record/<id>）
-- ---------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_trace AS
SELECT r.record_id,
       r.title,
       r.keywords_raw,
       (SELECT group_concat(method || ':' || keyword || ':' || round(score,3), ' | ')
          FROM candidates c WHERE c.record_id = r.record_id) AS candidates_trace,
       (SELECT group_concat(keyword_raw || '=>' || ifnull(keyword_gcmd,'(未映射)'), ' | ')
          FROM candidates_mapped cm WHERE cm.record_id = r.record_id) AS mapping_trace,
       (SELECT group_concat(a.annotator || ':' || a.label_json, ' | ')
          FROM annotations a WHERE a.record_id = r.record_id) AS annotation_trace,
       g.label_json AS gold_json,
       res.keywords_final,
       res.source_methods
FROM records r
LEFT JOIN gold g    ON g.record_id = r.record_id
LEFT JOIN results res ON res.record_id = r.record_id;
