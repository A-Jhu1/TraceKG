import unittest
from pathlib import Path

from src.kg.version_paths import default_output_dir, resolve_optional_dir


class VersionPathTests(unittest.TestCase):
    def test_default_output_dir_uses_versioned_stage_directory(self):
        self.assertEqual(default_output_dir("NER", "KDIGO2021"), Path("outputs/NER/KDIGO2021"))
        self.assertEqual(default_output_dir("RE", "KDIGO2021"), Path("outputs/RE/KDIGO2021"))
        self.assertEqual(default_output_dir("KG", "KDIGO2021"), Path("outputs/KG/KDIGO2021"))
        self.assertEqual(default_output_dir("NER_review", "KDIGO2021"), Path("outputs/NER_review/KDIGO2021"))

    def test_resolve_optional_dir_prefers_explicit_path_over_version_default(self):
        self.assertEqual(resolve_optional_dir("custom/ner", "NER", "KDIGO2021"), Path("custom/ner"))
        self.assertEqual(resolve_optional_dir(None, "NER", "KDIGO2021"), Path("outputs/NER/KDIGO2021"))


if __name__ == "__main__":
    unittest.main()
