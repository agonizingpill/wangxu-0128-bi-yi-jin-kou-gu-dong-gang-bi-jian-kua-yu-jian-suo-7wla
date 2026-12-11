"""Acceptance tests for the 辨厂问条 / factory-discrimination scenario.

Covers the narrative contract:

* English exact-width search over three matching factories plus 80
  width-mismatched receipts;
* every plausible factory stays 厂别待辨 until one answer identifies a maker
  (year 1912 -> 丙厂; double-star mark -> 乙厂);
* one question slip per inquiry number, idempotent under concurrent teller
  submission and disconnected retries;
* 40 exact searches with at least 38 under 4 ms at the 83-receipt scale;
* withdrawal of 乙厂's receipt changes fresh searches but the original slip,
  looked up by inquiry number, keeps the question and the A/B/C snapshot.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from domain import (
    appraisals,
    catalogs,
    factory_questions,
    factory_scenario,
    nib_translation,
    nibs,
    queries,
    translations,
)
from runtime import dispatch, storage
from runtime.errors import BusinessError

W = factory_scenario.WIDTH_HUNDREDTHS


@pytest.fixture()
def store():
    directory = TemporaryDirectory()
    path = Path(directory.name) / "factory.sqlite3"
    with storage.transaction(path) as conn:
        info = factory_scenario.install(conn)
    yield path, info
    directory.cleanup()


def _count_receipts(path):
    with storage.transaction(path, write=False) as conn:
        return conn.execute(
            "SELECT COUNT(*) AS n FROM appraisals_revisions WHERE revision=1"
        ).fetchone()["n"]


def test_cabinet_holds_three_matches_and_eighty_width_mismatches(store):
    path, info = store
    assert info["factories"] == 3
    assert info["decoy_receipts"] == 80
    assert _count_receipts(path) == 83
    with storage.connect(path) as conn:
        result = nib_translation.find_nibs(
            conn, factory_scenario.search_body(), "viewer"
        )
    assert result["query_grade"] == "F"
    makers = {m["maker"] for m in result["matches"]}
    assert makers == {"甲厂", "乙厂", "丙厂"}
    assert len(result["matches"]) == 3
    assert all(m["width"] == W for m in result["matches"])


def test_english_exact_width_search_lists_all_three_as_pending(store):
    path, _ = store
    with storage.connect(path) as conn:
        doc = nib_translation.discriminate(
            conn, factory_scenario.search_body(), "operator"
        )
    assert doc["status"] == "pending_discrimination"
    assert doc["state"] == "pending"
    assert "待辨" in doc["label"]
    assert doc["factory_count"] == 3
    by_maker = {f["maker"]: f for f in doc["factories"]}
    assert (by_maker["甲厂"]["year"], by_maker["甲厂"]["mark"]) == (1908, "single_star")
    assert (by_maker["乙厂"]["year"], by_maker["乙厂"]["mark"]) == (1908, "double_star")
    assert (by_maker["丙厂"]["year"], by_maker["丙厂"]["mark"]) == (1912, "single_star")
    # The year axis separates 1912 (丙) from the two 1908 factories.
    year_groups = doc["axes"]["year"]["groups"]
    assert set(year_groups["1908"]) == {"fs-cat-jia", "fs-cat-yi"}
    assert year_groups["1912"] == ["fs-cat-bing"]
    # The mark axis separates the double-star 乙 from the single-star pair.
    mark_groups = doc["axes"]["mark"]["groups"]
    assert set(mark_groups["single_star"]) == {"fs-cat-jia", "fs-cat-bing"}
    assert mark_groups["double_star"] == ["fs-cat-yi"]
    # The legacy search payload now carries the explicit discrimination block.
    with storage.connect(path) as conn:
        legacy = nib_translation.find_nibs(
            conn, factory_scenario.search_body(), "viewer"
        )
    assert legacy["discrimination"]["pending"] is True
    assert legacy["status"] == "needs_review"
    assert legacy["reason"] == "factory_discrimination_required"
    assert {
        f["factory_ref"] for f in legacy["discrimination"]["pending_factories"]
    } == {"fs-cat-jia", "fs-cat-yi", "fs-cat-bing"}


def test_two_same_width_single_star_factories_are_still_flagged():
    """The opening complaint: two factories, same width, both single star."""
    directory = TemporaryDirectory()
    path = Path(directory.name) / "bug.sqlite3"
    try:
        with storage.transaction(path) as conn:
            for key, maker, year in (("a", "甲厂", 1908), ("b", "乙厂", 1908)):
                catalogs.apply(
                    conn,
                    {"ref": f"c-{key}", "maker": maker, "model": "M", "decade": year},
                    "operator",
                )
                nibs.apply(
                    conn,
                    {
                        "ref": f"n-{key}",
                        "catalog_key": f"c-{key}",
                        "grade": "F",
                        "width": 44,
                        "catalogs": f"c-{key}",
                    },
                    "operator",
                )
                translations.apply(
                    conn,
                    {
                        "ref": f"t-{key}",
                        "nib_key": f"n-{key}",
                        "language": "en",
                        "term": "fine",
                        "approved": True,
                        "nibs": f"n-{key}",
                    },
                    "operator",
                )
                queries.apply(
                    conn,
                    {
                        "ref": f"q-{key}",
                        "translation_key": f"t-{key}",
                        "buyer": "b",
                        "year": 2026,
                        "translations": f"t-{key}",
                    },
                    "operator",
                )
                appraisals.apply(
                    conn,
                    {
                        "ref": f"p-{key}",
                        "query_key": f"q-{key}",
                        "evidence": "单星刻印",
                        "confidence": 88,
                        "queries": f"q-{key}",
                    },
                    "operator",
                )
        with storage.connect(path) as search_conn:
            search_body = {
                "term": "fine",
                "language": "en",
                "width_hundredths": 44,
                "width_margin": 0,
            }
            doc = nib_translation.discriminate(search_conn, search_body, "viewer")
            legacy = nib_translation.find_nibs(search_conn, search_body, "viewer")
        assert doc["status"] == "pending_discrimination"
        assert doc["factory_count"] == 2
        assert all(f["mark"] == "single_star" for f in doc["factories"])
        # The old endpoint must no longer report a plain match for two
        # same-width factories that both carry a single-star stamp.
        assert legacy["status"] == "needs_review"
        assert legacy["reason"] == "factory_discrimination_required"
        assert legacy["discrimination"]["pending"] is True
    finally:
        directory.cleanup()


def _issue_slip(path, inquiry="fs-inq-fine-44", kind="both", body=None):
    payload = {
        "inquiry_ref": inquiry,
        "ref": f"fq-{inquiry}",
        "question_kind": kind,
        **factory_scenario.search_body(),
    }
    if body:
        payload.update(body)
    with storage.connect(path) as conn:
        return factory_questions.issue(conn, payload, "operator")


def test_year_answer_1912_identifies_bing(store):
    path, _ = store
    slip = _issue_slip(path, inquiry="fs-inq-year", kind="year")
    assert slip["created"] is True
    assert slip["question"]["kind"] == "year"
    with storage.connect(path) as conn:
        answer = factory_questions.answer(
            conn,
            {"inquiry_ref": "fs-inq-year", "kind": "year", "answer": 1912},
            "operator",
        )
    assert answer["discrimination_state"] == "identified"
    assert answer["remaining_refs"] == ["fs-cat-bing"]
    assert answer["factory"]["maker"] == "丙厂"
    assert answer["status"] == "answered"


@pytest.mark.parametrize(
    "answer_value", ["双星", "双星刻印", "double_star", "double star", "two-star", 2]
)
def test_mark_answer_double_star_identifies_yi(store, answer_value):
    path, _ = store
    _issue_slip(
        path, inquiry=f"fs-inq-mark-{answer_value}".replace(" ", "-"), kind="mark"
    )
    inquiry = f"fs-inq-mark-{answer_value}".replace(" ", "-")
    with storage.connect(path) as conn:
        answer = factory_questions.answer(
            conn,
            {"inquiry_ref": inquiry, "kind": "mark", "answer": answer_value},
            "operator",
        )
    assert answer["discrimination_state"] == "identified"
    assert answer["remaining_refs"] == ["fs-cat-yi"]
    assert answer["factory"]["maker"] == "乙厂"


def test_year_answer_1908_leaves_two_factories_pending(store):
    path, _ = store
    _issue_slip(path, inquiry="fs-inq-1908", kind="year")
    with storage.connect(path) as conn:
        answer = factory_questions.answer(
            conn, {"inquiry_ref": "fs-inq-1908", "answer": "1908年"}, "operator"
        )
    assert answer["discrimination_state"] == "pending"
    assert set(answer["remaining_refs"]) == {"fs-cat-jia", "fs-cat-yi"}


def test_slip_snapshot_records_what_was_asked_and_which_factories(store):
    path, _ = store
    slip = _issue_slip(path)
    assert slip["revision"] == 1
    assert slip["question"]["kind"] == "both"
    assert "1912" in slip["question"]["text"] and "双星" in slip["question"]["text"]
    assert slip["candidate_refs"] == ["fs-cat-jia", "fs-cat-yi", "fs-cat-bing"]
    assert slip["candidate_makers"] == ["甲厂", "乙厂", "丙厂"]
    # Look up by the 询价号 alone (not the slip ref).
    with storage.connect(path) as conn:
        fetched = factory_questions.inspect(
            conn, {"inquiry_ref": "fs-inq-fine-44"}, "operator"
        )
    assert fetched["ref"] == "fq-fs-inq-fine-44"
    assert fetched["candidate_makers"] == ["甲厂", "乙厂", "丙厂"]


def test_two_tellers_concurrently_submit_one_slip(store):
    path, _ = store
    body = {
        "inquiry_ref": "fs-inq-fine-44",
        "ref": "fq-fs-inq-fine-44",
        **factory_scenario.search_body(),
    }
    barrier = threading.Barrier(2)

    def submit(_):
        barrier.wait(timeout=10)
        return dispatch.invoke(
            "issue-factory-question", dict(body), "operator", str(path)
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(submit, range(2)))
    assert {o["ref"] for o in outcomes} == {"fq-fs-inq-fine-44"}
    assert sorted(o.get("created") for o in outcomes) == [False, True]
    with storage.transaction(path, write=False) as conn:
        genesis = conn.execute(
            "SELECT COUNT(*) AS n FROM factory_questions_revisions "
            "WHERE inquiry_ref=? AND revision=1",
            ("fs-inq-fine-44",),
        ).fetchone()["n"]
        current = conn.execute(
            "SELECT COUNT(*) AS n FROM factory_questions_current"
        ).fetchone()["n"]
    assert genesis == 1
    assert current == 1


def test_disconnected_retry_with_idempotency_key_does_not_duplicate(store):
    path, _ = store
    body = {
        "inquiry_ref": "fs-inq-retry",
        "ref": "fq-fs-inq-retry",
        **factory_scenario.search_body(),
    }
    first = dispatch.invoke(
        "issue-factory-question",
        body,
        "operator",
        str(path),
        request_key="fixed-key-001",
    )
    second = dispatch.invoke(
        "issue-factory-question",
        dict(body),
        "operator",
        str(path),
        request_key="fixed-key-001",
    )
    assert first["ref"] == second["ref"] == "fq-fs-inq-retry"
    with storage.transaction(path, write=False) as conn:
        rows = conn.execute(
            "SELECT COUNT(*) AS n FROM factory_questions_revisions WHERE ref=?",
            ("fq-fs-inq-retry",),
        ).fetchone()["n"]
    assert rows == 1
    # Same key with a different body is a conflict.
    with pytest.raises(BusinessError) as exc:
        dispatch.invoke(
            "issue-factory-question",
            {**body, "width_hundredths": 45},
            "operator",
            str(path),
            request_key="fixed-key-001",
        )
    assert exc.value.status == 409


def test_retry_without_key_returns_original_slip(store):
    path, _ = store
    body = {
        "inquiry_ref": "fs-inq-plain",
        "ref": "fq-fs-inq-plain",
        **factory_scenario.search_body(),
    }
    first = dispatch.invoke("issue-factory-question", body, "operator", str(path))
    second = dispatch.invoke(
        "issue-factory-question", dict(body), "operator", str(path)
    )
    assert first["ref"] == second["ref"]
    assert first["created"] is True
    assert second["created"] is False


def test_performance_40_exact_searches_at_least_38_under_4ms(store):
    path, _ = store
    conn = storage.connect(path)
    try:
        body = factory_scenario.search_body()
        nib_translation.find_nibs(conn, body, "viewer")  # warm caches/plans
        elapsed_ms = []
        for _ in range(40):
            started = time.perf_counter()
            result = nib_translation.find_nibs(conn, body, "viewer")
            elapsed_ms.append((time.perf_counter() - started) * 1000)
        assert len(result["matches"]) == 3
        fast = sum(ms <= 4.0 for ms in elapsed_ms)
        assert fast >= 38, f"only {fast}/40 searches were <= 4ms: {sorted(elapsed_ms)}"
    finally:
        conn.close()


def test_withdrawn_yi_reduces_fresh_search_but_slip_remains_historical(store):
    path, _ = store
    slip = _issue_slip(path)
    assert slip["candidate_refs"] == ["fs-cat-jia", "fs-cat-yi", "fs-cat-bing"]
    with storage.transaction(path) as conn:
        withdrawn = appraisals.withdraw(
            conn,
            {"ref": "fs-app-yi", "expected_revision": 1, "reason": "乙厂撤回鉴定回执"},
            "admin",
        )
        assert withdrawn["status"] == "withdrawn"
        fresh = nib_translation.discriminate(
            conn, factory_scenario.search_body(), "operator"
        )
        original = factory_questions.inspect(
            conn, {"inquiry_ref": "fs-inq-fine-44"}, "operator"
        )
    live_refs = {f["factory_ref"] for f in fresh["factories"]}
    assert live_refs == {"fs-cat-jia", "fs-cat-bing"}
    assert fresh["status"] == "pending_discrimination"
    # The original slip still names all three factories and the exact question.
    assert original["revision"] == 1
    assert original["candidate_refs"] == ["fs-cat-jia", "fs-cat-yi", "fs-cat-bing"]
    assert original["candidate_makers"] == ["甲厂", "乙厂", "丙厂"]
    assert (
        "单星" in original["question"]["text"]
        and "双星" in original["question"]["text"]
    )


def test_viewer_may_read_but_operator_role_required_to_issue(store):
    path, _ = store
    body = {"inquiry_ref": "fs-inq-role", **factory_scenario.search_body()}
    listed = dispatch.invoke("list-factory-questions", {}, "viewer", str(path))
    assert "entries" in listed
    with pytest.raises(BusinessError) as exc:
        dispatch.invoke("issue-factory-question", body, "viewer", str(path))
    assert exc.value.status == 403
    issued = dispatch.invoke("issue-factory-question", body, "operator", str(path))
    assert issued["created"] is True
    # Admin can withdraw the slip following the revision contract.
    withdrawn = dispatch.invoke(
        "withdraw-factory-question",
        {"ref": issued["ref"], "expected_revision": 1, "reason": "test close"},
        "admin",
        str(path),
    )
    assert withdrawn["status"] == "withdrawn"
    with pytest.raises(BusinessError) as exc2:
        dispatch.invoke(
            "withdraw-factory-question",
            {"ref": issued["ref"], "expected_revision": 1, "reason": "stale"},
            "admin",
            str(path),
        )
    assert exc2.value.code == "stale_revision"
    # A closed slip cannot receive a new answer.
    with pytest.raises(BusinessError) as exc3:
        dispatch.invoke(
            "answer-factory-question",
            {"inquiry_ref": "fs-inq-role", "kind": "year", "answer": 1912},
            "operator",
            str(path),
        )
    assert exc3.value.code == "withdrawn"


def test_answer_validation_rejects_unknown_mark(store):
    path, _ = store
    _issue_slip(path, inquiry="fs-inq-bad", kind="mark")
    with storage.connect(path) as conn:
        with pytest.raises(BusinessError) as exc:
            factory_questions.answer(
                conn, {"inquiry_ref": "fs-inq-bad", "answer": "梅花刻印"}, "operator"
            )
        assert exc.value.status == 400
        assert exc.value.code == "invalid_field"


def test_factory_demo_replay_report_is_consistent():
    # Exercise the full narrative replay in its own disposable store.
    import app

    outcome = app.factory_demo()
    assert outcome["initial_search"]["status"] == "pending_discrimination"
    assert [f["maker"] for f in outcome["initial_search"]["factories"]] == [
        "甲厂",
        "乙厂",
        "丙厂",
    ]
    assert outcome["year_answer_1912"]["remaining_makers"] == ["丙厂"]
    assert outcome["mark_answer_double"]["remaining_makers"] == ["乙厂"]
    assert [f["maker"] for f in outcome["search_after_withdrawal"]["factories"]] == [
        "甲厂",
        "丙厂",
    ]
    assert outcome["original_slip_after_withdrawal"]["snapshot_makers"] == [
        "甲厂",
        "乙厂",
        "丙厂",
    ]
    assert outcome["slip_retry_same_ref"] is True


def test_discrimination_alias_module_exposes_same_handlers():
    from domain import discrimination

    assert discrimination.issue is factory_questions.issue
    assert discrimination.answer is factory_questions.answer
    assert discrimination.discriminate is nib_translation.discriminate
    assert discrimination.issue_question is factory_questions.issue
