import copy
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QInputDialog,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget, QAbstractItemView,
)

from nest import auxiliary_only, grouped, saved_paths, work_folder
from core import (DATA, discover, launch_game, load_library, merge_discovery,
                  new_game, path_key, save_library, detect_nest_roots, add_detected_roots)


class ScanThread(QThread):
    completed = Signal(object, object)
    failed = Signal(str)

    def __init__(self, roots, parent):
        super().__init__(parent)
        self.roots = list(roots)

    def run(self):
        try:
            result, warnings = discover(self.roots, self.isInterruptionRequested)
            self.completed.emit(result, warnings)
        except Exception as exc:
            self.failed.emit(str(exc))


class GameDialog(QDialog):
    def __init__(self, parent, game=None):
        super().__init__(parent)
        self.setWindowTitle("ゲームの登録" if game is None else "登録を編集")
        self.resize(650, 160)
        layout = QFormLayout(self)
        self.title_edit = QLineEdit(game["title"] if game else "")
        self.exe_edit = QLineEdit(game["exe"] if game else "")
        row = QHBoxLayout()
        row.addWidget(self.exe_edit)
        self.browse_button = QPushButton("参照…")
        self.browse_button.clicked.connect(self.browse)
        row.addWidget(self.browse_button)
        layout.addRow("ゲーム名", self.title_edit)
        layout.addRow("起動ファイル", row)
        self.favorite = QCheckBox("お気に入り")
        self.favorite.setChecked(game.get("favorite", False) if game else False)
        layout.addRow(self.favorite)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "起動するexeを選択", "", "実行ファイル (*.exe)")
        if path:
            self.exe_edit.setText(path)
            if not self.title_edit.text().strip():
                self.title_edit.setText(Path(path).parent.name)

    def validate(self):
        exe = Path(self.exe_edit.text().strip())
        if not self.title_edit.text().strip() or exe.suffix.lower() != ".exe" or not exe.is_file():
            QMessageBox.warning(self, "登録できません", "ゲーム名と、存在するexeファイルを指定してください。")
            return
        self.accept()

    def values(self):
        return {"title": self.title_edit.text().strip(),
                "exe": str(Path(self.exe_edit.text().strip()).absolute()),
                "favorite": self.favorite.isChecked()}


