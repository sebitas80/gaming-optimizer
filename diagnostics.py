"""
Diagnostico y medidores en vivo. Solo lee: nunca cambia nada.

Cada comprobacion busca un problema real y conocido (pantalla a menos Hz de los
que admite, memoria sin XMP/EXPO, disco lleno...) antes que aplicar ajustes a ciegas.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import winreg
from ctypes import wintypes
from datetime import date

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
POWER_SAVER = "a1841308-3541-4fab-bc81-f71556f20b4a"
BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
DRIVER_URLS = {
    "nvidia": "https://www.nvidia.com/drivers/",
    "amd": "https://www.amd.com/en/support/download/drivers.html",
    "intel": "https://www.intel.com/content/www/us/en/support/detect.html",
}
# Ryzen X3D de dos CCD: Windows necesita Game Bar y aparcado de nucleos para usar el CCD con V-Cache
_DUAL_X3D = re.compile(r"\b(7900X3D|7950X3D|9900X3D|9950X3D2?|7945HX3D|9955HX3D)\b", re.I)

_HARDWARE_SCRIPT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$gpu = Get-CimInstance Win32_VideoController | Where-Object { $_.PNPDeviceID -like 'PCI*' } | ForEach-Object {
  @{ name = $_.Name; date = if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd') } else { '' } } }
$ram = Get-CimInstance Win32_PhysicalMemory | ForEach-Object {
  @{ speed = $_.ConfiguredClockSpeed; type = $_.SMBIOSMemoryType; bytes = $_.Capacity } }
$cpu = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name
$dg = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
@{ gpu = @($gpu); ram = @($ram); cpu = $cpu; hvci = [bool]($dg.SecurityServicesRunning -contains 2) } | ConvertTo-Json -Depth 4 -Compress
"""

_cache: dict = {}


def hardware() -> dict:
    """CPU, GPU y memoria (una sola consulta por ejecucion)."""
    if "hardware" not in _cache:
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", _HARDWARE_SCRIPT],
                capture_output=True, encoding="utf-8", errors="replace",
                timeout=40, creationflags=NO_WINDOW).stdout
            _cache["hardware"] = json.loads(out)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"gpu": [], "ram": [], "cpu": "", "hvci": False}
    return _cache["hardware"]


def cpu_name() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except (OSError, AttributeError):
        return ""


def is_dual_x3d(name: str | None = None) -> bool:
    return bool(_DUAL_X3D.search(cpu_name() if name is None else name))


# -- pantallas -------------------------------------------------------------------

class _DisplayDevice(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("DeviceName", wintypes.WCHAR * 32),
                ("DeviceString", wintypes.WCHAR * 128), ("StateFlags", wintypes.DWORD),
                ("DeviceID", wintypes.WCHAR * 128), ("DeviceKey", wintypes.WCHAR * 128)]


class _DevMode(ctypes.Structure):
    _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                ("dmPosition", ctypes.c_byte * 16), ("dmColor", ctypes.c_short),
                ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD),
                ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
                ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                ("dmDisplayFrequency", wintypes.DWORD), ("dmTail", wintypes.DWORD * 8)]


def displays() -> list[dict]:
    """Por pantalla activa: resolucion, Hz actuales y Hz maximos a esa resolucion."""
    user32, out, index = ctypes.windll.user32, [], 0
    while True:
        device = _DisplayDevice(cb=ctypes.sizeof(_DisplayDevice))
        if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            return out
        index += 1
        current = _DevMode(dmSize=ctypes.sizeof(_DevMode))
        if not device.StateFlags & 1 or not user32.EnumDisplaySettingsW(
                device.DeviceName, -1, ctypes.byref(current)):
            continue
        best, mode_index = current.dmDisplayFrequency, 0
        while True:
            mode = _DevMode(dmSize=ctypes.sizeof(_DevMode))
            if not user32.EnumDisplaySettingsW(device.DeviceName, mode_index, ctypes.byref(mode)):
                break
            mode_index += 1
            if (mode.dmPelsWidth, mode.dmPelsHeight) == (current.dmPelsWidth, current.dmPelsHeight):
                best = max(best, mode.dmDisplayFrequency)
        out.append({"size": f"{current.dmPelsWidth}×{current.dmPelsHeight}",
                    "hz": current.dmDisplayFrequency, "max": best})


