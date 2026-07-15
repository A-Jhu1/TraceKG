import re
from typing import List, Dict, Any
from src.config import KEYWORDS


class ContentClassifier:
    """内容分类器：识别实践要点、推荐意见、推荐理由、图表"""

    def __init__(self):
        self.keywords = KEYWORDS

    def classify_blocks(self, blocks: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """对所有内容块进行分类"""
        classified = {
            "practice_points": [],
            "recommendations": [],
            "rationales": [],
            "figures": [],
            "unclassified": []
        }

        for block in blocks:
            category = self._classify_single_block(block)
            classified[category].append(block)

        return classified

    def _classify_single_block(self, block: Dict[str, Any]) -> str:
        """对单个内容块进行分类"""
        content = block.get("content", "")
        block_type = block.get("block_type", "")

        # 图片和表格直接归类为figures
        if block_type in ["image", "table"]:
            return "figures"

        # 文本块通过关键词匹配
        if isinstance(content, str):
            # 过滤掉标题块（通常很短且只包含标题）
            if self._is_title_only(content):
                return "unclassified"

            # 检查实践要点（必须包含完整的Practice Point标记）
            if self._contains_keywords(content, self.keywords["practice_points"]):
                return "practice_points"

            # 检查推荐意见（必须包含We recommend/suggest等）
            if self._contains_keywords(content, self.keywords["recommendations"]):
                # 确保不是单独的RATIONALE标题
                if not content.strip().upper() == "RATIONALE":
                    return "recommendations"

            # 检查推荐理由
            if self._contains_keywords(content, self.keywords["rationales"]):
                # 如果只是"RATIONALE"标题，跳过
                if len(content.strip()) < 50:
                    return "unclassified"
                return "rationales"

            # 检查图表标题
            if self._contains_keywords(content, self.keywords["figures"]):
                return "figures"

        return "unclassified"

    def _is_title_only(self, text: str) -> bool:
        """判断是否只是标题块"""
        text = text.strip()
        # 标题通常很短，全大写，或者只有一行
        if len(text) < 30 and (text.isupper() or '\n' not in text):
            # 常见的标题词
            title_words = ["INTRODUCTION", "BACKGROUND", "METHODS", "RESULTS",
                          "DISCUSSION", "CONCLUSION", "ABSTRACT", "SUMMARY"]
            if any(word in text.upper() for word in title_words):
                return True
        return False

    def _contains_keywords(self, text: str, keywords: List[str]) -> bool:
        """检查文本是否包含关键词"""
        text_lower = text.lower()
        for keyword in keywords:
            if keyword.lower() in text_lower:
                return True
        return False

    def group_by_case(self, classified: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        """将分类后的内容按病例分组"""
        cases = []

        # 简单策略：基于推荐意见进行分组
        recommendations = classified.get("recommendations", [])

        if not recommendations:
            # 如果没有推荐意见，返回空列表
            return cases

        # 为每个推荐意见创建一个case
        for i, rec in enumerate(recommendations):
            case_id = f"case_{i+1}"
            case = {
                "case_id": case_id,
                "case_title": self._extract_title(rec["content"]),
                "practice_points": [],
                "recommendations": [rec],
                "rationales": [],
                "figures": [],
                "relationships": {}
            }

            # 查找相关的实践要点（同一页或相邻页）
            for pp in classified.get("practice_points", []):
                if self._is_related(rec, pp):
                    case["practice_points"].append(pp)

            # 查找相关的推荐理由（同一页或相邻页）
            for rat in classified.get("rationales", []):
                if self._is_related(rec, rat):
                    case["rationales"].append(rat)

            # 查找相关的图表（同一页或相邻页）
            for fig in classified.get("figures", []):
                if self._is_related(rec, fig):
                    case["figures"].append(fig)

            cases.append(case)

        return cases

    def _is_related(self, block1: Dict[str, Any], block2: Dict[str, Any]) -> bool:
        """判断两个块是否相关（基于页面位置）"""
        page1 = block1.get("page", 0)
        page2 = block2.get("page", 0)

        # 同一页或相邻页
        return abs(page1 - page2) <= 1

    def _extract_title(self, text: str) -> str:
        """从推荐意见中提取标题"""
        # 提取第一句话作为标题
        lines = text.split("\n")
        for line in lines:
            line = line.strip()
            if len(line) > 10:  # 跳过太短的行
                # 截取前100个字符
                return line[:100] if len(line) > 100 else line

        # 如果没有找到合适的标题，返回前50个字符
        return text[:50].replace("\n", " ")