class RootsDialog(QDialog):
    def __init__(self, parent, roots):
        super().__init__(parent)
        self.setWindowTitle("ゲームの保存先フォルダ")
        self.resize(700, 300)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Nestでゲームを保存しているフォルダを追加してください。\nサブフォルダも読み取ります。ゲーム本体には書き込みません。"))
        self.list = QListWidget()
        self.list.addItems(roots)
        layout.addWidget(self.list)
        row = QHBoxLayout()
        add = QPushButton("フォルダを追加…")
        add.clicked.connect(self.add)
        remove = QPushButton("選択した保存先を解除")
        remove.clicked.connect(lambda: self.list.takeItem(self.list.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        layout.addLayout(row)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def add(self):
        path = QFileDialog.getExistingDirectory(self, "ゲームの保存先を選択")
        if path and path_key(path) not in {path_key(p) for p in self.values()}:
            self.list.addItem(path)

    def values(self):
        return [self.list.item(i).text() for i in range(self.list.count())]


class Window(QMainWindow):
    def __init__(self, data, auto_start=True):
        super().__init__()
        self.data = data
        self.choices = saved_paths()
        self.groups = {}
        self.worker = None
        self.setWindowTitle("オフライン ゲームライブラリ")
        self.resize(1100, 700)
        widget = QWidget()
        widget.setObjectName("library")
        widget.setStyleSheet("""
            #library { background: #ffffff; }
            QLabel, QCheckBox, QPushButton, QLineEdit, QTableWidget {
                color: #1a1a1a; font-size: 16px;
            }
            QLabel#heading { font-size: 25px; font-weight: bold; }
            QLabel#count { color: #415673; }
            QPushButton, QLineEdit {
                background: white; border: 1px solid #afbed1;
                border-radius: 7px; padding: 8px 13px;
            }
            QLineEdit { font-size: 16px; placeholder-text-color: #596b80; }
            QPushButton { color: #0031d8; border-color: #0031d8; min-height: 24px; }
            QPushButton:hover { background: #e6efff; text-decoration: underline; }
            QPushButton:focus, QLineEdit:focus { border: 3px solid #1a1a1a; padding: 6px 11px; }
            QCheckBox:focus { background: #fff099; }
            QTableWidget:focus { border: 2px solid #1a1a1a; }
            QPushButton:pressed { background: #cbdffa; }
            QPushButton:disabled { color: #607087; background: #e1e7ef; }
            QPushButton#play { font-size: 17px; font-weight: bold; min-width: 155px; }
            QPushButton#play:enabled { background: #0031d8; color: white; border-color: #0031d8; }
            QPushButton#play:hover:enabled { background: #11489f; }
            QPushButton#play:focus { border-color: #ffdc00; }
            QTableWidget {
                background: white; alternate-background-color: #f4f7fc;
                border: 1px solid #c8d4e4; font-size: 16px;
                selection-background-color: #d4e6ff; selection-color: #092d61;
            }
            QTableWidget::item { padding: 0 8px; }
            QTableWidget::item:selected { background: #d4e6ff; color: #092d61; }
            QHeaderView::section {
                border: none; background: #e3ebf6; color: #344966;
                font-size: 14px; font-weight: bold; padding: 9px;
            }
        """)
        self.setCentralWidget(widget)
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(16)
        toolbar = QHBoxLayout()
        heading = QLabel("ゲームライブラリ")
        heading.setObjectName("heading")
        toolbar.addWidget(heading)
        toolbar.addStretch()
        layout.addLayout(toolbar)
        row = QHBoxLayout()
        row.setSpacing(18)
        self.search = QLineEdit()
        search_label = QLabel("ゲームを検索")
        search_label.setBuddy(self.search)
        row.addWidget(search_label)
        self.search.setAccessibleDescription("ゲーム名または起動ファイルのパスで検索できます。")
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("ゲーム名・ファイルの場所で検索")
        self.search.textChanged.connect(self.render)
        row.addWidget(self.search, 1)
        self.favorite_only = QCheckBox("お気に入りのみ")
        self.favorite_only.toggled.connect(self.render)
        row.addWidget(self.favorite_only)
        self.show_extras = QCheckBox("DLC・補助ファイルも表示")
        self.show_extras.setToolTip("追加パックや更新パッチ、設定ツールなどと判定した作品を含めます。")
        self.show_extras.toggled.connect(self.render)
        row.addWidget(self.show_extras)
        self.count = QLabel()
        self.count.setObjectName("count")
        row.addWidget(self.count)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.mutations = []
        for target, label, action in [(toolbar, "保存先フォルダ…", self.roots),
                                      (toolbar, "ライブラリ更新", self.scan),
                                      (toolbar, "ゲームを登録…", self.add),
                                      (row, "登録を編集…", self.edit),
                                      (row, "登録を解除", self.remove)]:
            button = QPushButton(label)
            button.clicked.connect(action)
            target.addWidget(button)
            self.mutations.append(button)
        self.table = QTableWidget(0, 4)
        self.table.setAccessibleName("ゲーム一覧")
        self.table.setHorizontalHeaderLabels(["お気に入り", "ゲーム名", "起動ファイル", "状態"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(105)
        for col in (1, 2):
            self.table.horizontalHeaderItem(col).setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(2, 180)
        self.table.setColumnWidth(3, 145)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.verticalHeader().hide()
        self.table.itemSelectionChanged.connect(self.selection_changed)
        self.table.currentCellChanged.connect(self.selection_changed)
        self.table.doubleClicked.connect(self.play)
        layout.addWidget(self.table, 1)
        detail = QHBoxLayout()
        self.exe_path = QLineEdit()
        self.exe_path.setReadOnly(True)
        path_label = QLabel("起動ファイル")
        path_label.setBuddy(self.exe_path)
        detail.addWidget(path_label)
        detail.addWidget(self.exe_path, 1)
        self.copy_path = QPushButton("パスをコピー")
        self.copy_path.clicked.connect(self.copy_selected_path)
        detail.addWidget(self.copy_path)
        layout.addLayout(detail)
        self.message = QLabel()
        self.message.setWordWrap(True)
        row.insertWidget(0, self.message, 1)
        self.play_button = QPushButton("▶ ゲームを起動")
        self.play_button.setObjectName("play")
        self.play_button.setMinimumHeight(44)
        self.play_button.clicked.connect(self.play)
        row.addWidget(self.play_button)
        layout.addLayout(row)
        self.render()
        self.message.setText("ゲームをダブルクリックすると起動できます。" if data["games"]
                             else "「保存先フォルダ…」からゲームの場所を指定してください。")
        if auto_start:
            QTimer.singleShot(0, self.startup)

    def startup(self):
        data = copy.deepcopy(self.data)
        add_detected_roots(data, detect_nest_roots())
        if data != self.data and not self.commit(data):
            return
        if self.data["roots"]:
            self.scan()
        else:
            self.message.setText("Nestの保存先が見つかりません。「保存先フォルダ…」から指定してください。")

    def selected(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 1)
        if item is None or not item.isSelected():
            return None
        return next((g for g in self.data["games"] if g["id"] == item.data(Qt.ItemDataRole.UserRole)), None)

    def copy_selected_path(self):
        if self.exe_path.text():
            QApplication.clipboard().setText(self.exe_path.text())
            self.message.setText("起動ファイルのパスをコピーしました。")

    def selection_changed(self):
        game = self.selected()
        chosen = self.groups[game["id"]][1] if game else None
        path = chosen["exe"] if chosen else ""
        available = bool(path and Path(path).is_file())
        self.exe_path.setText(path)
        self.exe_path.setToolTip(path)
        self.copy_path.setEnabled(bool(path))
        self.play_button.setEnabled(available or bool(game and not chosen))
        self.play_button.setText("起動先を指定…" if game and not chosen else "▶ ゲームを起動")
        if game and not chosen:
            hint = "Nestの起動先が未確認です。「ライブラリ更新」で再読込できます。"
        elif not self.data["games"]:
            hint = "「保存先フォルダ…」からゲームの場所を指定してください。"
        elif not self.table.rowCount():
            hint = "該当するゲームがありません。検索条件を変更してください。"
        else:
            hint = "一覧から起動するゲームを選択してください。"
        self.exe_path.setPlaceholderText(hint)
        self.play_button.setToolTip(hint if not path else (
            "ゲームを起動" if available else "「登録を編集…」で起動ファイルを選び直してください。"))

    def render(self, *_):
        selection = self.selected() if hasattr(self, "table") else None
        query = self.search.text().strip().casefold()
        groups = list(grouped(self.data["games"], self.choices))
        games = []
        hidden = 0
        for members, chosen in groups:
            if not self.show_extras.isChecked() and auxiliary_only(members):
                hidden += 1
                continue
            favorite = any(g.get("favorite") for g in members)
            if self.favorite_only.isChecked() and not favorite:
                continue
            if not any(query in (g["title"] + " " + g["exe"]).casefold() for g in members):
                continue
            game = chosen or members[0]
            games.append((game, members, chosen, favorite))
        games.sort(key=lambda entry: (not entry[3], entry[0]["title"].casefold()))
        self.table.setRowCount(0)
        self.groups = {g["id"]: (members, chosen) for g, members, chosen, _ in games}
        for row, (game, members, chosen, favorite) in enumerate(games):
            self.table.insertRow(row)
            available = Path(game["exe"]).is_file()
            values = ["★" if favorite else "", game["title"],
                      Path(game["exe"]).name if chosen else f"候補 {len(members)}件",
                      ("起動可能" if available else "ファイルなし") if chosen else "起動先未確認"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, game["id"])
                item.setToolTip(game["exe"] if col == 2 and chosen else value)
                if col in (0, 3):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 0:
                    item.setForeground(QColor("#a36200"))
                elif col == 2:
                    item.setForeground(QColor("#50637b"))
                elif col == 3:
                    item.setForeground(QColor(("#08734f" if available else "#b52e30") if chosen else "#875200"))
                self.table.setItem(row, col, item)
            if selection and any(selection["id"] == g["id"] for g in members):
                self.table.selectRow(row)
        self.count.setText(f"{len(games)}作品 / 全{len(groups) - hidden}作品")
        self.count.setToolTip(f"DLC・補助ファイルとして非表示の作品は{hidden}件です。")
        self.selection_changed()

    def commit(self, data):
        try:
            save_library(data)
        except OSError as exc:
            QMessageBox.critical(self, "保存できません", f"変更は反映していません。\n{exc}")
            return False
        self.data = data
        self.render()
        return True

    def roots(self):
        dialog = RootsDialog(self, self.data["roots"])
        if dialog.exec():
            data = copy.deepcopy(self.data)
            data["roots"] = dialog.values()
            self.commit(data)

    def add(self):
        dialog = GameDialog(self)
        if dialog.exec():
            self.store_game(dialog.values())

    def edit(self):
        game = self.selected()
        if game:
            members, chosen = self.groups[game["id"]]
            dialog = GameDialog(self, dict(game, favorite=any(g.get("favorite") for g in members)))
            if len(members) > 1 or path_key(work_folder(game["exe"]) or game["exe"]) in self.choices:
                dialog.exe_edit.setReadOnly(True)
                dialog.browse_button.hide()
                if not chosen:
                    dialog.layout().setRowVisible(1, False)
                elif chosen.get("manual_target") and path_key(work_folder(game["exe"])) not in self.choices:
                    dialog.browse_button.show()
                    dialog.browse_button.setText("変更…")
                    dialog.browse_button.clicked.disconnect()
                    dialog.browse_button.clicked.connect(dialog.reject)
                    dialog.browse_button.clicked.connect(lambda: self.choose_target(members))
            if dialog.exec():
                self.store_game(dialog.values(), game["id"])
        else:
            self.message.setText("編集するゲームを選択してください。")

    def store_game(self, values, game_id=None):
        if any(path_key(g["exe"]) == path_key(values["exe"]) and g["id"] != game_id for g in self.data["games"]):
            QMessageBox.warning(self, "登録済み", "この起動ファイルはすでに登録されています。")
            return
        data = copy.deepcopy(self.data)
        if game_id:
            game = next(g for g in data["games"] if g["id"] == game_id)
            if path_key(game["exe"]) != path_key(values["exe"]):
                data["ignored"].append(game["exe"])
            game.update(values)
            for member in self.groups.get(game_id, ([], None))[0]:
                other = next(g for g in data["games"] if g["id"] == member["id"])
                other.update(title=values["title"], favorite=values["favorite"])
        else:
            game = new_game(values["exe"])
            game.update(values)
            data["games"].append(game)
        data["ignored"] = [p for p in data["ignored"] if path_key(p) != path_key(values["exe"])]
        self.commit(data)

    def remove(self):
        game = self.selected()
        if not game:
            return
        members, _ = self.groups[game["id"]]
        if QMessageBox.question(self, "登録を解除", f"「{game['title']}」の起動候補{len(members)}件を一覧から外しますか？\nゲーム本体は削除しません。再スキャンでも再登録しません。\n必要な場合は手動で登録できます。") != QMessageBox.StandardButton.Yes:
            return
        data = copy.deepcopy(self.data)
        data["games"] = [g for g in data["games"] if g not in members]
        data["ignored"].extend(g["exe"] for g in members)
        self.commit(data)

    def scan(self):
        if self.worker and self.worker.isRunning():
            return
        if not self.data["roots"]:
            self.roots()
            if not self.data["roots"]:
                return
        for button in self.mutations:
            button.setEnabled(False)
        self.message.setText("保存先を読み取り中… 新しく見つかったexeを起動候補として登録します。")
        self.worker = ScanThread(self.data["roots"], self)
        self.worker.completed.connect(self.scanned)
        self.worker.failed.connect(self.scan_failed)
        self.worker.finished.connect(self.scan_finished)
        self.worker.start()

    def scanned(self, candidates, warnings):
        self.choices = saved_paths()
        data = copy.deepcopy(self.data)
        count = merge_discovery(data, candidates)
        if self.commit(data):
            self.message.setText(f"更新完了：新規 {count}件。不要な候補は登録解除できます。")
        if warnings:
            QMessageBox.warning(self, "読み取れなかった保存先があります", "\n".join(warnings[:20]))

    def scan_failed(self, error):
        self.message.setText("更新に失敗しました。登録情報は保持しています。")
        QMessageBox.warning(self, "更新エラー", error)

    def scan_finished(self):
        for button in self.mutations:
            button.setEnabled(True)

    def choose_target(self, members):
        folder = work_folder(members[0]["exe"])
        options = {str(Path(g["exe"]).relative_to(folder)): g for g in members}
        choice, ok = QInputDialog.getItem(self, "起動先を指定",
            "Nestの記録がありません。Nestと同じ起動ファイルを指定してください。",
            ["選択してください", *options], 0, False)
        if not ok or choice not in options:
            return
        data = copy.deepcopy(self.data)
        for g in data["games"]:
            if g in members:
                g["manual_target"] = g["id"] == options[choice]["id"]
        self.commit(data)

    def play(self, *_):
        game = self.selected()
        if game:
            if work_folder(game["exe"]):
                choices = saved_paths()
                if choices != self.choices:
                    self.choices = choices
                    self.render()
                    self.message.setText("Nestの設定が変わりました。起動先を確認して再度実行してください。")
                    return
                game = self.selected()
                if not game:
                    return
                members, chosen = self.groups[game["id"]]
                if not chosen:
                    folder = work_folder(game["exe"])
                    if path_key(folder) in self.choices:
                        QMessageBox.warning(self, "起動先が一致しません", "Nestの設定と登録済みの候補を確認してください。")
                        return
                    self.choose_target(members)
                    return
                game = chosen
            try:
                launch_game(game)
                self.message.setText(f"「{game['title']}」を起動しました。")
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "起動できません", str(exc))
                self.render()

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.message.setText("スキャンを中断しています。完了後にもう一度閉じてください。")
            event.ignore()
        else:
            event.accept()


def configure_font(app):
    windows = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if not windows:
        return
    font_path = Path(windows) / "Fonts" / "YuGothR.ttc"
    if font_path.is_file():
        font_id = QFontDatabase.addApplicationFont(str(font_path))
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            app.setFont(QFont(families[0], 10))


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    configure_font(app)
    try:
        data = load_library()
    except (OSError, ValueError) as exc:
        QMessageBox.critical(None, "登録情報を読み込めません", f"{DATA}\n{exc}\n元のファイルは変更していません。")
        return 1
    window = Window(data)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
