"""
=============================================================
  WINDOWS GAMING OPTIMIZER  --  FiveM / GTA V
  Requires: Windows 10/11, Python 3.9+, pywebview, run as Administrator

  optimizer.py        <- optimizaciones, back ups y entrada
  games.py               <- catalogo de juegos y portadas
  webui.py + ui/         <- interfaz
  configs guardadas/     <- configs del usuario
  back_ups/
    original.json        <- estado previo al primer cambio
    back_up1.json, ...   <- estado previo a cada ejecucion
=============================================================
"""

from __future__ import annotations

import ctypes, sys, os, re, subprocess, shutil, winreg, json, time
from ctypes import wintypes
from contextlib import contextmanager, nullcontext
from pathlib import Path
from datetime import datetime
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from games import GAMES_CATALOG, installed_exes
from tweaks import TWEAKS, with_setting
import nvidia
import tweaks_perf  # noqa: F401  (agrega sus modulos a TWEAKS)

VERSION = "2.4.0"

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


def service_exists(name: str) -> bool:
    try:
        read_reg(HKLM, fr"{SERVICES_KEY}\{name}", "Start")
        return True
    except FileNotFoundError:
        return False


def disable_service(name: str, log) -> bool:
    if not service_exists(name):
        log(f"    Este Windows no tiene el servicio {name} (skip)")
        return True
    try:
        record(item_key("service", name), lambda: _service_item(name))
        run_checked(["sc", "config", name, "start=", "disabled"])
        run(["sc", "stop", name])
        log(f"OK  Servicio {name} desactivado")
        return True
    except Exception as e:
        log(f"ERR servicio {name}: {e}")
        return False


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


# -- memoria ---------------------------------------------------------------------
class _Privilege(ctypes.Structure):
    _fields_ = [("count", wintypes.DWORD), ("luid", ctypes.c_int64), ("flags", wintypes.DWORD)]
    _pack_ = 4


def purge_standby_list(log):
    """Vacia la lista de memoria en espera (lo que hace RAMMap de Microsoft)."""
    advapi, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                        ctypes.POINTER(wintypes.HANDLE)]
    token = wintypes.HANDLE()
    advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x28, ctypes.byref(token))
    luid = ctypes.c_int64()
    advapi.LookupPrivilegeValueW(None, "SeProfileSingleProcessPrivilege", ctypes.byref(luid))
    privilege = _Privilege(1, luid.value, 2)
    advapi.AdjustTokenPrivileges(token, False, ctypes.byref(privilege), 0, None, None)
    command = ctypes.c_int(4)                            # MemoryPurgeStandbyList
    status = ctypes.windll.ntdll.NtSetSystemInformation(80, ctypes.byref(command), 4)
    kernel.CloseHandle(token)
    if status:
        raise RuntimeError(f"Windows no permitio vaciar la memoria (0x{status & 0xFFFFFFFF:08X})")
    log("OK  Memoria en espera vaciada")


# -- panel de NVIDIA -------------------------------------------------------------
def _nvidia_item(ident: int) -> dict:
    return {"kind": "nvidia", "id": ident, "value": nvidia.get(ident)}


def set_nvidia(ident: int, value: int):
    record(item_key("nvidia", str(ident)), lambda: _nvidia_item(ident))
    nvidia.put(ident, value)


_RESTORERS = {"reg": _restore_reg, "service": _restore_service, "power": _restore_power,
              "nvidia": lambda item: nvidia.put(item["id"], item["value"])}


def restore_items(items: dict, log) -> int:
    """Restaura en orden inverso al de los cambios. Retorna cuantos fallaron."""
    ok_n = err_n = 0
    mouse = False
    for item in reversed(list(items.values())):
        kind = item.get("kind", "reg")
        what = (f"{item.get('path')}\\{item.get('name')}" if kind == "reg"
                else f"{kind} {item.get('name') or item.get('previous') or item.get('id')}")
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
        failed = sum(not disable_service(name, log) for name in services)
        for entry in values():
            ok, msg = set_reg(*entry)
            log(msg)
            failed += not ok
        if failed:
            raise RuntimeError(f"{failed} valores no se pudieron cambiar")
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


