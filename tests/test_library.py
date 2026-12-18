import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from launcher.core import (discover, empty_library, launch_game, load_library,
                           merge_discovery, path_key, save_library, add_detected_roots,
                           detect_nest_roots)


class LibraryTests(unittest.TestCase):
    def test_no_fixed_fallback_without_windows_environment(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(detect_nest_roots(), [])

    def test_duplicate_install_locations_are_scanned_once(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            root = Path(folder) / "DLsiteNest" / "Library" / "Game"
            root.mkdir(parents=True)
            env = {"ProgramFiles": folder, "ProgramFiles(x86)": folder}
            with patch.dict("os.environ", env, clear=True):
                self.assertEqual(detect_nest_roots(), [str(root)])

    def test_local_appdata_nest_root(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            root = Path(folder) / "DLsiteNest" / "Library" / "Game"
            with patch.dict("os.environ", {"LOCALAPPDATA": folder}):
                self.assertNotIn(str(root), detect_nest_roots())
                root.mkdir(parents=True)
                self.assertIn(str(root), detect_nest_roots())

    def test_nest_discovery_and_nested_titles_preserve_user_choices(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            install = Path(folder)
            root = install / "DLsiteNest" / "Library" / "Game"
            exe = root / "サークル" / "作品タイトル" / "bin" / "Game.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"never execute")
            with patch.dict("os.environ", {"ProgramFiles": str(install)}):
                self.assertIn(str(root), detect_nest_roots())
            data = empty_library()
            self.assertEqual(add_detected_roots(data, [str(root)]), 1)
            self.assertEqual(add_detected_roots(data, [str(root)]), 0)
            candidates, warnings = discover(data["roots"])
            self.assertEqual(warnings, [])
            self.assertEqual(merge_discovery(data, candidates), 1)
            self.assertEqual(data["games"][0]["title"], "作品タイトル")
            data["games"][0]["title"] = "編集後"
            second = root / "別サークル" / "追加作品" / "Game.exe"
            second.parent.mkdir(parents=True)
            second.write_bytes(b"new game")
            self.assertEqual(merge_discovery(data, discover(data["roots"])[0]), 1)
            self.assertEqual(data["games"][0]["title"], "編集後")
            self.assertEqual(data["games"][1]["title"], "追加作品")
            data["roots"] = []
            self.assertEqual(add_detected_roots(data, [str(root)]), 0)
            self.assertEqual(data["roots"], [])

    def test_scan_merge_preserves_edits_ignores_removed_and_never_changes_game(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            root = Path(folder)
            game = root / "ゲーム 日本語"
            game.mkdir()
            exe = game / "Game.exe"
            exe.write_bytes(b"test fixture, never executed")
            helper = game / "uninstall.exe"
            helper.write_bytes(b"helper")
            digest = hashlib.sha256(exe.read_bytes()).hexdigest()
            candidates, warnings = discover([str(root), str(game)])
            self.assertEqual(candidates, [str(exe)])
            self.assertEqual(warnings, [])
            data = empty_library()
            self.assertEqual(merge_discovery(data, candidates), 1)
            data["games"][0].update(title="手動で編集", favorite=True)
            self.assertEqual(merge_discovery(data, candidates), 0)
            self.assertEqual(data["games"][0]["title"], "手動で編集")
            self.assertTrue(data["games"][0]["favorite"])
            store = root / "data" / "library.json"
            save_library(data, store)
            self.assertEqual(load_library(store), data)
            data["games"] = []
            data["ignored"] = [str(exe)]
            self.assertEqual(merge_discovery(data, candidates), 0)
            self.assertEqual(hashlib.sha256(exe.read_bytes()).hexdigest(), digest)
            self.assertEqual(sorted(p.name for p in game.iterdir()), ["Game.exe", "uninstall.exe"])

    def test_missing_root_and_invalid_storage(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            missing = Path(folder) / "missing"
            candidates, warnings = discover([str(missing)])
            self.assertEqual(candidates, [])
            self.assertEqual(len(warnings), 1)
            self.assertEqual(load_library(missing), empty_library())
            broken = Path(folder) / "broken.json"
            broken.write_text('{"version": 9}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_library(broken)
            self.assertEqual(broken.read_text(), '{"version": 9}')

    def test_launch_uses_game_directory_without_shell(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
            exe = Path(folder) / "Game.exe"
            exe.write_bytes(b"never execute")
            with patch("launcher.core.subprocess.Popen") as popen:
                launch_game({"exe": str(exe)})
                popen.assert_called_once_with([str(exe)], cwd=str(exe.parent), shell=False)
            with self.assertRaises(ValueError):
                launch_game({"exe": str(Path(folder) / "absent.exe")})


if __name__ == "__main__":
    unittest.main()
