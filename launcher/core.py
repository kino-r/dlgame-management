"""Local library storage and read-only game discovery (no GUI dependency)."""
import json
import os
import subprocess
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data" / "library.json"


def detect_nest_roots():
    candidates = []
    for name in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(name):
            candidates.append(Path(os.environ[name]) / "DLsiteNest" / "Library" / "Game")
    found = {}
    for candidate in candidates:
        if candidate.is_dir():
            found[path_key(candidate)] = str(candidate)
    return list(found.values())


def add_detected_roots(data, detected):
    """Remember discovery so a root explicitly removed by the user stays removed."""
    previous = {path_key(p) for p in data.get("detected_roots", [])}
    known = {path_key(p) for p in data["roots"]}
    added = 0
    for root in detected:
        key = path_key(root)
        if key not in previous:
            if key not in known:
                data["roots"].append(root)
                known.add(key)
                added += 1
            data.setdefault("detected_roots", []).append(root)
            previous.add(key)
    return added


def nest_title(exe, roots):
    for root in sorted(roots, key=lambda p: len(str(p)), reverse=True):
        root = Path(root)
        if [part.casefold() for part in root.parts[-3:]] != ["dlsitenest", "library", "game"]:
            continue
        try:
            parts = Path(exe).relative_to(root).parts
        except ValueError:
            continue
        if len(parts) >= 3:
            return parts[1]  # Game / circle / title / ... / executable
    return None


def path_key(path):
    return os.path.normcase(os.path.abspath(path))


def empty_library():
    return {"version": 1, "roots": [], "games": [], "ignored": []}


def load_library(path=DATA):
    if not path.exists():
        return empty_library()
    with path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("未対応の登録情報です。ファイルを上書きせず終了します。")
    for name in ("roots", "games", "ignored"):
        if not isinstance(data.get(name), list):
            raise ValueError(f"登録情報の {name} が壊れています。")
    if not all(isinstance(x, str) for x in data["roots"] + data["ignored"]):
        raise ValueError("フォルダ情報が壊れています。")
    if not isinstance(data.get("detected_roots", []), list) or not all(
        isinstance(p, str) for p in data.get("detected_roots", [])
    ):
        raise ValueError("自動検出フォルダ情報が壊れています。")
    for game in data["games"]:
        if not isinstance(game, dict) or not all(
            isinstance(game.get(k), str) for k in ("id", "title", "exe")
        ) or not isinstance(game.get("favorite", False), bool):
            raise ValueError("ゲームの登録情報が壊れています。")
    return data


def save_library(data, path=DATA):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def new_game(exe, title=None):
    exe = Path(exe).absolute()
    return {"id": uuid.uuid4().hex, "title": title or exe.parent.name,
            "exe": str(exe), "favorite": False}


def discover(roots, cancelled=lambda: False):
    """List exe candidates; never execute files, unpack archives, or follow links."""
    found, warnings, seen = [], [], set()
    excluded = {"node_modules", ".git", ".venv", ".runtime", "$recycle.bin"}
    helper_names = {"unins000.exe", "uninstall.exe", "setup.exe", "dxsetup.exe",
                    "unitycrashhandler32.exe", "unitycrashhandler64.exe",
                    "crashreporter.exe", "notification_helper.exe"}

    def error(exc):
        warnings.append(f"読み取り不可: {exc.filename}")

    for root in roots:
        if cancelled():
            break
        root_path = Path(root)
        if not root_path.is_dir():
            warnings.append(f"見つからないフォルダ: {root}")
            continue
        for folder, dirs, files in os.walk(root, followlinks=False, onerror=error):
            if cancelled():
                return found, warnings
            dirs[:] = [d for d in dirs if d.lower() not in excluded
                       and not Path(folder, d).is_symlink()
                       and not (hasattr(Path(folder, d), "is_junction")
                                and Path(folder, d).is_junction())]
            for name in files:
                if not name.lower().endswith(".exe") or name.lower() in helper_names:
                    continue
                exe = Path(folder, name)
                key = path_key(exe)
                if key not in seen and not exe.is_symlink():
                    seen.add(key)
                    found.append(str(exe.absolute()))
    return sorted(found, key=str.casefold), warnings


def merge_discovery(data, candidates):
    known = {path_key(g["exe"]) for g in data["games"]}
    ignored = {path_key(p) for p in data["ignored"]}
    count = 0
    for exe in candidates:
        key = path_key(exe)
        if key not in known and key not in ignored:
            data["games"].append(new_game(exe, nest_title(exe, data["roots"])))
            known.add(key)
            count += 1
    return count


def launch_game(game):
    exe = Path(game["exe"])
    if exe.suffix.lower() != ".exe" or not exe.is_file():
        raise ValueError("起動ファイルがありません。「登録を編集」で選び直してください。")
    return subprocess.Popen([str(exe)], cwd=str(exe.parent), shell=False)
