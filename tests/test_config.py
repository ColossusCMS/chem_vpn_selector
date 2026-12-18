import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gsheet_desktop.config import Config, ConfigError, ConfigMissing, config_path, load_config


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
    def test_app_tab_default_and_override(self):
        self.assertEqual(load_config(self.write(FULL)).app_tab, "데스크탑 앱")
        data = {**FULL, "tabs": {"app": "버전 정보"}}
        self.assertEqual(load_config(self.write(data)).app_tab, "버전 정보")
    def test_invalid_app_tab(self):
        for bad in ("", "  ", None, 42):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                load_config(self.write({**FULL, "tabs": {"app": bad}}))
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
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = root / "설정 폴더"
        self.home.mkdir()
        self.exe = root / "프로그램" / "gsheet-desktop.exe"
        self.exe.parent.mkdir()
        self.enterContext(mock.patch.dict(os.environ, {"GSHEET_DESKTOP_HOME": str(self.home)}))
        os.environ.pop("GSHEET_DESKTOP_CONFIG", None)
        self.enterContext(mock.patch.object(sys, "frozen", True, create=True))
        self.enterContext(mock.patch.object(sys, "executable", str(self.exe)))
        self.enterContext(mock.patch.object(sys, "platform", "win32"))

    def test_environment_variable_overrides(self):
        other = self.home / "other.json"
        os.environ["GSHEET_DESKTOP_CONFIG"] = str(other)
        self.assertEqual(config_path(), other)

    def test_windows_exe(self):
        self.assertEqual(config_path(), self.exe.parent / "config.json")

    def test_macos_beside_app_bundle(self):
        sys.platform = "darwin"
        sys.executable = "/Applications/Foo.app/Contents/MacOS/gsheet-desktop"
        self.assertEqual(config_path(), Path("/Applications/config.json"))

    def test_source_run_uses_project_root(self):
        import gsheet_desktop
        sys.frozen = False
        root = Path(gsheet_desktop.__file__).resolve().parent.parent
        self.assertEqual(config_path(), root / "config.json")

    def test_settings_folder_copy_is_ignored_and_preserved(self):
        old = self.home / "config.json"
        original = json.dumps(FULL)
        old.write_text(original, encoding="utf-8")
        with self.assertRaises(ConfigMissing):
            load_config(config_path())
        self.assertEqual(old.read_text(encoding="utf-8"), original)
        self.assertFalse((self.exe.parent / "config.json").exists())
