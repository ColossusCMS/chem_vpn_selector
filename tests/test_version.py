import tomllib
import unittest
from pathlib import Path

import gsheet_desktop
from gsheet_desktop.version import VersionResult, VersionStatus, is_newer, latest_from_rows, parse_version


ROOT = Path(__file__).resolve().parent.parent


class VersionTest(unittest.TestCase):
    def test_package_and_project_versions_match(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertIsNotNone(parse_version(gsheet_desktop.__version__))
        self.assertEqual(project["version"], gsheet_desktop.__version__)

    def test_numeric_parts(self):
        for text, parts in [("2", (2,)), ("  v1.0.0 ", (1,)), ("V1.10", (1, 10)),
                            ("0.0", (0,)), ("1.0.1.0", (1, 0, 1))]:
            self.assertEqual(parse_version(text).numbers, parts)

    def test_invalid_version_never_triggers_update(self):
        for text in ("", " ", "vv2", "v 2", "v", "a2", "-2", "1..0", "2.", ".2",
                     "1. 2", "3e4", "2+1", "9" * 5000, "1.0.0-beta.1.2", "1.0.0-",
                     "1.0.0beta1", "1.0.0-preview", "1.0.0-beta.x", "1-rc.", "1-alpha.-1",
                     "1-beta1", "1-beta.1+build", "1-beta." + "9" * 5000):
            with self.subTest(text=text[:12]):
                self.assertIsNone(parse_version(text))
                self.assertFalse(is_newer(text, "1"))
                self.assertFalse(is_newer("2", text))

    def test_prerelease_order(self):
        ordered = ["1-alpha", "1-alpha.10", "1-beta", "1.0.0-beta.1", "1.0.0-beta.2",
                   "1-beta.10", "1-rc", "1.0.0-rc.1", "1.0.0-RC.2", "1.0.0",
                   "1.0.1-beta.1", "1.0.1"]
        for index, higher in enumerate(ordered):
            for lower in ordered[:index]:
                with self.subTest(lower=lower, higher=higher):
                    self.assertLess(parse_version(lower), parse_version(higher))
                    self.assertTrue(is_newer(higher, lower))
                    self.assertFalse(is_newer(lower, higher))

    def test_prerelease_equivalence_and_display(self):
        for a, b in (("1.0-beta.1", "1.0.0-beta.1"), ("1.0.0-beta", "v1-BETA.0"),
                     ("  V1.0.0-RC.2  ", "1-rc.02"), ("1-Alpha", "1.0-alpha.0")):
            self.assertEqual(parse_version(a), parse_version(b))
            self.assertFalse(is_newer(a, b))
            self.assertFalse(is_newer(b, a))
        self.assertEqual(VersionResult.compare(" V1.0.0-Beta.2 ", "1-beta.1"),
                         VersionResult(VersionStatus.NEW, "1.0.0-Beta.2"))

    def test_beta_and_release_update_results(self):
        beta = "1.0.0-beta.1"
        for value in (beta, "0.9.9", "1.0.0-alpha.3"):
            self.assertEqual(VersionResult.compare(value, beta).status, VersionStatus.CURRENT)
        for value in ("1.0.0-beta.2", "1.0.0", "1.0.1"):
            self.assertEqual(VersionResult.compare(value, beta), VersionResult(VersionStatus.NEW, value))
        self.assertEqual(VersionResult.compare("1.0.0-beta.9", "1.0.0").status, VersionStatus.CURRENT)

    def test_numeric_comparison_and_zero_padding(self):
        self.assertTrue(is_newer("1.10.0", "1.9.0"))
        self.assertTrue(is_newer(" V2 ", "v1.999"))
        self.assertTrue(is_newer("1.0.1", "1"))
        for latest, current in [("1.0", "1.0.0"), ("1.0.0", "1"), ("1", "1"),
                                ("v1.01.0", "1.1"), ("1.9", "1.10"), ("1", "1.0.1")]:
            self.assertFalse(is_newer(latest, current))

    def test_first_matching_row_with_or_without_header(self):
        rows = [[], ["항목", "값"], ["다른 항목"], [" 현재버전 ", " v1.2 "], ["현재버전", "2"]]
        self.assertEqual(latest_from_rows(rows), "v1.2")
        self.assertEqual(latest_from_rows([["현재버전", "1"]]), "1")

    def test_key_ignores_whitespace_only(self):
        for key in ("현재 버전", " 현재  버전 ", "현\t재\n버\u3000전"):
            with self.subTest(key=key):
                self.assertEqual(latest_from_rows([[key, " 1.2 "], ["현재버전", "3"]]), "1.2")
        self.assertIsNone(latest_from_rows([["현재버전:", "1.2"]]))

    def test_missing_or_blank_value(self):
        for rows in ([], [[]], [["기타", "1"]], [["현재버전"]], [["현재버전", "  "]],
                     [["현재버전"], ["현재버전", "2"]]):
            self.assertIsNone(latest_from_rows(rows))