# Etiquetas que tambien usa el diagnostico
GAME_MODE = "Enable Windows Game Mode"
WINDOWED = "Windowed games optimizations (Win11)"
DX_PREFS_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"
DX_PREFS_NAME = "DirectXUserGlobalSettings"

opt_game_mode = module(
    "Activar Modo de juego de Windows",
    lambda: [(HKCU, r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1)])


def _windowed_values():
    if sys.getwindowsversion().build < 22621:          # solo Windows 11 22H2 o posterior
        return []
    try:
        current = read_reg(HKCU, DX_PREFS_KEY, DX_PREFS_NAME)[0]
    except FileNotFoundError:
        current = ""
    merged = with_setting(current, "SwapEffectUpgradeEnable", 1)
    return [(HKCU, DX_PREFS_KEY, DX_PREFS_NAME, merged, winreg.REG_SZ)]


def opt_windowed_games(log):
    log("-- Optimizaciones para juegos en ventana --")
    values = _windowed_values()
    if not values:
        log("    Necesita Windows 11 22H2 o posterior (skip)")
    for entry in values:
        log(set_reg(*entry)[1])


opt_windowed_games.values = _windowed_values


# -- lista maestra -------------------------------------------------------------
OPTIMIZATIONS: list[tuple[str, object]] = [
    (GAME_MODE,                               opt_game_mode),
    (WINDOWED,                                opt_windowed_games),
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

# Solo lo documentado que no quita funciones ni gasta mas energia
RECOMMENDED: set[str] = {GAME_MODE, WINDOWED}


class _Program:
    """Acceso a las funciones de este archivo desde tweaks.py."""

    def __getattr__(self, name):
        return globals()[name]


def _tweak_module(spec: dict):
    kinds = {str: winreg.REG_SZ, bytes: winreg.REG_BINARY, int: winreg.REG_DWORD}

    def values():
        found = spec["values"]() if callable(spec["values"]) else spec["values"] or []
        return [(HIVE_KEYS[hive], path, name, value, kinds[type(value)])
                for hive, path, name, value in found]

    def extra(log):
        if spec["run"]:
            spec["run"](_Program(), log)

    if spec["values"] is None:
        def apply(log):
            log(f"-- {spec['title']} --")
            if spec["nvidia"]:
                if not nvidia.available():
                    log("    No hay gráfica NVIDIA (skip)")
                    return
                set_nvidia(*spec["nvidia"])
                log(f"OK  Panel de NVIDIA: {spec['title']}")
            if sum(not disable_service(name, log) for name in spec["services"]):
                raise RuntimeError("no se pudo desactivar algún servicio")
            extra(log)
        apply.values, apply.services = values, spec["services"]
    else:
        write = module(spec["title"], values, spec["services"], spec["after"])

        def apply(log):
            write(log)
            if not values():
                log("    No hay nada que cambiar en este equipo")
            extra(log)
        apply.values, apply.services = values, spec["services"]
    if spec["applied"]:
        apply.applied = lambda: spec["applied"](_Program())
    if spec["nvidia"]:
        ident, wanted = spec["nvidia"]
        apply.nvidia = spec["nvidia"]
        apply.applied = lambda: nvidia.available() and nvidia.get(ident) == wanted

    def available() -> bool:
        """False si en este equipo no hay nada que este modulo pueda cambiar."""
        if spec["available"]:
            return spec["available"]()
        if spec["nvidia"]:
            return nvidia.available()
        if callable(spec["values"]):
            return bool(values())
        if spec["services"] and not spec["values"]:
            return any(service_exists(name) for name in spec["services"])
        return True

    apply.available = available
    return apply


for _spec in TWEAKS:
    OPTIMIZATIONS.append((_spec["key"], _tweak_module(_spec)))
    if _spec["irreversible"]:
        IRREVERSIBLE.add(_spec["key"])
    if _spec["recommended"]:
        RECOMMENDED.add(_spec["key"])


def is_available(func) -> bool:
    try:
        return func.available() if hasattr(func, "available") else True
    except (OSError, RuntimeError, ValueError):
        return False


def is_applied(func) -> bool | None:
    """True si el PC ya tiene lo que este modulo pondria; None si no se puede saber."""
    try:
        if hasattr(func, "applied"):
            return bool(func.applied())
        values = getattr(func, "values", list)()
        services = getattr(func, "services", ())
        if not values and not services:
            return None
        for hive, path, name, value, *_ in values:
            if read_reg(hive, path, name)[0] != value:
                return False
        present = [s for s in services if service_exists(s)]
        if services and not present and not values:
            return None
        return all(read_reg(HKLM, fr"{SERVICES_KEY}\{s}", "Start")[0] == 4 for s in present)
    except FileNotFoundError:
        return False
    except (OSError, RuntimeError, ValueError):
        return None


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
    if nvidia.available():
        for func in funcs:
            if hasattr(func, "nvidia"):
                ident = func.nvidia[0]
                items[item_key("nvidia", str(ident))] = _nvidia_item(ident)
    return items


# ==============================================================================
#  SISTEMA DE JUEGOS  --  perfiles temporales por juego
# ==============================================================================

# Ajustes que Windows solo lee al arrancar
REBOOT_FLAGS = ("hags", "pstates", "memory", "workers", "nagle")


def needs_reboot(game: dict) -> bool:
    return any(game.get(flag) for flag in REBOOT_FLAGS)

# -- aplicar perfil de juego ---------------------------------------------------

def game_exes(game: dict) -> list[str]:
    """Ejecutables del catalogo, los de FiveM y los del juego instalado."""
    exes = list(game["exes"])
    if game.get("fivem"):
        exes += fivem_game_exes()
    exes += installed_exes(game.get("steam"))
    return list({e.lower(): e for e in exes}.values())


def profile_values(game: dict) -> list:
    """Valores de registro de un perfil de juego."""
    out = []
    for exe in game_exes(game):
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
    exes = game_exes(game)
    log(f"OK  Prioridad alta: {', '.join(exes[:4])}" if exes else
        "    No se encontro el ejecutable (juego no instalado): se omite la prioridad")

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


def run_tasks(tasks: list, label: str, log, status=lambda text: None) -> int:
    """Ejecuta [(funcion, nombre)] con back up. Retorna el numero de errores."""
    modules = {func for _, func in OPTIMIZATIONS}
    changes = any(func in modules for func, _ in tasks)
    errors = 0
    try:
        if changes and game_session_active():
            log("-- Revirtiendo primero la sesion de juego activa --")
            if revert_game_session(log):
                raise RuntimeError("no se pudo revertir la sesion de juego")
        backup = (Journal(_next_backup_path(), {"label": label or "optimizacion"})
                  if changes else None)
        with recording(backup) if backup else nullcontext():
            for index, (func, name) in enumerate(tasks, 1):
                status(f"[{index}/{len(tasks)}]  {name}")
                try:
                    func(log)
                except Exception as e:
                    errors += 1
                    log(f"ERR {name}: {e}")
        if backup and backup.path.exists():
            log(f"[BAK] Back up guardado -> {backup.path.name}")
    except Exception as e:
        errors += 1
        log(f"ERR {e}")
    return errors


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
        pythonw = Path(sys.executable).with_name("pythonw.exe")   # sin consola
        try:
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", str(pythonw if pythonw.exists() else sys.executable),
                " ".join(f'"{a}"' for a in [Path(__file__).resolve(), *sys.argv[1:]]),
                None, 1
            )
        except Exception:
            pass
        sys.exit(0)

    import webui
    webui.run(sys.modules[__name__])


if __name__ == "__main__":
    main()

