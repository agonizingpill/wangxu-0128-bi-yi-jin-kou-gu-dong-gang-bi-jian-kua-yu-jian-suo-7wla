-- 辨厂问条：一笔询价（询价号）对应一张问条，问条保存发问时的问题与候选厂快照。
-- 同一询价号只允许一条 genesis（revision=1），两名柜员并发提交或断线重试都不会重复发问。
CREATE TABLE factory_questions_revisions (
    ref TEXT NOT NULL CHECK(length(ref) BETWEEN 1 AND 80),
    revision INTEGER NOT NULL CHECK(revision > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    source TEXT NOT NULL CHECK(length(source) BETWEEN 1 AND 80),
    prior INTEGER,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    inquiry_ref TEXT NOT NULL CHECK(length(inquiry_ref) BETWEEN 1 AND 80),
    question_kind TEXT NOT NULL CHECK(question_kind IN ('year','mark','both')),
    question_text TEXT NOT NULL CHECK(length(question_text) BETWEEN 1 AND 400),
    question_json TEXT NOT NULL,
    criteria_json TEXT NOT NULL,
    candidates_json TEXT NOT NULL,
    answer_kind TEXT CHECK(answer_kind IS NULL OR answer_kind IN ('year','mark')),
    answer_value TEXT,
    resolution_json TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','answered','closed')),
    PRIMARY KEY (ref, revision),
    CHECK (prior IS NULL OR prior = revision - 1),
    FOREIGN KEY (ref, prior) REFERENCES factory_questions_revisions (ref, revision)
);

-- 一笔询价只发一张问条： genesis 行（revision=1）上对询价号加唯一约束。
CREATE UNIQUE INDEX factory_questions_inquiry_genesis
    ON factory_questions_revisions (inquiry_ref) WHERE revision = 1;

CREATE INDEX factory_questions_inquiry_lookup
    ON factory_questions_revisions (inquiry_ref, revision DESC);

CREATE INDEX factory_questions_current_reference
    ON factory_questions_revisions (ref, revision DESC);

-- 英文精确笔宽检索的热路径索引：等级 + 笔宽。
CREATE INDEX IF NOT EXISTS nibs_grade_width_lookup
    ON nibs_revisions (grade, width);

CREATE VIEW factory_questions_current AS
    SELECT r.* FROM factory_questions_revisions AS r
    WHERE r.revision = (
        SELECT MAX(v.revision) FROM factory_questions_revisions AS v WHERE v.ref = r.ref
    );
