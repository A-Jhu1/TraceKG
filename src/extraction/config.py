import os
from dotenv import load_dotenv

load_dotenv()

# LLM API配置
LLM_API_KEY = os.getenv("LLM_API_KEY")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.chatanywhere.tech/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

# 关键词配置 - 针对英文医学指南优化
KEYWORDS = {
    "practice_points": [
        "Practice Point", "Practice Points",
        "PRACTICE POINT", "PRACTICE POINTS",
        "Key Practice Point", "Clinical Practice Point"
    ],
    "recommendations": [
        "We recommend", "We suggest",
        "recommend that", "suggest that",
        "should be", "is recommended"
    ],
    "rationales": [
        "RATIONALE", "Rationale",
        "Justification", "Evidence",
        "Background", "Supporting Evidence"
    ],
    "figures": [
        "Figure", "Fig", "Table",
        "图", "表", "Chart", "Diagram"
    ]
}

OUTPUT_DIR = "outputs"
EXTRACTED_IMAGES_DIR = os.path.join(OUTPUT_DIR, "extracted_images")
RESULTS_DIR = os.path.join(OUTPUT_DIR, "results")

os.makedirs(EXTRACTED_IMAGES_DIR, exist_ok=True)
os.makedirs(RESULTS_DIR, exist_ok=True)
