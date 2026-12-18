import tomllib
import unittest
from pathlib import Path

import gsheet_desktop


ROOT = Path(__file__).resolve().parent.parent


class VersionTest(unittest.TestCase):
    def test_package_and_project_versions_match(self):
        project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(gsheet_desktop.__version__, "1.0.0")
        self.assertEqual(project["version"], gsheet_desktop.__version__)
