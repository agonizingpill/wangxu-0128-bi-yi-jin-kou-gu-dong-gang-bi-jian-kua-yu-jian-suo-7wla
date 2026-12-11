"""Singular-name compatibility shim for :mod:`domain.factory_questions`.

The service's domain modules conventionally use plural names
(``catalogs``, ``nibs``, ``appraisals``); this shim also allows callers
that derive the module name from the singular ``factory-question`` command.
"""

from domain.factory_questions import *  # noqa: F401,F403
from domain.factory_questions import (  # noqa: F401
    answer,
    apply,
    available,
    current,
    current_by_inquiry,
    document,
    history,
    inspect,
    inquiry_ref_from,
    issue,
    withdraw,
)
from domain.nib_translation import discriminate, factory_candidates  # noqa: F401

issue_factory_question = issue
answer_factory_question = answer
inspect_factory_question = inspect
list_factory_questions = available
