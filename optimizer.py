"""
=============================================================
  WINDOWS GAMING OPTIMIZER  --  FiveM / GTA V  [SAFE]
  Requires: Python 3.8+  |  Run as Administrator

  optimizer/
    optimizer.py
    configs guardadas/     <- configs del usuario
    back_ups/              <- back_up1.json, back_up2.json ...
=============================================================
"""

import ctypes, sys, os, subprocess, shutil, winreg, json, threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, simpledialog
from pathlib import Path
from datetime import datetime

# -- rutas ---------------------------------------------------------------------
BASE_DIR    = Path(__file__).parent
CONFIGS_DIR = BASE_DIR / "configs guardadas"
BACKUPS_DIR = BASE_DIR / "back_ups"
CONFIGS_DIR.mkdir(exist_ok=True)
BACKUPS_DIR.mkdir(exist_ok=True)

GAME_SESSION_FILE = BACKUPS_DIR / "game_session.json"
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
GRAY   = "#555555"
FONT   = "Consolas"

# -- sistema de snapshot -------------------------------------------------------
_BACKUP_ENABLED = False
_BACKUP_DATA: dict = {}

HIVE_NAMES = {
    winreg.HKEY_LOCAL_MACHINE: "HKLM",
    winreg.HKEY_CURRENT_USER:  "HKCU",
    winreg.HKEY_USERS:         "HKU",
}
HIVE_KEYS = {v: k for k, v in HIVE_NAMES.items()}


def _snapshot(hive, path, name):
    """Guarda el valor actual del registro ANTES de modificarlo."""
    if not _BACKUP_ENABLED:
        return
    key_id = f"{HIVE_NAMES.get(hive,'?')}||{path}||{name}"
    if key_id in _BACKUP_DATA:
        return
    try:
        k = winreg.OpenKey(hive, path)
        val, typ = winreg.QueryValueEx(k, name)
        winreg.CloseKey(k)
        if isinstance(val, bytes):
            val = list(val)
        _BACKUP_DATA[key_id] = {
            "hive": HIVE_NAMES.get(hive), "path": path,
            "name": name, "type": typ, "value": val, "existed": True,
        }
    except FileNotFoundError:
        _BACKUP_DATA[key_id] = {
            "hive": HIVE_NAMES.get(hive), "path": path,
            "name": name, "existed": False,
        }
    except Exception:
        pass


def _next_backup_path() -> Path:
    """Retorna back_ups/back_up1.json, back_up2.json, ... incrementando."""
    existing = sorted(
        int(p.stem.replace("back_up", ""))
        for p in BACKUPS_DIR.glob("back_up*.json")
        if p.stem.replace("back_up", "").isdigit()
    )
    n = (existing[-1] + 1) if existing else 1
    return BACKUPS_DIR / f"back_up{n}.json"


def save_numbered_backup(data: dict, label: str = "") -> Path:
    """Guarda data en back_upN.json y retorna la ruta."""
    path = _next_backup_path()
    payload = {
        "created":  datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "label":    label,
        "registry": data,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return path


def snapshot_full_system() -> dict:
    """
    Toma un snapshot manual (sin ejecutar optimizaciones).
    Lee todos los valores de las claves que el optimizer puede tocar.
    """
    snap: dict = {}
    for label, func in OPTIMIZATIONS:
        # activa el flag, corre la funcion en modo "dry" imposible,
        # pero es mas simple hacer una lectura directa de claves conocidas.
        pass  # se hace por la via directa abajo

    # lista de (hive, path, name) que el optimizer puede escribir
    entries = _all_registry_targets()
    for hive, path, name in entries:
        key_id = f"{HIVE_NAMES.get(hive,'?')}||{path}||{name}"
        try:
            k = winreg.OpenKey(hive, path)
            val, typ = winreg.QueryValueEx(k, name)
            winreg.CloseKey(k)
            if isinstance(val, bytes):
                val = list(val)
            snap[key_id] = {
                "hive": HIVE_NAMES.get(hive), "path": path,
                "name": name, "type": typ, "value": val, "existed": True,
            }
        except FileNotFoundError:
            snap[key_id] = {
                "hive": HIVE_NAMES.get(hive), "path": path,
                "name": name, "existed": False,
            }
        except Exception:
            pass
    return snap


def restore_from_backup(data: dict, log):
    """Restaura el sistema desde un dict de backup."""
    ok_n = err_n = 0
    for key_id, info in data.items():
        hive = HIVE_KEYS.get(info.get("hive"))
        path = info.get("path", "")
        name = info.get("name", "")
        if hive is None:
            continue
        if not info.get("existed", True):
            try:
                k = winreg.OpenKey(hive, path, 0, winreg.KEY_SET_VALUE)
                winreg.DeleteValue(k, name)
                winreg.CloseKey(k)
                log(f"DEL {path}\\{name}")
                ok_n += 1
            except Exception as e:
                log(f"ERR {path}\\{name}  ->  {e}")
                err_n += 1
        else:
            typ = info["type"]
            val = info["value"]
            if isinstance(val, list):
                val = bytes(val)
            ok, msg = set_reg(hive, path, name, val, typ)
            log(msg)
            if ok: ok_n += 1
            else:  err_n += 1
    log(f"-- Restauracion completa: {ok_n} OK, {err_n} errores.")
    log("OK  Reinicia el PC para que los cambios tomen efecto.")


def restore_defaults_wrap(log):
    """Funcion wrapper para la opcion Restaurar Config Predeterminada."""
    backups = sorted(
        p for p in BACKUPS_DIR.glob("back_up*.json")
        if p.stem.replace("back_up","").isdigit()
    )
    if not backups:
        log("ERR No hay backups en back_ups/. Ejecuta una optimizacion primero.")
        return
    oldest = backups[0]
    log(f"-- Restaurando desde {oldest.name} --")
    with open(oldest, encoding="utf-8") as f:
        payload = json.load(f)
    restore_from_backup(payload.get("registry", payload), log)


# -- helpers de sistema --------------------------------------------------------
def is_admin():
    try:    return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except: return False


def run_cmd(cmd: str) -> str:
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return (r.stdout + r.stderr).strip()


def set_reg(hive, path: str, name: str, value, reg_type=winreg.REG_DWORD):
    _snapshot(hive, path, name)
    try:
        key = winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, name, 0, reg_type, value)
        winreg.CloseKey(key)
        return True, f"OK  {path}\\{name}"
    except Exception as e:
        return False, f"ERR {path}\\{name}  ->  {e}"


# ==============================================================================
#  MODULOS DE OPTIMIZACION
# ==============================================================================

def opt_max_cpu_frequency(log):
    log("-- Max Processor Frequency (unhide setting) --")
    ok, msg = set_reg(
        winreg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Control\Power\PowerSettings"
        r"\54533251-82be-4824-96c1-47b60b740d00\75b0ae3f-bce0-45a7-8c89-c9611c25e100",
        "Attributes", 2)
    log(msg)


def opt_cpu_boost_desktop(log):
    log("-- CPU Boost / Desktop UI tweaks --")
    for path, name, val, rtype in [
        (r"S-1-5-18\Control Panel\Desktop", "DragFullWindows",          "1",  winreg.REG_SZ),
        (r"S-1-5-18\Control Panel\Desktop", "FontSmoothing",            "2",  winreg.REG_SZ),
        (r"S-1-5-18\Control Panel\Desktop", "FontSmoothingOrientation", 1,    winreg.REG_DWORD),
        (r"S-1-5-18\Control Panel\Desktop", "FontSmoothingType",        2,    winreg.REG_DWORD),
        (r"S-1-5-18\Control Panel\Desktop", "LockScreenAutoLockActive", "0",  winreg.REG_SZ),
    ]:
        ok, msg = set_reg(winreg.HKEY_USERS, path, name, val, rtype)
        log(msg)
    for name, val, rtype in [
        ("AutoRepeatDelay",        "75",   winreg.REG_SZ),
        ("AutoRepeatRate",         "15",   winreg.REG_SZ),
        ("BounceTime",             "0",    winreg.REG_SZ),
        ("DelayBeforeAcceptance",  "0",    winreg.REG_SZ),
        ("Flags",                  "0",    winreg.REG_SZ),
        ("Last BounceKey Setting", 0,      winreg.REG_DWORD),
        ("Last Valid Delay",       0,      winreg.REG_DWORD),
        ("Last Valid Repeat",      0,      winreg.REG_DWORD),
        ("Last Valid Wait",        0x3e8,  winreg.REG_DWORD),
        ("TCMinput",               0xff,   winreg.REG_DWORD),
        ("On",                     1,      winreg.REG_DWORD),
    ]:
        ok, msg = set_reg(winreg.HKEY_CURRENT_USER,
                          r"Control Panel\Accessibility\Keyboard Response",
                          name, val, rtype)
        log(msg)


def opt_games_multimedia(log):
    log("-- Multimedia SystemProfile / Games task (High priority) --")
    base = (r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
            r"\Multimedia\SystemProfile\Tasks\Games")
    for name, val, rtype in [
        ("Affinity",           0,       winreg.REG_DWORD),
        ("Background Only",    "False", winreg.REG_SZ),
        ("Clock Rate",         0x2710,  winreg.REG_DWORD),
        ("GPU Priority",       8,       winreg.REG_DWORD),
        ("Priority",           6,       winreg.REG_DWORD),
        ("Scheduling Category","High",  winreg.REG_SZ),
        ("SFIO Priority",      "High",  winreg.REG_SZ),
        ("Latency Sensitive",  "True",  winreg.REG_SZ),
    ]:
        ok, msg = set_reg(winreg.HKEY_LOCAL_MACHINE, base, name, val, rtype)
        log(msg)


