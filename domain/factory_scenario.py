"""Deterministic 辨厂 scenario desk.

The story's cabinet holds three receipts whose nib widths exactly match the
buyer's English fine-nib inquiry:

* 甲厂 (jia)  - 1908, single-star engraving (单星刻印)
* 乙厂 (yi)   - 1908, double-star engraving (双星刻印)
* 丙厂 (bing) - 1912, single-star engraving (单星刻印)

Plus 80 further receipts whose nib widths do NOT match the requested width.
Every record goes through the same revision-chain command handlers as real
data, so withdrawal and live-read semantics apply unchanged.
"""

from domain import (
    appraisals,
    catalogs,
    factory_questions,
    nib_translation,
    nibs,
    queries,
    translations,
)

WIDTH_HUNDREDTHS = 44
LANGUAGE = "en"
TERM = "fine"

BUYER_INQUIRY_REF = "fs-ask-buyer"
SLIP_INQUIRY_REF = "fs-inq-fine-44"
SLIP_REF = "fq-fs-inq-fine-44"

FACTORIES = [
    {
        "key": "jia",
        "maker": "甲厂",
        "model": "单星 No.甲",
        "year": 1908,
        "evidence": "单星刻印",
        "mark": "single_star",
        "confidence": 92,
    },
    {
        "key": "yi",
        "maker": "乙厂",
        "model": "双星 No.乙",
        "year": 1908,
        "evidence": "双星刻印",
        "mark": "double_star",
        "confidence": 90,
    },
    {
        "key": "bing",
        "maker": "丙厂",
        "model": "单星 No.丙",
        "year": 1912,
        "evidence": "单星刻印",
        "mark": "single_star",
        "confidence": 95,
    },
]

DECOY_COUNT = 80


def search_body(**overrides):
    body = {
        "term": TERM,
        "language": LANGUAGE,
        "width_hundredths": WIDTH_HUNDREDTHS,
        "width_margin": 0,
    }
    body.update(overrides)
    return body


def install(conn):
    """Install the scenario unless its anchor catalog already exists."""
    if catalogs.current(conn, "fs-cat-jia") is not None:
        return {
            "installed": False,
            "factories": len(FACTORIES),
            "decoy_receipts": DECOY_COUNT,
            "width_hundredths": WIDTH_HUNDREDTHS,
        }
    for factory in FACTORIES:
        key = factory["key"]
        catalog_ref = f"fs-cat-{key}"
        nib_ref = f"fs-nib-{key}"
        translation_ref = f"fs-tr-{key}"
        query_ref = f"fs-ask-{key}"
        appraisal_ref = f"fs-app-{key}"
        catalogs.apply(
            conn,
            {
                "ref": catalog_ref,
                "maker": factory["maker"],
                "model": factory["model"],
                "decade": factory["year"],
            },
            "operator",
        )
        nibs.apply(
            conn,
            {
                "ref": nib_ref,
                "catalog_key": catalog_ref,
                "grade": "F",
                "width": WIDTH_HUNDREDTHS,
                "catalogs": catalog_ref,
            },
            "operator",
        )
        translations.apply(
            conn,
            {
                "ref": translation_ref,
                "nib_key": nib_ref,
                "language": LANGUAGE,
                "term": TERM,
                "approved": True,
                "nibs": nib_ref,
            },
            "operator",
        )
        queries.apply(
            conn,
            {
                "ref": query_ref,
                "translation_key": translation_ref,
                "buyer": "来询买家",
                "year": 2026,
                "translations": translation_ref,
            },
            "operator",
        )
        appraisals.apply(
            conn,
            {
                "ref": appraisal_ref,
                "query_key": query_ref,
                "evidence": factory["evidence"],
                "confidence": factory["confidence"],
                "queries": query_ref,
            },
            "operator",
        )
    # The buyer's own inquiry number is a registered query anchored to the
    # English fine translation of the 甲 chain; the width search itself is
    # evaluated across every live receipt.
    queries.apply(
        conn,
        {
            "ref": BUYER_INQUIRY_REF,
            "translation_key": "fs-tr-jia",
            "buyer": "来询买家",
            "year": 2026,
            "translations": "fs-tr-jia",
        },
        "operator",
    )
    # 80 cabinet receipts with widths that never equal the requested width.
    other_widths = [w for w in range(10, 101) if w != WIDTH_HUNDREDTHS]
    for index in range(DECOY_COUNT):
        tag = f"d{index:03d}"
        width = other_widths[index % len(other_widths)]
        year = 1880 + (index % 81)
        catalog_ref = f"fs-cat-{tag}"
        nib_ref = f"fs-nib-{tag}"
        translation_ref = f"fs-tr-{tag}"
        query_ref = f"fs-ask-{tag}"
        appraisal_ref = f"fs-app-{tag}"
        catalogs.apply(
            conn,
            {
                "ref": catalog_ref,
                "maker": f"柜存杂厂{index:03d}",
                "model": "柜存规格",
                "decade": year,
            },
            "operator",
        )
        nibs.apply(
            conn,
            {
                "ref": nib_ref,
                "catalog_key": catalog_ref,
                "grade": "F",
                "width": width,
                "catalogs": catalog_ref,
            },
            "operator",
        )
        translations.apply(
            conn,
            {
                "ref": translation_ref,
                "nib_key": nib_ref,
                "language": LANGUAGE,
                "term": TERM,
                "approved": True,
                "nibs": nib_ref,
            },
            "operator",
        )
        queries.apply(
            conn,
            {
                "ref": query_ref,
                "translation_key": translation_ref,
                "buyer": "柜存",
                "year": 2026,
                "translations": translation_ref,
            },
            "operator",
        )
        appraisals.apply(
            conn,
            {
                "ref": appraisal_ref,
                "query_key": query_ref,
                "evidence": "单星刻印",
                "confidence": 70 + (index % 26),
                "queries": query_ref,
            },
            "operator",
        )
    return {
        "installed": True,
        "factories": len(FACTORIES),
        "decoy_receipts": DECOY_COUNT,
        "width_hundredths": WIDTH_HUNDREDTHS,
        "inquiry_ref": SLIP_INQUIRY_REF,
        "buyer_query_ref": BUYER_INQUIRY_REF,
    }


