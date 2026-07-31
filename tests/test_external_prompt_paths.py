from pathlib import Path


def test_ner_prompt_response_layout_uses_version_scoped_output_paths():
    prompt = Path("docs/ner_csv_local_normalization_prompt.txt").read_text(encoding="utf-8")
    response_layout = prompt.split("十六、输出文件", maxsplit=1)[1]

    assert "FILE: outputs/NER/{GUIDELINE_VERSION}/claims.jsonl" in response_layout
    assert "FILE: outputs/NER/{GUIDELINE_VERSION}/mention_entity_map.jsonl" in response_layout
    assert "\n1. claims.jsonl\n" not in response_layout
    assert "\n2. mention_entity_map.jsonl\n" not in response_layout
