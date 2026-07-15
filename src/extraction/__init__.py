"""Guideline text extraction module."""

__all__ = ["PDFParser", "PDFExtractor", "ContentClassifier"]


def __getattr__(name):
    """Load heavy PDF dependencies only when the legacy classes are requested."""
    if name == "PDFParser":
        from .pdf_parser import PDFParser

        return PDFParser
    if name == "PDFExtractor":
        from .pdf_extractor import PDFExtractor

        return PDFExtractor
    if name == "ContentClassifier":
        from .content_classifier import ContentClassifier

        return ContentClassifier
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
