"""Facade for the factory-discrimination feature under the longer module name.

Canonical implementation: :mod:`domain.factory_questions` (辨厂问条) and
:mod:`domain.nib_translation` (English candidate search and grouping).
"""

from domain.factory_questions import (  # noqa: F401
    answer,
    apply,
    available,
    current,
    document,
    history,
    inspect,
    issue,
    withdraw,
)
from domain.nib_translation import (  # noqa: F401
    discriminate,
    factory_candidates,
    filter_factories,
    normalize_mark,
)

issue_factory_question = issue
answer_factory_question = answer
inspect_factory_question = inspect
list_factory_questions = available
discriminate_factories = discriminate
