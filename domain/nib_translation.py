"""Resolve old pen-nib terms with source-aware multilingual search.

The search walks the same revision-pinned chain as the command modules
(catalog -> nib -> translation -> query -> appraisal).  The hot exact-width
path is a single indexed JOIN so that dozens of English width searches stay
well under a few milliseconds even when the cabinet holds many receipts.

Beyond ranking, :func:`discriminate` groups every plausible factory for a
buyer inquiry and keeps all of them as ``pending_discrimination`` (厂别待辨)
until the buyer supplies a distinguishing answer (box year or nib mark).
"""

from dataclasses import dataclass
import re
import unicodedata

from domain import appraisals, catalogs, nibs, queries, translations
from domain.contract import require_int, require_text

LANE = {
    "f": "F",
    "fein": "F",
    "fine": "F",
    "fin": "F",
    "細字": "F",
    "细字": "F",
    "m": "M",
    "mittel": "M",
    "medium": "M",
    "moyen": "M",
    "中字": "M",
    "b": "B",
    "breit": "B",
    "broad": "B",
    "large": "B",
    "粗字": "B",
}

SINGLE_STAR = "single_star"
DOUBLE_STAR = "double_star"
MARK_LABELS = {SINGLE_STAR: "单星", DOUBLE_STAR: "双星"}

_SINGLE_MARK_TOKENS = ("single", "one", "单", "單")
_DOUBLE_MARK_TOKENS = ("double", "two", "双", "雙")
_STAR_TOKENS = ("star", "星")

# One JOIN over the current views, pinned to the exact parent revisions the
# child records were registered against.  The read_live() helpers hide a chain
# whenever any link is withdrawn or revised; the join encodes the same rule.
CANDIDATE_SQL = """
SELECT a.ref AS evidence_ref,
       a.evidence AS mark_text,
       a.confidence AS confidence,
       a.revision AS appraisal_revision,
       q.ref AS inquiry_ref,
       q.revision AS query_revision,
       c.ref AS catalog_ref,
       c.maker AS maker,
       c.model AS model,
       c.decade AS year,
       c.revision AS catalog_revision,
       n.ref AS nib_ref,
       n.grade AS grade,
       n.width AS width,
       n.revision AS nib_revision,
       t.ref AS translation_ref,
       t.language AS language,
       t.term AS term,
       t.revision AS translation_revision
FROM appraisals_current AS a
JOIN queries_current AS q
  ON q.ref = a.queries_ref AND q.revision = a.queries_revision AND q.withdrawn = 0
JOIN translations_current AS t
  ON t.ref = q.translations_ref AND t.revision = q.translations_revision AND t.withdrawn = 0
JOIN nibs_current AS n
  ON n.ref = t.nibs_ref AND n.revision = t.nibs_revision AND n.withdrawn = 0
JOIN catalogs_current AS c
  ON c.ref = n.catalogs_ref AND c.revision = n.catalogs_revision AND c.withdrawn = 0
WHERE a.withdrawn = 0
  AND a.confidence >= 70
  AND t.approved = 1
  AND n.grade = ?
  AND n.width BETWEEN ? AND ?
  AND c.decade BETWEEN ? AND ?
"""


@dataclass(frozen=True)
class Match:
    reference: str
    maker: str
    model: str
    year: int
    grade: str
    width: int
    mark: str
    term: str
    language: str
    revisions: tuple
    distance: int
    confidence: int
    factory_ref: str = ""
    mark_code: str = ""


def fold(value):
    expanded = unicodedata.normalize("NFKD", value.casefold())
    return "".join(ch for ch in expanded if not unicodedata.combining(ch))


def grade_for(value):
    words = re.findall(r"[a-z]+|[一-鿿]+", fold(value))
    if "extra" in words or "double" in words:
        return None
    grades = {LANE[word] for word in words if word in LANE}
    return next(iter(grades)) if len(grades) == 1 else None


