from typing import List, Dict, Any, Tuple
from openai import OpenAI
from src.config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL


class RelationshipBuilder:
    """关系构建器：建立内容块之间的关系"""

    def __init__(self, use_llm: bool = True):
        self.use_llm = use_llm
        if use_llm and LLM_API_KEY:
            self.client = OpenAI(
                api_key=LLM_API_KEY,
                base_url=LLM_BASE_URL
            )
            self.model = LLM_MODEL
        else:
            self.client = None
            self.model = None

    def build_relationships(self, case: Dict[str, Any]) -> Dict[str, List[List[int]]]:
        """为单个case建立内容块之间的关系"""
        relationships = {
            "practice_to_recommendation": [],
            "recommendation_to_rationale": [],
            "recommendation_to_figure": [],
            "rationale_to_figure": []
        }

        # 空间关系分析
        spatial_rels = self._spatial_analysis(case)
        relationships = self._merge_relationships(relationships, spatial_rels)

        # 语义关系分析（使用LLM）
        if self.use_llm and self.client:
            semantic_rels = self._semantic_analysis(case)
            relationships = self._merge_relationships(relationships, semantic_rels)

        return relationships

    def _spatial_analysis(self, case: Dict[str, Any]) -> Dict[str, List[List[int]]]:
        """基于空间位置分析内容块关系"""
        relationships = {
            "practice_to_recommendation": [],
            "recommendation_to_rationale": [],
            "recommendation_to_figure": [],
            "rationale_to_figure": []
        }

        practice_points = case.get("practice_points", [])
        recommendations = case.get("recommendations", [])
        rationales = case.get("rationales", [])
        figures = case.get("figures", [])

        # 实践要点 -> 推荐意见（基于页面和垂直距离）
        for i, pp in enumerate(practice_points):
            for j, rec in enumerate(recommendations):
                if self._is_spatially_related(pp, rec):
                    relationships["practice_to_recommendation"].append([i, j])

        # 推荐意见 -> 推荐理由
        for i, rec in enumerate(recommendations):
            for j, rat in enumerate(rationales):
                if self._is_spatially_related(rec, rat):
                    relationships["recommendation_to_rationale"].append([i, j])

        # 推荐意见 -> 图表
        for i, rec in enumerate(recommendations):
            for j, fig in enumerate(figures):
                if self._is_spatially_related(rec, fig):
                    relationships["recommendation_to_figure"].append([i, j])

        # 推荐理由 -> 图表
        for i, rat in enumerate(rationales):
            for j, fig in enumerate(figures):
                if self._is_spatially_related(rat, fig):
                    relationships["rationale_to_figure"].append([i, j])

        return relationships

    def _is_spatially_related(self, block1: Dict[str, Any], block2: Dict[str, Any]) -> bool:
        """判断两个内容块是否在空间上相关"""
        # 同一页面
        if block1["page"] == block2["page"]:
            bbox1 = block1["bbox"]
            bbox2 = block2["bbox"]

            # 计算垂直距离
            vertical_distance = abs(bbox1[1] - bbox2[1])

            # 如果垂直距离小于200像素，认为相关
            if vertical_distance < 200:
                return True

        # 相邻页面
        if abs(block1["page"] - block2["page"]) == 1:
            return True

        return False

    def _semantic_analysis(self, case: Dict[str, Any]) -> Dict[str, List[List[int]]]:
        """使用LLM进行语义关系分析"""
        relationships = {
            "practice_to_recommendation": [],
            "recommendation_to_rationale": [],
            "recommendation_to_figure": [],
            "rationale_to_figure": []
        }

        try:
            # 构建提示词
            prompt = self._build_semantic_prompt(case)

            # 调用OpenAI兼容API（ChatAnywhere）
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                max_tokens=2000,
                temperature=0.7
            )

            # 解析响应
            response_text = response.choices[0].message.content
            semantic_rels = self._parse_semantic_response(response_text)
            relationships = self._merge_relationships(relationships, semantic_rels)

        except Exception as e:
            print(f"语义分析失败: {e}")

        return relationships

    def _build_semantic_prompt(self, case: Dict[str, Any]) -> str:
        """构建语义分析的提示词"""
        prompt = "请分析以下医学文档内容块之间的关系，返回JSON格式的关系索引。\n\n"

        # 添加实践要点
        prompt += "实践要点:\n"
        for i, pp in enumerate(case.get("practice_points", [])):
            content = pp.get("content", "")
            if isinstance(content, str):
                prompt += f"[{i}] {content[:200]}\n"

        # 添加推荐意见
        prompt += "\n推荐意见:\n"
        for i, rec in enumerate(case.get("recommendations", [])):
            content = rec.get("content", "")
            if isinstance(content, str):
                prompt += f"[{i}] {content[:200]}\n"

        # 添加推荐理由
        prompt += "\n推荐理由:\n"
        for i, rat in enumerate(case.get("rationales", [])):
            content = rat.get("content", "")
            if isinstance(content, str):
                prompt += f"[{i}] {content[:200]}\n"

        prompt += "\n请返回JSON格式，例如: {\"practice_to_recommendation\": [[0, 0]], \"recommendation_to_rationale\": [[0, 0]]}"

        return prompt

    def _parse_semantic_response(self, response: str) -> Dict[str, List[List[int]]]:
        """解析LLM返回的语义关系"""
        import json
        import re

        # 尝试提取JSON
        json_match = re.search(r'\{.*\}', response, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass

        return {
            "practice_to_recommendation": [],
            "recommendation_to_rationale": [],
            "recommendation_to_figure": [],
            "rationale_to_figure": []
        }

    def _merge_relationships(self, rel1: Dict, rel2: Dict) -> Dict:
        """合并两个关系字典，去重"""
        merged = {}
        for key in rel1.keys():
            combined = rel1.get(key, []) + rel2.get(key, [])
            # 去重
            unique = []
            for item in combined:
                if item not in unique:
                    unique.append(item)
            merged[key] = unique
        return merged
