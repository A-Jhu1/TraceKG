import json
import os
from typing import List, Dict, Any
from .pdf_parser import PDFParser
from .content_classifier import ContentClassifier
from src.relationship_builder import RelationshipBuilder
from .config import RESULTS_DIR


class PDFExtractor:
    """PDF内容提取器主类：协调整个提取流程"""

    def __init__(self, use_llm: bool = True):
        self.use_llm = use_llm
        self.classifier = ContentClassifier()
        self.relationship_builder = RelationshipBuilder(use_llm=use_llm)

    def extract(self, pdf_path: str) -> List[Dict[str, Any]]:
        """提取PDF中的结构化内容"""
        print(f"开始处理PDF: {pdf_path}")

        # 1. 解析PDF
        print("步骤1: 解析PDF...")
        parser = PDFParser(pdf_path)
        parsed_data = parser.parse()
        parser.close()

        print(f"  - 提取了 {len(parsed_data['text_blocks'])} 个文本块")
        print(f"  - 提取了 {len(parsed_data['images'])} 张图片")
        print(f"  - 提取了 {len(parsed_data['tables'])} 个表格")

        # 2. 分类内容
        print("步骤2: 分类内容...")
        all_blocks = (
            parsed_data["text_blocks"] +
            parsed_data["images"] +
            parsed_data["tables"]
        )
        classified = self.classifier.classify_blocks(all_blocks)

        print(f"  - 实践要点: {len(classified['practice_points'])} 个")
        print(f"  - 推荐意见: {len(classified['recommendations'])} 个")
        print(f"  - 推荐理由: {len(classified['rationales'])} 个")
        print(f"  - 图表: {len(classified['figures'])} 个")
        print(f"  - 未分类: {len(classified['unclassified'])} 个")

        # 3. 按病例分组
        print("步骤3: 按病例分组...")
        cases = self.classifier.group_by_case(classified)
        print(f"  - 识别出 {len(cases)} 个病例")

        # 4. 建立关系
        print("步骤4: 建立内容关系...")
        for i, case in enumerate(cases):
            print(f"  - 处理病例 {i+1}/{len(cases)}: {case['case_id']}")
            case["relationships"] = self.relationship_builder.build_relationships(case)

        print("提取完成!")
        return cases

    def save_results(self, cases: List[Dict[str, Any]], output_filename: str):
        """保存提取结果为JSON文件"""
        output_path = os.path.join(RESULTS_DIR, output_filename)

        # 转换为可序列化的格式
        serializable_cases = self._make_serializable(cases)

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(serializable_cases, f, ensure_ascii=False, indent=2)

        print(f"结果已保存到: {output_path}")
        return output_path

    def _make_serializable(self, cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """将提取结果转换为可JSON序列化的格式"""
        serializable = []

        for case in cases:
            serializable_case = {
                "case_id": case["case_id"],
                "case_title": case["case_title"],
                "practice_points": self._serialize_blocks(case["practice_points"]),
                "recommendations": self._serialize_blocks(case["recommendations"]),
                "rationales": self._serialize_blocks(case["rationales"]),
                "figures": self._serialize_blocks(case["figures"]),
                "relationships": case["relationships"]
            }
            serializable.append(serializable_case)

        return serializable

    def _serialize_blocks(self, blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """序列化内容块"""
        serialized = []
        for block in blocks:
            serialized_block = {
                "content": self._serialize_content(block.get("content")),
                "page": block.get("page"),
                "bbox": block.get("bbox"),
                "block_type": block.get("block_type")
            }

            # 如果是图片，添加图片路径
            if block.get("block_type") == "image":
                serialized_block["image_path"] = block.get("image_path")

            serialized.append(serialized_block)

        return serialized

    def _serialize_content(self, content: Any) -> Any:
        """序列化内容（处理表格等特殊类型）"""
        if isinstance(content, list):
            # 表格数据
            return content
        elif isinstance(content, str):
            return content
        else:
            return str(content)

    def generate_html_report(self, cases: List[Dict[str, Any]], output_filename: str):
        """生成可视化HTML报告"""
        output_path = os.path.join(RESULTS_DIR, output_filename)

        html_content = self._build_html(cases)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        print(f"HTML报告已生成: {output_path}")
        return output_path

    def _build_html(self, cases: List[Dict[str, Any]]) -> str:
        """构建HTML内容"""
        html = """
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>PDF提取结果报告</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; background-color: #f5f5f5; }
        .case { background: white; margin: 20px 0; padding: 20px; border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
        .case-title { font-size: 24px; font-weight: bold; color: #333; margin-bottom: 20px; border-bottom: 2px solid #4CAF50; padding-bottom: 10px; }
        .section { margin: 15px 0; }
        .section-title { font-size: 18px; font-weight: bold; color: #4CAF50; margin-bottom: 10px; }
        .content-block { background: #f9f9f9; padding: 10px; margin: 5px 0; border-left: 3px solid #4CAF50; }
        .meta { color: #666; font-size: 12px; margin-top: 5px; }
        .relationships { background: #e3f2fd; padding: 10px; margin-top: 10px; border-radius: 4px; }
        img { max-width: 100%; height: auto; margin: 10px 0; }
    </style>
</head>
<body>
    <h1>PDF内容提取结果报告</h1>
"""

        for case in cases:
            html += f"""
    <div class="case">
        <div class="case-title">{case['case_id']}: {case['case_title']}</div>
"""

            # 实践要点
            if case['practice_points']:
                html += '<div class="section"><div class="section-title">实践要点</div>'
                for block in case['practice_points']:
                    content = block.get('content', '')
                    if isinstance(content, str):
                        html += f'<div class="content-block">{content}<div class="meta">页码: {block.get("page")}</div></div>'
                html += '</div>'

            # 推荐意见
            if case['recommendations']:
                html += '<div class="section"><div class="section-title">推荐意见</div>'
                for block in case['recommendations']:
                    content = block.get('content', '')
                    if isinstance(content, str):
                        html += f'<div class="content-block">{content}<div class="meta">页码: {block.get("page")}</div></div>'
                html += '</div>'

            # 推荐理由
            if case['rationales']:
                html += '<div class="section"><div class="section-title">推荐理由</div>'
                for block in case['rationales']:
                    content = block.get('content', '')
                    if isinstance(content, str):
                        html += f'<div class="content-block">{content}<div class="meta">页码: {block.get("page")}</div></div>'
                html += '</div>'

            # 图表
            if case['figures']:
                html += '<div class="section"><div class="section-title">相关图表</div>'
                for block in case['figures']:
                    if block.get('block_type') == 'image' and block.get('image_path'):
                        html += f'<img src="../{block["image_path"]}" alt="图表"><div class="meta">页码: {block.get("page")}</div>'
                html += '</div>'

            # 关系
            html += '<div class="relationships"><strong>内容关系:</strong><br>'
            for rel_type, rel_list in case['relationships'].items():
                if rel_list:
                    html += f'{rel_type}: {rel_list}<br>'
            html += '</div>'

            html += '</div>'

        html += """
</body>
</html>
"""
        return html
