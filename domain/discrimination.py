"""Compatibility facade for the factory-discrimination workflow.

The canonical implementation lives in :mod:`domain.factory_questions`
(辨厂问条) and :mod:`domain.nib_translation` (English candidate search).
This module exposes the same operations under the shorter
``discrimination`` naming used by some callers.
"""

from domain.factory_questions import (
    answer,
    available,
    current,
    document,
    history,
    inspect,
    issue,
    withdraw,
)
from domain.nib_translation import (
    discriminate,
    factory_candidates,
    filter_factories,
    normalize_mark,
    question_spec,
)

# Verbose aliases for callers that prefer action-oriented names.
discriminate_factories = discriminate
find_factory_candidates = factory_candidates
analyze_inquiry = factory_candidates
issue_question = issue
create_question = issue
create_slip = issue
issue_slip = issue
dispatch_question = issue
submit_answer = answer
record_answer = answer
resolve_question = answer
reply_question = answer
get_question = inspect
inspect_question = inspect
list_questions = available

__all__ = [
    "answer",
    "available",
    "current",
    "discriminate",
    "discriminate_factories",
    "document",
    "factory_candidates",
    "filter_factories",
    "find_factory_candidates",
    "history",
    "inspect",
    "inspect_question",
    "issue",
    "issue_question",
    "create_question",
    "create_slip",
    "issue_slip",
    "dispatch_question",
    "submit_answer",
    "record_answer",
    "resolve_question",
    "reply_question",
    "get_question",
    "list_questions",
    "normalize_mark",
    "question_spec",
    "withdraw",
    "analyze_inquiry",
]