def normalize_mark(value):
    """Canonicalize a star engraving answer/evidence to ``single_star``/``double_star``.

    Accepts English codes and phrases (``double_star``, ``double star``,
    ``two-star``) as well as Chinese engraving text (``双星``, ``单星刻印``).
    Returns ``None`` when the star count cannot be determined.
    """
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        if value == 1:
            return SINGLE_STAR
        if value == 2:
            return DOUBLE_STAR
        return None
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    compact = re.sub(r"[\s_\-–—·、，,。.:：;；()（）\[\]【】]+", "", text)
    exact = {
        "singlestar": SINGLE_STAR,
        "single": SINGLE_STAR,
        "onestar": SINGLE_STAR,
        "one": SINGLE_STAR,
        "单星": SINGLE_STAR,
        "單星": SINGLE_STAR,
        "一颗星": SINGLE_STAR,
        "一個星": SINGLE_STAR,
        "1星": SINGLE_STAR,
        "doublestar": DOUBLE_STAR,
        "double": DOUBLE_STAR,
        "twostar": DOUBLE_STAR,
        "two": DOUBLE_STAR,
        "双星": DOUBLE_STAR,
        "雙星": DOUBLE_STAR,
        "两颗星": DOUBLE_STAR,
        "兩顆星": DOUBLE_STAR,
        "二星": DOUBLE_STAR,
        "2星": DOUBLE_STAR,
    }
    if compact in exact:
        return exact[compact]
    has_double = any(token in compact for token in _DOUBLE_MARK_TOKENS)
    has_single = any(token in compact for token in _SINGLE_MARK_TOKENS)
    has_star = any(token in compact for token in _STAR_TOKENS)
    if has_double and not has_single:
        return DOUBLE_STAR
    if has_single and not has_double:
        return SINGLE_STAR
    # Text that only mentions the star engraving without a count is not decisive.
    if has_star and has_double:
        return DOUBLE_STAR
    if has_star and has_single:
        return SINGLE_STAR
    return None


def mark_label(code, raw=None):
    if code in MARK_LABELS:
        return MARK_LABELS[code]
    return raw or ""


def match_inventory(conn, grade, lang, target, margin, first_year, last_year):
    rows = conn.execute(
        "SELECT ref FROM appraisals_current WHERE confidence>=70 ORDER BY ref"
    )
    for row in rows:
        proof = appraisals.read_live(conn, row["ref"])
        if proof is None:
            continue
        order = queries.read_live(conn, proof["queries_ref"])
        translation = translations.read_live(conn, order["translations_ref"])
        nib = nibs.read_live(conn, translation["nibs_ref"])
        parent = catalogs.read_live(conn, nib["catalogs_ref"])
        distance = abs(nib["width"] - target)
        if not translation["approved"] or nib["grade"] != grade:
            continue
        if grade_for(translation["term"]) != grade and translation["language"] != lang:
            continue
        if distance > margin or not first_year <= parent["decade"] <= last_year:
            continue
        mark_code = normalize_mark(proof["evidence"])
        yield Match(
            proof["ref"],
            parent["maker"],
            parent["model"],
            parent["decade"],
            nib["grade"],
            nib["width"],
            proof["evidence"],
            translation["term"],
            translation["language"],
            (
                parent["revision"],
                nib["revision"],
                translation["revision"],
                proof["revision"],
            ),
            distance,
            proof["confidence"],
            parent["ref"],
            mark_code or "",
        )


def parse_search_body(body):
    """Validate the shared English-search transport fields.

    Returns ``(criteria, error)``; exactly one is ``None``.  Field type errors
    raise :class:`runtime.errors.BusinessError` at the command boundary.
    """
    words = require_text(body, "term", limit=120)
    language = require_text(body, "language", limit=12, default="en").casefold()
    width = require_int(body, "width_hundredths", 1, 100)
    margin = require_int(body, "width_margin", 0, 50, default=8)
    floor = require_int(body, "from_year", 1800, 2100, default=1880)
    ceil = require_int(body, "through_year", 1800, 2100, default=1970)
    criteria = {
        "term": words,
        "language": language,
        "grade": grade_for(words),
        "width_hundredths": width,
        "width_margin": margin,
        "from_year": floor,
        "through_year": ceil,
    }
    if floor > ceil:
        return criteria, {
            "status": "needs_review",
            "reason": "reversed_date_filter",
            "matches": [],
        }
    if criteria["grade"] is None:
        return criteria, {
            "status": "needs_review",
            "reason": "unknown_or_multiple_grades",
            "matches": [],
        }
    return criteria, None