def opt_gtav_cpu_priority(log):
    log("-- GTA V / FiveM process CPU priority class --")
    for exe, cls in [("GTA5.exe", 3), ("gtavlauncher.exe", 5), ("subprocess.exe", 5)]:
        path = (fr"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
                fr"\Image File Execution Options\{exe}\PerfOptions")
        ok, msg = set_reg(winreg.HKEY_LOCAL_MACHINE, path, "CpuPriorityClass", cls)
        log(msg)


def opt_port_thread_priority(log):
    log("-- Port Thread Priority (Print) --")
    ok, msg = set_reg(winreg.HKEY_LOCAL_MACHINE,
                      r"SYSTEM\CurrentControlSet\Control\Print",
                      "PortThreadPriority", 1)
    log(msg)


def opt_wake_up_cores(log):
    log("-- Wake Up Cores (processor parking) --")
    ok, msg = set_reg(
        winreg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Control\Power\PowerSettings"
        r"\54533251-82be-4824-96c1-47b60b740d00\0cc5b647-c1df-4637-891a-dec35c318583",
        "Attributes", 2)
    log(msg)


def opt_disable_gamebar_dvr(log):
    log("-- Disable Game Bar / Game DVR --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    hkcu = winreg.HKEY_CURRENT_USER
    for hive, path, vals in [
        (hkcu, r"SOFTWARE\Microsoft\GameBar",
               [("ShowStartupPanel", 0), ("GamePanelStartupTipIndex", 3),
                ("AllowAutoGameMode", 0), ("AutoGameModeEnabled", 0),
                ("UseNexusForGameBarEnabled", 0)]),
        (hkcu, r"System\GameConfigStore",
               [("GameDVR_Enabled", 0), ("GameDVR_FSEBehaviorMode", 2),
                ("GameDVR_FSEBehavior", 2), ("GameDVR_HonorUserFSEBehaviorMode", 1),
                ("GameDVR_DXGIHonorFSEWindowsCompatible", 1),
                ("GameDVR_EFSEFeatureFlags", 0), ("GameDVR_DSEBehavior", 2)]),
        (hklm, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR",
               [("AllowGameDVR", 0)]),
        (hkcu, r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR",
               [("AppCaptureEnabled", 0)]),
    ]:
        for name, val in vals:
            ok, msg = set_reg(hive, path, name, val)
            log(msg)


def opt_power_plan_performance(log):
    log("-- Power Plan / Performance tweaks --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hklm,
                      r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling",
                      "PowerThrottlingOff", 1)
    log(msg)
    ok, msg = set_reg(hklm, r"SYSTEM\CurrentControlSet\Control",
                      "SvcHostSplitThresholdInKB", 0x3838068)
    log(msg)


def opt_multimedia_profile_full(log):
    log("-- Full Multimedia SystemProfile (all tasks) --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    base = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
    for name, val in [
        ("NetworkThrottlingIndex", 0x0000000a),
        ("SystemResponsiveness",   0x0000000a),
        ("NoLazyMode",             1),
        ("LazyModeTimeout",        0x000249f0),
    ]:
        ok, msg = set_reg(hklm, base, name, val)
        log(msg)
    tasks = {
        "Audio":                [("Affinity",0x07),("Background Only","True",winreg.REG_SZ),("Clock Rate",0x2710),("GPU Priority",8),("Priority",6),("Scheduling Category","Medium",winreg.REG_SZ),("SFIO Priority","Normal",winreg.REG_SZ)],
        "Capture":              [("Affinity",0),("Background Only","True",winreg.REG_SZ),("Clock Rate",0x2710),("GPU Priority",8),("Priority",5),("Scheduling Category","Medium",winreg.REG_SZ),("SFIO Priority","Normal",winreg.REG_SZ)],
        "DisplayPostProcessing":[("Affinity",0),("Background Only","True",winreg.REG_SZ),("BackgroundPriority",0x18),("Clock Rate",0x2710),("GPU Priority",0x12),("Priority",8),("Scheduling Category","High",winreg.REG_SZ),("SFIO Priority","High",winreg.REG_SZ),("Latency Sensitive","True",winreg.REG_SZ)],
        "Distribution":        [("Affinity",0),("Background Only","True",winreg.REG_SZ),("Clock Rate",0x2710),("GPU Priority",8),("Priority",4),("Scheduling Category","Medium",winreg.REG_SZ),("SFIO Priority","Normal",winreg.REG_SZ)],
        "Games":               [("Affinity",0),("Background Only","False",winreg.REG_SZ),("Clock Rate",0x1388),("GPU Priority",0x12),("Priority",6),("Scheduling Category","High",winreg.REG_SZ),("SFIO Priority","High",winreg.REG_SZ),("Latency Sensitive","True",winreg.REG_SZ)],
        "Playback":            [("Affinity",0),("Background Only","False",winreg.REG_SZ),("BackgroundPriority",4),("Clock Rate",0x2710),("GPU Priority",8),("Priority",3),("Scheduling Category","Medium",winreg.REG_SZ),("SFIO Priority","Normal",winreg.REG_SZ)],
        "Pro Audio":           [("GPU Priority",8),("Affinity",0),("Background Only","False",winreg.REG_SZ),("Clock Rate",0x2710),("Priority",1),("Scheduling Category","High",winreg.REG_SZ),("SFIO Priority","Normal",winreg.REG_SZ)],
        "Window Manager":      [("Affinity",0),("Background Only","True",winreg.REG_SZ),("Clock Rate",0x2710),("GPU Priority",8),("Priority",5),("Scheduling Category","Medium",winreg.REG_SZ),("SFIO Priority","Normal",winreg.REG_SZ)],
    }
    for task, vals in tasks.items():
        tp = fr"{base}\Tasks\{task}"
        for entry in vals:
            name  = entry[0]; val = entry[1]
            rtype = entry[2] if len(entry) == 3 else winreg.REG_DWORD
            ok, msg = set_reg(hklm, tp, name, val, rtype)
            log(msg)
    ok, msg = set_reg(hklm, r"SYSTEM\ControlSet001\Control\PriorityControl",
                      "Win32PrioritySeparation", 0x26)
    log(msg)


def opt_ultimate_performance_plan(log):
    log("-- Ultimate Performance power plan --")
    guid = "e9a42b02-d5df-448d-aa00-03f14749eb61"
    out  = run_cmd(f"powercfg -duplicatescheme {guid}")
    log(out if out else "Plan creado o ya existente.")
    schemes  = run_cmd("powercfg /list")
    new_guid = None
    for line in schemes.splitlines():
        if "Ultimate" in line or guid[:8].lower() in line.lower():
            for p in line.split():
                if len(p) == 36 and p.count("-") == 4:
                    new_guid = p
            if new_guid: break
    if new_guid:
        run_cmd(f"powercfg /setactive {new_guid}")
        log(f"OK  Plan activo -> {new_guid}")
    else:
        log("SKIP No se pudo activar automaticamente. Abri powercfg.cpl.")


def opt_flush_dns_and_temp(log):
    log("-- Flush DNS + Clear Temp files --")
    log(run_cmd("ipconfig /flushdns"))
    for d in [os.environ.get("TEMP",""), os.environ.get("TMP",""),
              r"C:\Windows\Temp", r"C:\Windows\Prefetch"]:
        if not d or not os.path.isdir(d): continue
        cleared = errors = 0
        for item in os.listdir(d):
            ip = os.path.join(d, item)
            try:
                if os.path.isfile(ip) or os.path.islink(ip): os.remove(ip)
                else: shutil.rmtree(ip, ignore_errors=True)
                cleared += 1
            except Exception: errors += 1
        log(f"  {d}  ->  {cleared} eliminados, {errors} omitidos")


def opt_clear_fivem_cache(log):
    log("-- Clear FiveM cache --")
    base = os.path.join(os.environ.get("LOCALAPPDATA",""),
                        "FiveM", "FiveM.app", "data")
    for d in ["cache", "nui-storage", "server-cache", "server-cache-priv"]:
        full = os.path.join(base, d)
        if os.path.isdir(full):
            shutil.rmtree(full, ignore_errors=True)
            log(f"  Eliminado: {full}")
        else:
            log(f"  No encontrado (skip): {full}")


def opt_clear_event_logs(log):
    log("-- Clear Windows Event Logs --")
    result = subprocess.run(["wevtutil", "el"], capture_output=True, text=True)
    logs   = result.stdout.splitlines()
    for ev in logs:
        if ev.strip():
            subprocess.run(["wevtutil","cl",ev.strip()], capture_output=True, text=True)
    log(f"  {len(logs)} event logs limpiados.")


def opt_fix_input_delay(log):
    log("-- Fix Input Delay (registry) --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hklm, r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                      "Win32PrioritySeparation", 0x28)
    log(msg)
    lanman = r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters"
    for name, val in [
        ("autodisconnect",         0xFFFFFFFF),
        ("Size",                   3),
        ("IRPStackSize",           0x20),
        ("SharingViolationDelay",  0),
        ("SharingViolationRetries",0),
    ]:
        ok, msg = set_reg(hklm, lanman, name, val)
        log(msg)
    ok, msg = set_reg(hklm,
                      r"SYSTEM\CurrentControlSet\Services\kbdclass\Parameters",
                      "KeyboardDataQueueSize", 0x14)
    log(msg)


def opt_system_responsiveness_zero(log):
    log("-- System Responsiveness -> 0 (maximo foreground) --")
    ok, msg = set_reg(
        winreg.HKEY_LOCAL_MACHINE,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
        "SystemResponsiveness", 0)
    log(msg)


def opt_network_ping_reduction(log):
    log("-- Network / Ping Reduction --")
    for cmd in [
        "netsh interface teredo set state disabled",
        "netsh interface 6to4 set state disabled",
        "netsh int isatap set state disable",
        "netsh int ip set global taskoffload=disabled",
        "netsh int ip set global neighborcachelimit=4096",
        "netsh int tcp set global timestamps=disabled",
        "netsh int tcp set heuristics disabled",
        "netsh int tcp set global autotuninglevel=disable",
        "netsh int tcp set global chimney=disabled",
        "netsh int tcp set global ecncapability=disabled",
        "netsh int tcp set global rss=enabled",
        "netsh int tcp set global rsc=disabled",
        "netsh int tcp set global dca=enabled",
        "netsh int tcp set global netdma=enabled",
        "netsh int tcp set global nonsackrttresiliency=disabled",
        "netsh int tcp set security mpp=disabled",
        "netsh int tcp set security profiles=disabled",
        "netsh int ip set global icmpredirects=disabled",
        "netsh int ip set global multicastforwarding=disabled",
        'powershell "ForEach($a In Get-NetAdapter){Disable-NetAdapterLso -Name $a.Name -ErrorAction SilentlyContinue}"',
        'powershell "ForEach($a In Get-NetAdapter){Disable-NetAdapterPowerManagement -Name $a.Name -ErrorAction SilentlyContinue}"',
    ]:
        out   = run_cmd(cmd)
        short = cmd.split()[-1]
        log(f"  {short}  ->  {out[:60] if out else 'OK'}")
    hklm  = winreg.HKEY_LOCAL_MACHINE
    tcpip = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
    for name, val in [
        ("EnableICMPRedirect",     1), ("EnablePMTUDiscovery",   1),
        ("Tcp1323Opts",            0), ("TcpMaxDupAcks",         2),
        ("TcpTimedWaitDelay",     32), ("GlobalMaxTcpWindowSize",8760),
        ("TcpWindowSize",       8760), ("MaxConnectionsPerServer",0),
        ("MaxUserPort",        65534), ("SackOpts",              0),
        ("DefaultTTL",            64),
    ]:
        ok, msg = set_reg(hklm, tcpip, name, val)
        log(msg)
    ok, msg = set_reg(hklm,
        r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
        "NetworkThrottlingIndex", "ffffffff", winreg.REG_SZ)
    log(msg)


def opt_network_provider_priority(log):
    log("-- Network Provider Priorities --")
    path = r"SYSTEM\CurrentControlSet\Services\Tcpip\ServiceProvider"
    for name, val in [("LocalPriority",4),("HostsPriority",5),
                       ("DnsPriority",6),("NetbtPriority",7)]:
        ok, msg = set_reg(winreg.HKEY_LOCAL_MACHINE, path, name, val)
        log(msg)


def opt_monitor_1ms(log):
    log("-- Monitor 1 ms / GPU StutterModeThreshold --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    for sub in ["0000","0001","0002","0003"]:
        ok, msg = set_reg(hklm, fr"{base}\{sub}",
                          "PP_MCLK_StutterModeThreshold", 0x3E)
        log(msg)


def opt_nvidia_performance(log):
    log("-- NVIDIA Performance / Disable Dynamic Pstate + GR535 --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    for sub in ["0000","0001","0002","0003","0004"]:
        ok, msg = set_reg(hklm, fr"{base}\{sub}", "DisableDynamicPstate", 1)
        log(msg)
    ok, msg = set_reg(hklm,
                      r"SYSTEM\CurrentControlSet\Services\nvlddmkm\FTS",
                      "EnableGR535", 0)
    log(msg)


def opt_visual_performance(log):
    """
    Ajusta efectos visuales de Windows para rendimiento.
    VisualFXSetting=2 desactiva animaciones de ventanas.
    EnableTransparency=0 quita la transparencia de la barra de tareas.
    Puramente cosmético, sin riesgo de inestabilidad.
    """
    log("-- Visual Effects for Performance --")
    hkcu = winreg.HKEY_CURRENT_USER
    ok, msg = set_reg(hkcu,
                      r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects",
                      "VisualFXSetting", 2)
    log(msg)
    ok, msg = set_reg(hkcu,
                      r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                      "EnableTransparency", 0)
    log(msg)
    log("OK  Efectos visuales ajustados para rendimiento.")


def opt_clean_gpu_installers(log):
    """
    Elimina carpetas de instaladores viejos de NVIDIA y AMD.
    C:\\NVIDIA y C:\\AMD son caches de instaladores que el driver
    deja tras cada actualizacion -- no son necesarios para el funcionamiento.
    NO toca directorios de servicios activos (NetService, Display.NvContainer, etc.).
    """
    log("-- Clear Old GPU Installer Cache --")
    safe_paths = [r"C:\NVIDIA", r"C:\AMD"]
    for p in safe_paths:
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
            log(f"  Eliminado: {p}")
        else:
            log(f"  No encontrado (skip): {p}")
    log("OK  Cache de instaladores de GPU eliminada.")


def opt_network_gaming_pro(log):
    """
    Optimiza la latencia de red por interfaz:
    - TcpAckFrequency=1  : ACK inmediato, no espera acumular paquetes
    - TCPNoDelay=1       : deshabilita el algoritmo Nagle (envia datos al instante)
    - TcpDelAckTicks=0   : elimina el retraso de confirmacion de ACK
    Aplica sobre todas las interfaces TCP/IP activas en el registro.
    NOTA: autotuninglevel se pone en 'normal' (mejor que 'disable' para la
    mayoria de conexiones; si usas opt_network_ping_reduction que lo pone en
    disable, este modulo lo vuelve a normal — usalos por separado).
    """
    log("-- Optimizacion de Latencia de Red (Ping/WiFi) --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    path_interfaces = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
    count = 0
    try:
        interfaces_key = winreg.OpenKey(hklm, path_interfaces)
        num_ifaces     = winreg.QueryInfoKey(interfaces_key)[0]
        for i in range(num_ifaces):
            iface_id  = winreg.EnumKey(interfaces_key, i)
            full_path = fr"{path_interfaces}\{iface_id}"
            ok1, _ = set_reg(hklm, full_path, "TcpAckFrequency", 1)
            ok2, _ = set_reg(hklm, full_path, "TCPNoDelay",      1)
            ok3, _ = set_reg(hklm, full_path, "TcpDelAckTicks",  0)
            if ok1 or ok2 or ok3:
                count += 1
        winreg.CloseKey(interfaces_key)
        log(f"OK  Tweaks aplicados en {count} interfaz/interfaces.")
    except Exception as e:
        log(f"ERR iterando interfaces TCP: {e}")

    # autotuninglevel normal: mejor para la mayoria de conexiones
    out = run_cmd("netsh int tcp set global autotuninglevel=normal")
    log(f"  autotuninglevel=normal  ->  {out[:60] if out else 'OK'}")
    out = run_cmd("netsh int tcp set global rss=enabled")
    log(f"  rss=enabled             ->  {out[:60] if out else 'OK'}")
    out = run_cmd("ipconfig /flushdns")
    log(f"  flushdns                ->  {out[:60] if out else 'OK'}")
    log("OK  Red optimizada para menor latencia.")


def opt_monitor_input_lag_pro(log):
    """
    Reduce el input lag del monitor:
    - Desactiva Fullscreen Optimizations (GameConfigStore) que agregan
      una capa de composicion extra y varios ms de latencia.
    - Bloquea GameDVR via politica MDM (PolicyManager) para que no se
      reactive solo. Las claves GameConfigStore basicas ya las toca
      opt_disable_gamebar_dvr; aqui se agrega solo lo nuevo.
    """
    log("-- Reduccion de Input Lag del Monitor --")
    hkcu = winreg.HKEY_CURRENT_USER
    hklm = winreg.HKEY_LOCAL_MACHINE

    # Estas claves refuerzan lo de opt_disable_gamebar_dvr con valores
    # explicitos para Fullscreen Optimization
    for name, val in [
        ("GameDVR_FSEBehavior",              2),  # FSE desactivado
        ("GameDVR_HonorUserFSEBehaviorMode", 1),
        ("GameDVR_Enabled",                  0),
        ("GameDVR_DXGIHonorFSEWindowsCompatible", 1),
    ]:
        ok, msg = set_reg(hkcu, r"System\GameConfigStore", name, val)
        log(msg)

    # Bloquea AllowGameDVR via MDM PolicyManager (nueva clave, no esta en otros modulos)
    ok, msg = set_reg(
        hklm,
        r"SOFTWARE\Microsoft\PolicyManager\default\ApplicationManagement\AllowGameDVR",
        "value", 0
    )
    log(msg)

    log("OK  Input lag reducido (Fullscreen Optimization off + MDM policy).")


def opt_clear_windows_update_cache(log):
    """Detiene el servicio de Windows Update, borra la cache y lo reinicia."""
    log("-- Delete Windows Update Cache --")
    # Detener servicios
    for svc in ["wuauserv", "UsoSvc"]:
        out = run_cmd(f'net stop "{svc}"')
        log(f"  stop {svc}  ->  {out[:80] if out else 'OK'}")
    # Borrar y recrear SoftwareDistribution
    sd = r"C:\Windows\SoftwareDistribution"
    if os.path.isdir(sd):
        shutil.rmtree(sd, ignore_errors=True)
        log(f"  Eliminado: {sd}")
    os.makedirs(sd, exist_ok=True)
    log(f"  Recreado:  {sd}")
    # Reiniciar servicios
    for svc in ["wuauserv", "UsoSvc"]:
        out = run_cmd(f'net start "{svc}"')
        log(f"  start {svc}  ->  {out[:80] if out else 'OK'}")
    log("OK  Windows Update Cache limpiado.")


def opt_delete_temp_files_advanced(log):
    """Limpieza agresiva de temporales con takeown (equivalente al bat de Adamx)."""
    log("-- Delete Temporary Files (Advanced) --")
    targets = [
        os.environ.get("TEMP", ""),
        os.environ.get("TMP",  ""),
        r"C:\Windows\Temp",
    ]
    for d in targets:
        if not d:
            continue
        log(f"  Procesando: {d}")
        # takeown para asegurarse de tener permisos
        run_cmd(f'takeown /f "{d}" /r /d y')
        run_cmd(f'icacls "{d}" /grant administrators:F /t /q')
        # borrar contenido
        if os.path.isdir(d):
            cleared = errors = 0
            for item in os.listdir(d):
                ip = os.path.join(d, item)
                try:
                    if os.path.isfile(ip) or os.path.islink(ip):
                        os.remove(ip)
                    else:
                        shutil.rmtree(ip, ignore_errors=True)
                    cleared += 1
                except Exception:
                    errors += 1
            log(f"  {d}  ->  {cleared} eliminados, {errors} omitidos")
        # recrear si desaparecio
        os.makedirs(d, exist_ok=True)
    log("OK  Temporales limpiados.")


def opt_delete_log_files(log):
    """
    Elimina archivos .log de rutas seguras del sistema
    (NO barre el disco entero para no borrar logs de aplicaciones activas).
    """
    log("-- Delete Log Files (rutas seguras) --")
    safe_paths = [
        r"C:\Windows\Logs",
        r"C:\Windows\Temp",
        r"C:\Windows\Prefetch",
        os.environ.get("TEMP", ""),
        os.environ.get("TMP",  ""),
        r"C:\Windows\SoftwareDistribution\DataStore\Logs",
        r"C:\Windows\SoftwareDistribution\ReportingEvents.log",
    ]
    total_del = total_err = 0
    for base in safe_paths:
        if not base or not os.path.exists(base):
            continue
        if os.path.isfile(base) and base.endswith(".log"):
            try:
                os.remove(base)
                log(f"  DEL {base}")
                total_del += 1
            except Exception as e:
                log(f"  ERR {base}  ->  {e}")
                total_err += 1
            continue
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            for fname in files:
                if fname.lower().endswith(".log"):
                    fp = os.path.join(root, fname)
                    try:
                        os.remove(fp)
                        total_del += 1
                    except Exception:
                        total_err += 1
    log(f"OK  {total_del} archivos .log eliminados, {total_err} omitidos.")


def opt_disable_hags(log):
    """
    Desactiva Hardware-Accelerated GPU Scheduling (HAGS).
    HAGS ayuda en GPUs modernas (RTX 40xx, RX 7xxx) pero puede causar
    stuttering en GPUs de generaciones anteriores (GTX 10xx/20xx/30xx,
    RX 5xxx/6xxx). Usar este modulo SI tu GPU no se beneficia de HAGS.
    CONFLICTO: no usar junto con modulos que activen HAGS (HwSchMode=2).
    """
    log("-- Disable Hardware-Accelerated GPU Scheduling (HAGS) --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hklm,
                      r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                      "HwSchMode", 1)
    log(msg)
    log("OK  HAGS desactivado.")
    log("    NOTA: Conflicto con modulos que activan HAGS. Usa uno o el otro.")


def opt_disable_mpo(log):
    """
    Desactiva Multi-Plane Overlay (MPO).
    Corrige parpadeo, tearing y stuttering en configuraciones multi-monitor
    o con GPUs especificas. OverlayTestMode=5 es el valor estandar documentado
    por Microsoft para desactivar MPO.
    """
    log("-- Disable Multi-Plane Overlay (MPO) --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hklm, r"SOFTWARE\Microsoft\Windows\Dwm",
                      "OverlayTestMode", 5)
    log(msg)
    log("OK  MPO desactivado - estabilidad visual mejorada.")


def opt_irq8_priority(log):
    """
    Establece IRQ8Priority=1 para mejor precision del reloj del sistema.
    Mejora la respuesta de perifericos y la estabilidad de hitbox en
    juegos competitivos. Ya se aplica automaticamente en los perfiles
    de juego que lo necesitan; este modulo lo aplica globalmente.
    """
    log("-- Set IRQ8Priority = 1 --")
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hklm,
                      r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                      "IRQ8Priority", 1)
    log(msg)
    log("OK  IRQ8 priorizado.")


def opt_disable_notifications(log):
    """
    Desactiva las notificaciones toast de Windows.
    Elimina pop-ups que interrumpen el juego y consumen ciclos de CPU.
    Afecta todas las notificaciones del sistema, no solo las de juegos.
    """
    log("-- Disable Windows Notifications --")
    hkcu = winreg.HKEY_CURRENT_USER
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hkcu,
                      r"SOFTWARE\Microsoft\Windows\CurrentVersion\PushNotifications",
                      "ToastEnabled", 0)
    log(msg)
    ok, msg = set_reg(hklm,
                      r"SOFTWARE\Policies\Microsoft\Windows\CurrentVersion\PushNotifications",
                      "NoToastApplicationNotification", 1)
    log(msg)
    ok, msg = set_reg(hkcu,
                      r"SOFTWARE\Microsoft\Windows\CurrentVersion\Notifications\Settings",
                      "NOC_GLOBAL_SETTING_TOASTS_ENABLED", 0)
    log(msg)
    log("OK  Notificaciones desactivadas.")
    log("    NOTA: Afecta todas las notificaciones, no solo las de juegos.")


def opt_disable_sysmain(log):
    """
    Desactiva SysMain (Superfetch).
    En sistemas con SSD es innecesario y consume RAM y CPU precargando apps.
    EN HDD puede empeorar el rendimiento al arrancar aplicaciones.
    Solo usar si tienes SSD como disco principal del sistema.
    """
    log("-- Disable SysMain / Superfetch --")
    run_cmd('sc config "SysMain" start= disabled')
    run_cmd('sc stop "SysMain"')
    hklm = winreg.HKEY_LOCAL_MACHINE
    pfetch = (r"SYSTEM\CurrentControlSet\Control\Session Manager"
              r"\Memory Management\PrefetchParameters")
    ok, msg = set_reg(hklm, pfetch, "EnableSuperfetch", 0)
    log(msg)
    ok, msg = set_reg(hklm, pfetch, "EnablePrefetcher", 0)
    log(msg)
    log("OK  SysMain desactivado.")
    log("    NOTA: Solo recomendado en sistemas con SSD.")


def opt_disable_search_indexing(log):
    """
    Desactiva el servicio de indexacion de Windows Search.
    Elimina accesos continuos al disco durante el juego.
    Contra: la busqueda en el menu de inicio sera mas lenta.
    El comando fsutil USN journal se omite deliberadamente por ser
    demasiado agresivo y afectar backups/VSS/antivirus.
    """
    log("-- Disable Windows Search Indexing --")
    run_cmd('sc config "WSearch" start= disabled')
    run_cmd('sc stop "WSearch"')
    hklm = winreg.HKEY_LOCAL_MACHINE
    ok, msg = set_reg(hklm,
                      r"SOFTWARE\Policies\Microsoft\Windows\Windows Search",
                      "DisableIndexer", 1)
    log(msg)
    log("OK  Indexacion de Windows Search desactivada.")
    log("    NOTA: La busqueda del menu inicio sera mas lenta.")


# -- lista maestra -------------------------------------------------------------
OPTIMIZATIONS: list[tuple[str, object]] = [
    ("Max Processor Frequency (unhide)",      opt_max_cpu_frequency),
    ("CPU Boost / Desktop UI tweaks",         opt_cpu_boost_desktop),
    ("Games Multimedia Task (High prio)",     opt_games_multimedia),
    ("GTA V / FiveM EXE CPU priority",        opt_gtav_cpu_priority),
    ("Port Thread Priority",                  opt_port_thread_priority),
    ("Wake Up Cores (parking off)",           opt_wake_up_cores),
    ("Disable Game Bar / Game DVR",           opt_disable_gamebar_dvr),
    ("Power Plan / Performance tweaks",       opt_power_plan_performance),
    ("Full Multimedia Profile (all tasks)",   opt_multimedia_profile_full),
    ("Ultimate Performance power plan",       opt_ultimate_performance_plan),
    ("Flush DNS + Clear Temp files",          opt_flush_dns_and_temp),
    ("Clear FiveM cache",                     opt_clear_fivem_cache),
    ("Clear Windows Event Logs",              opt_clear_event_logs),
    ("Fix Input Delay (LanmanServer / IRP)",  opt_fix_input_delay),
    ("System Responsiveness -> 0",            opt_system_responsiveness_zero),
    ("Network / Ping Reduction (TCP tweaks)", opt_network_ping_reduction),
    ("Network Provider Priorities",           opt_network_provider_priority),
    ("Monitor 1 ms (GPU StutterThreshold)",   opt_monitor_1ms),
    ("NVIDIA Performance (Dynamic Pstate)",   opt_nvidia_performance),
    ("Red Gaming Pro (TCP No Delay por iface)",opt_network_gaming_pro),
    ("Monitor Input Lag Pro (FSE + MDM)",     opt_monitor_input_lag_pro),
    ("Visual Effects for Performance",        opt_visual_performance),
    ("Clean Old GPU Installer Cache",         opt_clean_gpu_installers),
    ("Delete Windows Update Cache",           opt_clear_windows_update_cache),
    ("Delete Temporary Files (Advanced)",     opt_delete_temp_files_advanced),
    ("Delete Log Files (rutas seguras)",      opt_delete_log_files),
    # -- Modulos avanzados nuevos --
    ("Disable HAGS (para GPUs antiguas)",      opt_disable_hags),
    ("Disable Multi-Plane Overlay (MPO)",      opt_disable_mpo),
    ("IRQ8Priority = 1 (precision reloj)",     opt_irq8_priority),
    ("Disable Windows Notifications",          opt_disable_notifications),
    ("Disable SysMain / Superfetch (SSD)",     opt_disable_sysmain),
    ("Disable Windows Search Indexing",        opt_disable_search_indexing),
]

RECOMMENDED: set[str] = {
    "Max Processor Frequency (unhide)",
    "Games Multimedia Task (High prio)",
    "GTA V / FiveM EXE CPU priority",
    "Disable Game Bar / Game DVR",
    "Ultimate Performance power plan",
    "Flush DNS + Clear Temp files",
    "Clear FiveM cache",
    "Network Provider Priorities",
    "Visual Effects for Performance",
}


def _all_registry_targets() -> list[tuple]:
    """Devuelve todas las tuplas (hive, path, name) que el optimizer puede tocar."""
    H = winreg.HKEY_LOCAL_MACHINE
    U = winreg.HKEY_CURRENT_USER
    K = winreg.HKEY_USERS
    base_gpu = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    base_mm  = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile"
    entries  = []

    # max cpu freq
    entries.append((H, r"SYSTEM\CurrentControlSet\Control\Power\PowerSettings\54533251-82be-4824-96c1-47b60b740d00\75b0ae3f-bce0-45a7-8c89-c9611c25e100", "Attributes"))
    # cpu boost desktop
    for n in ["DragFullWindows","FontSmoothing","FontSmoothingOrientation","FontSmoothingType","LockScreenAutoLockActive"]:
        entries.append((K, r"S-1-5-18\Control Panel\Desktop", n))
    for n in ["AutoRepeatDelay","AutoRepeatRate","BounceTime","DelayBeforeAcceptance","Flags","Last BounceKey Setting","Last Valid Delay","Last Valid Repeat","Last Valid Wait","TCMinput","On"]:
        entries.append((U, r"Control Panel\Accessibility\Keyboard Response", n))
    # games multimedia
    base_g = fr"{base_mm}\Tasks\Games"
    for n in ["Affinity","Background Only","Clock Rate","GPU Priority","Priority","Scheduling Category","SFIO Priority","Latency Sensitive"]:
        entries.append((H, base_g, n))
    # gtav cpu priority
    for exe in ["GTA5.exe","gtavlauncher.exe","subprocess.exe"]:
        entries.append((H, fr"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\{exe}\PerfOptions", "CpuPriorityClass"))
    # port thread priority
    entries.append((H, r"SYSTEM\CurrentControlSet\Control\Print", "PortThreadPriority"))
    # wake up cores
    entries.append((H, r"SYSTEM\CurrentControlSet\Control\Power\PowerSettings\54533251-82be-4824-96c1-47b60b740d00\0cc5b647-c1df-4637-891a-dec35c318583", "Attributes"))
    # game bar
    for n in ["ShowStartupPanel","GamePanelStartupTipIndex","AllowAutoGameMode","AutoGameModeEnabled","UseNexusForGameBarEnabled"]:
        entries.append((U, r"SOFTWARE\Microsoft\GameBar", n))
    for n in ["GameDVR_Enabled","GameDVR_FSEBehaviorMode","GameDVR_FSEBehavior","GameDVR_HonorUserFSEBehaviorMode","GameDVR_DXGIHonorFSEWindowsCompatible","GameDVR_EFSEFeatureFlags","GameDVR_DSEBehavior"]:
        entries.append((U, r"System\GameConfigStore", n))
    entries.append((H, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR"))
    entries.append((U, r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled"))
    # power plan
    entries.append((H, r"SYSTEM\CurrentControlSet\Control\Power\PowerThrottling", "PowerThrottlingOff"))
    entries.append((H, r"SYSTEM\CurrentControlSet\Control", "SvcHostSplitThresholdInKB"))
    # multimedia profile
    for n in ["NetworkThrottlingIndex","SystemResponsiveness","NoLazyMode","LazyModeTimeout"]:
        entries.append((H, base_mm, n))
    for task in ["Audio","Capture","DisplayPostProcessing","Distribution","Games","Playback","Pro Audio","Window Manager"]:
        for n in ["Affinity","Background Only","Clock Rate","GPU Priority","Priority","Scheduling Category","SFIO Priority","Latency Sensitive","BackgroundPriority"]:
            entries.append((H, fr"{base_mm}\Tasks\{task}", n))
    entries.append((H, r"SYSTEM\ControlSet001\Control\PriorityControl", "Win32PrioritySeparation"))
    # input delay
    entries.append((H, r"SYSTEM\CurrentControlSet\Control\PriorityControl", "Win32PrioritySeparation"))
    lanman = r"SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters"
    for n in ["autodisconnect","Size","IRPStackSize","SharingViolationDelay","SharingViolationRetries"]:
        entries.append((H, lanman, n))
    entries.append((H, r"SYSTEM\CurrentControlSet\Services\kbdclass\Parameters", "KeyboardDataQueueSize"))
    # system responsiveness
    entries.append((H, base_mm, "SystemResponsiveness"))
    # network
    tcpip = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters"
    for n in ["EnableICMPRedirect","EnablePMTUDiscovery","Tcp1323Opts","TcpMaxDupAcks","TcpTimedWaitDelay","GlobalMaxTcpWindowSize","TcpWindowSize","MaxConnectionsPerServer","MaxUserPort","SackOpts","DefaultTTL"]:
        entries.append((H, tcpip, n))
    entries.append((H, base_mm, "NetworkThrottlingIndex"))
    # network provider
    svc = r"SYSTEM\CurrentControlSet\Services\Tcpip\ServiceProvider"
    for n in ["LocalPriority","HostsPriority","DnsPriority","NetbtPriority"]:
        entries.append((H, svc, n))
    # monitor 1ms + nvidia
    for sub in ["0000","0001","0002","0003","0004"]:
        entries.append((H, fr"{base_gpu}\{sub}", "PP_MCLK_StutterModeThreshold"))
        entries.append((H, fr"{base_gpu}\{sub}", "DisableDynamicPstate"))
    entries.append((H, r"SYSTEM\CurrentControlSet\Services\nvlddmkm\FTS", "EnableGR535"))

    return entries


# ==============================================================================
#  SISTEMA DE JUEGOS  --  perfiles temporales por juego
# ==============================================================================

# -- BCD snapshot/restore ------------------------------------------------------

def _bcd_get(key: str):
    """Lee un valor del BCD {current}. Retorna el valor como str o None si no existe."""
    out = subprocess.run("bcdedit /enum {current}", shell=True,
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        stripped = line.strip()
        if stripped.lower().startswith(key.lower()):
            parts = stripped.split(None, 1)
            return parts[1].strip() if len(parts) > 1 else ""
    return None


def _bcd_snapshot_gaming() -> dict:
    keys = ["disabledynamictick", "useplatformtick"]
    return {k: _bcd_get(k) for k in keys}


def _bcd_restore_gaming(snap: dict):
    for k, v in snap.items():
        if v is None:
            subprocess.run(f"bcdedit /deletevalue {k}",
                           shell=True, capture_output=True)
        else:
            subprocess.run(f"bcdedit /set {k} {v}",
                           shell=True, capture_output=True)


# -- tarea de arranque ---------------------------------------------------------

def _register_restore_task():
    """Registra una tarea en el Programador de tareas que revierte la sesion al iniciar."""
    python = sys.executable
    script = str(Path(__file__).resolve())
    arg    = str(GAME_SESSION_FILE)
    cmd = (
        f'schtasks /create /tn "{TASK_NAME}" '
        f'/tr "\\"{python}\\" \\"{script}\\" --restore-game \\"{arg}\\"" '
        f'/sc ONLOGON /rl HIGHEST /f'
    )
    subprocess.run(cmd, shell=True, capture_output=True)


def _unregister_restore_task():
    subprocess.run(f'schtasks /delete /tn "{TASK_NAME}" /f',
                   shell=True, capture_output=True)


# -- restore silencioso (llamado por la tarea) ---------------------------------

def _silent_restore_game(session_path: str):
    """Restaura el sistema sin GUI. Lo llama la tarea de inicio de Windows."""
    p = Path(session_path)
    if not p.exists():
        _unregister_restore_task()
        return
    with open(p, encoding="utf-8") as f:
        session = json.load(f)
    # restaurar registro
    def nolog(_): pass
    restore_from_backup(session.get("registry", {}), nolog)
    # restaurar BCD
    _bcd_restore_gaming(session.get("bcdedit", {}))
    # limpiar
    p.unlink(missing_ok=True)
    _unregister_restore_task()


# -- helpers de sesion ---------------------------------------------------------

def game_session_active() -> bool:
    return GAME_SESSION_FILE.exists()


def get_active_game_name() -> str:
    if not GAME_SESSION_FILE.exists():
        return ""
    try:
        with open(GAME_SESSION_FILE, encoding="utf-8") as f:
            return json.load(f).get("game_name", "")
    except Exception:
        return ""


def revert_game_session_now(log):
    """Revierte la sesion de juego inmediatamente (sin esperar reinicio)."""
    if not GAME_SESSION_FILE.exists():
        log("ERR No hay sesion de juego activa.")
        return
    with open(GAME_SESSION_FILE, encoding="utf-8") as f:
        session = json.load(f)
    log(f"-- Revirtiendo sesion: {session.get('game_name','')} --")
    restore_from_backup(session.get("registry", {}), log)
    _bcd_restore_gaming(session.get("bcdedit", {}))
    GAME_SESSION_FILE.unlink(missing_ok=True)
    _unregister_restore_task()
    log("OK  Sesion de juego revertida.")
    log("    Los cambios de BCD requieren reinicio para completarse.")


# -- catalogo de juegos --------------------------------------------------------
#
# Flags por juego:
#   nagle   : TCPNoDelay+TcpAckFrequency por interfaz
#   hags    : HwSchMode=2 (Hardware Accelerated GPU Scheduling)
#   pstates : DisableDynamicPstate en subkeys GPU
#   memory  : DisablePagingExecutive=1
#   workers : AdditionalWorkerThreads=64
#   mouse   : eliminar aceleracion de raton
#   qos     : NonBestEffortLimit=0
#   usb     : USB selective suspend off (volantes/perifericos)
#   irq8    : IRQ8Priority=1
#   cpperf  : CPPERF=100 via powercfg

GAMES_CATALOG: list[dict] = [
    {
        "id": "roblox", "name": "Roblox", "emoji": "🎮",
        "exes": ["RobloxPlayerBeta.exe", "RobloxPlayer.exe", "RobloxStudio.exe"],
        "nagle": True,  "hags": False, "pstates": False, "memory": False,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\Roblox\logs"],
    },
    {
        "id": "lol", "name": "League of Legends", "emoji": "⚔️",
        "exes": ["League of Legends.exe", "LeagueClient.exe",
                 "LeagueClientUx.exe", "RiotClientServices.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "sims4", "name": "The Sims 4", "emoji": "🏠",
        "exes": ["TS4_x64.exe", "TS4.exe", "Sims4Launcher.exe"],
        "nagle": False, "hags": False, "pstates": False, "memory": True,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%USERPROFILE%\Documents\Electronic Arts\The Sims 4\cache"],
    },
    {
        "id": "forza", "name": "Forza Horizon 4/5", "emoji": "🏎️",
        "exes": ["ForzaHorizon5.exe", "ForzaHorizon4.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "nba2k", "name": "NBA 2K25", "emoji": "🏀",
        "exes": ["NBA2K25.exe", "NBA2K24.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "eafc", "name": "EA Sports FC 24/25", "emoji": "⚽",
        "exes": ["FC25.exe", "FC24.exe", "EASportsFC.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": True,  "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "beamng", "name": "BeamNG.drive", "emoji": "💥",
        "exes": ["BeamNG.drive.x64.exe", "BeamNG.drive.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\BeamNG.drive\cache"],
    },
    {
        "id": "ets2", "name": "Euro Truck Simulator 2", "emoji": "🚛",
        "exes": ["eurotrucks2.exe", "eurotrucks2_x64.exe"],
        "nagle": False, "hags": True,  "pstates": False, "memory": True,
        "workers": False, "mouse": True,  "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%USERPROFILE%\Documents\Euro Truck Simulator 2\cache"],
    },
    {
        "id": "msfs", "name": "MS Flight Simulator", "emoji": "✈️",
        "exes": ["FlightSimulator.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "fallguys", "name": "Fall Guys", "emoji": "🫘",
        "exes": ["FallGuysClient.exe", "FallGuysEAC.exe"],
        "nagle": False, "hags": False, "pstates": False, "memory": False,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "pubg", "name": "PUBG", "emoji": "🎯",
        "exes": ["TslGame.exe", "TslGame_BE.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\TslGame\Saved\PipelineCaches"],
    },
    {
        "id": "7d2d", "name": "7 Days to Die", "emoji": "🧟",
        "exes": ["7DaysToDie.exe", "7DaysToDie_EAC.exe"],
        "nagle": False, "hags": True,  "pstates": False, "memory": True,
        "workers": True,  "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "dayz", "name": "DayZ", "emoji": "🏕️",
        "exes": ["DayZ_x64.exe", "DayZ_BE.exe", "DayZLauncher.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": True,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        # LargeSystemCache removido -- es para servidores, baja perf en gaming
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "minecraft", "name": "Minecraft", "emoji": "⛏️",
        "exes": ["javaw.exe", "MinecraftLauncher.exe"],
        "nagle": False, "hags": False, "pstates": False, "memory": True,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        # LargeSystemCache removido -- es para servidores, baja perf en gaming
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%APPDATA%\.minecraft\cache"],
    },
    {
        "id": "eldenring", "name": "Elden Ring", "emoji": "💀",
        "exes": ["eldenring.exe", "start_protected_game.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": True,
        "workers": False, "mouse": True,  "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "rdr2", "name": "Red Dead Redemption 2", "emoji": "🤠",
        "exes": ["RDR2.exe", "Launcher.exe"],
        "nagle": False, "hags": True,  "pstates": False, "memory": True,
        "workers": True,  "mouse": True,  "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
        # RDR2/Settings removido -- es config del usuario, no cache
    },
    {
        "id": "tf2", "name": "Team Fortress 2", "emoji": "🔫",
        "exes": ["hl2.exe"],
        "nagle": True,  "hags": False, "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "destiny2", "name": "Destiny 2", "emoji": "🚀",
        "exes": ["destiny2.exe", "destiny2launcher.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "apex", "name": "Apex Legends", "emoji": "🦾",
        "exes": ["r5apex.exe", "EasyAntiCheat.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": True,  "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "ow2", "name": "Overwatch 2", "emoji": "🎪",
        "exes": ["Overwatch.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": True,  "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\Battle.net\Cache"],
    },
    {
        "id": "carx", "name": "CarX Drift Racing", "emoji": "🏁",
        "exes": ["CarX.exe", "CarXDrift.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "acrally", "name": "Assetto Corsa Rally", "emoji": "🛞",
        "exes": ["AC2.exe", "AC2-Win64-Shipping.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": False, "mouse": False, "qos": False, "usb": True,
        "irq8": True,  "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "acevo", "name": "Assetto Corsa EVO", "emoji": "🏎️",
        "exes": ["AC2.exe", "AC2-Win64-Shipping.exe"],
        "nagle": False, "hags": True,  "pstates": True,  "memory": True,
        "workers": False, "mouse": False, "qos": False, "usb": True,
        "irq8": True,  "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "dota2", "name": "Dota 2", "emoji": "🧙",
        "exes": ["dota2.exe"],
        "nagle": True,  "hags": True,  "pstates": False, "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "ac", "name": "Assetto Corsa / ACC", "emoji": "🏆",
        "exes": ["acs.exe", "acc.exe", "AssettoCorsaCompetizione.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": True,  "qos": True,  "usb": True,
        "irq8": True,  "cpperf": True,
        # cfg removido -- son setups del usuario, no cache
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache"],
    },
    {
        "id": "cyberpunk", "name": "Cyberpunk 2077", "emoji": "🤖",
        "exes": ["Cyberpunk2077.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "qos": False, "usb": False,
        "irq8": False, "cpperf": False,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\CD Projekt Red\Cyberpunk 2077\cache"],
    },
    {
        "id": "f1", "name": "F1 23/24", "emoji": "🏁",
        "exes": ["F1_24.exe", "F1_23.exe", "F1.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": True,
        "workers": True,  "mouse": False, "qos": True,  "usb": True,
        "irq8": True,  "cpperf": True,
        "cache": [r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache"],
    },
    {
        "id": "fortnite", "name": "Fortnite", "emoji": "🎯",
        "exes": ["FortniteClient-Win64-Shipping.exe",
                 "FortniteClient-Win64-Shipping_EAC.exe",
                 "FortniteLauncher.exe"],
        "nagle": True,  "hags": True,  "pstates": True,  "memory": False,
        "workers": False, "mouse": True,  "qos": True,  "usb": False,
        "irq8": False, "cpperf": False,
        # PreferSystemMemoryContiguous, SystemResponsiveness=0, NetworkThrottlingIndex
        # se aplican via tweaks extra abajo
        "extra_reg": [
            ("HKLM", r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0000", "PreferSystemMemoryContiguous", 1),
            ("HKLM", r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0001", "PreferSystemMemoryContiguous", 1),
            ("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "SystemResponsiveness", 0),
            ("HKLM", r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile", "NetworkThrottlingIndex", 0xffffffff),
        ],
        "cache": [r"%LOCALAPPDATA%\FortniteGame\Saved\PipelineCaches",
                  r"%LOCALAPPDATA%\NVIDIA\DXCache",
                  r"%LOCALAPPDATA%\NVIDIA\GLCache",
                  r"%LOCALAPPDATA%\AMD\GLCache",
                  r"%LOCALAPPDATA%\Epic Games\Fortnite\Saved\WebCache"],
    },
]


# -- aplicar perfil de juego ---------------------------------------------------

def apply_game_profile(game: dict, log, snapshot_reg: dict):
    """
    Aplica todos los tweaks del perfil de juego.
    snapshot_reg se llena en-lugar via _snapshot() durante set_reg().
    """
    hklm = winreg.HKEY_LOCAL_MACHINE
    hkcu = winreg.HKEY_CURRENT_USER
    name = game["name"]

    log(f"-- {name} -- aplicando perfil --")

    # 1. IFEO CPU/IO High para los ejecutables del juego
    for exe in game["exes"]:
        path = (fr"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
                fr"\Image File Execution Options\{exe}\PerfOptions")
        set_reg(hklm, path, "CpuPriorityClass", 3)
        set_reg(hklm, path, "IoPriority", 3)
    log(f"OK  CPU/IO High -> {', '.join(game['exes'][:2])}")

    # 2. Win32PrioritySeparation
    set_reg(hklm, r"SYSTEM\CurrentControlSet\Control\PriorityControl",
            "Win32PrioritySeparation", 38)
    log("OK  Win32PrioritySeparation = 38")

    # 3. GPU Priority (Games Multimedia Task)
    gp = (r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
          r"\Multimedia\SystemProfile\Tasks\Games")
    set_reg(hklm, gp, "GPU Priority", 8)
    set_reg(hklm, gp, "Priority", 6)
    log("OK  GPU Priority 8 / Scheduling High")

    # 4. HAGS
    if game["hags"]:
        set_reg(hklm, r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers",
                "HwSchMode", 2)
        log("OK  HAGS activado")

    # 5. GPU P-States
    if game["pstates"]:
        base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for sub in ["0000", "0001", "0002", "0003"]:
            set_reg(hklm, fr"{base}\{sub}", "DisableDynamicPstate", 1)
        log("OK  GPU P-States desactivados")

    # 6. Memoria
    if game["memory"]:
        set_reg(hklm,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management",
                "DisablePagingExecutive", 1)
        log("OK  Kernel anclado en RAM")

    # 7. Worker Threads
    if game["workers"]:
        set_reg(hklm,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Executive",
                "AdditionalWorkerThreads", 64)
        log("OK  Worker Threads = 64")

    # 8. IRQ8
    if game["irq8"]:
        set_reg(hklm,
                r"SYSTEM\CurrentControlSet\Control\PriorityControl",
                "IRQ8Priority", 1)
        log("OK  IRQ8Priority = 1")

    # 9. Nagle off por interfaz
    if game["nagle"]:
        iface_base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        try:
            k = winreg.OpenKey(hklm, iface_base)
            for i in range(winreg.QueryInfoKey(k)[0]):
                sub = winreg.EnumKey(k, i)
                fp  = fr"{iface_base}\{sub}"
                set_reg(hklm, fp, "TcpAckFrequency", 1)
                set_reg(hklm, fp, "TCPNoDelay",      1)
            winreg.CloseKey(k)
        except Exception:
            pass
        log("OK  Nagle desactivado por interfaz")

    # 10. QoS
    if game["qos"]:
        set_reg(hklm, r"SOFTWARE\Policies\Microsoft\Windows\Psched",
                "NonBestEffortLimit", 0)
        log("OK  QoS = 100% ancho de banda")

    # 11. Aceleracion de raton off
    if game["mouse"]:
        set_reg(hkcu, r"Control Panel\Mouse", "MouseSpeed", "0", winreg.REG_SZ)
        set_reg(hkcu, r"Control Panel\Mouse", "MouseThreshold1", "0", winreg.REG_SZ)
        set_reg(hkcu, r"Control Panel\Mouse", "MouseThreshold2", "0", winreg.REG_SZ)
        log("OK  Aceleracion de raton eliminada")

    # 12. Game Bar/DVR off
    set_reg(hkcu, r"SOFTWARE\Microsoft\Windows\CurrentVersion\GameDVR",
            "AppCaptureEnabled", 0)
    set_reg(hkcu, r"System\GameConfigStore", "GameDVR_Enabled", 0)
    log("OK  Game Bar/DVR desactivados")

    # 13. USB selective suspend off (volantes)
    if game["usb"]:
        run_cmd("powercfg -setacvalueindex scheme_current "
                "2a737441-1930-4402-8d77-b2bebba308a3 "
                "48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0")
        run_cmd("powercfg -setdcvalueindex scheme_current "
                "2a737441-1930-4402-8d77-b2bebba308a3 "
                "48e6b7a6-50f5-4782-a5d4-53bb8f07e226 0")
        run_cmd("powercfg -setactive scheme_current")
        log("OK  USB selective suspend desactivado")

    # 14. Core parking off
    run_cmd("powercfg -setacvalueindex scheme_current sub_processor CPMINCORES 100")
    run_cmd("powercfg -setacvalueindex scheme_current sub_processor CPMAXCORES 100")
    if game["cpperf"]:
        run_cmd("powercfg -setacvalueindex scheme_current sub_processor CPPERF 100")
    run_cmd("powercfg -setactive scheme_current")
    log("OK  Core Parking desactivado")

    # 15. BCD: Dynamic Tick off  (requiere reinicio para activarse)
    run_cmd("bcdedit /set disabledynamictick yes")
    run_cmd("bcdedit /set useplatformtick yes")
    log("OK  Dynamic Tick off (activo tras reinicio)")

    # 16. Power Plan High Performance
    run_cmd("powercfg -setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c")
    log("OK  Power plan: High Performance")

    # 17. Limpiar shader cache
    cleared = 0
    for cache_path_template in game.get("cache", []):
        p = Path(os.path.expandvars(cache_path_template))
        if p.is_dir():
            for item in p.iterdir():
                try:
                    if item.is_file(): item.unlink()
                    else: shutil.rmtree(item, ignore_errors=True)
                    cleared += 1
                except Exception:
                    pass
    log(f"OK  Shader/cache limpiado ({cleared} elementos)")

    # 18. Tweaks extra especificos del juego
    hive_map = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}
    for entry in game.get("extra_reg", []):
        h, p, n, v = entry
        ok, msg = set_reg(hive_map.get(h, winreg.HKEY_LOCAL_MACHINE), p, n, v)
        log(msg)

    log(f"-- {name}: perfil aplicado --")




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


# ==============================================================================
#  APP
# ==============================================================================

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Gaming Optimizer  --  FiveM / GTA V")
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

        self.show("main")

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
        tk.Label(hdr, text="FiveM / GTA V  |  Safe Edition",
                 font=(FONT, 11), fg=GREEN, bg=PANEL).pack(pady=(4, 0))

        body = tk.Frame(self, bg=BG)
        body.pack(expand=True, fill="both", padx=70, pady=22)

        self._card(body,
            icon="[OPT]", label="OPTIMIZAR",
            desc="Elegis el nivel de optimizacion, revesas la lista y ejecutas",
            color=ACCENT,
            cmd=lambda: self.app.show("optimize_menu"))

        tk.Frame(body, bg=PANEL2, height=1).pack(fill="x", pady=10)

        self._card(body,
            icon="[ADV]", label="OPCIONES AVANZADAS",
            desc="Selecciona modulo por modulo y guarda configs personalizadas",
            color=YELLOW,
            cmd=lambda: self.app.show("selection",
                                       mode="all",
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
            desc="Perfil temporal por juego — se revierte automaticamente al reiniciar",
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
        if name:
            self._session_lbl.configure(
                text=f"SESION ACTIVA: {name}  —  se revertira al reiniciar")
        else:
            self._session_lbl.configure(text="")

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
                     "OPTIMIZAR", "Elegis el modo",
                     back_to="main", accent=ACCENT)

        body = tk.Frame(self, bg=BG)
        body.pack(expand=True, fill="both", padx=60, pady=16)

        opts = [
            ("1", "Optimizacion Completa",
             f"Revisa y aplica los {len(OPTIMIZATIONS)} modulos disponibles",
             GREEN,
             lambda: self.app.show("selection",
                                    mode="all",
                                    back_to="optimize_menu",
                                    title="Optimizacion Completa",
                                    color=GREEN)),

            ("2", "Optimizacion Recomendada",
             f"Solo los {len(RECOMMENDED)} modulos sin contras ni efectos secundarios",
             ACCENT,
             lambda: self.app.show("selection",
                                    mode="recommended",
                                    back_to="optimize_menu",
                                    title="Optimizacion Recomendada",
                                    color=ACCENT)),

            ("3", "Restaurar Config Predeterminada",
             "Revierte al back_up mas antiguo (el estado pre-optimizacion)",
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
        backups = sorted(
            p for p in BACKUPS_DIR.glob("back_up*.json")
            if p.stem.replace("back_up","").isdigit()
        )
        if not backups:
            messagebox.showwarning(
                "Sin back ups disponibles",
                "No hay back_ups en back_ups/.\n\n"
                "Crea un back_up desde el menu principal antes de optimizar, "
                "o ejecuta una optimizacion (se crea automaticamente)."
            )
            return
        oldest = backups[0]
        if messagebox.askyesno(
            "Restaurar config original",
            f"Restaurar desde {oldest.name}?\n\n"
            "Esto revertira todos los cambios de registro del optimizer."
        ):
            self.app.run_tasks(
                [(restore_defaults_wrap, "Restaurar configuracion original")],
                "Restaurando configuracion original...",
                backup_label=""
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
            var    = tk.BooleanVar(value=True)
            row    = tk.Frame(self._inner, bg=BG)
            row.pack(fill="x", padx=6, ipady=2)
            tk.Label(row, text="*" if is_rec else " ",
                     fg=GREEN if is_rec else GRAY,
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
        tk.Label(leg, text="*  Recomendado (sin contras)      sin marca = avanzado",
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
            self._select_all()
        elif mode == "recommended":
            self._select_recommended()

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
        self.app.run_tasks(tasks, "Ejecutando optimizacion...",
                           backup_label=labels)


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
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        labels = set(cfg.get("selected", []))
        tasks  = [(func, label) for label, func in OPTIMIZATIONS if label in labels]
        if not tasks:
            messagebox.showwarning("Config vacia", "Esta config no tiene modulos validos.")
            return
        self.app.run_tasks(tasks, f"Config: {cfg.get('name', path.stem)}",
                           backup_label=f"config:{path.stem}")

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
        self._paths = sorted(
            (p for p in BACKUPS_DIR.glob("back_up*.json")
             if p.stem.replace("back_up","").isdigit()),
            key=lambda p: int(p.stem.replace("back_up",""))
        )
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
            n    = len(meta.get("registry", {}))
            lbl  = meta.get("label", "")
            date = meta.get("created", "")
            self.detail_lbl.configure(
                text=f"Creado: {date}   |   Claves guardadas: {n}   |   {lbl}"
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
            "Tomar un snapshot del estado actual del registro?\n\n"
            "Esto puede tardar unos segundos."
        ):
            return
        def _worker():
            data = snapshot_full_system()
            path = save_numbered_backup(data, label="manual")
            self.after(0, self._refresh)
            messagebox.showinfo("Back Up creado",
                                f"Guardado como {path.name}\nen back_ups/")
        threading.Thread(target=_worker, daemon=True).start()

    def _restore(self):
        path = self._selected_path()
        if not path: return
        with open(path, encoding="utf-8") as f:
            meta = json.load(f)
        date = meta.get("created", path.name)
        if not messagebox.askyesno(
            "Restaurar Back Up",
            f"Restaurar el sistema desde {path.name}?\n"
            f"Creado: {date}\n\n"
            "Esto revertira todos los cambios de registro capturados en ese back up."
        ):
            return

        reg = meta.get("registry", meta)

        def _task(log):
            restore_from_backup(reg, log)

        self.app.run_tasks(
            [(_task, f"Restaurar desde {path.name}")],
            f"Restaurando desde {path.name}...",
            backup_label=""
        )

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
                     "Perfil temporal — se revierte al reiniciar",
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
            text="Los tweaks se aplican al instante. BCD requiere reinicio.\nAl reiniciar el PC todo se revierte automaticamente.",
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
            self._sess_lbl.configure(
                text=f"SESION ACTIVA: {name}  —  se revertira al reiniciar")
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
            ("ok",  f"CPU/IO High  ->  {', '.join(game['exes'][:2])}{'...' if len(game['exes'])>2 else ''}"),
            ("ok",  "Win32PrioritySeparation = 38"),
            ("ok",  "GPU Priority 8 / Scheduling High"),
            ("ok",  "Game Bar y DVR desactivados"),
            ("ok",  "Core Parking desactivado (powercfg)"),
            ("warn","Dynamic Tick off  (requiere reinicio para activarse)"),
            ("ok",  "Power Plan: High Performance"),
        ]
        if game["hags"]:
            tweaks.append(("ok", "HAGS activado (Hardware Accelerated GPU Scheduling)"))
        if game["pstates"]:
            tweaks.append(("ok", "GPU P-States desactivados (GPU siempre al maximo)"))
        if game["memory"]:
            tweaks.append(("ok", "Kernel anclado en RAM (DisablePagingExecutive)"))
        if game["workers"]:
            tweaks.append(("ok", "Worker Threads = 64"))
        if game["irq8"]:
            tweaks.append(("ok", "IRQ8Priority = 1 (precision de hitbox/FFB)"))
        if game["nagle"]:
            tweaks.append(("ok", "Nagle desactivado por interfaz (menor ping)"))
        if game["qos"]:
            tweaks.append(("ok", "QoS = 100% ancho de banda"))
        if game["mouse"]:
            tweaks.append(("ok", "Aceleracion de raton eliminada"))
        if game["usb"]:
            tweaks.append(("ok", "USB selective suspend off (volante/periferico siempre activo)"))
        if game["cpperf"]:
            tweaks.append(("ok", "CPPERF = 100 (rendimiento CPU maximo)"))
        cache_count = len(game.get("cache", []))
        if cache_count:
            tweaks.append(("ok", f"Limpieza de shader/cache ({cache_count} rutas)"))

        tweaks.append(("tip", ""))
        tweaks.append(("tip", "AL REINICIAR: tarea de Windows revierte todo automaticamente."))
        tweaks.append(("tip", "O usa 'Revertir ahora' para deshacer sin reiniciar."))

        for tag, text in tweaks:
            self._detail_box.insert("end", f"  {'[+]' if tag=='ok' else '[!]' if tag=='warn' else '[i]'}  {text}\n", tag)

        self._detail_box.configure(state="disabled")
        self._apply_btn.configure(state="normal")

    def _activate(self):
        if not self._selected:
            return
        game = self._selected

        if game_session_active():
            active = get_active_game_name()
            if not messagebox.askyesno(
                "Sesion activa",
                f"Ya hay una sesion activa: {active}\n\n"
                "Reemplazarla con el nuevo perfil?"
            ):
                return

        if not messagebox.askyesno(
            "Activar perfil de juego",
            f"Activar perfil para {game['name']}?\n\n"
            "Los tweaks se aplican AHORA.\n"
            "Al reiniciar el PC todo se revierte automaticamente.\n\n"
            "Se creara un back_up antes de aplicar."
        ):
            return

        run: RunScreen = self.app.screens["run"]
        run.set_title(f"{game['emoji']}  {game['name']}  — Activando perfil...")
        run.set_backup_label(f"game:{game['id']}")
        run.set_game_session(game)
        self.app.show("run")
        run.start_game_profile(game)

    def _revert_now(self):
        if not messagebox.askyesno(
            "Revertir sesion",
            "Revertir la sesion de juego ahora?\n\n"
            "Los cambios de registro se deshacen inmediatamente.\n"
            "Los cambios de BCD requieren reinicio."
        ):
            return
        run: RunScreen = self.app.screens["run"]
        run.set_title("Revirtiendo sesion de juego...")
        run.set_backup_label("")
        run.set_game_session(None)
        self.app.show("run")
        run.start([(revert_game_session_now, "Revertir sesion de juego")])


# ==============================================================================
#  PANTALLA 8 -- Ejecucion con log
# ==============================================================================

class RunScreen(tk.Frame):
    NAME = "run"

    def __init__(self, parent, app: App):
        super().__init__(parent, bg=BG)
        self.app           = app
        self._backup_label = ""
        self._game_session = None   # dict del juego activo, o None
        self._build()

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

    def set_game_session(self, game):
        self._game_session = game

    def _log(self, text: str):
        self.log_box.configure(state="normal")
        if   text.startswith("OK"):   tag = "ok"
        elif text.startswith("ERR"):  tag = "err"
        elif text.startswith("DEL"):  tag = "del"
        elif text.startswith("[BAK"): tag = "bak"
        elif text.startswith("--"):   tag = "hdr"
        else:                         tag = ""
        self.log_box.insert("end", text + "\n", tag)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _reset_ui(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        self.back_btn.configure(state="disabled")
        self.progress.start(10)

    def start(self, tasks: list):
        self._reset_ui()
        threading.Thread(target=self._worker, args=(tasks,), daemon=True).start()

    def start_game_profile(self, game: dict):
        """Flujo especial para perfiles de juego con snapshot BCD y session file."""
        self._reset_ui()
        threading.Thread(target=self._worker_game, args=(game,), daemon=True).start()

    # -- worker normal (optimizaciones del sistema) ----------------------------
    def _worker(self, tasks: list):
        global _BACKUP_ENABLED, _BACKUP_DATA

        is_restore = (
            len(tasks) == 1 and
            (tasks[0][0] is restore_defaults_wrap or
             "Restaurar" in tasks[0][1] or
             "Revertir" in tasks[0][1])
        )

        if not is_restore:
            _BACKUP_DATA    = {}
            _BACKUP_ENABLED = True

        total = len(tasks)
        for idx, (func, label) in enumerate(tasks, 1):
            self.status_lbl.configure(text=f"[{idx}/{total}]  {label}...")
            try:
                func(self._log)
            except Exception as e:
                self._log(f"ERR {label}: {e}")

        if not is_restore and _BACKUP_DATA:
            bak_path = save_numbered_backup(
                _BACKUP_DATA,
                label=self._backup_label or "optimizacion"
            )
            _BACKUP_ENABLED = False
            _BACKUP_DATA    = {}
            self._log(f"[BAK] Back up guardado -> {bak_path.name}")
        else:
            _BACKUP_ENABLED = False
            _BACKUP_DATA    = {}

        self.progress.stop()
        self.status_lbl.configure(text="Listo. Reinicia el PC.")
        self.back_btn.configure(state="normal")
        messagebox.showinfo("Completado",
                            "Proceso finalizado.\n"
                            "Reinicia el PC para que los cambios tomen efecto.")

    # -- worker de juego (temporal) --------------------------------------------
    def _worker_game(self, game: dict):
        global _BACKUP_ENABLED, _BACKUP_DATA

        # 1. snapshot BCD antes de cambiar
        self._log("-- Tomando snapshot del sistema antes de aplicar... --")
        bcd_snap = _bcd_snapshot_gaming()
        self._log(f"OK  BCD snapshot: {bcd_snap}")

        # 2. activar snapshot de registro
        _BACKUP_DATA    = {}
        _BACKUP_ENABLED = True

        self.status_lbl.configure(text=f"Aplicando perfil: {game['name']}...")

        try:
            apply_game_profile(game, self._log, _BACKUP_DATA)
        except Exception as e:
            self._log(f"ERR durante apply_game_profile: {e}")

        _BACKUP_ENABLED = False

        # 3. guardar session file
        session = {
            "game_name": game["name"],
            "game_id":   game["id"],
            "created":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "bcdedit":   bcd_snap,
            "registry":  _BACKUP_DATA,
        }
        with open(GAME_SESSION_FILE, "w", encoding="utf-8") as f:
            json.dump(session, f, indent=2, ensure_ascii=False)
        self._log(f"[BAK] Sesion guardada -> {GAME_SESSION_FILE.name}")

        # 4. registrar tarea de restauracion al inicio
        _register_restore_task()
        self._log("[BAK] Tarea de restauracion registrada en Windows (ONLOGON)")

        # 5. guardar back_up numerado tambien
        bak_path = save_numbered_backup(
            _BACKUP_DATA,
            label=f"game-session:{game['id']}"
        )
        self._log(f"[BAK] Back up permanente -> {bak_path.name}")
        _BACKUP_DATA = {}

        self.progress.stop()
        self.status_lbl.configure(text=f"Activo: {game['name']}")
        self.back_btn.configure(state="normal")
        messagebox.showinfo(
            "Perfil activado",
            f"Perfil de {game['name']} activado.\n\n"
            "Los tweaks de registro ya estan activos.\n"
            "Reinicia el PC para activar tambien los cambios de BCD.\n\n"
            "Al volver a iniciar Windows, todo se revertira automaticamente."
        )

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



# ==============================================================================
#  Entry point
# ==============================================================================

def main():
    # -- modo silencioso: restaurar sesion de juego (llamado por tarea de Windows)
    if "--restore-game" in sys.argv:
        try:
            idx  = sys.argv.index("--restore-game")
            path = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else str(GAME_SESSION_FILE)
        except Exception:
            path = str(GAME_SESSION_FILE)
        _silent_restore_game(path)
        sys.exit(0)

    if not is_admin():
        try:
            ctypes.windll.shell32.ShellExecuteW(
                None, "runas", sys.executable,
                " ".join(f'"{a}"' for a in sys.argv),
                None, 1
            )
        except Exception:
            pass
        sys.exit(0)
    App().mainloop()


if __name__ == "__main__":
    main()

