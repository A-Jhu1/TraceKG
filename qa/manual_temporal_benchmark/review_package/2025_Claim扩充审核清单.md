# 2025 Claim 扩充审核清单

## 为什么 test_120 目前被阻塞

现有版本化 Claim 共 82 条：2012 年 24 条、2021 年 25 条、2025 年 33 条。Development 草稿已经占用 40 个不重复 Claim（2012 年 5、2021 年 5、2025 年 30），按 Claim/lineage 防泄漏后只剩 42 个现有 Claim，其中 2025 年只剩 3 个。

Test 计划需要 120 个槽位，其中 15 个是 out-of-scope，另外 105 个需要充分 KG 证据（45 current、30 condition/qualifier、30 temporal）。在“一个现有 Claim 只对应一个独立 lineage 题目”的保守规则下，42 个剩余 Claim 无法覆盖 105 个证据题，且 3 个剩余 2025 Claim 显然无法覆盖 75 个 current/condition 槽位。因此不能通过复制题目、复用 lineage 或伪造 Claim 来填满测试集。

## 未被 Development 使用的现有 Claim

- 2012（19）：`KDIGO2012_REC_10.1.1`、`KDIGO2012_REC_10.1.2`、`KDIGO2012_REC_10.1.3`、`KDIGO2012_REC_10.2.1`、`KDIGO2012_REC_10.2.2`、`KDIGO2012_REC_10.2.3`、`KDIGO2012_REC_10.3.1`、`KDIGO2012_REC_10.4.1`、`KDIGO2012_REC_10.4.2`、`KDIGO2012_REC_10.5.3.1`、`KDIGO2012_REC_10.6.1.1`、`KDIGO2012_REC_10.6.2.1`、`KDIGO2012_REC_10.6.2.2`、`KDIGO2012_REC_10.6.3.1`、`KDIGO2012_REC_10.6.3.2`、`KDIGO2012_REC_11.1.1`、`KDIGO2012_REC_11.1.2`、`KDIGO2012_REC_11.2.1`、`KDIGO2012_REC_11.3.1`
- 2021（20）：`KDIGO2021_PP_2.1.1`、`KDIGO2021_PP_2.2.1`、`KDIGO2021_PP_2.3.1`、`KDIGO2021_PP_2.3.1.1`、`KDIGO2021_PP_2.3.1.2`、`KDIGO2021_PP_2.3.1.3`、`KDIGO2021_PP_2.3.1.4`、`KDIGO2021_PP_2.3.1.5`、`KDIGO2021_PP_2.3.2`、`KDIGO2021_REC_2.3.1`、`KDIGO2021_REC_2.3.1.1`、`KDIGO2021_REC_2.3.2`、`KDIGO2021_PP_2.4.3`、`KDIGO2021_PP_2.4.5`、`KDIGO2021_PP_2.5.1`、`KDIGO2021_PP_2.6.1`、`KDIGO2021_PP_2.7.1.1`、`KDIGO2021_PP_2.7.2.1`、`KDIGO2021_PP_2.8.1`、`KDIGO2021_PP_2.8.1.1`
- 2025（3）：`KDIGO2025_PP_1.3.2`、`KDIGO2025_PP_1.4.4.1`、`KDIGO2025_PP_1.5.5`

## 如何扩充为原子 Claim

1. 只从未进入 Development 的来源 statement/段落开始；Development 已用 Claim 的同一 statement、改写版本和派生子句默认整体隔离，避免父子 Claim 跨 split 泄漏。
2. 每个原子 Claim 只表达一个主体—关系—客体或一个规范性动作，并完整保留否定、条件、例外、阈值、单位、时间窗和人群。
3. 对复合 statement 按语义边界拆分，而不是按标点机械切割；共享条件组必须显式复制引用或通过条件组边关联，不能丢失作用域。
4. 每个原子 Claim 记录原始 `source_statement_id`、年份、指南、精确原文 span/页码及父 Claim；ID 在人工验收后按项目命名规则确定，不在模板中预造 ID。
5. 跨年份仅在语义主题和适用范围可比较时建立 lineage；新增、删除、加强、减弱、修改或不变必须由双年份原文支持。
6. 原子拆分完成后先做 Development lineage/Claim/规范化题干碰撞检查，再允许进入 test 候选池。不得查看任何检索排名或模型答案。

## 接受检查表

- [ ] 原文、页码/路径、statement ID 和年份可复查。
- [ ] 单一原子断言，无隐含的第二个可独立判断动作。
- [ ] 极性、情态强度、证据等级、条件、限定词、例外和单位完整。
- [ ] Claim ID、父 Claim、lineage 和版本状态经过人工核验。
- [ ] 不与 Development 的 Claim、父 statement、lineage 或语义改写重叠。
- [ ] current、condition/qualifier、historical/evolution 分类明确。
- [ ] hard negative 是真实版本/条件/极性干扰，而非无关选项。
- [ ] 作者与独立 reviewer 完成核验；分歧已真实仲裁。
- [ ] 在冻结前重新统计 45/30/30/15，并生成 SHA-256 manifest。