def collect_matches(conn, criteria):
    """Run the indexed chain query and apply the term/language grade rule."""
    rows = conn.execute(
        CANDIDATE_SQL,
        (
            criteria["grade"],
            criteria["width_hundredths"] - criteria["width_margin"],
            criteria["width_hundredths"] + criteria["width_margin"],
            criteria["from_year"],
            criteria["through_year"],
        ),
    ).fetchall()
    lang = criteria["language"]
    grade = criteria["grade"]
    target = criteria["width_hundredths"]
    matches = []
    for row in rows:
        if grade_for(row["term"]) != grade and row["language"] != lang:
            continue
        mark_code = normalize_mark(row["mark_text"])
        matches.append(
            Match(
                reference=row["evidence_ref"],
                maker=row["maker"],
                model=row["model"],
                year=row["year"],
                grade=row["grade"],
                width=row["width"],
                mark=row["mark_text"],
                term=row["term"],
                language=row["language"],
                revisions=(
                    row["catalog_revision"],
                    row["nib_revision"],
                    row["translation_revision"],
                    row["appraisal_revision"],
                ),
                distance=abs(row["width"] - target),
                confidence=row["confidence"],
                factory_ref=row["catalog_ref"],
                mark_code=mark_code or "",
            )
        )
    matches.sort(
        key=lambda item: (
            item.distance,
            -item.confidence,
            item.language != lang,
            item.reference,
        )
    )
    return matches


def _match_payload(item):
    return {
        "evidence_ref": item.reference,
        "maker": item.maker,
        "model": item.model,
        "year": item.year,
        "grade": item.grade,
        "width": item.width,
        "source_language": item.language,
        "matched_term": item.term,
        "mark": item.mark,
        "mark_code": item.mark_code or None,
        "factory_ref": item.factory_ref or None,
        "revisions": list(item.revisions),
    }


def group_factories(matches):
    """Collapse ranked receipt matches into the plausible factory candidates."""
    groups = {}
    order = []
    for item in matches:
        key = item.factory_ref or f"maker:{item.maker}"
        if key not in groups:
            groups[key] = {
                "factory_ref": key,
                "catalog_ref": item.factory_ref or None,
                "maker": item.maker,
                "model": item.model,
                "year": item.year,
                "grade": item.grade,
                "widths": [],
                "marks": [],
                "mark_texts": [],
                "evidence_refs": [],
                "inquiry_refs": [],
                "nib_refs": [],
                "translation_refs": [],
                "confidence": item.confidence,
                "revisions": list(item.revisions),
            }
            order.append(key)
        group = groups[key]
        if item.width not in group["widths"]:
            group["widths"].append(item.width)
        if item.mark_code and item.mark_code not in group["marks"]:
            group["marks"].append(item.mark_code)
        if item.mark and item.mark not in group["mark_texts"]:
            group["mark_texts"].append(item.mark)
        if item.reference not in group["evidence_refs"]:
            group["evidence_refs"].append(item.reference)
        group["confidence"] = max(group["confidence"], item.confidence)
        group["revisions"] = list(item.revisions)
    factories = []
    for key in order:
        group = groups[key]
        widths = sorted(group.pop("widths"))
        marks = group.pop("marks")
        mark_texts = group.pop("mark_texts")
        primary_mark = marks[0] if len(marks) == 1 else ("mixed" if marks else None)
        group["width"] = widths[0] if len(widths) == 1 else None
        group["widths"] = widths
        group["mark"] = primary_mark
        group["mark_label"] = (
            MARK_LABELS.get(primary_mark, "")
            if primary_mark in MARK_LABELS
            else (mark_texts[0] if mark_texts else "")
        )
        group["mark_options"] = marks
        group["mark_texts"] = mark_texts
        group["evidence_ref"] = group["evidence_refs"][0]
        factories.append(group)
    factories.sort(key=lambda f: (f["year"], f["factory_ref"] or "", f["maker"]))
    return factories


