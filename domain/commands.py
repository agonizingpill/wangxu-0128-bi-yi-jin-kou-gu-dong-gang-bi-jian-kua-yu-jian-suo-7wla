"""CLI and HTTP command table for 笔译 · 进口古董钢笔尖跨语检索."""
from domain import catalogs, nibs, translations, queries, appraisals, factory_questions

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'catalog': (catalogs.apply, TEAM),
    'inspect-catalog': (catalogs.inspect, ALL),
    'history-catalog': (catalogs.history, TEAM),
    'withdraw-catalog': (catalogs.withdraw, ADMIN),
    'list-catalog': (catalogs.available, ALL),
    'nib': (nibs.apply, TEAM),
    'inspect-nib': (nibs.inspect, ALL),
    'history-nib': (nibs.history, TEAM),
    'withdraw-nib': (nibs.withdraw, ADMIN),
    'list-nib': (nibs.available, ALL),
    'translation': (translations.apply, TEAM),
    'inspect-translation': (translations.inspect, ALL),
    'history-translation': (translations.history, TEAM),
    'withdraw-translation': (translations.withdraw, ADMIN),
    'list-translation': (translations.available, ALL),
    'query': (queries.apply, TEAM),
    'inspect-query': (queries.inspect, ALL),
    'history-query': (queries.history, TEAM),
    'withdraw-query': (queries.withdraw, ADMIN),
    'list-query': (queries.available, ALL),
    'appraisal': (appraisals.apply, TEAM),
    'inspect-appraisal': (appraisals.inspect, ALL),
    'history-appraisal': (appraisals.history, TEAM),
    'withdraw-appraisal': (appraisals.withdraw, ADMIN),
    'list-appraisal': (appraisals.available, ALL),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-catalog',
    'history-catalog',
    'withdraw-catalog',
    'list-catalog',
    'nib',
    'inspect-nib',
    'history-nib',
    'withdraw-nib',
    'list-nib',
    'translation',
    'inspect-translation',
    'history-translation',
    'withdraw-translation',
    'list-translation',
    'query',
    'inspect-query',
    'history-query',
    'withdraw-query',
    'list-query',
    'appraisal',
    'inspect-appraisal',
    'history-appraisal',
    'withdraw-appraisal',
    'list-appraisal',
})


from domain import nib_translation
OPERATIONS['find-imported-nibs'] = (nib_translation.find_nibs, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'find-imported-nibs'}

# 厂别待辨：英文精确笔宽检索 + 工厂候选归并（只读）。
for name, handler in (
    ('discriminate-factories', nib_translation.discriminate),
    ('find-factory-candidates', nib_translation.discriminate),
    ('factory-discrimination', nib_translation.discriminate),
    ('factory-search', nib_translation.discriminate),
):
    OPERATIONS[name] = (handler, ALL)

# 辨厂问条：一笔询价一张问条，询价号唯一，并发/重试不重复发问。
FACTORY_QUESTION_COMMANDS = {
    'factory-question': (factory_questions.issue, TEAM),
    'issue-factory-question': (factory_questions.issue, TEAM),
    'create-factory-question': (factory_questions.issue, TEAM),
    'dispatch-factory-question': (factory_questions.issue, TEAM),
    'issue-discrimination': (factory_questions.issue, TEAM),
    'answer-factory-question': (factory_questions.answer, TEAM),
    'submit-factory-answer': (factory_questions.answer, TEAM),
    'reply-factory-question': (factory_questions.answer, TEAM),
    'resolve-factory-question': (factory_questions.answer, TEAM),
    'answer-discrimination': (factory_questions.answer, TEAM),
    'inspect-factory-question': (factory_questions.inspect, ALL),
    'inspect-discrimination': (factory_questions.inspect, ALL),
    'inspect-factory-slip': (factory_questions.inspect, ALL),
    'get-factory-question': (factory_questions.inspect, ALL),
    'factory-question-answer': (factory_questions.answer, TEAM),
    'issue-discrimination-question': (factory_questions.issue, TEAM),
    'history-factory-question': (factory_questions.history, TEAM),
    'withdraw-factory-question': (factory_questions.withdraw, ADMIN),
    'list-factory-questions': (factory_questions.available, ALL),
    'list-factory-question': (factory_questions.available, ALL),
    'list-discriminations': (factory_questions.available, ALL),
}
OPERATIONS.update(FACTORY_QUESTION_COMMANDS)
