# NER 人工复核输出

`outputs/NER_review/KDIGO2025/` 用于保存实体标准化的人工审阅表、差异记录和修订辅助文件。

这里的文件是审阅证据，不是知识图谱的直接输入。正式 KG 应由 `outputs/NER/KDIGO2025/` 与 `outputs/RE/KDIGO2025/` 物化，以避免未经确认的表格修改绕过抽取流程。

历史版本的复核资产只保存在 `historical/<版本>/artifacts/NER_review/`。
