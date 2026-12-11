# 业务操作路径

进口老钢笔笔尖规格与术语译本 → 附年代与刻痕来源的相同规格候选

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `catalog` | `{"rank": 1, "score": 86}` |
| catalogs | `nib` | `{"rank": 1, "score": 93}` |
| nibs | `translation` | `{"rank": 1, "score": 96}` |
| translations | `query` | `{"rank": 1, "score": 88}` |
| queries | `appraisal` | `{"rank": 1, "score": 94}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。

## 厂别待辨流程（进口细尖英文询价）

1. 柜员用英文精确查笔宽：`discriminate-factories`，体如 `{"term":"fine","language":"en","width_hundredths":44,"width_margin":0}`。系统核对目录与有效回执，把所有说得通的厂列为 `pending_discrimination`（甲 1908 单星、乙 1908 双星、丙 1912 单星），不擅自报厂名。
2. 柜员凭询价号发一张 `issue-factory-question` 辨厂问条，问条快照当时的问题与三家候选。两名柜员并发提交或断线重试，因询价号唯一约束只产生一张问条。
3. 买家只核对一项并答复：答年份 `1912` → `answer-factory-question` 只剩丙厂；答刻印 `双星` → 只剩乙厂，状态转为 `factory_identified` 才报厂名。
4. 乙厂撤回鉴定回执后，重新 `discriminate-factories` 只剩甲、丙待辨；用询价号 `inspect-factory-question` 翻原问条，仍可核对当时问的内容和所指的甲/乙/丙。
5. 规模与性能：柜内另有 80 份笔宽不符回执时，精确笔宽检索走 `nibs_grade_width_lookup` 与单条链式 JOIN；40 遍中至少 38 遍耗时不超过 4 毫秒（`tests/test_factory_discrimination.py::test_performance_40_exact_searches_at_least_38_under_4ms`）。

完整可重放演示：`python3 -m app factory-demo`。
