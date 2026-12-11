# 请求字段和参照关系

- `catalog` 读取 maker, model, decade，关联 无外部记录。示例请求 `{"ref": "pen-1908", "maker": "恒墨", "model": "No.4", "decade": 1908}`。
- `nib` 读取 catalog_key, grade, width，关联 catalogs。示例请求 `{"ref": "nib-1908", "catalog_key": "pen-1908", "grade": "F", "width": 45, "catalogs": "pen-1908"}`。
- `translation` 读取 nib_key, language, term, approved，关联 nibs。示例请求 `{"ref": "tr-1908", "nib_key": "nib-1908", "language": "de", "term": "fein", "approved": true, "nibs": "nib-1908"}`。
- `query` 读取 translation_key, buyer, year，关联 translations。示例请求 `{"ref": "ask-1908", "translation_key": "tr-1908", "buyer": "沐藏", "year": 2026, "translations": "tr-1908"}`。
- `appraisal` 读取 query_key, evidence, confidence，关联 queries。示例请求 `{"ref": "app-1908", "query_key": "ask-1908", "evidence": "刻痕照片", "confidence": 94, "queries": "ask-1908"}`。

## 厂别检索与辨厂问条

- `discriminate-factories`（别名 `find-factory-candidates`、`factory-discrimination`、`factory-search`）读取与 `find-imported-nibs` 相同的 `term`、`language`、`width_hundredths`、`width_margin`、`from_year`、`through_year`。返回 `status`（`empty` / `needs_review` / `pending_discrimination` / `factory_identified`）、中文 `label`、`factories`（每家厂的 `factory_ref`、`maker`、`year`、`mark`=`single_star|double_star`、`mark_label`=`单星|双星`、`width`、`evidence_ref` 等）、`axes.year`（年份选项与分组）和 `axes.mark`（刻印选项与分组）。请求可带 `answer_kind`/`answer` 直接按一项答复过滤。
- `issue-factory-question`（别名 `factory-question`、`create-factory-question`、`dispatch-factory-question`、`issue-discrimination` 等，operator/admin）主输入 `inquiry_ref`（询价号；也接受 `inquiry_no`、`query_ref`、`ask_ref`），可选 `ref`（问条号，默认 `fq-<inquiry_ref>`）、`question_kind`（`year`/`mark`/`both`，默认 `both`）以及检索条件。未给 `width_hundredths` 且 `inquiry_ref` 是有效 `queries` 记录时，沿其活链继承笔宽、等级与术语。同一询价号重复或并发提交返回同一张问条（响应 `created: false`），genesis 行有 `inquiry_ref` 唯一索引。
- `answer-factory-question`（别名 `submit-factory-answer`、`reply-factory-question`、`resolve-factory-question`、`factory-question-answer`）输入 `inquiry_ref` 或 `ref`，以及 `kind`（`year`/`mark`，可由答案自动判别）和 `answer`：年份如 `1912`/`"1912年"`；刻印接受 `双星`/`双星刻印`/`double_star`/`double star`/`two-star`/`2` 与单星对应写法。返回问条文档，含 `discrimination_state`（`identified`/`pending`/`empty`）、`remaining_refs`、`remaining_factories`、`factory`（唯一认准时）。相同答复重试幂等；不同答复返回 409 `already_answered`。
- `inspect-factory-question`（别名 `inspect-discrimination`、`get-factory-question`）按 `ref` 或询价号读取问条，`question` 保存当时所问（含两条辨轴选项），`factories` 保存发问时指认的候选厂快照；后续回执撤回不改变该快照。
- `history-factory-question`（operator/admin）读取追加修订链；`withdraw-factory-question`（admin，需 `expected_revision` 与 `reason`）关闭问条；`list-factory-questions`（所有角色，`after`/`limit` 分页）列出未关闭问条。

场景数据由 `domain.factory_scenario.install` 安装（`python3 -m app seed` 自动执行）：`fs-cat-jia/yi/bing` 三家笔宽 44 的 F 级英文 `fine` 候选（甲 1908 单星 `fs-app-jia`、乙 1908 双星 `fs-app-yi`、丙 1912 单星 `fs-app-bing`），外加 `fs-app-d000..d079` 共 80 份笔宽不符的回执；`python3 -m app factory-demo` 在临时库重放完整故事。