def build_axes(factories):
    """Build the year/mark answer axes and the option->factory grouping."""
    year_groups = {}
    year_maker_groups = {}
    mark_groups = {SINGLE_STAR: [], DOUBLE_STAR: []}
    mark_maker_groups = {SINGLE_STAR: [], DOUBLE_STAR: []}
    year_options = sorted({f["year"] for f in factories})
    for factory in factories:
        year_key = str(factory["year"])
        year_groups.setdefault(year_key, []).append(factory["factory_ref"])
        year_maker_groups.setdefault(year_key, []).append(factory["maker"])
        codes = factory["mark_options"] or (
            [factory["mark"]] if factory["mark"] in MARK_LABELS else []
        )
        for code in codes:
            if code in mark_groups:
                if factory["factory_ref"] not in mark_groups[code]:
                    mark_groups[code].append(factory["factory_ref"])
                if factory["maker"] not in mark_maker_groups[code]:
                    mark_maker_groups[code].append(factory["maker"])
    mark_options = [code for code in (SINGLE_STAR, DOUBLE_STAR) if mark_groups[code]]
    axes = {
        "year": {
            "kind": "year",
            "field": "year",
            "label": "盒上年份",
            "prompt": "请核对盒上年份（box year），按年份答复",
            "options": year_options,
            "groups": year_groups,
            "maker_groups": year_maker_groups,
        },
        "mark": {
            "kind": "mark",
            "field": "mark",
            "label": "笔尖刻印",
            "prompt": "请核对笔尖刻印（nib engraving）：单星或双星",
            "options": mark_options,
            "labels": dict(MARK_LABELS),
            "groups": mark_groups,
            "maker_groups": mark_maker_groups,
        },
    }
    return axes


def question_spec(axes, kind="both"):
    """The single 辨厂问条 posed to the buyer (one answer only)."""
    kind = kind or "both"
    if kind == "year":
        selected = {"year": axes["year"]}
        years = "、".join(str(v) for v in axes["year"]["options"])
        text = f"请核对盒上年份（box year），只答一项：盒上年份可选 {years}。"
    elif kind == "mark":
        selected = {"mark": axes["mark"]}
        labels = "、".join(
            f"{MARK_LABELS[c]}（{c.replace('_', ' ')}）"
            for c in axes["mark"]["options"]
        )
        text = f"请核对笔尖刻印（nib engraving），只答一项：刻印可选 {labels}。"
    else:
        selected = {"year": axes["year"], "mark": axes["mark"]}
        years = "、".join(str(v) for v in axes["year"]["options"])
        marks = "、".join(MARK_LABELS[c] for c in axes["mark"]["options"])
        text = (
            f"请核对盒上年份或笔尖刻印，两项只答一项："
            f"年份可选 {years}；刻印可选 {marks}。"
        )
    return {"kind": kind, "text": text, "axes": selected}


def discrimination_document(matches, criteria, answer=None):
    all_factories = group_factories(matches)
    axes = build_axes(all_factories)
    questions = [question_spec(axes, "both")]
    if answer:
        factories = filter_factories(
            all_factories, answer.get("kind"), answer.get("value")
        )
    else:
        factories = all_factories
    if not matches:
        status, state, label = "empty", "empty", "无符合笔宽与等级的有效回执"
    elif answer:
        if len(factories) == 1:
            status, state, label = (
                "factory_identified",
                "identified",
                "凭答复可认准一家厂",
            )
        elif len(factories) > 1:
            status, state, label = (
                "pending_discrimination",
                "pending",
                "答复后仍有多家厂说得通，厂别待辨",
            )
        else:
            status, state, label = "empty", "empty", "该答复下没有符合的厂"
    elif len(factories) > 1:
        status, state, label = (
            "pending_discrimination",
            "pending",
            "仍有多家厂说得通，厂别待辨",
        )
    else:
        status, state, label = "factory_identified", "identified", "可认准一家厂"
    return {
        "status": status,
        "state": state,
        "label": label,
        "pending": state == "pending",
        "answer": answer,
        "query_grade": criteria["grade"],
        "term": criteria["term"],
        "language": criteria["language"],
        "width_hundredths": criteria["width_hundredths"],
        "width_margin": criteria["width_margin"],
        "from_year": criteria["from_year"],
        "through_year": criteria["through_year"],
        "factory_count": len(factories),
        "factories": factories,
        "pending_factories": factories if state == "pending" else [],
        "candidate_factories": factories,
        "axes": axes,
        "questions": questions,
        "matches": [_match_payload(item) for item in matches[:12]],
    }


