# RE 输出说明

RE 输出必须按版本隔离。不要再使用旧的顶层文件，例如 `outputs/RE/semantic_edges.jsonl`。

版本目录：

```text
outputs/RE/KDIGO2025/
outputs/RE/KDIGO2021/
outputs/RE/KDIGO2012/
```

每个版本目录应包含：

```text
semantic_edges.jsonl
conditions.jsonl
condition_groups.jsonl
condition_group_edges.jsonl
claim_condition_group_links.jsonl
claim_entity_mentions.jsonl
re_errors.jsonl
re_quality_report.jsonl
```

Condition scope is assertion-scoped（条件作用域位于 assertion 层）：

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
```

权威条件作用域是：

```text
condition_groups.applies_to_assertion_ids
```

如果一个 condition 适用于整条 claim，也必须在 `applies_to_assertion_ids` 中显式列出所有受影响的同 claim assertion ID；不要依赖 claim-level inheritance。

`claim_condition_group_links.jsonl is not the authoritative condition scope source`。它只是从 claim 到 condition group 的导航 / 审查索引，不能解释为“这个 condition 适用于该 claim 的所有 assertions”。

Phase 1 写入 assertion skeleton：

```text
semantic_edges.jsonl
```

Phase 2 写入 scoped conditions 和 condition groups：

```text
conditions.jsonl
condition_groups.jsonl
condition_group_edges.jsonl
claim_condition_group_links.jsonl
```

示例：

```powershell
python .\scripts\build_re_llm.py --version KDIGO2021
python .\scripts\generate_re_quality_report.py --version KDIGO2021
```
