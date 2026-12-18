import unittest
from pathlib import Path

from core import new_game, path_key
from nest import auxiliary_only, grouped, work_folder


class NestTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path.cwd() / "DLsiteNest/Library/Game/Circle/Title"
        self.games = [new_game(self.folder / name) for name in
                      ("Game.exe", "Title/Game.exe", "English/Game.exe")]

    def test_no_guess(self):
        self.assertEqual(list(grouped(self.games, {})), [(self.games, None)])

    def test_standalone_dlc_and_mixed_games_stay_visible(self):
        folder = self.folder.with_name("Special DLC")
        tools = [new_game(folder / name) for name in ("Config.exe", "DLC1_for_v1.exe")]
        self.assertTrue(auxiliary_only(tools))
        self.assertFalse(auxiliary_only(tools + [new_game(folder / "Game.exe")]))
        self.assertFalse(auxiliary_only(self.games))

    def test_update_and_support_files(self):
        folder = self.folder.with_name("追加パック")
        for name in ("Title Update Ver.2.exe", "Titleアップデートパッチ.exe",
                     "ゲームが起動しない方へ/nwjs/Game.exe", "DLCインストーラー.exe"):
            self.assertTrue(auxiliary_only([new_game(folder / name)]), name)

    def test_nest_overrides_manual(self):
        self.games[0]["manual_target"] = True
        self.assertEqual(next(grouped(self.games, {}))[1], self.games[0])
        choices = {path_key(self.folder): path_key(self.games[2]["exe"])}
        self.assertEqual(next(grouped(self.games, choices))[1], self.games[2])
        self.assertIsNone(next(grouped(self.games[:2], choices))[1])

    def test_separate_folders(self):
        self.games.append(new_game(self.folder.parents[1] / "Other/Title/Game.exe"))
        self.games.append(new_game("Game.exe"))
        self.assertIsNone(work_folder("Game.exe"))
        self.assertEqual(len(list(grouped(self.games, {}))), 3)