# -- registro --------------------------------------------------------------------

def _value(hive, path: str, name: str):
    try:
        with winreg.OpenKey(hive, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def startup_apps() -> int:
    """Programas en las claves Run que el Administrador de tareas no tiene desactivados."""
    count = 0
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        approved = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
        try:
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    state = _value(hive, approved, winreg.EnumValue(key, i)[0])
                    count += not (state and state[0] & 1)
        except OSError:
            pass
    return count


# -- diagnostico -------------------------------------------------------------------

def _check(ident: str, level: str, title: str, detail: str, action=None, button: str = "") -> dict:
    """level: ok | warn | info. action: ("module", etiqueta) o ("open", destino)."""
    return {"id": ident, "level": level, "title": title, "detail": detail,
            "action": list(action) if action else None, "button": button}


def memory_check(modules: list) -> dict | None:
    speeds = [m["speed"] for m in modules if m.get("speed")]
    if not speeds:
        return None
    speed, kind = min(speeds), modules[0].get("type")
    total = sum(int(m.get("bytes") or 0) for m in modules) / 2**30
    name = {24: "DDR3", 26: "DDR4", 34: "DDR5"}.get(kind, "RAM")
    detail = f"{total:.0f} GB {name} en {len(modules)} módulo(s) a {speed} MT/s."
    # velocidades base JEDEC que usa la placa cuando XMP/EXPO esta apagado
    if (kind == 26 and speed <= 2666) or (kind == 34 and speed <= 4800):
        return _check("ram", "warn", "La memoria parece ir a su velocidad base",
                      detail + " Si tu kit es más rápido, activa XMP o EXPO en la BIOS.")
    return _check("ram", "ok", "Velocidad de la memoria", detail)


def gpu_checks(gpus: list, hags, today: date) -> list[dict]:
    out = []
    for gpu in gpus:
        name, when = gpu.get("name", ""), gpu.get("date", "")
        vendor = next((v for v, keys in (("nvidia", ("nvidia", "geforce")), ("amd", ("amd", "radeon")),
                                         ("intel", ("intel",)))
                       if any(k in name.lower() for k in keys)), None)
        if when:
            age = (today - date.fromisoformat(when)).days
            old = age > 180
            out.append(_check(
                "driver", "warn" if old else "ok",
                "Driver de vídeo antiguo" if old else "Driver de vídeo al día",
                f"{name}: driver del {when}" + (f", hace {age // 30} meses." if old else "."),
                ("open", vendor) if old and vendor else None, "Buscar driver"))
        if hags == 1 and re.search(r"RTX\s*[45]0\d\d", name):
            out.append(_check("hags", "warn", "HAGS está desactivado",
                              "DLSS Frame Generation lo necesita. Actívalo y reinicia.",
                              ("open", "graphics"), "Abrir ajustes"))
    return out


def run(core) -> dict:
    """Todas las comprobaciones. No cambia nada."""
    hkcu, hklm = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
    info, checks = hardware(), []

    for n, screen in enumerate(displays(), 1):
        if screen["max"] > screen["hz"] + 1:
            checks.append(_check(
                f"display{n}", "warn", f"La pantalla {n} va por debajo de sus Hz",
                f"Está en {screen['hz']} Hz y admite {screen['max']} Hz a {screen['size']}.",
                ("open", "display"), "Cambiar Hz"))
        else:
            checks.append(_check(f"display{n}", "ok", f"Pantalla {n}",
                                 f"{screen['size']} a {screen['hz']} Hz, su máximo."))

    memory = memory_check(info["ram"])
    if memory:
        checks.append(memory)

    if _value(hkcu, r"Software\Microsoft\GameBar", "AutoGameModeEnabled") == 0:
        checks.append(_check("gamemode", "warn", "Modo de juego desactivado",
                             "Windows lo trae para priorizar el juego y frenar actualizaciones.",
                             ("module", core.GAME_MODE), "Activar"))
    else:
        checks.append(_check("gamemode", "ok", "Modo de juego", "Activado."))

    if sys.getwindowsversion().build >= 22621:
        current = _value(hkcu, core.DX_PREFS_KEY, core.DX_PREFS_NAME) or ""
        if "SwapEffectUpgradeEnable=1" in current:
            checks.append(_check("windowed", "ok", "Optimizaciones para juegos en ventana",
                                 "Activadas."))
        else:
            checks.append(_check(
                "windowed", "warn", "Optimizaciones para juegos en ventana sin activar",
                "Menos latencia en juegos DirectX 10 y 11 en ventana o sin bordes.",
                ("module", core.WINDOWED), "Activar"))

    hags = _value(hklm, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode")
    checks += gpu_checks(info["gpu"], hags, date.today())

    dual = is_dual_x3d(info["cpu"] or None)
    try:
        scheme = core.active_scheme().lower()
    except (OSError, RuntimeError, AttributeError, ValueError):
        scheme = ""
    if scheme == POWER_SAVER:
        checks.append(_check("power", "warn", "Plan de ahorro de energía activo",
                             "Frena el procesador mientras juegas.", ("open", "power"), "Cambiar plan"))
    elif dual and scheme and scheme != BALANCED:
        checks.append(_check("power", "warn", "Tu Ryzen X3D rinde mejor en Equilibrado",
                             "Con dos CCD, otros planes impiden que el juego use el CCD con V-Cache.",
                             ("open", "power"), "Cambiar plan"))
    elif scheme:
        checks.append(_check("power", "ok", "Plan de energía", "Sin limitaciones conocidas."))

    drive = os.environ.get("SystemDrive", "C:") + "\\"
    disk = shutil.disk_usage(drive)
    free = disk.free / 2**30
    low = free < 20 or disk.free / disk.total < 0.10
    checks.append(_check("disk", "warn" if low else "ok",
                         "Poco espacio en disco" if low else "Espacio en disco",
                         f"{free:.0f} GB libres en {drive}",
                         ("open", "storage") if low else None, "Liberar espacio"))

    count = startup_apps()
    checks.append(_check("startup", "warn" if count > 8 else "ok",
                         "Muchos programas al arrancar" if count > 8 else "Programas de inicio",
                         f"{count} programas arrancan con Windows.",
                         ("open", "startup") if count > 8 else None, "Revisar"))

    if info["hvci"]:
        checks.append(_check("hvci", "info", "Integridad de memoria activada",
                             "Cuesta algo de FPS, pero protege el sistema. No la tocamos."))

    order = {"warn": 0, "info": 1, "ok": 2}
    checks.sort(key=lambda c: order[c["level"]])
    scored = [c for c in checks if c["level"] != "info"]
    return {
        "checks": checks,
        "ok": sum(c["level"] == "ok" for c in scored),
        "total": len(scored),
        "cpu": info["cpu"] or cpu_name(),
        "gpu": ", ".join(g["name"] for g in info["gpu"]),
    }


# -- medidores en vivo -------------------------------------------------------------

class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD),
                ("ullTotalPhys", ctypes.c_uint64), ("ullAvailPhys", ctypes.c_uint64),
                ("rest", ctypes.c_uint64 * 5)]


