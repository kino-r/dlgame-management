"""Read only Nest's saved choices. Never execute a path taken from the database."""
import os
import re
import struct
from pathlib import Path

from core import path_key


_TOOL = re.compile(
    r"^(?:config(?:uration)?|initsetting|settings?|filecopy|setup|install(?:er)?|"
    r"uninstall|unins\d+|環境設定|設定(?:ツール)?|crashreportclient|unitycrashhandler\d*)$"
    r"|(?:インストーラ|アップデートパッチ|アップデーター|パッチ(?:[①-⑳\d]|$))"
    r"|(?:^|[\s_.+-])(?:patch(?:all)?|updater?|installer|setup)(?=$|[\s_.+-]|\d)"
    r"|^DLC\d+_for_|^vc_redist\.|^UE\d?PrereqSetup", re.I)


def auxiliary_only(members):
    """Hide a work only if every candidate looks like a tool or add-on."""
    for game in members:
        exe = Path(game["exe"])
        folder = work_folder(exe)
        if _TOOL.search(exe.stem) or exe.stem.endswith("アップデート"):
            continue
        if folder and re.search(r"DLC|追加パック|追加コンテンツ", folder.name, re.I):
            if exe.stem.lower() == "charastudio" or "ゲームが起動しない方へ" in str(exe.relative_to(folder)):
                continue
        return False
    return True


def work_folder(exe):
    path = Path(exe)
    for root in path.parents:
        if tuple(s.lower() for s in root.parts[-3:]) == ("dlsitenest", "library", "game"):
            parts = path.relative_to(root).parts
            if len(parts) >= 3:
                return root.joinpath(*parts[:2])
    return None


def _pages(raw):
    if len(raw) % 8192:
        raise ValueError("Incomplete LiteDB snapshot")
    for offset in range(0, len(raw), 8192):
        page = raw[offset:offset+8192]
        yield int.from_bytes(page[:4], "little"), page


def _records(db, log):
    # LiteDB format 8. Apply only confirmed transactions from the write-ahead log.
    if not db[32:].startswith(b"** This is a LiteDB file **\x08"):
        return
    pages = dict(_pages(db))
    pending = {}
    for number, page in _pages(log):
        transaction = page[14:18]
        pending.setdefault(transaction, {})[number] = page
        if page[18] == 1:
            pages.update(pending.pop(transaction))
    for page in pages.values():
        if page[4] != 4 or not page[23]:
            continue
        for slot in range(page[30] + 1):
            size, start = struct.unpack_from("<HH", page, -4 * (slot + 1))
            if start < 32 or size < 11 or page[start:start+6] != b"\0" + b"\xff"*5:
                continue
            doc = page[start+6:start+size]
            if len(doc) == size-6 == int.from_bytes(doc[:4], "little") and doc.endswith(b"\0"):
                yield doc


def _string(doc, field):
    _, found, tail = doc.partition(b"\x02" + field + b"\0")
    length = int.from_bytes(tail[:4], "little")
    if found and 1 < length <= len(tail)-4 and tail[3+length] == 0:
        return tail[4:3+length].decode("utf-8")


def saved_paths(directory=None):
    if directory is None:
        if not os.getenv("APPDATA"):
            return {}
        directory = Path(os.environ["APPDATA"]) / "DLsiteNest"
    files = [directory / name for name in ("dlsite.db", "dlsite-log.db")]

    def snapshot():
        return [(p.stat().st_size, p.stat().st_mtime_ns) if p.exists() else None for p in files]

    try:
        before = snapshot()
        if not before[0] or any(s and s[0] > 64*1024*1024 for s in before):
            return {}
        db, log = (p.read_bytes() if s else b"" for p, s in zip(files, before))
        if before != snapshot():
            return {}
        result = {}
        for doc in _records(db, log):
            exe = _string(doc, b"ExeFilePath")
            folder = _string(doc, b"DownloadPath")
            if exe and folder and Path(exe).is_absolute() and work_folder(exe) == Path(folder):
                key = path_key(folder)
                if result.setdefault(key, path_key(exe)) != path_key(exe):
                    result[key] = None
        return result
    except (OSError, ValueError, struct.error):
        return {}


def grouped(games, choices):
    groups = {}
    for game in games:
        folder = work_folder(game["exe"])
        groups.setdefault(path_key(folder or game["exe"]), []).append(game)
    for key, members in groups.items():
        target = choices.get(key)
        chosen = next((g for g in members if path_key(g["exe"]) == target), None)
        if key not in choices:
            manual = [g for g in members if g.get("manual_target") is True]
            if len(members) == 1:
                chosen = members[0]
            elif len(manual) == 1:
                chosen = manual[0]
        yield members, chosen
