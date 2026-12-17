import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gsheet_desktop.config import Config, ConfigError, config_path, load_config


FULL = {"spreadsheet_id": "sid", "client_id": "cid", "client_secret": "sec",
        "tabs": {"board": "현황", "roster": "명단2", "alerts": "알림2"}}

class LoadConfigTest(unittest.TestCase):       # setUp: self.dir = 임시 폴더, write(data)로 config.json 작성
    def setUp(self):
        # 사용자의 설정 파일과 섞이지 않게 매번 새 임시 폴더를 쓴다.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, data):
        path = self.dir / "config.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_reads_all_values(self):
        self.assertEqual(load_config(self.write(FULL)), Config("sid", "cid", "sec", "현황", "명단2", "알림2"))
    def test_tabs_default(self):
        data = {k: v for k, v in FULL.items() if k != "tabs"}
        self.assertEqual(load_config(self.write(data)), Config("sid", "cid", "sec", "시트1", "명단", "알림"))
    def test_partial_tabs(self):
        cfg = load_config(self.write({**FULL, "tabs": {"board": "현황"}}))
        self.assertEqual((cfg.board_tab, cfg.roster_tab, cfg.alerts_tab), ("현황", "명단", "알림"))
    def test_missing_file(self):
        path = self.dir / "config.json"
        with self.assertRaises(ConfigError) as cm:
            load_config(path)
        self.assertEqual(str(cm.exception), f"config.json을 찾을 수 없습니다: {path}")
    def test_not_json(self):
        path = self.dir / "config.json"; path.write_text("{ 깨진", encoding="utf-8")
        with self.assertRaises(ConfigError) as cm:
            load_config(path)
        self.assertEqual(str(cm.exception), f"config.json을 읽을 수 없습니다: {path}")
    def test_missing_or_empty_required_value(self):
        for key in ("spreadsheet_id", "client_id", "client_secret"):
            for bad in ({k: v for k, v in FULL.items() if k != key}, {**FULL, key: ""}):
                with self.assertRaises(ConfigError) as cm:
                    load_config(self.write(bad))
                self.assertEqual(str(cm.exception), f"config.json에 {key} 값이 없습니다")

class ConfigPathTest(unittest.TestCase):
    def test_source_run_uses_project_root(self):
        import gsheet_desktop
        with mock.patch.dict(os.environ):
            os.environ.pop("GSHEET_DESKTOP_CONFIG", None)
            self.assertEqual(config_path(), Path(gsheet_desktop.__file__).resolve().parent.parent / "config.json")
    def test_environment_variable_overrides(self):
        with mock.patch.dict(os.environ, {"GSHEET_DESKTOP_CONFIG": r"C:\Temp\other.json"}):
            self.assertEqual(config_path(), Path(r"C:\Temp\other.json"))
