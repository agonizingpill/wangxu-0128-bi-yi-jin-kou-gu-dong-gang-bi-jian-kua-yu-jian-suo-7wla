# 笔译 · 进口古董钢笔尖跨语检索

进口老钢笔笔尖规格与术语译本 → 附年代与刻痕来源的相同规格候选

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 钢笔目录 | `catalog` | maker, model, decade | rank, score |
| 笔尖规格 | `nib` | catalog_key, grade, width | rank, score |
| 术语译本 | `translation` | nib_key, language, term, approved | rank, score |
| 古董询价 | `query` | translation_key, buyer, year | rank, score |
| 鉴定回执 | `appraisal` | query_key, evidence, confidence | rank, score |
| 厂别检索 | `discriminate-factories` | term, language, width_hundredths | status, factories, axes |
| 辨厂问条 | `issue-factory-question` | inquiry_ref, term, width_hundredths, question_kind | ref, question, factories |
| 答复问条 | `answer-factory-question` | inquiry_ref, kind, answer | discrimination_state, remaining_factories |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app factory-demo
python3 -m app commands --role operator
python3 -m app call inspect-appraisal --body '{"ref": "app-1908"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

`python3 -m app factory-demo` 在一次性数据库内重放完整的辨厂场景：甲厂（1908·单星）、乙厂（1908·双星）、丙厂（1912·单星）三家笔宽同为 44，另有 80 份笔宽不符的回执；演示英文精确检索、按年份/刻印答复认厂、两名柜员并发提交只发一张问条、乙厂撤回回执后新查只剩甲丙、而凭询价号翻原问条仍能看到当时的问题与甲/乙/丙快照。`python3 -m app seed` 会同时安装这份场景数据（`fs-*` 记录）。

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

按语言对照表归并笔尖级别，并结合笔迹实测允差、目录年代、刻痕证据和批准译本排序。最近候选在厂商和刻痕证据上冲突时保留多项供人工鉴定。

```sh
python3 -m app call find-imported-nibs --body '{"term": "fine", "language": "en", "width_hundredths": 44}'
```

确认数据的在线传播时，查询 `inspect-appraisal` 可读取持久化回执。

### 厂别待辨与辨厂问条

英文精确查笔宽时，系统按目录与**有效**鉴定回执归并候选厂：仍有几家说得通就返回 `status: "pending_discrimination"`（`label: "厂别待辨"`）并把所有候选厂列入 `factories` / `pending_factories`，只有答复后仅剩一家才返回 `factory_identified` 并给出 `factory`。`axes` 给出盒上年份（year）与笔尖单/双星刻印（mark）两条可辨轴及每个答案对应的厂。

```sh
# 1) 英文精确查笔宽 44：甲(1908/单星)、乙(1908/双星)、丙(1912/单星) 三家待辨
python3 -m app call discriminate-factories --role operator \
  --body '{"term": "fine", "language": "en", "width_hundredths": 44, "width_margin": 0}'

# 2) 凭询价号发一张辨厂问条（同一 inquiry_ref 重复/并发提交只返回同一张问条）
python3 -m app call issue-factory-question --role operator \
  --body '{"inquiry_ref": "fs-inq-fine-44", "term": "fine", "language": "en",
           "width_hundredths": 44, "width_margin": 0, "question_kind": "both"}'

# 3) 买家只答一项：答 1912 认丙厂；答“双星”(double_star) 认乙厂
python3 -m app call answer-factory-question --role operator \
  --body '{"inquiry_ref": "fs-inq-fine-44", "kind": "year", "answer": 1912}'
python3 -m app call answer-factory-question --role operator \
  --body '{"inquiry_ref": "fs-inq-mark", "kind": "mark", "answer": "双星"}'

# 4) 凭询价号翻原问条：保存发问时的问题与候选厂快照（不受后续撤回影响）
python3 -m app call inspect-factory-question --role operator \
  --body '{"inquiry_ref": "fs-inq-fine-44"}'
```

问条表 `factory_questions_revisions` 为追加式修订链，`inquiry_ref` 在 genesis 行上有唯一索引，因此两名柜员并发提交或断线重试（HTTP 还可带 `Idempotency-Key`）都不会重复发问。乙厂回执撤回后，新的 `discriminate-factories` 只余甲、丙；旧问条的快照仍保留甲、乙、丙与原问题。
