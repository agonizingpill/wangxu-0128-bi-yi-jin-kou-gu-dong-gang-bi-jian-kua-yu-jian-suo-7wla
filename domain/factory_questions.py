"""辨厂问条 · factory-discrimination question slips.

A teller checks the catalog and the *live* appraisal receipts against one
buyer inquiry.  Whenever several factories remain plausible, the teller
issues exactly one question slip for the inquiry number (询价号).  The slip
freezes the question that was asked and the factories it referred to at
issuance time; later receipt withdrawals change fresh searches but never
rewrite the original slip.

Concurrency and retries: the genesis row carries a UNIQUE partial index on
``inquiry_ref``, and issuance first looks up the existing slip.  Two tellers
submitting the same inquiry at the same time, or a disconnected client
retrying, therefore receive the same slip instead of a duplicate question.
"""

import json
import re
import sqlite3

from domain import nib_translation
from domain.contract import require_int, require_text
from runtime.errors import BusinessError

INQUIRY_FIELDS = ("inquiry_ref", "inquiry_no", "inquiry", "query_ref", "ask_ref")
SLIP_REF_PREFIX = "fq-"


def inquiry_ref_from(body):
    """Read the 询价号 from any of the accepted transport field names."""
    for name in INQUIRY_FIELDS:
        value = body.get(name)
        if isinstance(value, str):
            normalized = value.strip()
            if normalized:
                return require_text({name: normalized}, name, limit=80)
    return None


def current(conn, reference):
    return conn.execute(
        "SELECT * FROM factory_questions_current WHERE ref=?",
        (reference,),
    ).fetchone()


def current_by_inquiry(conn, inquiry_ref):
    return conn.execute(
        "SELECT * FROM factory_questions_current WHERE inquiry_ref=? ORDER BY revision DESC LIMIT 1",
        (inquiry_ref,),
    ).fetchone()


def genesis_by_inquiry(conn, inquiry_ref):
    return conn.execute(
        "SELECT * FROM factory_questions_revisions WHERE inquiry_ref=? AND revision=1",
        (inquiry_ref,),
    ).fetchone()


