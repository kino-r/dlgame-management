"""Headless Qt integration smoke test; writes only into a project temp directory."""
import copy
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication
import app as gui
from core import empty_library, load_library, save_library

application = QApplication([])
gui.configure_font(application)
with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as folder:
    exe = Path(folder) / "Game.exe"
    exe.write_bytes(b"not a real executable")
    store = Path(folder) / "library.json"
    with patch.object(gui, "save_library", side_effect=lambda data: save_library(data, store)):
        window = gui.Window(empty_library(), auto_start=False)
        window.show()
        application.processEvents()
        window.store_game({"title": "テストゲーム", "exe": str(exe), "favorite": True})
        assert window.table.rowCount() == 1
        window.table.selectRow(0)
        assert window.play_button.isEnabled()
        assert window.exe_path.text() == str(exe)
        assert window.copy_path.isEnabled()
        assert window.table.item(0, 2).text() == exe.name
        assert window.table.item(0, 2).toolTip() == str(exe)
        window.search.setText("一致しない検索")
        assert window.table.rowCount() == 0
        assert not window.exe_path.text()
        assert not window.copy_path.isEnabled()
        assert not window.play_button.isEnabled()
        window.search.clear()
        with patch.object(gui, "auxiliary_only", return_value=True):
            window.render()
            assert window.table.rowCount() == 0
            window.show_extras.setChecked(True)
            assert window.table.rowCount() == 1
        window.show_extras.setChecked(False)
        data = copy.deepcopy(window.data)
        data["roots"] = [folder]
        window.commit(data)
        window.scan()
        for _ in range(2000):
            application.processEvents()
            if not window.worker.isRunning():
                break
            window.worker.wait(5)
        application.processEvents()
        assert not window.worker.isRunning()
        assert len(load_library(store)["games"]) == 1
        assert load_library(store)["games"][0]["title"] == "テストゲーム"
        assert all(button.isEnabled() for button in window.mutations)
        window.grab().save(str(Path(__file__).resolve().parent.parent / ".setup-temp" / "preview.png"))
        window.close()
        # First-run discovery is automatic; no button click or manual root setup.
        with patch.object(gui, "detect_nest_roots", return_value=[folder]):
            auto_window = gui.Window(empty_library())
            auto_window.show()
            application.processEvents()
            assert auto_window.worker is not None
            for _ in range(2000):
                application.processEvents()
                if not auto_window.worker.isRunning():
                    break
                auto_window.worker.wait(5)
            application.processEvents()
            assert auto_window.data["roots"] == [folder]
            assert len(auto_window.data["games"]) == 1
            assert auto_window.table.rowCount() == 1
            auto_window.close()
            # A new download is picked up on the next launch; saved edits survive.
            saved = load_library(store)
            saved["games"][0]["title"] = "名前を保持"
            save_library(saved, store)
            (Path(folder) / "NewGame.exe").write_bytes(b"never execute")
            reopened = gui.Window(load_library(store))
            reopened.show()
            application.processEvents()
            for _ in range(2000):
                application.processEvents()
                if not reopened.worker.isRunning():
                    break
                reopened.worker.wait(5)
            application.processEvents()
            assert len(reopened.data["games"]) == 2
            assert reopened.data["games"][0]["title"] == "名前を保持"
            reopened.close()
print("Qt smoke test passed: register, search, selection, background scan, save")
print("Startup smoke test passed: automatic root detection, scan, new download on restart")