def _brief_factory(factory):
    return {
        k: factory.get(k)
        for k in (
            "factory_ref",
            "maker",
            "year",
            "mark",
            "mark_label",
            "width",
            "evidence_ref",
        )
    }


def replay(conn):
    """Run the whole narrative and return a JSON-safe verification report."""
    installed = install(conn)
    initial = nib_translation.discriminate(conn, search_body(), "operator")
    issue_body = {"inquiry_ref": SLIP_INQUIRY_REF, "ref": SLIP_REF, **search_body()}
    slip = factory_questions.issue(conn, issue_body, "operator")
    # A retry / second teller submission returns the same slip.
    again = factory_questions.issue(conn, dict(issue_body), "operator")
    year_slip = factory_questions.issue(
        conn,
        {
            "inquiry_ref": "fs-inq-year",
            "ref": "fq-fs-inq-year",
            "question_kind": "year",
            **search_body(),
        },
        "operator",
    )
    year_answer = factory_questions.answer(
        conn, {"inquiry_ref": "fs-inq-year", "kind": "year", "answer": 1912}, "operator"
    )
    mark_slip = factory_questions.issue(
        conn,
        {
            "inquiry_ref": "fs-inq-mark",
            "ref": "fq-fs-inq-mark",
            "question_kind": "mark",
            **search_body(),
        },
        "operator",
    )
    mark_answer = factory_questions.answer(
        conn,
        {"inquiry_ref": "fs-inq-mark", "kind": "mark", "answer": "双星"},
        "operator",
    )  # 乙厂 withdraws its appraisal after the question was sent.
    withdrawn = appraisals.withdraw(
        conn,
        {"ref": "fs-app-yi", "expected_revision": 1, "reason": "乙厂撤回鉴定回执"},
        "admin",
    )
    after_withdrawal = nib_translation.discriminate(conn, search_body(), "operator")
    original = factory_questions.inspect(
        conn, {"inquiry_ref": SLIP_INQUIRY_REF}, "operator"
    )
    return {
        "installed": installed,
        "initial_search": {
            "status": initial["status"],
            "label": initial["label"],
            "factories": [_brief_factory(f) for f in initial["factories"]],
        },
        "slip_issue": {
            "ref": slip["ref"],
            "inquiry_ref": slip["inquiry_ref"],
            "created": slip.get("created"),
            "revision": slip["revision"],
            "question_text": slip["question_text"],
            "candidate_refs": slip["candidate_refs"],
            "candidate_makers": slip["candidate_makers"],
        },
        "slip_retry_same_ref": again["ref"] == slip["ref"]
        and again.get("created") is False,
        "year_answer_1912": {
            "slip_ref": year_slip["ref"],
            "state": year_answer["discrimination_state"],
            "remaining_makers": year_answer["resolution"]["remaining_makers"],
        },
        "mark_answer_double": {
            "slip_ref": mark_slip["ref"],
            "state": mark_answer["discrimination_state"],
            "remaining_makers": mark_answer["resolution"]["remaining_makers"],
        },
        "yi_withdrawal": withdrawn,
        "search_after_withdrawal": {
            "status": after_withdrawal["status"],
            "factories": [_brief_factory(f) for f in after_withdrawal["factories"]],
        },
        "original_slip_after_withdrawal": {
            "ref": original["ref"],
            "revision": original["revision"],
            "question_text": original["question_text"],
            "snapshot_makers": original["candidate_makers"],
            "snapshot_refs": original["candidate_refs"],
        },
    }
