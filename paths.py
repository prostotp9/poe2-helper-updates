"""Где на этом компьютере лежат документы, загрузки и игра. Папки бывают перенесены в OneDrive или на другой диск."""
import os, re
try: import winreg
except ImportError: winreg = None
HOME = os.path.expanduser("~")


def reg(key, name, root="HKEY_CURRENT_USER"):
    try:
        with winreg.OpenKey(getattr(winreg, root), key) as k: return os.path.expandvars(winreg.QueryValueEx(k, name)[0])
    except (OSError, AttributeError, TypeError): return None


FOLDERS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
def documents(): return reg(FOLDERS, "Personal") or os.path.join(HOME, "Documents")
def downloads(): return reg(FOLDERS, "{374DE290-123F-4565-9164-39C4925E467B}") or os.path.join(HOME, "Downloads")
GAME = os.path.join(documents(), "My Games", "Path of Exile 2")


def logs():
    """Все места, где может быть журнал игры: библиотеки Steam, Epic и отдельный клиент."""
    steam = [p for p in (reg(r"Software\Valve\Steam", "SteamPath"), reg(r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath", "HKEY_LOCAL_MACHINE"), r"C:\Program Files (x86)\Steam") if p]; libs = list(steam)
    for s in steam:
        try:
            with open(os.path.join(s, "steamapps", "libraryfolders.vdf"), encoding="utf8", errors="replace") as f: libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError: pass
    libs += [rf"{d}:\SteamLibrary" for d in "CDEFG"]; out = [os.path.join(l, "steamapps", "common", "Path of Exile 2") for l in libs]
    own = reg(r"Software\GrindingGearGames\Path of Exile 2", "InstallLocation")
    out += [own] if own else []
    out += [rf"{d}:\{p}" for d in "CDEFG" for p in (r"Program Files (x86)\Grinding Gear Games\Path of Exile 2", r"Games\Path of Exile 2", r"Program Files\Epic Games\PathOfExile2", r"Epic Games\PathOfExile2")]
    return list(dict.fromkeys(os.path.normpath(os.path.join(p, "logs", "Client.txt")) for p in out))
