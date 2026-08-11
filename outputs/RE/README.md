# RE 输出

关系抽取活动输出固定写入 `outputs/RE/KDIGO2025/`：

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

抽取分为两阶段：第一阶段生成 Assertion 骨架与语义边；第二阶段生成条件、条件组及其明确的 Assertion 作用域。

Condition scope is assertion-scoped（条件作用域位于 Assertion 层）。权威条件作用域是 `condition_groups.applies_to_assertion_ids`。

`claim_condition_group_links.jsonl is not the authoritative condition scope source`：该文件仅用于导航和审计，不能推断某个条件适用于同一 Claim 的全部 Assertion。

```text
Claim --HAS_ASSERTION--> ClaimAssertion
ClaimAssertion --LIMITED_BY--> ConditionGroup
ConditionGroup --HAS_MEMBER--> Condition
ConditionGroup --HAS_SUBGROUP--> ConditionGroup
```

```powershell
python scripts\build_re_llm.py
python scripts\generate_re_quality_report.py
```

历史 RE 结果只保存在 `historical/<版本>/artifacts/RE/`。
