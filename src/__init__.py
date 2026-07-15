"""
PDF医学文档内容提取工具
"""

__version__ = "1.0.0"
__author__ = "TKDKG Team"

__all__ = [
    "PDFExtractor",
    "PDFParser",
    "ContentClassifier",
    "RelationshipBuilder"
]


def __getattr__(name):
    """Lazily expose legacy extraction classes without loading heavy PDF deps."""
    if name == "PDFExtractor":
        from src.pdf_extractor import PDFExtractor
        return PDFExtractor
    if name == "PDFParser":
        from src.pdf_parser import PDFParser
        return PDFParser
    if name == "ContentClassifier":
        from src.content_classifier import ContentClassifier
        return ContentClassifier
    if name == "RelationshipBuilder":
        from src.relationship_builder import RelationshipBuilder
        return RelationshipBuilder
    raise AttributeError(f"module 'src' has no attribute {name!r}")