def _loads(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


def document(row, *, created=None):
    """Serialize a current revision row into the nested slip document."""
    if row is None:
        return None
    data = dict(row)
    question = _loads(data.pop("question_json", None), {})
    criteria = _loads(data.pop("criteria_json", None), {})
    factories = _loads(data.pop("candidates_json", None), [])
    resolution = _loads(data.pop("resolution_json", None), None)
    data["question"] = question
    data["criteria"] = criteria
    data["factories"] = factories
    data["resolution"] = resolution
    data["inquiry_no"] = data.get("inquiry_ref")
    data["candidate_refs"] = [
        f.get("factory_ref") for f in factories if isinstance(f, dict)
    ]
    data["candidate_makers"] = [
        f.get("maker") for f in factories if isinstance(f, dict)
    ]
    if resolution:
        data["remaining_factories"] = resolution.get("remaining_factories", [])
        data["remaining_refs"] = resolution.get("remaining_refs", [])
        data["discrimination_state"] = resolution.get("state")
        remaining = data["remaining_factories"]
        data["factory"] = remaining[0] if len(remaining) == 1 else None
    else:
        data["remaining_factories"] = None
        data["remaining_refs"] = None
        data["discrimination_state"] = None
        data["factory"] = None
    data["status_label"] = {
        "open": "问条已发，待买家答复",
        "answered": "买家已答复",
        "closed": "问条已关闭",
    }.get(data.get("status"), data.get("status"))
    if created is not None:
        data["created"] = created
    return data


def _criteria_from_body(conn, body, inquiry_ref):
    """Build search criteria from explicit fields or the linked 询价 record."""
    explicit = {}
    for name in ("term", "language"):
        if name in body and body[name] is not None:
            explicit[name] = body[name]
    for name in ("width_hundredths", "width_margin", "from_year", "through_year"):
        if name in body and body[name] is not None:
            explicit[name] = body[name]
    if "width_hundredths" in explicit:
        if "term" not in explicit:
            explicit["term"] = "fine"
        if "language" not in explicit:
            explicit["language"] = "en"
        return explicit
    # The 询价号 may be a registered queries record; inherit its live chain.
    from domain import queries as queries_module

    order = queries_module.read_live(conn, inquiry_ref) if inquiry_ref else None
    if order is not None:
        from domain import translations as translations_module
        from domain import nibs as nibs_module

        translation = translations_module.read_live(conn, order["translations_ref"])
        nib = nibs_module.read_live(conn, translation["nibs_ref"])
        return {
            "term": translation["term"],
            "language": translation["language"],
            "width_hundredths": nib["width"],
            "width_margin": require_int(body, "width_margin", 0, 50, default=0),
            "from_year": require_int(body, "from_year", 1800, 2100, default=1880),
            "through_year": require_int(body, "through_year", 1800, 2100, default=1970),
        }
    raise BusinessError(
        "Provide width_hundredths (or an inquiry_ref that references a live query)",
        400,
        code="invalid_field",
    )


def _insert_revision(
    conn,
    *,
    ref,
    revision,
    withdrawn,
    source,
    prior,
    inquiry_ref,
    question_kind,
    question_text,
    question,
    criteria,
    factories,
    answer_kind=None,
    answer_value=None,
    resolution=None,
    status,
):
    conn.execute(
        """INSERT INTO factory_questions_revisions (
               ref, revision, withdrawn, source, prior, inquiry_ref,
               question_kind, question_text, question_json, criteria_json, candidates_json,
               answer_kind, answer_value, resolution_json, status)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            ref,
            revision,
            int(withdrawn),
            source,
            prior,
            inquiry_ref,
            question_kind,
            question_text,
            json.dumps(question, ensure_ascii=False, sort_keys=True),
            json.dumps(criteria, ensure_ascii=False, sort_keys=True),
            json.dumps(factories, ensure_ascii=False, sort_keys=True),
            answer_kind,
            answer_value,
            json.dumps(resolution, ensure_ascii=False, sort_keys=True)
            if resolution is not None
            else None,
            status,
        ),
    )


def issue(conn, body, role):
    """Issue the one discrimination slip for an inquiry (idempotent per 询价号)."""
    inquiry_ref = inquiry_ref_from(body)
    if not inquiry_ref:
        raise BusinessError(
            "inquiry_ref expects text of at most 80 characters",
            400,
            code="invalid_field",
        )
    question_kind = body.get("question_kind", body.get("kind", "both"))
    if question_kind not in ("year", "mark", "both"):
        raise BusinessError(
            "question_kind must be one of year, mark, both", 400, code="invalid_field"
        )
    source = require_text(body, "source", limit=80, default=role)

    # Fast path for concurrent/retry submission: the slip already exists.
    existing = current_by_inquiry(conn, inquiry_ref)
    if existing is not None and not existing["withdrawn"]:
        return document(existing, created=False)

    criteria_body = _criteria_from_body(conn, body, inquiry_ref)
    discovery = nib_translation.factory_candidates(conn, criteria_body)
    if discovery.get("status") == "needs_review":
        raise BusinessError(
            discovery.get("reason", "invalid_search"), 400, code="invalid_field"
        )
    factories = discovery["factories"]
    axes = discovery["axes"]
    question = nib_translation.question_spec(axes, question_kind)

    ref = body.get("ref")
    if ref is not None:
        ref = require_text(body, "ref", limit=80)
    else:
        ref = f"{SLIP_REF_PREFIX}{inquiry_ref}"[:80]

    if current(conn, ref) is not None:
        same = current_by_inquiry(conn, inquiry_ref)
        if same is not None:
            return document(same, created=False)
        raise BusinessError(
            "Slip reference is already used by another inquiry", 409, code="constraint"
        )

    try:
        _insert_revision(
            conn,
            ref=ref,
            revision=1,
            withdrawn=0,
            source=source,
            prior=None,
            inquiry_ref=inquiry_ref,
            question_kind=question_kind,
            question_text=question["text"],
            question=question,
            criteria=criteria_body,
            factories=factories,
            status="open",
        )
    except sqlite3.IntegrityError:
        # Two tellers raced past the lookup; the unique genesis index won.
        row = current_by_inquiry(conn, inquiry_ref) or current(conn, ref)
        if row is None:
            raise
        return document(row, created=False)
    return document(current(conn, ref), created=True)


def _resolve_slip(conn, body):
    ref = body.get("ref")
    if isinstance(ref, str) and ref.strip():
        row = current(conn, require_text(body, "ref", limit=80))
        if row is not None:
            return row
    inquiry_ref = inquiry_ref_from(body)
    if inquiry_ref:
        row = current_by_inquiry(conn, inquiry_ref)
        if row is not None:
            return row
        # Callers may pass the 询价号 as ``ref``.
        row = current(conn, inquiry_ref)
        if row is not None:
            return row
    raise BusinessError(
        "Factory question slip does not exist for this inquiry", 404, code="not_found"
    )


def _parse_answer(body, slip):
    kind = body.get("answer_kind") or body.get("axis") or body.get("question_kind")
    value = body.get("answer", body.get("value"))
    if value is None:
        raise BusinessError(
            "answer (year or star mark) is required", 400, code="invalid_field"
        )
    if kind not in ("year", "mark"):
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and 1800 <= value <= 2100
        ):
            kind = "year"
        elif isinstance(value, str):
            digits = "".join(ch for ch in value if ch.isdigit())
            if re.fullmatch(r"\s*(18|19|20)\d{2}\s*年?\s*", value):
                kind = "year"
            elif nib_translation.normalize_mark(value) is not None:
                kind = "mark"
            elif digits and 1800 <= int(digits) <= 2100 and len(digits) == 4:
                kind = "year"
            else:
                kind = "mark"
        else:
            kind = "mark"
    if kind == "year":
        if isinstance(value, bool):
            raise BusinessError(
                "year answer expects an integer year", 400, code="invalid_field"
            )
        if isinstance(value, int):
            year = value
        else:
            digits = "".join(ch for ch in str(value) if ch.isdigit())
            if not digits:
                raise BusinessError(
                    "year answer expects a year such as 1912", 400, code="invalid_field"
                )
            year = int(digits)
        if not 1800 <= year <= 2100:
            raise BusinessError(
                "year answer must be between 1800 and 2100", 400, code="invalid_field"
            )
        return "year", str(year), year
    code = nib_translation.normalize_mark(value)
    if code is None:
        raise BusinessError(
            "mark answer must be single_star/单星 or double_star/双星",
            400,
            code="invalid_field",
        )
    return "mark", code, code


def answer(conn, body, role):
    """Record the buyer's one answer and report the factories still matching."""
    slip = _resolve_slip(conn, body)
    if slip["withdrawn"]:
        raise BusinessError("Question slip is closed", 409, code="withdrawn")
    kind, stored_value, normalized = _parse_answer(body, slip)

    # A retried identical answer is idempotent and never appends a revision.
    if slip["answer_kind"] and slip["answer_value"] is not None:
        if slip["answer_kind"] == kind and slip["answer_value"] == stored_value:
            return document(slip)
        raise BusinessError(
            "This question slip already received a different answer",
            409,
            code="already_answered",
        )

    criteria = _loads(slip["criteria_json"], {})
    discovery = nib_translation.factory_candidates(conn, criteria)
    live_factories = discovery.get("factories", [])
    remaining = nib_translation.filter_factories(live_factories, kind, normalized)
    state = (
        "identified" if len(remaining) == 1 else ("pending" if remaining else "empty")
    )
    resolution = {
        "answer_kind": kind,
        "answer_value": stored_value,
        "state": state,
        "remaining_refs": [f["factory_ref"] for f in remaining],
        "remaining_makers": [f["maker"] for f in remaining],
        "remaining_factories": remaining,
    }
    new_revision = slip["revision"] + 1
    source = require_text(body, "source", limit=80, default=role)
    _insert_revision(
        conn,
        ref=slip["ref"],
        revision=new_revision,
        withdrawn=0,
        source=source,
        prior=slip["revision"],
        inquiry_ref=slip["inquiry_ref"],
        question_kind=slip["question_kind"],
        question_text=slip["question_text"],
        question=_loads(slip["question_json"], {}),
        criteria=criteria,
        factories=_loads(slip["candidates_json"], []),
        answer_kind=kind,
        answer_value=stored_value,
        resolution=resolution,
        status="answered",
    )
    return document(current(conn, slip["ref"]))


def inspect(conn, body, role):
    row = _resolve_slip(conn, body)
    if row is None:
        raise BusinessError(
            "Factory question slip does not exist", 404, code="not_found"
        )
    if row["withdrawn"] and role == "viewer":
        return {"ref": row["ref"], "revision": row["revision"], "status": "unavailable"}
    return document(row)


def history(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    prior_to = require_int(body, "before_revision", 1, 1000000001, default=1000000001)
    maximum = require_int(body, "limit", 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM factory_questions_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?",
        (reference, prior_to, maximum),
    ).fetchall()
    if (
        not rows
        and current(conn, reference) is None
        and genesis_by_inquiry(conn, reference) is None
    ):
        raise BusinessError(
            "Factory question slip does not exist", 404, code="not_found"
        )
    return {"ref": reference, "revisions": [dict(row) for row in rows]}


def withdraw(conn, body, role):
    reference = require_text(body, "ref", limit=80)
    expect = require_int(body, "expected_revision", 1, 1000000000)
    reason = require_text(body, "reason", limit=80)
    old = current(conn, reference)
    if old is None:
        # Allow withdrawal by 询价号 as well.
        old = current_by_inquiry(conn, reference)
        if old is None:
            raise BusinessError(
                "Factory question slip does not exist", 404, code="not_found"
            )
    if old["revision"] != expect:
        raise BusinessError(
            "Revision changed since last inspection", code="stale_revision"
        )
    if old["withdrawn"]:
        return {"ref": old["ref"], "revision": expect, "status": "withdrawn"}
    _insert_revision(
        conn,
        ref=old["ref"],
        revision=expect + 1,
        withdrawn=1,
        source=reason,
        prior=expect,
        inquiry_ref=old["inquiry_ref"],
        question_kind=old["question_kind"],
        question_text=old["question_text"],
        question=_loads(old["question_json"], {}),
        criteria=_loads(old["criteria_json"], {}),
        factories=_loads(old["candidates_json"], []),
        answer_kind=old["answer_kind"],
        answer_value=old["answer_value"],
        resolution=_loads(old["resolution_json"], None),
        status="closed",
    )
    return {"ref": old["ref"], "revision": expect + 1, "status": "withdrawn"}


def available(conn, body, role):
    cursor = require_text(body, "after", limit=80, default="", allow_empty=True)
    maximum = require_int(body, "limit", 1, 100, default=25)
    candidates = conn.execute(
        "SELECT ref FROM factory_questions_current WHERE ref>? AND withdrawn=0 ORDER BY ref",
        (cursor,),
    ).fetchall()
    entries = []
    for candidate in candidates:
        row = current(conn, candidate["ref"])
        if row is not None:
            entries.append(document(row))
            if len(entries) >= maximum:
                break
    return {
        "entries": entries,
        "after": entries[-1]["ref"] if len(entries) == maximum else None,
    }


# Conventional aliases following the aggregate module naming used across the
# service (every domain aggregate exposes apply/inspect/history/withdraw/available).
apply = issue
create_question = issue
create_slip = issue
issue_question = issue
issue_slip = issue
dispatch_question = issue
submit_answer = answer
record_answer = answer
resolve_question = answer
reply_question = answer
get_question = inspect
inspect_question = inspect
list_questions = available
