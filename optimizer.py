"""
=============================================================
  WINDOWS GAMING OPTIMIZER  --  FiveM / GTA V
  Requires: Windows 10/11, Python 3.9+, run as Administrator

  optimizer.py
  configs guardadas/     <- configs del usuario
  back_ups/
    original.json        <- estado previo al primer cambio
    back_up1.json, ...   <- estado previo a cada ejecucion
=============================================================
"""

from __future__ import annotations

import ctypes, sys, os, re, subprocess, shutil, winreg, json, threading, time, queue
import tkinter as tk
from contextlib import contextmanager, nullcontext
from tkinter import ttk, scrolledtext, messagebox, simpledialog
from pathlib import Path
from datetime import datetime
from xml.sax.saxutils import escape

VERSION = "1.1.0"

# -- rutas ---------------------------------------------------------------------
BASE_DIR    = Path(__file__).resolve().parent
CONFIGS_DIR = BASE_DIR / "configs guardadas"
BACKUPS_DIR = BASE_DIR / "back_ups"
CONFIGS_DIR.mkdir(exist_ok=True)
BACKUPS_DIR.mkdir(exist_ok=True)

BASELINE_FILE     = BACKUPS_DIR / "original.json"
GAME_SESSION_FILE = BACKUPS_DIR / "game_session.json"
RESTORE_LOG       = BACKUPS_DIR / "restore.log"
TASK_NAME         = "GamingOptimizerRestore"

# -- colores -------------------------------------------------------------------
BG     = "#0d0d0d"
PANEL  = "#141414"
PANEL2 = "#1c1c1c"
ACCENT = "#00e5ff"
GREEN  = "#00e676"
RED    = "#ff1744"
YELLOW = "#ffd740"
PURPLE = "#ce93d8"
ORANGE = "#ff9100"
WHITE  = "#e0e0e0"
GRAY   = "#777777"
FONT   = "Consolas"

# -- claves usadas en varios sitios --------------------------------------------
HKLM = winreg.HKEY_LOCAL_MACHINE
HKCU = winreg.HKEY_CURRENT_USER
HKU  = winreg.HKEY_USERS

HIVE_NAMES = {HKLM: "HKLM", HKCU: "HKCU", HKU: "HKU"}
HIVE_KEYS  = {v: k for k, v in HIVE_NAMES.items()}

GPU_CLASS    = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
MM_PROFILE   = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
IFEO         = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
TCP_IFACES   = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
PRIORITY_KEY = r"SYSTEM\CurrentControlSet\Control\PriorityControl"
SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"
MOUSE_KEY    = r"Control Panel\Mouse"

# -- planes de energia ---------------------------------------------------------
HIGH_PERF_SCHEME     = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
ULTIMATE_SCHEME      = "e9a42b02-d5df-448d-aa00-03f14749eb61"
OWN_ULTIMATE_SCHEME  = "7d0f1a52-6b3e-4c19-9a41-6f7074000001"
OWN_GAME_SCHEME      = "7d0f1a52-6b3e-4c19-9a41-6f7074000002"
GUID_RE = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