def filter_factories(factories, kind, value):
    """Apply one buyer answer (year or star mark) to live candidate factories."""
    if kind == "year":
        target = value
        if isinstance(value, str):
            digits = re.sub(r"\D", "", value)
            target = int(digits) if digits else None
        elif isinstance(value, bool):
            target = None
        return [f for f in factories if target is not None and f["year"] == target]
    if kind == "mark":
        code = normalize_mark(value)
        if code is None:
            # Fall back to a substring match against the raw engraving text.
            needle = fold(str(value))
            return [
                f
                for f in factories
                if any(
                    needle and needle in fold(text) for text in f.get("mark_texts", [])
                )
                or needle in fold(f.get("mark_label", ""))
            ]
        return [
            f
            for f in factories
            if f.get("mark") == code or code in f.get("mark_options", [])
        ]
    return list(factories)


def factory_candidates(conn, body):
    """Fast English exact/fuzzy width search returning the factory discrimination doc."""
    criteria, error = parse_search_body(body)
    if error is not None:
        return error
    matches = collect_matches(conn, criteria)
    answer = _optional_answer(body)
    return discrimination_document(matches, criteria, answer=answer)


def _optional_answer(body):
    kind = body.get("answer_kind") or body.get("axis") or body.get("question_kind")
    value = body.get("answer", body.get("value"))
    if value is None:
        return None
    if kind not in ("year", "mark"):
        # Auto-detect: a four-digit year answers the year axis; otherwise a mark.
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and 1800 <= value <= 2100
        ):
            kind = "year"
        elif isinstance(value, str) and re.fullmatch(
            r"\s*(18|19|20)\d{2}\s*年?", value.strip()
        ):
            kind = "year"
        else:
            kind = "mark"
    return {"kind": kind, "value": value}


def discriminate(conn, body, role):
    """Command handler: English nib search with factory-identity discrimination."""
    return factory_candidates(conn, body)


def find_nibs(conn, body, role):
    words = require_text(body, "term", limit=120)
    language = require_text(body, "language", limit=12, default="en").casefold()
    width = require_int(body, "width_hundredths", 1, 100)
    margin = require_int(body, "width_margin", 0, 50, default=8)
    floor = require_int(body, "from_year", 1800, 2100, default=1880)
    ceil = require_int(body, "through_year", 1800, 2100, default=1970)
    if floor > ceil:
        return {
            "status": "needs_review",
            "reason": "reversed_date_filter",
            "matches": [],
        }
    grade = grade_for(words)
    if grade is None:
        return {
            "status": "needs_review",
            "reason": "unknown_or_multiple_grades",
            "matches": [],
        }
    criteria = {
        "term": words,
        "language": language,
        "grade": grade,
        "width_hundredths": width,
        "width_margin": margin,
        "from_year": floor,
        "through_year": ceil,
    }
    result = collect_matches(conn, criteria)
    result.sort(
        key=lambda item: (
            item.distance,
            -item.confidence,
            item.language != language,
            item.reference,
        )
    )
    document = discrimination_document(result, criteria)
    if not result:
        status, reason = "empty", None
    elif document["pending"]:
        # Several factories remain plausible — even when their star stamps are
        # identical — so the result must flag 厂别待辨 instead of reporting
        # a plain match with multiple factory names.
        status, reason = "needs_review", "factory_discrimination_required"
    else:
        status, reason = "matches", None
    payload = {
        "status": status,
        "query_grade": grade,
        "matches": [_match_payload(item) for item in result[:12]],
        "discrimination": document,
    }
    if reason:
        payload["reason"] = reason
    return payload