def _cpu_times() -> tuple[int, int]:
    idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
    ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(t) for t in (idle, kernel, user)))
    ticks = [(t.dwHighDateTime << 32) + t.dwLowDateTime for t in (idle, kernel, user)]
    return ticks[0], ticks[1] + ticks[2]           # el tiempo de kernel incluye el ocioso


def parse_gpu(text: str) -> dict:
    """"3, 45.59" -> uso y temperatura (algunos drivers dan decimales)."""
    load, temp = (round(float(x)) for x in text.splitlines()[0].split(","))
    return {"load": load, "temp": temp}


def _nvidia() -> dict | None:
    path = shutil.which("nvidia-smi")
    if not path:
        return None
    try:
        out = subprocess.run(
            [path, "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW).stdout
        return parse_gpu(out)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def live() -> dict:
    """Uso actual de CPU, memoria, disco del sistema y GPU NVIDIA."""
    idle, total = _cpu_times()
    last_idle, last_total = _cache.get("cpu_times", (idle, total))
    _cache["cpu_times"] = (idle, total)
    span = total - last_total
    memory = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    disk = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
    return {
        "cpu": round(100 * (1 - (idle - last_idle) / span)) if span > 0 else None,
        "ram": memory.dwMemoryLoad,
        "ram_gb": round((memory.ullTotalPhys - memory.ullAvailPhys) / 2**30, 1),
        "disk": round(100 * disk.used / disk.total),
        "gpu": _nvidia(),
    }