# -- comandos ------------------------------------------------------------------
def run(args: list) -> tuple[int, str]:
    """Ejecuta un comando sin shell. Retorna (codigo, salida)."""
    try:
        r = subprocess.run(
            args, capture_output=True, text=True, errors="replace",
            encoding="oem" if sys.platform == "win32" else "utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as e:
        return 1, str(e)
    return r.returncode, (r.stdout + r.stderr).strip()


def run_checked(args: list) -> str:
    code, out = run(args)
    if code != 0:
        raise RuntimeError(f"{' '.join(args)}  ->  {out[:120] or code}")
    return out


# -- archivos json -------------------------------------------------------------
def read_json(path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, data):
    """Escritura atomica: un corte a la mitad no deja un back up roto."""
    tmp = Path(f"{path}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ==============================================================================
#  BACK UPS  --  cada cambio se guarda en disco ANTES de hacerse
# ==============================================================================

def item_key(*parts) -> str:
    # CurrentControlSet y ControlSet001 son la misma clave
    return "||".join(parts).lower().replace("controlset001", "currentcontrolset")


def payload_items(payload: dict) -> dict:
    """Items de un back up, tambien los del formato v1.0 ("registry")."""
    if "items" in payload:
        return dict(payload["items"])
    out = {}
    for info in payload.get("registry", {}).values():
        key = item_key("reg", info.get("hive", ""), info.get("path", ""), info.get("name", ""))
        out.setdefault(key, {"kind": "reg", **info})
    return out


class Journal:
    """Un archivo de back up que se va completando y guardando item a item."""

    def __init__(self, path, meta: dict | None = None):
        self.path = Path(path)
        if self.path.exists():
            self.data = read_json(self.path)
        else:
            self.data = {
                "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                **(meta or {}),
                "items": {},
            }

    def has(self, key: str) -> bool:
        return key in self.data["items"]

    def add(self, key: str, item: dict):
        self.data["items"][key] = item      # el primer valor visto es el que vale
        self.save()

    def save(self):
        write_json(self.path, self.data)


_JOURNALS: list = []


@contextmanager
def recording(*journals):
    """Todo cambio dentro de este bloque queda en original.json y en `journals`."""
    _JOURNALS[:] = [Journal(BASELINE_FILE, {"label": "original"}), *journals]
    try:
        yield
    finally:
        _JOURNALS.clear()


def record(key: str, capture):
    """Guarda el estado actual antes de cambiarlo. Sin back up no hay cambio."""
    if not _JOURNALS:
        raise RuntimeError("no hay back up activo")
    pending = [j for j in _JOURNALS if not j.has(key)]
    if pending:
        item = capture()
        for journal in pending:
            journal.add(key, item)


def numbered_backups() -> list[Path]:
    """back_up1.json, back_up2.json, ... en orden numerico."""
    found = [
        (int(p.stem[len("back_up"):]), p)
        for p in BACKUPS_DIR.glob("back_up*.json")
        if p.stem[len("back_up"):].isdigit()
    ]
    return [p for _, p in sorted(found)]


def _next_backup_path() -> Path:
    existing = numbered_backups()
    n = int(existing[-1].stem[len("back_up"):]) + 1 if existing else 1
    return BACKUPS_DIR / f"back_up{n}.json"


def save_numbered_backup(items: dict, label: str = "") -> Path:
    path = _next_backup_path()
    write_json(path, {
        "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "label":   label,
        "items":   items,
    })
    return path


def original_items() -> dict:
    """El estado mas antiguo conocido de cada cosa que se ha cambiado."""
    payloads = [read_json(p) for p in numbered_backups()]
    sources = [p for p in payloads if "items" not in p]        # back ups de v1.0
    if BASELINE_FILE.exists():
        sources.append(read_json(BASELINE_FILE))
    else:
        sources += [p for p in payloads if "items" in p and p.get("label") != "manual"]
    merged: dict = {}
    for payload in sources:
        for key, item in payload_items(payload).items():
            merged.setdefault(key, item)
    return merged


# -- registro ------------------------------------------------------------------
def read_reg(hive, path: str, name: str):
    """Retorna (valor, tipo); FileNotFoundError si no existe."""
    k = winreg.OpenKey(hive, path)
    try:
        return winreg.QueryValueEx(k, name)
    finally:
        winreg.CloseKey(k)


def _reg_item(hive, path: str, name: str) -> dict:
    item = {"kind": "reg", "hive": HIVE_NAMES[hive], "path": path, "name": name}
    try:
        val, typ = read_reg(hive, path, name)
    except FileNotFoundError:
        item["existed"] = False
    else:
        if isinstance(val, bytes):
            val = list(val)
        item.update(existed=True, type=typ, value=val)
    return item


def set_reg(hive, path: str, name: str, value, reg_type=winreg.REG_DWORD):
    try:
        record(item_key("reg", HIVE_NAMES[hive], path, name),
               lambda: _reg_item(hive, path, name))
        key = winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.SetValueEx(key, name, 0, reg_type, value)
        finally:
            winreg.CloseKey(key)
        return True, f"OK  {path}\\{name}"
    except Exception as e:
        return False, f"ERR {path}\\{name}  ->  {e}"


def _restore_reg(item: dict):
    hive, path, name = HIVE_KEYS[item["hive"]], item["path"], item["name"]
    if not item.get("existed", True):
        try:
            k = winreg.OpenKey(hive, path, 0, winreg.KEY_SET_VALUE)
            try:
                winreg.DeleteValue(k, name)
            finally:
                winreg.CloseKey(k)
        except FileNotFoundError:
            pass                            # ya no estaba
        return
    val = item["value"]
    if item["type"] == winreg.REG_BINARY and isinstance(val, list):
        val = bytes(val)
    k = winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE)
    try:
        winreg.SetValueEx(k, name, 0, item["type"], val)
    finally:
        winreg.CloseKey(k)


def apply_mouse_settings():
    """Aplica al momento la aceleracion del raton que hay en el registro."""
    try:
        values = [int(read_reg(HKCU, MOUSE_KEY, n)[0])
                  for n in ("MouseThreshold1", "MouseThreshold2", "MouseSpeed")]
        ctypes.windll.user32.SystemParametersInfoW(
            0x0004, 0, (ctypes.c_int * 3)(*values), 0x0002)
    except (OSError, ValueError, AttributeError):
        pass


# -- servicios -----------------------------------------------------------------
def service_running(name: str) -> bool:
    return "RUNNING" in run(["sc", "query", name])[1]


def _service_item(name: str) -> dict:
    path = fr"{SERVICES_KEY}\{name}"
    item = {"kind": "service", "name": name}
    try:
        start = read_reg(HKLM, path, "Start")[0]
    except FileNotFoundError:
        item["existed"] = False
        return item
    try:
        delayed = bool(read_reg(HKLM, path, "DelayedAutostart")[0])
    except FileNotFoundError:
        delayed = False
    item.update(existed=True, start=start, delayed=delayed, running=service_running(name))
    return item


def disable_service(name: str, log):
    try:
        record(item_key("service", name), lambda: _service_item(name))
        run_checked(["sc", "config", name, "start=", "disabled"])
        run(["sc", "stop", name])
        log(f"OK  Servicio {name} desactivado")
    except Exception as e:
        log(f"ERR servicio {name}: {e}")


def _restore_service(item: dict):
    if not item.get("existed", True):
        return
    mode = {2: "delayed-auto" if item.get("delayed") else "auto",
            3: "demand", 4: "disabled"}[item["start"]]
    run_checked(["sc", "config", item["name"], "start=", mode])
    if item.get("running"):
        run(["sc", "start", item["name"]])


# -- energia -------------------------------------------------------------------
def active_scheme() -> str:
    out = run_checked(["powercfg", "/getactivescheme"])
    match = GUID_RE.search(out)
    if not match:
        raise RuntimeError("no se pudo leer el plan de energia activo")
    return match.group(0).lower()


def _power_item(created: str | None) -> dict:
    return {"kind": "power", "previous": active_scheme(), "created": created}


def use_own_scheme(own: str, sources: list, title: str):
    """
    Activa un plan propio copiado de `sources`. Nunca se modifican los planes
    del usuario: revertir es volver al anterior y borrar el propio.
    """
    record(item_key("power", own), lambda: _power_item(own))
    if own not in run(["powercfg", "/list"])[1].lower():
        for source in [*sources, active_scheme()]:
            if run(["powercfg", "-duplicatescheme", source, own])[0] == 0:
                break
        else:
            raise RuntimeError("no se pudo crear el plan de energia")
        run(["powercfg", "-changename", own, title])
    run_checked(["powercfg", "-setactive", own])


def _restore_power(item: dict):
    run_checked(["powercfg", "-setactive", item["previous"]])
    created = item.get("created")
    if created and created != item["previous"]:
        run(["powercfg", "-delete", created])


_RESTORERS = {"reg": _restore_reg, "service": _restore_service, "power": _restore_power}


def restore_items(items: dict, log) -> int:
    """Restaura en orden inverso al de los cambios. Retorna cuantos fallaron."""
    ok_n = err_n = 0
    mouse = False
    for item in reversed(list(items.values())):
        kind = item.get("kind", "reg")
        what = (f"{item.get('path')}\\{item.get('name')}" if kind == "reg"
                else f"{kind} {item.get('name') or item.get('previous')}")
        try:
            _RESTORERS[kind](item)
            log(f"OK  {what}")
            ok_n += 1
            mouse = mouse or item.get("path") == MOUSE_KEY
        except Exception as e:
            log(f"ERR {what}  ->  {e}")
            err_n += 1
    if mouse:
        apply_mouse_settings()
    log(f"-- Restauracion terminada: {ok_n} OK, {err_n} errores.")
    return err_n


def restore_defaults_wrap(log):
    """Vuelve al estado anterior a cualquier cambio del optimizer."""
    if game_session_active():
        revert_game_session(log)
    items = original_items()
    if not items:
        log("ERR No hay back ups. No se ha cambiado nada todavia.")
        return
    log("-- Restaurando la configuracion original --")
    restore_items(items, log)
    log("OK  Reinicia el PC para que los cambios tomen efecto.")


# -- helpers de sistema --------------------------------------------------------
def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except (AttributeError, OSError):
        return False


def clear_folder(folder, keep: tuple = ()) -> tuple[int, int]:
    """Vacia una carpeta. No sigue enlaces ni junctions. (borrados, omitidos)"""
    folder = Path(folder)
    if not folder.is_dir():
        return 0, 0
    deleted = skipped = 0
    for item in folder.iterdir():
        if item.name.lower() in keep:
            continue
        try:
            attrs = getattr(item.lstat(), "st_file_attributes", 0)
            if item.is_symlink() or attrs & 0x400:           # reparse point
                try:    os.rmdir(item)
                except OSError: item.unlink()
            elif item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink()
        except OSError:
            pass
        if os.path.lexists(item):
            skipped += 1
        else:
            deleted += 1
    return deleted, skipped


def nvidia_subkeys() -> list[str]:
    """Subclaves de la clase de video que pertenecen a una GPU NVIDIA."""
    found = []
    for i in range(16):
        path = fr"{GPU_CLASS}\{i:04d}"
        try:
            provider = read_reg(HKLM, path, "ProviderName")[0]
        except OSError:
            continue
        if "nvidia" in str(provider).lower():
            found.append(path)
    return found


def tcp_interfaces() -> list[str]:
    try:
        k = winreg.OpenKey(HKLM, TCP_IFACES)
    except OSError:
        return []
    try:
        return [fr"{TCP_IFACES}\{winreg.EnumKey(k, i)}"
                for i in range(winreg.QueryInfoKey(k)[0])]
    finally:
        winreg.CloseKey(k)


FIVEM_BUILDS = ("", "b2189_", "b2372_", "b2545_", "b2612_", "b2699_", "b2802_",
                "b2944_", "b3095_", "b3258_", "b3407_", "b3570_")


def fivem_data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", "")) / "FiveM" / "FiveM.app" / "data"


def fivem_game_exes() -> list[str]:
    """FiveM no usa GTA5.exe sino FiveM_<build>_GTAProcess.exe."""
    installed = sorted(p.name for p in
                       (fivem_data_dir() / "cache" / "subprocess").glob("FiveM*GTAProcess.exe"))
    return installed or [f"FiveM_{b}GTAProcess.exe" for b in FIVEM_BUILDS]


# ==============================================================================
#  MODULOS DE OPTIMIZACION
# ==============================================================================

def module(title: str, values, services: tuple = (), after: str = ""):
    """
    Modulo declarado como datos: `values()` da las tuplas
    (hive, path, name, value[, tipo]). El back up manual usa la misma lista.
    """
    def apply(log):
        log(f"-- {title} --")
        for name in services:
            disable_service(name, log)
        for entry in values():
            _, msg = set_reg(*entry)
            log(msg)
        if after:
            log(after)
    apply.values = values
    apply.services = services
    return apply


def dw(hive, path, pairs):
    return [(hive, path, name, value) for name, value in pairs]


def _power_setting(guid):
    return (r"SYSTEM\CurrentControlSet\Control\Power\PowerSettings"
            r"\54533251-82be-4824-96c1-47b60b740d00" + "\\" + guid)


opt_show_max_frequency = module(
    "Mostrar opcion 'Frecuencia maxima del procesador'",
    lambda: [(HKLM, _power_setting("75b0ae3f-bce0-45a7-8c89-c9611c25e100"), "Attributes", 2)],
    after="    Solo hace visible la opcion en Energia; no cambia el rendimiento.")

opt_show_core_parking = module(
    "Mostrar opciones de aparcado de nucleos",
    lambda: [(HKLM, _power_setting("0cc5b647-c1df-4637-891a-dec35c318583"), "Attributes", 2)],
    after="    Solo hace visible la opcion en Energia; no cambia el rendimiento.")


def _games_task_values():
    base = fr"{MM_PROFILE}\Tasks\Games"
    sz = winreg.REG_SZ
    return dw(HKLM, base, [("Affinity", 0), ("Clock Rate", 0x2710),
                           ("GPU Priority", 8), ("Priority", 6)]) + [
        (HKLM, base, "Background Only",     "False", sz),
        (HKLM, base, "Scheduling Category", "High",  sz),
        (HKLM, base, "SFIO Priority",       "High",  sz),
        (HKLM, base, "Latency Sensitive",   "True",  sz),
    ]


opt_games_multimedia = module("Multimedia SystemProfile / tarea Games", _games_task_values)

opt_gtav_cpu_priority = module(
    "Prioridad de CPU alta para GTA V / FiveM",
    lambda: [(HKLM, fr"{IFEO}\{exe}\PerfOptions", "CpuPriorityClass", 3)
             for exe in ["GTA5.exe", "GTA5_Enhanced.exe", *fivem_game_exes()]])

opt_disable_gamebar_dvr = module(
    "Desactivar Game Bar / Game DVR",
    lambda: (
        dw(HKCU, r"SOFTWARE\Microsoft\GameBar",
           [("ShowStartupPanel", 0), ("GamePanelStartupTipIndex", 3),
            ("UseNexusForGameBarEnabled", 0)])
        + dw(HKCU, r"System\GameConfigStore",
             [("GameDVR_Enabled", 0), ("GameDVR_FSEBehaviorMode", 2),
              ("GameDVR_FSEBehavior", 2), ("GameDVR_HonorUserFSEBehaviorMode", 1),
              ("GameDVR_DXGIHonorFSEWindowsCompatible", 1),
              ("GameDVR_EFSEFeatureFlags", 0), ("GameDVR_DSEBehavior", 2)])
        + [(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 0),
           (HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR",
            "AppCaptureEnabled", 0)]))

opt_power_throttling = module(
    "Desactivar Power Throttling",
    lambda: [(HKLM, r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling",
              "PowerThrottlingOff", 1)])


def _multimedia_values():
    sz = winreg.REG_SZ
    out = dw(HKLM, MM_PROFILE, [
        ("NetworkThrottlingIndex", 10), ("SystemResponsiveness", 10),
        ("NoLazyMode", 1), ("LazyModeTimeout", 0x000249f0)])
    # tarea: (Background Only, Clock Rate, GPU Priority, Priority, Category, SFIO)
    tasks = {
        "Audio":                 ("True",  0x2710, 8,    6, "Medium", "Normal"),
        "Capture":               ("True",  0x2710, 8,    5, "Medium", "Normal"),
        "DisplayPostProcessing": ("True",  0x2710, 0x12, 8, "High",   "High"),
        "Distribution":          ("True",  0x2710, 8,    4, "Medium", "Normal"),
        "Games":                 ("False", 0x1388, 0x12, 6, "High",   "High"),
        "Playback":              ("False", 0x2710, 8,    3, "Medium", "Normal"),
        "Pro Audio":             ("False", 0x2710, 8,    1, "High",   "Normal"),
        "Window Manager":        ("True",  0x2710, 8,    5, "Medium", "Normal"),
    }
    for task, (bg, clock, gpu, prio, category, sfio) in tasks.items():
        path = fr"{MM_PROFILE}\Tasks\{task}"
        affinity = 0x07 if task == "Audio" else 0
        out += dw(HKLM, path, [("Affinity", affinity), ("Clock Rate", clock),
                               ("GPU Priority", gpu), ("Priority", prio)])
        out += [(HKLM, path, "Background Only", bg, sz),
                (HKLM, path, "Scheduling Category", category, sz),
                (HKLM, path, "SFIO Priority", sfio, sz)]
        if task in ("DisplayPostProcessing", "Games"):
            out.append((HKLM, path, "Latency Sensitive", "True", sz))
    out += dw(HKLM, fr"{MM_PROFILE}\Tasks\DisplayPostProcessing", [("BackgroundPriority", 0x18)])
    out += dw(HKLM, fr"{MM_PROFILE}\Tasks\Playback", [("BackgroundPriority", 4)])
    out.append((HKLM, PRIORITY_KEY, "Win32PrioritySeparation", 0x26))
    return out


opt_multimedia_profile_full = module("Perfil multimedia completo", _multimedia_values)


def opt_ultimate_performance_plan(log):
    log("-- Plan de energia Ultimate Performance --")
    use_own_scheme(OWN_ULTIMATE_SCHEME, [ULTIMATE_SCHEME, HIGH_PERF_SCHEME],
                   "Gaming Optimizer - maximo rendimiento")
    log("OK  Plan de maximo rendimiento activado")


def _temp_dirs() -> list[str]:
    seen = {}
    for d in (os.environ.get("TEMP"), os.environ.get("TMP"),
              os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Temp")):
        if d:
            seen.setdefault(os.path.normcase(os.path.abspath(d)), d)
    return list(seen.values())


def opt_flush_dns_and_temp(log):
    log("-- Vaciar DNS y archivos temporales --")
    code, out = run(["ipconfig", "/flushdns"])
    log("OK  Cache DNS vaciada" if code == 0 else f"ERR flushdns: {out[:80]}")
    for d in _temp_dirs():
        deleted, skipped = clear_folder(d)
        log(f"  {d}  ->  {deleted} eliminados, {skipped} en uso")


def opt_clear_fivem_cache(log):
    log("-- Limpiar cache de FiveM --")
    data = fivem_data_dir()
    # "game" es el juego descargado y nui-storage guarda ajustes: no se tocan
    for name, keep in (("cache", ("game",)), ("server-cache", ()), ("server-cache-priv", ())):
        deleted, skipped = clear_folder(data / name, keep)
        log(f"  {data / name}  ->  {deleted} eliminados, {skipped} en uso")


def opt_clear_event_logs(log):
    log("-- Limpiar registros de eventos de Windows --")
    names = [n.strip() for n in run_checked(["wevtutil", "el"]).splitlines() if n.strip()]
    cleared = sum(run(["wevtutil", "cl", n])[0] == 0 for n in names)
    log(f"OK  {cleared} registros limpiados, {len(names) - cleared} omitidos")


def opt_network_gaming_pro_values():
    return [(HKLM, path, name, value)
            for path in tcp_interfaces()
            for name, value in (("TcpAckFrequency", 1), ("TCPNoDelay", 1), ("TcpDelAckTicks", 0))]


opt_network_gaming_pro = module(
    "Latencia de red (sin Nagle, por interfaz)", opt_network_gaming_pro_values,
    after="    Reinicia el PC para que tome efecto.")


def _nvidia_values():
    return [(HKLM, path, "DisableDynamicPstate", 1) for path in nvidia_subkeys()]


def opt_nvidia_performance(log):
    log("-- NVIDIA: desactivar P-States dinamicos --")
    values = _nvidia_values()
    if not values:
        log("  No se detecto ninguna GPU NVIDIA (skip)")
    for entry in values:
        log(set_reg(*entry)[1])


opt_nvidia_performance.values = _nvidia_values

opt_visual_performance = module(
    "Efectos visuales para rendimiento",
    lambda: [
        (HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
         "VisualFXSetting", 2),
        (HKCU, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
         "EnableTransparency", 0)])


def opt_clean_gpu_installers(log):
    log("-- Limpiar instaladores antiguos de GPU --")
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    for name in ("NVIDIA", "AMD"):
        path = os.path.join(drive, name)
        if os.path.isdir(path):
            deleted, skipped = clear_folder(path)
            log(f"  {path}  ->  {deleted} eliminados, {skipped} en uso")
        else:
            log(f"  No encontrado (skip): {path}")


def opt_clear_windows_update_cache(log):
    """Borra solo las descargas; el historial de actualizaciones se conserva."""
    log("-- Limpiar cache de Windows Update --")
    running = [s for s in ("bits", "wuauserv") if service_running(s)]
    try:
        for svc in running:
            run_checked(["net", "stop", svc, "/y"])
        folder = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                              "SoftwareDistribution", "Download")
        deleted, skipped = clear_folder(folder)
        log(f"OK  {deleted} eliminados, {skipped} en uso")
    finally:
        for svc in running:
            run(["net", "start", svc])


def opt_delete_log_files(log):
    """Borra .log solo en rutas del sistema, sin barrer el disco."""
    log("-- Borrar archivos .log --")
    root = os.environ.get("SystemRoot", r"C:\Windows")
    bases = [os.path.join(root, "Logs"),
             os.path.join(root, "SoftwareDistribution", "DataStore", "Logs"),
             *_temp_dirs()]
    files = [os.path.join(folder, f)
             for base in bases if os.path.isdir(base)
             for folder, _, names in os.walk(base)
             for f in names if f.lower().endswith(".log")]
    files.append(os.path.join(root, "SoftwareDistribution", "ReportingEvents.log"))
    deleted = skipped = 0
    for path in files:
        try:
            os.remove(path)
            deleted += 1
        except FileNotFoundError:
            pass
        except OSError:
            skipped += 1
    log(f"OK  {deleted} archivos .log eliminados, {skipped} omitidos")


opt_disable_hags = module(
    "Desactivar HAGS",
    lambda: [(HKLM, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode", 1)],
    after="    Reinicia el PC. Los perfiles de juego pueden activarlo temporalmente.")

opt_disable_mpo = module(
    "Desactivar Multi-Plane Overlay (MPO)",
    lambda: [(HKLM, r"SOFTWARE\Microsoft\Windows\Dwm", "OverlayTestMode", 5)])

opt_disable_notifications = module(
    "Desactivar notificaciones de Windows",
    lambda: [
        (HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\PushNotifications",
         "ToastEnabled", 0),
        (HKLM, r"SOFTWARE\Policies\Microsoft\Windows\CurrentVersion\PushNotifications",
         "NoToastApplicationNotification", 1),
        (HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Notifications\Settings",
         "NOC_GLOBAL_SETTING_TOASTS_ENABLED", 0)])

opt_disable_sysmain = module(
    "Desactivar SysMain / Superfetch",
    lambda: dw(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager"
                     r"\Memory Management\PrefetchParameters",
               [("EnableSuperfetch", 0), ("EnablePrefetcher", 0)]),
    services=("SysMain",),
    after="    Solo recomendado si Windows esta en un SSD.")

opt_disable_search_indexing = module(
    "Desactivar indexado de Windows Search",
    lambda: [(HKLM, r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
              "DisableIndexer", 1)],
    services=("WSearch",),
    after="    La busqueda del menu inicio sera mas lenta.")


# -- lista maestra -------------------------------------------------------------
OPTIMIZATIONS: list[tuple[str, object]] = [
    ("Mostrar 'Frecuencia maxima CPU' (solo visibilidad)", opt_show_max_frequency),
    ("Games Multimedia Task (High prio)",     opt_games_multimedia),
    ("GTA V / FiveM EXE CPU priority",        opt_gtav_cpu_priority),
    ("Mostrar aparcado de nucleos (solo visibilidad)", opt_show_core_parking),
    ("Disable Game Bar / Game DVR",           opt_disable_gamebar_dvr),
    ("Disable Power Throttling",              opt_power_throttling),
    ("Full Multimedia Profile (all tasks)",   opt_multimedia_profile_full),
    ("Ultimate Performance power plan",       opt_ultimate_performance_plan),
    ("Flush DNS + Clear Temp files",          opt_flush_dns_and_temp),
    ("Clear FiveM cache",                     opt_clear_fivem_cache),
    ("Clear Windows Event Logs",              opt_clear_event_logs),
    ("Red Gaming Pro (TCP No Delay por iface)", opt_network_gaming_pro),
    ("NVIDIA Performance (Dynamic Pstate)",   opt_nvidia_performance),
    ("Visual Effects for Performance",        opt_visual_performance),
    ("Clean Old GPU Installer Cache",         opt_clean_gpu_installers),
    ("Delete Windows Update Cache",           opt_clear_windows_update_cache),
    ("Delete Log Files (rutas seguras)",      opt_delete_log_files),
    ("Disable HAGS (para GPUs antiguas)",     opt_disable_hags),
    ("Disable Multi-Plane Overlay (MPO)",     opt_disable_mpo),
    ("Disable Windows Notifications",         opt_disable_notifications),
    ("Disable SysMain / Superfetch (SSD)",    opt_disable_sysmain),
    ("Disable Windows Search Indexing",       opt_disable_search_indexing),
]

# Borran archivos: ningun back up los recupera
IRREVERSIBLE: set[str] = {
    "Flush DNS + Clear Temp files",
    "Clear FiveM cache",
    "Clear Windows Event Logs",
    "Clean Old GPU Installer Cache",
    "Delete Windows Update Cache",
    "Delete Log Files (rutas seguras)",
}

RECOMMENDED: set[str] = {
    "Games Multimedia Task (High prio)",
    "GTA V / FiveM EXE CPU priority",
    "Disable Game Bar / Game DVR",
    "Ultimate Performance power plan",
}


def snapshot_full_system() -> dict:
    """Estado actual de todo lo que el optimizer puede cambiar (solo lectura)."""
    funcs = [func for _, func in OPTIMIZATIONS]
    entries = [e for f in funcs for e in getattr(f, "values", list)()]
    entries += [e for game in GAMES_CATALOG for e in profile_values(game)]
    items: dict = {}
    for hive, path, name, *_ in entries:
        key = item_key("reg", HIVE_NAMES[hive], path, name)
        if key not in items:
            items[key] = _reg_item(hive, path, name)
    for name in sorted({s for f in funcs for s in getattr(f, "services", ())}):
        items[item_key("service", name)] = _service_item(name)
    items["power||manual"] = _power_item(None)
    return items


# ==============================================================================
#  SISTEMA DE JUEGOS  --  perfiles temporales por juego
# ==============================================================================

# Ajustes que Windows solo lee al arrancar
REBOOT_FLAGS = ("hags", "pstates", "memory", "workers", "nagle")


def needs_reboot(game: dict) -> bool:
    return any(game.get(flag) for flag in REBOOT_FLAGS)

GAMES_CATALOG: list[dict] = [
    {
        "id": "roblox", "name": "Roblox", "emoji": "🎮",
        "exes": ["RobloxPlayerBeta.exe", "RobloxPlayer.exe", "RobloxStudio.exe"],
        "nagle": True,  "hags": False, "pstates": False, "memory": False,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\Roblox\logs"],
    },
    {
        "id": "lol", "name": "League of Legends", "emoji": "⚔️",
        "exes": ["League of Legends.exe", "LeagueClient.exe",
                 "LeagueClientUx.exe", "RiotClientServices.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "sims4", "name": "The Sims 4", "emoji": "🏠",
        "exes": ["TS4_x64.exe", "TS4.exe", "Sims4Launcher.exe"],
        "nagle": False, "hags": False, "pstates": False, "memory": True,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%USERPROFILE%\Documents\Electronic Arts\The Sims 4\cache"],
    },
    {
        "id": "forza", "name": "Forza Horizon 4/5", "emoji": "🏎️",
        "exes": ["ForzaHorizon5.exe", "ForzaHorizon4.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "nba2k", "name": "NBA 2K25", "emoji": "🏀",
        "exes": ["NBA2K25.exe", "NBA2K24.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "eafc", "name": "EA Sports FC 24/25", "emoji": "⚽",
        "exes": ["FC25.exe", "FC24.exe", "EASportsFC.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": True,  "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "beamng", "name": "BeamNG.drive", "emoji": "💥",
        "exes": ["BeamNG.drive.x64.exe", "BeamNG.drive.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "usb": False,
        "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\BeamNG.drive\cache"],
    },
    {
        "id": "ets2", "name": "Euro Truck Simulator 2", "emoji": "🚛",
        "exes": ["eurotrucks2.exe", "eurotrucks2_x64.exe"],
        "nagle": False, "hags": True,  "pstates": False, "memory": True,
        "workers": False, "mouse": True, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%USERPROFILE%\Documents\Euro Truck Simulator 2\cache"],
    },
    {
        "id": "msfs", "name": "MS Flight Simulator", "emoji": "✈️",
        "exes": ["FlightSimulator.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "fallguys", "name": "Fall Guys", "emoji": "🫘",
        "exes": ["FallGuysClient.exe", "FallGuysEAC.exe"],
        "nagle": False, "hags": False, "pstates": False, "memory": False,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "pubg", "name": "PUBG", "emoji": "🎯",
        "exes": ["TslGame.exe", "TslGame_BE.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\TslGame\Saved\PipelineCaches"],
    },
    {
        "id": "7d2d", "name": "7 Days to Die", "emoji": "🧟",
        "exes": ["7DaysToDie.exe", "7DaysToDie_EAC.exe"],
        "nagle": False, "hags": True,  "pstates": False, "memory": True,
        "workers": True,  "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "dayz", "name": "DayZ", "emoji": "🏕️",
        "exes": ["DayZ_x64.exe", "DayZ_BE.exe", "DayZLauncher.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": True,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        # LargeSystemCache removido -- es para servidores, baja perf en gaming
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "minecraft", "name": "Minecraft", "emoji": "⛏️",
        "exes": ["Minecraft.Windows.exe", "MinecraftLauncher.exe"],
        "nagle": False, "hags": False, "pstates": False, "memory": True,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        # LargeSystemCache removido -- es para servidores, baja perf en gaming
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%APPDATA%\.minecraft\cache"],
    },
    {
        "id": "eldenring", "name": "Elden Ring", "emoji": "💀",
        "exes": ["eldenring.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": True,
        "workers": False, "mouse": True, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "rdr2", "name": "Red Dead Redemption 2", "emoji": "🤠",
        "exes": ["RDR2.exe"],
        "nagle": False, "hags": True,  "pstates": False, "memory": True,
        "workers": True,  "mouse": True, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
        # RDR2/Settings removido -- es config del usuario, no cache
    },
    {
        "id": "tf2", "name": "Team Fortress 2", "emoji": "🔫",
        "exes": ["hl2.exe"],
        "nagle": True,  "hags": False, "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "destiny2", "name": "Destiny 2", "emoji": "🚀",
        "exes": ["destiny2.exe", "destiny2launcher.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "apex", "name": "Apex Legends", "emoji": "🦾",
        "exes": ["r5apex.exe", "r5apex_dx12.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "ow2", "name": "Overwatch 2", "emoji": "🎪",
        "exes": ["Overwatch.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\Battle.net\Cache"],
    },
    {
        "id": "carx", "name": "CarX Drift Racing", "emoji": "🏁",
        "exes": ["CarX.exe", "CarXDrift.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "acrally", "name": "Assetto Corsa Rally", "emoji": "🛞",
        # nombres de ejecutable sin verificar
        "exes": ["AC2.exe", "AC2-Win64-Shipping.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": False, "mouse": False, "usb": True,
        "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "acevo", "name": "Assetto Corsa EVO", "emoji": "🏎️",
        "exes": ["AssettoCorsaEVO.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": False, "mouse": False, "usb": True,
        "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "dota2", "name": "Dota 2", "emoji": "🧙",
        "exes": ["dota2.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "ac", "name": "Assetto Corsa / ACC", "emoji": "🏆",
        "exes": ["acs.exe", "acc.exe", "AssettoCorsaCompetizione.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": True,  "usb": True,
        "cpperf": True,
        # cfg removido -- son setups del usuario, no cache
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "cyberpunk", "name": "Cyberpunk 2077", "emoji": "🤖",
        "exes": ["Cyberpunk2077.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "usb": False,
        "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\CD Projekt Red\Cyberpunk 2077\cache"],
    },
    {
        "id": "f1", "name": "F1 23/24", "emoji": "🏁",
        "exes": ["F1_24.exe", "F1_23.exe", "F1.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False,  "usb": True,
        "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "fortnite", "name": "Fortnite", "emoji": "🎯",
        "exes": ["FortniteClient-Win64-Shipping.exe",
                 "FortniteClient-Win64-Shipping_EAC.exe",
                 "FortniteLauncher.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": False,
        "workers": False, "mouse": True,  "usb": False,
        "cpperf": False,
        "extra_reg": [
            ("HKLM", MM_PROFILE, "NetworkThrottlingIndex", 0xffffffff),
        ],
        "cache": [r"%LOCALAPPDATA%\FortniteGame\Saved\PipelineCaches",
                  r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache",
                  r"%LOCALAPPDATA%\Epic Games\Fortnite\Saved\WebCache"],
    },
]


# -- aplicar perfil de juego ---------------------------------------------------

def profile_values(game: dict) -> list:
    """Valores de registro de un perfil de juego."""
    out = []
    for exe in game["exes"]:
        out += dw(HKLM, fr"{IFEO}\{exe}\PerfOptions",
                  [("CpuPriorityClass", 3), ("IoPriority", 3)])
    out.append((HKLM, PRIORITY_KEY, "Win32PrioritySeparation", 38))
    out += dw(HKLM, fr"{MM_PROFILE}\Tasks\Games", [("GPU Priority", 8), ("Priority", 6)])
    if game["hags"]:
        out.append((HKLM, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode", 2))
    if game["pstates"]:
        out += _nvidia_values()
    memory = r"SYSTEM\CurrentControlSet\Control\Session Manager"
    if game["memory"]:
        out.append((HKLM, memory + r"\Memory Management", "DisablePagingExecutive", 1))
    if game["workers"]:
        out.append((HKLM, memory + r"\Executive", "AdditionalWorkerThreads", 64))
    if game["nagle"]:
        for path in tcp_interfaces():
            out += dw(HKLM, path, [("TcpAckFrequency", 1), ("TCPNoDelay", 1)])
    if game["mouse"]:
        out += [(HKCU, MOUSE_KEY, n, "0", winreg.REG_SZ)
                for n in ("MouseSpeed", "MouseThreshold1", "MouseThreshold2")]
    out.append((HKCU, r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR",
                "AppCaptureEnabled", 0))
    out.append((HKCU, r"System\GameConfigStore", "GameDVR_Enabled", 0))
    out += [(HIVE_KEYS[h], p, n, v) for h, p, n, v in game.get("extra_reg", [])]
    return out


def apply_game_profile(game: dict, log):
    """Aplica el perfil. Debe llamarse dentro de recording()."""
    name = game["name"]
    log(f"-- {name} -- aplicando perfil --")

    failed = 0
    for entry in profile_values(game):
        ok, msg = set_reg(*entry)
        if not ok:
            log(msg)
            failed += 1
    log(f"OK  Registro aplicado ({failed} errores)")
    if game["mouse"]:
        apply_mouse_settings()
        log("OK  Aceleracion de raton desactivada")

    # plan de energia propio: aparcado de nucleos y USB solo se tocan ahi
    try:
        use_own_scheme(OWN_GAME_SCHEME, [HIGH_PERF_SCHEME], "Gaming Optimizer - juego")
        settings = [("sub_processor", "CPMINCORES", "100"),
                    ("sub_processor", "CPMAXCORES", "100")]
        if game["cpperf"]:
            settings.append(("sub_processor", "CPPERF", "100"))
        if game["usb"]:
            settings.append(("2a737441-1930-4402-8d77-b2bebba308a3",
                             "48e6b7a6-50f5-4782-a5d4-53bb8f07e226", "0"))
        for sub, setting, value in settings:
            for source in ("-setacvalueindex", "-setdcvalueindex"):
                code, out = run(["powercfg", source, OWN_GAME_SCHEME, sub, setting, value])
                if code != 0:
                    log(f"ERR powercfg {setting}: {out[:80]}")
        run_checked(["powercfg", "-setactive", OWN_GAME_SCHEME])
        log("OK  Plan de energia del perfil activado")
    except Exception as e:
        log(f"ERR plan de energia: {e}")

    # caches de shaders (se regeneran solas)
    cleared = sum(clear_folder(os.path.expandvars(p))[0] for p in game.get("cache", []))
    log(f"OK  Shader/cache limpiado ({cleared} elementos)")
    log(f"-- {name}: perfil aplicado --")


# -- tarea de arranque ---------------------------------------------------------

def _task_xml(user: str, command: str, arguments: str, run_level: str) -> str:
    """Tarea al iniciar sesion, tambien en portatiles con bateria."""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>{escape(user)}</UserId></LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>{run_level}</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{escape(command)}</Command><Arguments>{escape(arguments)}</Arguments></Exec>
  </Actions>
</Task>
"""


def _current_user() -> str:
    return "\\".join(filter(None, (os.environ.get("USERDOMAIN"), os.environ.get("USERNAME"))))


def _register_restore_task() -> bool:
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    python = str(pythonw if pythonw.exists() else sys.executable)
    script = str(Path(__file__).resolve())
    xml = BACKUPS_DIR / "task.xml"
    xml.write_text(
        _task_xml(_current_user(), python,
                  f'"{script}" --restore-game "{GAME_SESSION_FILE}"', "HighestAvailable"),
        encoding="utf-16")
    code, _ = run(["schtasks", "/create", "/tn", TASK_NAME, "/xml", str(xml), "/f"])
    xml.unlink(missing_ok=True)
    return code == 0


def _unregister_restore_task():
    run(["schtasks", "/delete", "/tn", TASK_NAME, "/f"])


# -- sesion de juego -----------------------------------------------------------

def boot_time() -> float:
    """Momento del ultimo arranque real (no cambia al cerrar sesion)."""
    ticks = ctypes.windll.kernel32.GetTickCount64
    ticks.restype = ctypes.c_ulonglong
    return time.time() - ticks() / 1000


def game_session_active() -> bool:
    return GAME_SESSION_FILE.exists()


def get_active_game_name() -> str:
    try:
        return read_json(GAME_SESSION_FILE).get("game_name", "")
    except (OSError, ValueError):
        return ""


def activate_game(game: dict, log) -> bool:
    """Activa un perfil temporal. Retorna False si no se llego a aplicar."""
    if game_session_active():
        log("-- Revirtiendo primero la sesion anterior --")
        if revert_game_session(log):
            log("ERR No se pudo revertir la sesion anterior; no se aplica el perfil nuevo.")
            return False

    session = Journal(GAME_SESSION_FILE, {
        "game_name":  game["name"],
        "game_id":    game["id"],
        "boot":       boot_time(),
        "skip_boots": int(needs_reboot(game)),
    })
    session.save()
    if not _register_restore_task():
        GAME_SESSION_FILE.unlink(missing_ok=True)
        log("ERR No se pudo crear la tarea de restauracion. No se cambio nada.")
        return False
    log("[BAK] Tarea de restauracion registrada en Windows")

    backup = Journal(_next_backup_path(), {"label": f"game-session:{game['id']}"})
    with recording(session, backup):
        apply_game_profile(game, log)
    return True


def revert_game_session(log, path=None) -> int:
    """Revierte la sesion activa. Retorna el numero de errores."""
    path = Path(path or GAME_SESSION_FILE)
    session = read_json(path)
    log(f"-- Revirtiendo sesion: {session.get('game_name', '')} --")
    errors = restore_items(payload_items(session), log)
    if not errors:                      # si algo fallo se conserva para reintentar
        path.unlink(missing_ok=True)
        _unregister_restore_task()
    return errors


def revert_game_session_now(log):
    if not game_session_active():
        log("ERR No hay sesion de juego activa.")
        return
    if not revert_game_session(log):
        log("OK  Sesion de juego revertida.")


def _silent_restore_game(session_path: str):
    """
    Lo llama la tarea de Windows al iniciar sesion. Si el perfil tiene ajustes
    de arranque, sobrevive al primer reinicio y se revierte en el segundo.
    """
    path = Path(session_path)
    if not path.exists():
        _unregister_restore_task()
        return
    session = read_json(path)
    boot = boot_time()
    if abs(boot - session.get("boot", 0)) < 120:
        return                          # mismo arranque: solo se volvio a entrar
    if session.get("skip_boots", 0) > 0:
        session.update(skip_boots=session["skip_boots"] - 1, boot=boot)
        write_json(path, session)
        return
    with open(RESTORE_LOG, "a", encoding="utf-8") as f:
        revert_game_session(lambda line: f.write(line + "\n"), path)


def build_topbar(parent, app, title: str, subtitle: str = "",
                 back_to: str = None, accent: str = ACCENT):
    tk.Frame(parent, bg=accent, height=4).pack(fill="x")
    bar = tk.Frame(parent, bg=PANEL, pady=13)
    bar.pack(fill="x")

    if back_to:
        back_btn = tk.Button(
            bar, text="<-  Volver",
            command=lambda: app.show(back_to),
            bg=PANEL2, fg=WHITE, font=(FONT, 9, "bold"),
            relief="flat", cursor="hand2",
            padx=14, pady=5, bd=0,
            activebackground="#2a2a2a", activeforeground=accent,
        )
        back_btn.pack(side="left", padx=10)
        back_btn.bind("<Enter>", lambda e: back_btn.configure(fg=accent))
        back_btn.bind("<Leave>", lambda e: back_btn.configure(fg=WHITE))

    tk.Label(bar, text=title,
             font=(FONT, 15, "bold"), fg=accent, bg=PANEL
             ).pack(side="left", padx=(6 if back_to else 20, 6))
    if subtitle:
        tk.Label(bar, text=subtitle,
                 font=(FONT, 9), fg=GRAY, bg=PANEL).pack(side="left")


def session_text(name: str) -> str:
    return f"SESION ACTIVA: {name}  —  temporal, se revierte al reiniciar"


def confirm_and_run(app, tasks: list, title: str, backup_label: str):
    labels = [label for _, label in tasks]
    text = f"Se van a aplicar {len(tasks)} modulos.\n"
    lost = [l for l in labels if l in IRREVERSIBLE]
    if lost:
        text += "\nBorran archivos y NO se pueden revertir:\n- " + "\n- ".join(lost) + "\n"
    if game_session_active():
        text += "\nLa sesion de juego activa se revertira primero.\n"
    if messagebox.askyesno("Confirmar", text + "\nContinuar?"):
        app.run_tasks(tasks, title, backup_label=backup_label)


# ==============================================================================
#  APP
# ==============================================================================

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"Gaming Optimizer {VERSION}  --  FiveM / GTA V")
        self.configure(bg=BG)
        self.geometry("980x700")
        self.minsize(820, 560)

        container = tk.Frame(self, bg=BG)
        container.pack(fill="both", expand=True)
        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

        self.screens: dict[str, tk.Frame] = {}
        for Cls in (MainScreen, OptimizeMenuScreen, SelectionScreen,
                    LoadConfigScreen, BackupScreen, GameScreen, RunScreen):
            s = Cls(container, self)
            self.screens[Cls.NAME] = s
            s.grid(row=0, column=0, sticky="nsew")

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.show("main")

    def _on_close(self):
        if self.screens["run"].busy and not messagebox.askyesno(
            "Hay un proceso en marcha",
            "Cerrar ahora deja la optimizacion a medias.\n"
            "Lo ya cambiado tiene back up.\n\nCerrar de todos modos?"
        ):
            return
        self.destroy()

    def show(self, name: str, **kwargs):
        s = self.screens[name]
        if hasattr(s, "on_show"):
            s.on_show(**kwargs)
        s.tkraise()

    def run_tasks(self, tasks: list, title: str = "Ejecutando...",
                  backup_label: str = ""):
        run: RunScreen = self.screens["run"]
        run.set_title(title)
        run.set_backup_label(backup_label)
        self.show("run")
        run.start(tasks)


# ==============================================================================
#  PANTALLA 1 -- Menu principal
# ==============================================================================

class MainScreen(tk.Frame):
    NAME = "main"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app = app
        self._build()

    def _build(self):
        tk.Frame(self, bg=ACCENT, height=5).pack(fill="x")

        hdr = tk.Frame(self, bg=PANEL, pady=26)
        hdr.pack(fill="x")
        tk.Label(hdr, text="GAMING OPTIMIZER",
                 font=(FONT, 28, "bold"), fg=ACCENT, bg=PANEL).pack()
        tk.Label(hdr, text="FiveM / GTA V  |  Con back up y restauracion",
                 font=(FONT, 11), fg=GREEN, bg=PANEL).pack(pady=(4, 0))

        body = tk.Frame(self, bg=BG)
        body.pack(expand=True, fill="both", padx=70, pady=22)

        self._card(body,
            icon="[OPT]", label="OPTIMIZAR",
            desc="Elegi el nivel de optimizacion, revisa la lista y ejecuta",
            color=ACCENT,
            cmd=lambda: self.app.show("optimize_menu"))

        tk.Frame(body, bg=PANEL2, height=1).pack(fill="x", pady=10)

        self._card(body,
            icon="[ADV]", label="OPCIONES AVANZADAS",
            desc="Selecciona modulo por modulo y guarda configs personalizadas",
            color=YELLOW,
            cmd=lambda: self.app.show("selection",
                                       mode="none",
                                       back_to="main",
                                       title="Opciones Avanzadas",
                                       color=YELLOW))

        tk.Frame(body, bg=PANEL2, height=1).pack(fill="x", pady=10)

        self._card(body,
            icon="[BAK]", label="BACK UP",
            desc="Crea un back_up manual del estado actual del sistema  /  Restaura desde un back_up anterior",
            color=ORANGE,
            cmd=lambda: self.app.show("backup"))

        tk.Frame(body, bg=PANEL2, height=1).pack(fill="x", pady=10)

        self._card(body,
            icon="[GAME]", label="OPTIMIZAR JUEGO",
            desc="Perfil temporal por juego — se revierte solo al reiniciar",
            color=GREEN,
            cmd=lambda: self.app.show("games"))

        # indicador de sesion de juego activa
        self._session_lbl = tk.Label(self,
            text="", font=(FONT, 8, "bold"), fg=GREEN, bg=BG)
        self._session_lbl.pack(pady=(2, 0))

        tk.Label(self,
                 text="Requiere Administrador  |  Se recomienda reiniciar luego de optimizar",
                 font=(FONT, 8), fg=GRAY, bg=BG).pack(pady=(2, 8))

    def on_show(self):
        name = get_active_game_name()
        self._session_lbl.configure(text=session_text(name) if name else "")

    def _card(self, parent, icon, label, desc, color, cmd):
        card = tk.Frame(parent, bg=PANEL2, pady=18, padx=26, cursor="hand2")
        card.pack(fill="x", pady=4)

        info = tk.Frame(card, bg=PANEL2)
        info.pack(side="left", fill="both", expand=True)

        top_row = tk.Frame(info, bg=PANEL2)
        top_row.pack(fill="x")
        tk.Label(top_row, text=icon, font=(FONT, 9), fg=GRAY,
                 bg=PANEL2).pack(side="left", padx=(0, 8))
        tk.Label(top_row, text=label, font=(FONT, 14, "bold"),
                 fg=color, bg=PANEL2).pack(side="left")
        tk.Label(info, text=desc, font=(FONT, 9),
                 fg=GRAY, bg=PANEL2, anchor="w").pack(fill="x", pady=(5, 0))

        btn = tk.Button(card, text="  >  ", command=cmd,
                        bg=color, fg=BG, font=(FONT, 14, "bold"),
                        relief="flat", cursor="hand2", padx=16, pady=10)
        btn.pack(side="right")

        for w in (card, info, top_row):
            w.bind("<Button-1>", lambda e, c=cmd: c())
        card.bind("<Enter>", lambda e: card.configure(bg="#1e1e1e"))
        card.bind("<Leave>", lambda e: card.configure(bg=PANEL2))


# ==============================================================================
#  PANTALLA 2 -- Submenu Optimizar
# ==============================================================================

class OptimizeMenuScreen(tk.Frame):
    NAME = "optimize_menu"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app = app
        self._build()

    def _build(self):
        build_topbar(self, self.app,
                     "OPTIMIZAR", "Elegi el modo",
                     back_to="main", accent=ACCENT)

        body = tk.Frame(self, bg=BG)
        body.pack(expand=True, fill="both", padx=60, pady=16)

        opts = [
            ("1", "Optimizacion Completa",
             f"Marca los {len(OPTIMIZATIONS) - len(IRREVERSIBLE)} modulos reversibles de {len(OPTIMIZATIONS)}",
             GREEN,
             lambda: self.app.show("selection",
                                    mode="all",
                                    back_to="optimize_menu",
                                    title="Optimizacion Completa",
                                    color=GREEN)),

            ("2", "Optimizacion Recomendada",
             f"Solo {len(RECOMMENDED)} modulos, todos reversibles",
             ACCENT,
             lambda: self.app.show("selection",
                                    mode="recommended",
                                    back_to="optimize_menu",
                                    title="Optimizacion Recomendada",
                                    color=ACCENT)),

            ("3", "Restaurar Config Predeterminada",
             "Vuelve al estado anterior a cualquier optimizacion",
             YELLOW,
             self._restore),

            ("4", "Cargar Config Guardada",
             "Ejecuta una configuracion que hayas guardado anteriormente",
             PURPLE,
             lambda: self.app.show("load_config")),
        ]

        for num, title, desc, color, cmd in opts:
            self._card(body, num, title, desc, color, cmd)

    def _card(self, parent, num, title, desc, color, cmd):
        card = tk.Frame(parent, bg=PANEL2, pady=15, padx=22, cursor="hand2")
        card.pack(fill="x", pady=4)

        tk.Label(card, text=num, font=(FONT, 22, "bold"),
                 fg=color, bg=PANEL2, width=3).pack(side="left", padx=(0, 14))

        info = tk.Frame(card, bg=PANEL2)
        info.pack(side="left", fill="both", expand=True)
        tk.Label(info, text=title, font=(FONT, 12, "bold"),
                 fg=color, bg=PANEL2, anchor="w").pack(fill="x")
        tk.Label(info, text=desc, font=(FONT, 9),
                 fg=GRAY, bg=PANEL2, anchor="w").pack(fill="x", pady=(3,0))

        btn = tk.Button(card, text=" > ", command=cmd,
                        bg=color, fg=BG, font=(FONT, 11, "bold"),
                        relief="flat", cursor="hand2", padx=14, pady=7)
        btn.pack(side="right")

        for w in (card, info):
            w.bind("<Button-1>", lambda e, c=cmd: c())
        card.bind("<Enter>", lambda e: card.configure(bg="#1e1e1e"))
        card.bind("<Leave>", lambda e: card.configure(bg=PANEL2))

    def _restore(self):
        if not original_items():
            messagebox.showwarning(
                "Sin back ups disponibles",
                "No hay back ups: el optimizer todavia no ha cambiado nada."
            )
            return
        if messagebox.askyesno(
            "Restaurar config original",
            "Volver al estado anterior a cualquier optimizacion?\n\n"
            "Registro, servicios y plan de energia. Los archivos borrados\n"
            "por las limpiezas no se pueden recuperar."
        ):
            self.app.run_tasks(
                [(restore_defaults_wrap, "Restaurar configuracion original")],
                "Restaurando configuracion original...",
            )


# ==============================================================================
#  PANTALLA 3 -- Seleccion de modulos
# ==============================================================================

class SelectionScreen(tk.Frame):
    NAME = "selection"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app    = app
        self._back  = "main"
        self._color = ACCENT
        self.checks: list[tuple[tk.BooleanVar, object, str]] = []
        self._topbar_host = tk.Frame(self, bg=BG)
        self._topbar_host.pack(fill="x")
        self._build_list()
        self._build_bottom()

    def _build_list(self):
        mid = tk.Frame(self, bg=BG)
        mid.pack(fill="both", expand=True, padx=14, pady=(6, 0))

        self._canvas = tk.Canvas(mid, bg=BG, highlightthickness=0)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self._canvas.yview)
        self._inner = tk.Frame(self._canvas, bg=BG)

        self._inner.bind(
            "<Configure>",
            lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        )
        self._canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)
        self._canvas.bind_all(
            "<MouseWheel>",
            lambda e: self._canvas.yview_scroll(int(-1*(e.delta/120)), "units")
        )

        self.checks.clear()
        for label, func in OPTIMIZATIONS:
            is_rec = label in RECOMMENDED
            var    = tk.BooleanVar(value=False)
            row    = tk.Frame(self._inner, bg=BG)
            row.pack(fill="x", padx=6, ipady=2)
            lost   = label in IRREVERSIBLE
            tk.Label(row, text="*" if is_rec else "!" if lost else " ",
                     fg=GREEN if is_rec else ORANGE,
                     bg=BG, font=(FONT, 11, "bold"), width=2).pack(side="left")
            cb = tk.Checkbutton(
                row, text=label, variable=var,
                font=(FONT, 9), fg=WHITE, bg=BG,
                selectcolor=PANEL2, activebackground=BG,
                activeforeground=ACCENT, anchor="w",
                wraplength=840, justify="left",
            )
            cb.pack(side="left", fill="x", expand=True)
            self.checks.append((var, func, label))

    def _build_bottom(self):
        leg = tk.Frame(self, bg=PANEL, pady=4)
        leg.pack(fill="x")
        tk.Label(leg, text="*  Recomendado     !  Borra archivos (no reversible)     sin marca = avanzado",
                 font=(FONT, 8), fg=GRAY, bg=PANEL).pack(side="left", padx=14)

        bottom = tk.Frame(self, bg=PANEL, pady=10)
        bottom.pack(fill="x", padx=10, pady=(2, 8))

        lf = tk.Frame(bottom, bg=PANEL)
        lf.pack(side="left")
        for text, color, cmd in [
            ("Seleccionar todo",  WHITE, self._select_all),
            ("Ninguno",           GRAY,  self._deselect_all),
            ("Solo recomendados", GREEN, self._select_recommended),
        ]:
            b = tk.Button(lf, text=text, command=cmd,
                          bg=PANEL2, fg=color, font=(FONT, 9),
                          relief="flat", cursor="hand2", padx=10, pady=4)
            b.pack(side="left", padx=3)
            b.bind("<Enter>", lambda e, w=b: w.configure(bg="#2b2b2b"))
            b.bind("<Leave>", lambda e, w=b: w.configure(bg=PANEL2))

        self._save_btn = tk.Button(
            bottom, text="Guardar config",
            command=self._save_config,
            bg=PANEL2, fg=YELLOW, font=(FONT, 9),
            relief="flat", cursor="hand2", padx=12, pady=4
        )
        self._save_btn.pack(side="left", padx=20)

        self._run_btn = tk.Button(
            bottom, text="  EJECUTAR SELECCION  ",
            command=self._run,
            bg=ACCENT, fg=BG, font=(FONT, 11, "bold"),
            relief="flat", cursor="hand2", padx=20, pady=7
        )
        self._run_btn.pack(side="right", padx=6)

    def on_show(self, mode: str = "all", back_to: str = "main",
                title: str = "Seleccion", color: str = ACCENT):
        self._back  = back_to
        self._color = color
        for w in self._topbar_host.winfo_children():
            w.destroy()
        build_topbar(self._topbar_host, self.app,
                     title, "", back_to=back_to, accent=color)
        self._run_btn.configure(bg=color)
        if mode == "all":
            for var, _, label in self.checks:
                var.set(label not in IRREVERSIBLE)
        elif mode == "recommended":
            self._select_recommended()
        else:
            self._deselect_all()

    def _select_all(self):
        for var, _, __ in self.checks: var.set(True)

    def _deselect_all(self):
        for var, _, __ in self.checks: var.set(False)

    def _select_recommended(self):
        for var, _, label in self.checks:
            var.set(label in RECOMMENDED)

    def _save_config(self):
        selected = [label for var, _, label in self.checks if var.get()]
        if not selected:
            messagebox.showwarning("Nada seleccionado",
                                   "Selecciona al menos un modulo para guardar.")
            return
        name = simpledialog.askstring(
            "Guardar configuracion", "Nombre para esta configuracion:", parent=self
        )
        if not name or not name.strip(): return
        safe = "".join(c for c in name.strip() if c not in r'\/:*?"<>|').strip()
        if not safe:
            messagebox.showerror("Nombre invalido",
                                 "El nombre contiene caracteres invalidos.")
            return
        path = CONFIGS_DIR / f"{safe}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"name": name.strip(), "selected": selected},
                      f, indent=2, ensure_ascii=False)
        messagebox.showinfo("Guardado",
                            f'Config "{safe}" guardada en configs guardadas\\{safe}.json')

    def _run(self):
        tasks = [(func, label) for var, func, label in self.checks if var.get()]
        if not tasks:
            messagebox.showwarning("Nada seleccionado",
                                   "Selecciona al menos un modulo.")
            return
        labels = ", ".join(l for _, l in tasks[:3])
        if len(tasks) > 3: labels += f" (+{len(tasks)-3} mas)"
        confirm_and_run(self.app, tasks, "Ejecutando optimizacion...", labels)


# ==============================================================================
#  PANTALLA 4 -- Cargar Config Guardada
# ==============================================================================

class LoadConfigScreen(tk.Frame):
    NAME = "load_config"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app    = app
        self._paths: list[Path] = []
        self._build()

    def on_show(self): self._refresh()

    def _build(self):
        build_topbar(self, self.app, "CONFIGS GUARDADAS", "",
                     back_to="optimize_menu", accent=PURPLE)

        info_bar = tk.Frame(self, bg=PANEL, pady=6)
        info_bar.pack(fill="x", padx=16, pady=(8, 0))
        self.info_lbl = tk.Label(info_bar, text="",
                                  font=(FONT, 9), fg=GRAY, bg=PANEL)
        self.info_lbl.pack(side="left", padx=10)
        tk.Label(info_bar, text=str(CONFIGS_DIR),
                 font=(FONT, 8), fg="#333", bg=PANEL).pack(side="right", padx=10)

        lf = tk.Frame(self, bg=BG)
        lf.pack(fill="both", expand=True, padx=16, pady=8)
        self.listbox = tk.Listbox(
            lf, bg=PANEL2, fg=WHITE, font=(FONT, 12),
            selectbackground=PURPLE, selectforeground=BG,
            relief="flat", activestyle="none", highlightthickness=0,
        )
        sb = ttk.Scrollbar(lf, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        self.detail_lbl = tk.Label(
            self, text="", font=(FONT, 8), fg=GRAY, bg=BG,
            justify="left", wraplength=900, anchor="w",
        )
        self.detail_lbl.pack(fill="x", padx=24, pady=(0, 4))

        bottom = tk.Frame(self, bg=PANEL, pady=10)
        bottom.pack(fill="x", padx=16, pady=(4, 10))
        tk.Button(bottom, text="Eliminar", command=self._delete,
                  bg=PANEL2, fg=RED, font=(FONT, 9),
                  relief="flat", cursor="hand2", padx=12, pady=4
                  ).pack(side="left", padx=4)
        tk.Button(bottom, text="  Cargar y Ejecutar  ", command=self._load_run,
                  bg=PURPLE, fg=BG, font=(FONT, 11, "bold"),
                  relief="flat", cursor="hand2", padx=20, pady=6
                  ).pack(side="right", padx=4)
        self._refresh()

    def _refresh(self):
        self.listbox.delete(0, "end")
        self._paths = sorted(
            p for p in CONFIGS_DIR.glob("*.json")
            if not p.name.startswith("_")
        )
        for p in self._paths:
            self.listbox.insert("end", f"   {p.stem}")
        n = len(self._paths)
        self.info_lbl.configure(
            text=f"{n} configuracion{'es' if n!=1 else ''} guardada{'s' if n!=1 else ''}"
        )
        self.detail_lbl.configure(text="")

    def _on_select(self, _=None):
        sel = self.listbox.curselection()
        if not sel:
            self.detail_lbl.configure(text=""); return
        try:
            with open(self._paths[sel[0]], encoding="utf-8") as f:
                cfg = json.load(f)
            items = cfg.get("selected", [])
            self.detail_lbl.configure(
                text=f"Modulos ({len(items)}): " + "  |  ".join(items))
        except Exception:
            self.detail_lbl.configure(text="No se pudo leer la config.")

    def _selected_path(self):
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showwarning("Sin seleccion", "Selecciona una config de la lista.")
            return None
        return self._paths[sel[0]]

    def _load_run(self):
        path = self._selected_path()
        if not path: return
        try:
            cfg = read_json(path)
            labels = set(cfg.get("selected", []))
        except (OSError, ValueError, AttributeError):
            messagebox.showerror("Config danada", "No se pudo leer la config.")
            return
        tasks = [(func, label) for label, func in OPTIMIZATIONS if label in labels]
        missing = labels - {label for _, label in tasks}
        if missing:
            messagebox.showwarning(
                "Modulos que ya no existen",
                "Se omiten:\n- " + "\n- ".join(sorted(missing)))
        if not tasks:
            return
        confirm_and_run(self.app, tasks, f"Config: {cfg.get('name', path.stem)}",
                        f"config:{path.stem}")

    def _delete(self):
        path = self._selected_path()
        if not path: return
        if messagebox.askyesno("Eliminar", f'Eliminar la config "{path.stem}"?'):
            path.unlink(); self._refresh()


# ==============================================================================
#  PANTALLA 5 -- Back Up / Restaurar
# ==============================================================================

class BackupScreen(tk.Frame):
    NAME = "backup"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app    = app
        self._paths: list[Path] = []
        self._build()

    def on_show(self): self._refresh()

    def _build(self):
        build_topbar(self, self.app, "BACK UP", "Crea y restaura snapshots del sistema",
                     back_to="main", accent=ORANGE)

        # -- info bar
        info_bar = tk.Frame(self, bg=PANEL, pady=6)
        info_bar.pack(fill="x", padx=16, pady=(10, 0))
        self.count_lbl = tk.Label(info_bar, text="",
                                   font=(FONT, 9), fg=GRAY, bg=PANEL)
        self.count_lbl.pack(side="left", padx=10)
        tk.Label(info_bar, text=str(BACKUPS_DIR),
                 font=(FONT, 8), fg="#333", bg=PANEL).pack(side="right", padx=10)

        # -- lista de backups
        lf = tk.Frame(self, bg=BG)
        lf.pack(fill="both", expand=True, padx=16, pady=8)

        self.listbox = tk.Listbox(
            lf, bg=PANEL2, fg=WHITE, font=(FONT, 11),
            selectbackground=ORANGE, selectforeground=BG,
            relief="flat", activestyle="none", highlightthickness=0,
        )
        sb = ttk.Scrollbar(lf, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        # detalle del backup seleccionado
        self.detail_lbl = tk.Label(
            self, text="", font=(FONT, 8), fg=GRAY, bg=BG,
            justify="left", wraplength=900, anchor="w",
        )
        self.detail_lbl.pack(fill="x", padx=24, pady=(0, 4))

        # -- botones
        bottom = tk.Frame(self, bg=PANEL, pady=10)
        bottom.pack(fill="x", padx=16, pady=(4, 10))

        tk.Button(bottom,
                  text="+ Crear Back Up ahora",
                  command=self._create_manual,
                  bg=ORANGE, fg=BG, font=(FONT, 10, "bold"),
                  relief="flat", cursor="hand2", padx=16, pady=6
                  ).pack(side="left", padx=4)

        tk.Button(bottom,
                  text="Eliminar",
                  command=self._delete,
                  bg=PANEL2, fg=RED, font=(FONT, 9),
                  relief="flat", cursor="hand2", padx=12, pady=4
                  ).pack(side="left", padx=6)

        tk.Button(bottom,
                  text="  Restaurar este Back Up  ",
                  command=self._restore,
                  bg=ORANGE, fg=BG, font=(FONT, 11, "bold"),
                  relief="flat", cursor="hand2", padx=20, pady=6
                  ).pack(side="right", padx=4)

        self._refresh()

    def _refresh(self):
        self.listbox.delete(0, "end")
        self._paths = numbered_backups()
        for p in self._paths:
            try:
                with open(p, encoding="utf-8") as f:
                    meta = json.load(f)
                created = meta.get("created", "")
                label   = meta.get("label", "manual")
                entry   = f"   {p.stem}   {created}   {label[:60]}"
            except Exception:
                entry = f"   {p.stem}"
            self.listbox.insert("end", entry)

        n = len(self._paths)
        self.count_lbl.configure(
            text=f"{n} back up{'s' if n!=1 else ''} almacenado{'s' if n!=1 else ''}"
        )
        self.detail_lbl.configure(text="")

    def _on_select(self, _=None):
        sel = self.listbox.curselection()
        if not sel:
            self.detail_lbl.configure(text=""); return
        try:
            with open(self._paths[sel[0]], encoding="utf-8") as f:
                meta = json.load(f)
            n    = len(payload_items(meta))
            lbl  = meta.get("label", "")
            date = meta.get("created", "")
            self.detail_lbl.configure(
                text=f"Creado: {date}   |   Valores guardados: {n}   |   {lbl}"
            )
        except Exception:
            self.detail_lbl.configure(text="No se pudo leer el back up.")

    def _selected_path(self):
        sel = self.listbox.curselection()
        if not sel:
            messagebox.showwarning("Sin seleccion",
                                   "Selecciona un back up de la lista.")
            return None
        return self._paths[sel[0]]

    def _create_manual(self):
        if not messagebox.askyesno(
            "Crear Back Up",
            "Guardar el estado actual de todo lo que el optimizer puede cambiar?"
        ):
            return

        def _task(log):
            path = save_numbered_backup(snapshot_full_system(), label="manual")
            log(f"[BAK] Back up guardado -> {path.name}")

        self.app.run_tasks([(_task, "Back up manual")], "Creando back up...")

    def _restore(self):
        path = self._selected_path()
        if not path: return
        try:
            meta = read_json(path)
        except (OSError, ValueError):
            messagebox.showerror("Back up danado", "No se pudo leer el back up.")
            return
        if not messagebox.askyesno(
            "Restaurar Back Up",
            f"Restaurar el sistema desde {path.name}?\n"
            f"Creado: {meta.get('created', '')}\n\n"
            "Se revierte solo lo que ese back up contiene."
        ):
            return

        def _task(log):
            restore_items(payload_items(meta), log)

        self.app.run_tasks([(_task, f"Restaurar desde {path.name}")],
                           f"Restaurando desde {path.name}...")

    def _delete(self):
        path = self._selected_path()
        if not path: return
        if messagebox.askyesno("Eliminar", f'Eliminar "{path.name}"?'):
            path.unlink(); self._refresh()


# ==============================================================================
#  PANTALLA 7 -- Optimizacion por Juego (sesion temporal)
# ==============================================================================

class GameScreen(tk.Frame):
    NAME = "games"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app          = app
        self._selected    = None   # dict del juego seleccionado
        self._build()

    def on_show(self):
        self._refresh_session_bar()

    def _build(self):
        build_topbar(self, self.app, "OPTIMIZAR JUEGO",
                     "Perfil temporal — se revierte solo",
                     back_to="main", accent=GREEN)

        # -- barra de sesion activa
        self._sess_bar = tk.Frame(self, bg=PANEL, pady=6)
        self._sess_bar.pack(fill="x", padx=16, pady=(6, 0))
        self._sess_lbl = tk.Label(self._sess_bar, text="",
                                   font=(FONT, 9, "bold"), fg=GREEN, bg=PANEL)
        self._sess_lbl.pack(side="left", padx=10)
        self._revert_btn = tk.Button(
            self._sess_bar, text="Revertir ahora",
            command=self._revert_now,
            bg=RED, fg=BG, font=(FONT, 9, "bold"),
            relief="flat", cursor="hand2", padx=10, pady=3
        )

        # -- cuerpo: lista izquierda + detalle derecho
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=8)

        # lista de juegos
        left = tk.Frame(body, bg=PANEL2, width=260)
        left.pack(side="left", fill="y", padx=(0, 8))
        left.pack_propagate(False)

        tk.Label(left, text="Selecciona el juego",
                 font=(FONT, 9, "bold"), fg=GREEN, bg=PANEL2
                 ).pack(anchor="w", padx=10, pady=(8, 4))

        lf = tk.Frame(left, bg=PANEL2)
        lf.pack(fill="both", expand=True, padx=4)

        self._listbox = tk.Listbox(
            lf, bg=BG, fg=WHITE, font=(FONT, 10),
            selectbackground=GREEN, selectforeground=BG,
            relief="flat", activestyle="none", highlightthickness=0,
            borderwidth=0,
        )
        sb = ttk.Scrollbar(lf, command=self._listbox.yview)
        self._listbox.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._listbox.pack(fill="both", expand=True)

        for g in GAMES_CATALOG:
            self._listbox.insert("end", f"  {g['emoji']}  {g['name']}")

        self._listbox.bind("<<ListboxSelect>>", self._on_game_select)

        # panel de detalle
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True)

        self._game_title = tk.Label(right, text="<- Selecciona un juego",
                                     font=(FONT, 14, "bold"), fg=GREEN, bg=BG,
                                     anchor="w")
        self._game_title.pack(fill="x", pady=(4, 8))

        self._detail_box = scrolledtext.ScrolledText(
            right, font=(FONT, 9), bg=PANEL2, fg=WHITE,
            relief="flat", wrap="word", state="disabled",
            height=12,
        )
        self._detail_box.pack(fill="both", expand=True)
        self._detail_box.tag_config("ok",  foreground=GREEN)
        self._detail_box.tag_config("tip", foreground=YELLOW)
        self._detail_box.tag_config("warn",foreground=ORANGE)

        # barra inferior
        bottom = tk.Frame(self, bg=PANEL, pady=10)
        bottom.pack(fill="x", padx=12, pady=(4, 8))

        self._info_lbl = tk.Label(
            bottom,
            text="Usa 'Reiniciar', no 'Apagar' (el inicio rapido no cuenta).\nLas caches borradas se regeneran solas.",
            font=(FONT, 8), fg=GRAY, bg=PANEL, justify="left"
        )
        self._info_lbl.pack(side="left", padx=8)

        self._apply_btn = tk.Button(
            bottom, text="  ACTIVAR PARA ESTA SESION  ",
            command=self._activate,
            bg=GREEN, fg=BG, font=(FONT, 11, "bold"),
            relief="flat", cursor="hand2", padx=20, pady=7,
            state="disabled",
        )
        self._apply_btn.pack(side="right", padx=6)

        self._refresh_session_bar()

    # -- helpers ---------------------------------------------------------------

    def _refresh_session_bar(self):
        name = get_active_game_name()
        if name:
            self._sess_lbl.configure(text=session_text(name))
            self._revert_btn.pack(side="right", padx=8)
        else:
            self._sess_lbl.configure(text="Sin sesion activa")
            self._revert_btn.pack_forget()

    def _on_game_select(self, _=None):
        sel = self._listbox.curselection()
        if not sel:
            return
        game = GAMES_CATALOG[sel[0]]
        self._selected = game
        self._game_title.configure(text=f"{game['emoji']}  {game['name']}")

        # armar resumen de tweaks
        self._detail_box.configure(state="normal")
        self._detail_box.delete("1.0", "end")

        tweaks = [
            ("ok", f"CPU/IO High  ->  {', '.join(game['exes'][:2])}{'...' if len(game['exes'])>2 else ''}"),
            ("ok", "Win32PrioritySeparation = 38"),
            ("ok", "GPU Priority 8 / Priority 6 (tarea Games)"),
            ("ok", "Game Bar y DVR desactivados"),
            ("ok", "Plan de energia propio: aparcado de nucleos desactivado"),
        ]
        for flag, description in (
            ("hags",    "HAGS activado  (tras reiniciar)"),
            ("pstates", "P-States desactivados, solo NVIDIA  (tras reiniciar)"),
            ("memory",  "DisablePagingExecutive  (tras reiniciar)"),
            ("workers", "Worker Threads = 64  (tras reiniciar)"),
            ("nagle",   "Nagle desactivado por interfaz  (tras reiniciar)"),
            ("mouse",   "Aceleracion de raton desactivada"),
            ("usb",     "USB selective suspend desactivado"),
            ("cpperf",  "Aparcado tambien desactivado en nucleos clase 1 (CPPERF)"),
        ):
            if game[flag]:
                tweaks.append(("ok", description))
        if game.get("extra_reg"):
            tweaks.append(("ok", "Network Throttling desactivado"))
        if game.get("cache"):
            tweaks.append(("ok", f"Limpieza de shader/cache ({len(game['cache'])} rutas)"))

        tweaks.append(("tip", ""))
        if needs_reboot(game):
            tweaks.append(("warn", "REINICIA para activar lo marcado. El perfil dura ese arranque"))
            tweaks.append(("warn", "y se revierte solo en el segundo reinicio."))
        else:
            tweaks.append(("tip", "Se revierte solo al reiniciar el PC."))
        tweaks.append(("tip", "O usa 'Revertir ahora' cuando quieras."))

        for tag, text in tweaks:
            self._detail_box.insert("end", f"  {'[+]' if tag=='ok' else '[!]' if tag=='warn' else '[i]'}  {text}\n", tag)

        self._detail_box.configure(state="disabled")
        self._apply_btn.configure(state="normal")

    def _activate(self):
        if not self._selected:
            return
        game = self._selected

        extra = ""
        if game_session_active():
            extra = f"\nPrimero se revierte la sesion actual: {get_active_game_name()}."
        if not messagebox.askyesno(
            "Activar perfil de juego",
            f"Activar perfil para {game['name']}?\n\n"
            "Es temporal y se guarda un back up antes de cada cambio."
            + extra
        ):
            return

        run_screen: RunScreen = self.app.screens["run"]
        run_screen.set_title(f"{game['emoji']}  {game['name']}  — Activando perfil...")
        self.app.show("run")
        run_screen.start_game_profile(game)

    def _revert_now(self):
        if not messagebox.askyesno(
            "Revertir sesion",
            "Revertir la sesion de juego ahora?\n\n"
            "Lo que se lee al arrancar termina de revertirse al reiniciar."
        ):
            return
        self.app.run_tasks([(revert_game_session_now, "Revertir sesion de juego")],
                           "Revirtiendo sesion de juego...")


# ==============================================================================
#  PANTALLA 8 -- Ejecucion con log
# ==============================================================================

class RunScreen(tk.Frame):
    NAME = "run"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app           = app
        self.busy          = False
        self._backup_label = ""
        self._ui: queue.Queue = queue.Queue()   # Tk solo se toca desde su hilo
        self._build()
        self._pump()

    def _build(self):
        tk.Frame(self, bg=GREEN, height=5).pack(fill="x")

        hdr = tk.Frame(self, bg=PANEL, pady=12)
        hdr.pack(fill="x")
        self.title_lbl = tk.Label(hdr, text="Ejecutando...",
                                   font=(FONT, 13, "bold"), fg=GREEN, bg=PANEL)
        self.title_lbl.pack(side="left", padx=20)

        self.log_box = scrolledtext.ScrolledText(
            self, font=(FONT, 9), bg="#080808", fg=WHITE,
            insertbackground=ACCENT, relief="flat", wrap="word", state="disabled",
        )
        self.log_box.pack(fill="both", expand=True, padx=12, pady=8)
        self.log_box.tag_config("ok",  foreground=GREEN)
        self.log_box.tag_config("err", foreground=RED)
        self.log_box.tag_config("hdr", foreground=ACCENT, font=(FONT, 9, "bold"))
        self.log_box.tag_config("del", foreground=YELLOW)
        self.log_box.tag_config("bak", foreground=ORANGE, font=(FONT, 9, "bold"))

        bottom = tk.Frame(self, bg=PANEL, pady=10)
        bottom.pack(fill="x", padx=12, pady=(0, 4))

        self.progress = ttk.Progressbar(bottom, mode="indeterminate", length=240)
        self.progress.pack(side="left", padx=8)

        self.status_lbl = tk.Label(bottom, text="",
                                    font=(FONT, 9), fg=GRAY, bg=PANEL)
        self.status_lbl.pack(side="left", padx=8)

        self.back_btn = tk.Button(
            bottom, text="<-  Volver al menu",
            command=lambda: self.app.show("main"),
            bg=PANEL2, fg=WHITE, font=(FONT, 9, "bold"),
            relief="flat", cursor="hand2", padx=14, pady=5, state="disabled",
        )
        self.back_btn.pack(side="right", padx=8)
        self.back_btn.bind("<Enter>", lambda e: self.back_btn.configure(fg=ACCENT))
        self.back_btn.bind("<Leave>", lambda e: self.back_btn.configure(fg=WHITE))

    def set_title(self, title: str):
        self.title_lbl.configure(text=title)

    def set_backup_label(self, label: str):
        self._backup_label = label

    def _pump(self):
        self.after(50, self._pump)
        while not self._ui.empty():
            self._ui.get_nowait()()

    def _log(self, line: str):
        self._ui.put(lambda: self._write(line))

    def _status(self, line: str):
        self._ui.put(lambda: self.status_lbl.configure(text=line))

    def _write(self, line: str):
        self.log_box.configure(state="normal")
        if   line.startswith("OK"):   tag = "ok"
        elif line.startswith("ERR"):  tag = "err"
        elif line.startswith("[BAK"): tag = "bak"
        elif line.startswith("--"):   tag = "hdr"
        else:                         tag = ""
        self.log_box.insert("end", line + "\n", tag)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _launch(self, worker, *args):
        self.busy = True
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        self.back_btn.configure(state="disabled")
        self.progress.start(10)
        threading.Thread(target=worker, args=args, daemon=True).start()

    def _finish(self, status: str, title: str, message: str):
        def done():
            self.busy = False
            self.progress.stop()
            self.status_lbl.configure(text=status)
            self.back_btn.configure(state="normal")
            messagebox.showinfo(title, message)
        self._ui.put(done)

    def start(self, tasks: list):
        self._launch(self._worker, tasks, self._backup_label)

    def start_game_profile(self, game: dict):
        self._launch(self._worker_game, game)

    def _worker(self, tasks: list, label: str):
        modules = {func for _, func in OPTIMIZATIONS}
        changes = any(func in modules for func, _ in tasks)
        errors = 0
        try:
            if changes and game_session_active():
                self._log("-- Revirtiendo primero la sesion de juego activa --")
                if revert_game_session(self._log):
                    raise RuntimeError("no se pudo revertir la sesion de juego")
            backup = (Journal(_next_backup_path(), {"label": label or "optimizacion"})
                      if changes else None)
            with recording(backup) if backup else nullcontext():
                for idx, (func, name) in enumerate(tasks, 1):
                    self._status(f"[{idx}/{len(tasks)}]  {name}...")
                    try:
                        func(self._log)
                    except Exception as e:
                        errors += 1
                        self._log(f"ERR {name}: {e}")
            if backup and backup.path.exists():
                self._log(f"[BAK] Back up guardado -> {backup.path.name}")
        except Exception as e:
            errors += 1
            self._log(f"ERR {e}")
        self._finish(
            "Listo." if not errors else f"Terminado con {errors} errores.",
            "Completado",
            "Proceso finalizado. Revisa el registro.\n"
            "Algunos cambios toman efecto al reiniciar el PC.")

    def _worker_game(self, game: dict):
        try:
            ok = activate_game(game, self._log)
        except Exception as e:
            self._log(f"ERR {e}")
            ok = False
        if not ok:
            self._finish("No se activo el perfil.", "Error",
                         "No se pudo activar el perfil. Revisa el registro.")
            return
        message = f"Perfil de {game['name']} activado.\n\n"
        if needs_reboot(game):
            message += ("Reinicia para activar todo. Se revierte solo en el "
                        "segundo reinicio.")
        else:
            message += "Se revierte solo al reiniciar el PC."
        self._finish(f"Activo: {game['name']}", "Perfil activado", message)


# ==============================================================================
#  Entry point
# ==============================================================================

def main():
    # -- modo silencioso: restaurar sesion de juego (llamado por tarea de Windows)
    if "--restore-game" in sys.argv:
        idx  = sys.argv.index("--restore-game")
        path = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else str(GAME_SESSION_FILE)
        _silent_restore_game(path)
        sys.exit(0)

    if not is_admin():
        try:
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable,
                " ".join(f'"{a}"' for a in [Path(__file__).resolve(), *sys.argv[1:]]),
                None, 1
            )
        except Exception:
            pass
        sys.exit(0)
    App().mainloop()


if __name__ == "__main__":
    main()

