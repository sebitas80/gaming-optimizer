"""
Medidor de FPS con PresentMon (Intel, MIT): escucha los eventos de Windows, no
se inyecta en el juego. Sirve para comprobar si un ajuste ayuda de verdad.

El ejecutable se descarga de su publicacion oficial la primera vez y se comprueba
su SHA-256 cada vez antes de usarlo, porque se lanza como administrador.
"""
from __future__ import annotations

import csv
import ctypes
import hashlib
import json
import os
import subprocess
import urllib.request
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TOOL = BASE_DIR / "herramientas" / "PresentMon.exe"
HISTORY = BASE_DIR / "mediciones.json"
VERSION = "2.6.1"
URL = (f"https://github.com/GameTechDev/PresentMon/releases/download/v{VERSION}/"
       f"PresentMon-{VERSION}-x64.exe")
SHA256 = "809c339627136cb618b1c702a330045614d90bed42a9a4c74f0d817d8142845a"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ventanas que nunca son un juego
_NOT_GAMES = {
    "explorer.exe", "applicationframehost.exe", "textinputhost.exe", "systemsettings.exe",
    "msedgewebview2.exe", "searchhost.exe", "shellexperiencehost.exe", "python.exe",
    "pythonw.exe", "windowsterminal.exe", "cmd.exe", "powershell.exe", "taskmgr.exe",
    "startmenuexperiencehost.exe", "nvidia overlay.exe",
}


def verified(path: Path = TOOL) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == SHA256
    except OSError:
        return False


def download(log):
    if verified():
        return
    log(f"    Descargando PresentMon {VERSION} (Intel, 1 MB)…")
    with urllib.request.urlopen(URL, timeout=60) as response:
        data = response.read(20 * 2**20)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise RuntimeError("la descarga no coincide con la huella oficial; no se usa")
    TOOL.parent.mkdir(exist_ok=True)
    TOOL.write_bytes(data)
    log("OK  PresentMon verificado")


def running_apps(known: set[str] = frozenset()) -> list[dict]:
    """Programas con ventana visible; primero los que son juegos conocidos."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    found: dict[str, dict] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if not user32.IsWindowVisible(hwnd) or not length:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel32.OpenProcess(0x1000, False, pid.value)   # solo consultar el nombre
        if not handle:
            return True
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        ok = kernel32.QueryFullProcessImageNameW(
            ctypes.c_void_p(handle), 0, buffer, ctypes.byref(size))
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        exe = os.path.basename(buffer.value) if ok else ""
        if exe and exe.lower() not in _NOT_GAMES:
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            found.setdefault(exe.lower(), {
                "exe": exe, "title": title.value, "game": exe.lower() in known})
        return True

    user32.EnumWindows(visit, 0)
    return sorted(found.values(), key=lambda a: (not a["game"], a["title"].lower()))


def command(exe: str, seconds: int, output: Path) -> list[str]:
    if os.path.basename(exe) != exe or not exe.lower().endswith(".exe"):
        raise ValueError("nombre de programa no válido")
    return [str(TOOL), "--process_name", exe, "--output_file", str(output),
            "--timed", str(int(seconds)), "--terminate_after_timed", "--no_console_stats",
            "--session_name", "GamingOptimizer", "--stop_existing_session"]


def summarize(frametimes: list[float]) -> dict:
    """FPS medio y "1 % low": los FPS de la media del peor 1 % de fotogramas."""
    worst = sorted(frametimes, reverse=True)

    def low(share: float) -> float:
        slice_ = worst[:max(1, int(len(worst) * share))]
        return 1000 / (sum(slice_) / len(slice_))

    return {"frames": len(worst), "fps": round(1000 * len(worst) / sum(worst), 1),
            "low1": round(low(0.01), 1), "low01": round(low(0.001), 1)}


def parse_csv(path: Path) -> list[float]:
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as handle:
        rows = csv.DictReader(handle)
        column = next((c for c in ("MsBetweenPresents", "msBetweenPresents", "FrameTime")
                       if c in (rows.fieldnames or [])), None)
        if not column:
            return []
        out = []
        for row in rows:
            try:
                value = float(row[column])
            except (TypeError, ValueError):
                continue
            if 0 < value < 10_000:
                out.append(value)
        return out


def capture(exe: str, seconds: int, log) -> dict:
    """Graba `seconds` segundos del programa. Necesita permisos de administrador."""
    download(log)
    if not verified():
        raise RuntimeError("PresentMon no coincide con la huella oficial")
    output = TOOL.parent / "captura.csv"
    output.unlink(missing_ok=True)
    done = subprocess.run(command(exe, seconds, output), capture_output=True, text=True,
                          errors="replace", timeout=seconds + 40, creationflags=NO_WINDOW)
    frames = parse_csv(output) if output.exists() else []
    output.unlink(missing_ok=True)
    if len(frames) < 30:
        for line in (done.stderr or done.stdout or "").strip().splitlines()[-3:]:
            log(f"    {line}")
        raise RuntimeError("no se registraron fotogramas: deja el juego en primer plano")
    return summarize(frames)


# -- historial -------------------------------------------------------------------

def history() -> list[dict]:
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _write(entries: list):
    temp = HISTORY.with_suffix(".tmp")
    temp.write_text(json.dumps(entries, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, HISTORY)


def save(exe: str, profile: str, result: dict) -> dict:
    entry = {"id": datetime.now().strftime("%Y%m%d%H%M%S%f"),
             "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
             "exe": exe, "profile": profile, **result}
    _write([*history(), entry][-50:])
    return entry


def delete(entry_id: str):
    _write([e for e in history() if e.get("id") != entry_id])
