"""
Modulos de latencia (input lag) y FPS: panel de NVIDIA, procesador, red,
juegos instalados y procesos en segundo plano. Se suman al catalogo de tweaks.py.

Los que dependen del equipo solo tocan lo que ya existe en el: si no hay nada
que cambiar, el modulo aparece como "No aplica aqui".
"""
from __future__ import annotations

import secrets
import winreg

import diagnostics
import tweaks
from tweaks import (CURRENT, DX_GLOBAL, DX_KEY, NET_CLASS, POLICIES, _read, _subkeys,
                    hkcu, hklm, tweak, with_setting)

GPU_GUID = "{4d36e968-e325-11ce-bfc1-08002be10318}"
PCI = r"SYSTEM\CurrentControlSet\Enum\PCI"
IFEO = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options"
LAYERS = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
SCHEMES = r"SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes"
OWN_PREFIX = "7d0f1a52-6b3e-4c19-9a41-6f70"
PROCESSOR = "54533251-82be-4824-96c1-47b60b740d00"

LAG, FPS = ("lag",), ("fps",)
BOTH = ("lag", "fps")


# -- panel de NVIDIA ---------------------------------------------------------------

def _nvidia(key, title, desc, ident, value, **options):
    tweak(key, "NVIDIA", title, desc, nvidia=(ident, value), **options)


_nvidia("NVIDIA max performance power", "Energía: máximo rendimiento",
        "La GPU no baja de frecuencia en plena partida. Más consumo en reposo.",
        0x1057EB71, 1, evidence="pc", tags=BOTH)
_nvidia("NVIDIA one prerendered frame", "Un solo fotograma en cola",
        "La CPU prepara menos fotogramas por adelantado: menos input lag. Reflex tiene prioridad.",
        0x007BA09E, 1, evidence="doc", tags=LAG)
_nvidia("NVIDIA VR one prerendered frame", "Un fotograma en cola para VR",
        "Lo mismo, para realidad virtual.", 0x10111133, 1, evidence="pc", tags=LAG)
_nvidia("NVIDIA vsync off", "V-Sync desactivado",
        "Menos input lag; puede verse la imagen partida sin G-Sync.",
        0x00A879CF, 0x08416747, evidence="doc", tags=LAG, manual=True)
_nvidia("NVIDIA fast texture filtering", "Filtrado de texturas rápido",
        "Modo «Alto rendimiento»: algo más de FPS, algo menos de nitidez.",
        0x00CE2691, 0x14, evidence="pc", tags=FPS)
_nvidia("NVIDIA quality substitution", "Sustituir «alta calidad» por «calidad»",
        "Evita el filtrado más caro cuando un juego lo pide.", 0x00CE2692, 1,
        evidence="pc", tags=FPS)
_nvidia("NVIDIA threaded optimization", "Optimización por subprocesos",
        "El driver reparte trabajo en varios núcleos (juegos OpenGL).",
        0x20C1221E, 1, evidence="pc", tags=FPS)
_nvidia("NVIDIA unlimited shader cache", "Caché de shaders sin límite",
        "Menos tirones por recompilar shaders.", 0x00AC8497, 0xFFFFFFFF,
        evidence="pc", tags=FPS)


# -- procesador y energia ------------------------------------------------------------

def _active_has(core, settings) -> bool:
    base = fr"{SCHEMES}\{core.active_scheme()}"
    return all(_read(winreg.HKEY_LOCAL_MACHINE, fr"{base}\{sub}\{setting}", "ACSettingIndex")
               == value for sub, setting, value in settings)


def _power(key, group, title, desc, settings, *, skip_dual_x3d=False, **options):
    """Copia el plan activo, cambia ahi los ajustes (con el cargador) y lo activa."""
    def run(core, log):
        if _active_has(core, settings):
            log("    Ya estaba así")
            return
        own = OWN_PREFIX + secrets.token_hex(4)
        core.use_own_scheme(own, [], f"Gaming Optimizer - {title}")
        for sub, setting, value in settings:
            core.run_checked(["powercfg", "-setacvalueindex", own, sub, setting, str(value)])
        core.run_checked(["powercfg", "-setactive", own])
        log(f"OK  {title}")

    tweak(key, group, title, desc, run=run, applied=lambda core: _active_has(core, settings),
          available=(lambda: not diagnostics.is_dual_x3d()) if skip_dual_x3d else None,
          **options)


_power("CPU minimum 100", "Procesador", "Procesador siempre a tope",
       "El estado mínimo pasa al 100 %. Más calor y consumo.",
       [(PROCESSOR, "893dee8e-2bef-41e0-89c6-b55d0929964c", 100)],
       evidence="pc", tags=BOTH, manual=True)
_power("CPU no core parking", "Procesador", "Sin aparcado de núcleos",
       "Todos los núcleos despiertos. No aplica a Ryzen X3D de dos CCD.",
       [(PROCESSOR, "0cc5b647-c1df-4637-891a-dec35c318583", 100)],
       evidence="pc", tags=BOTH, skip_dual_x3d=True)
_power("CPU aggressive boost", "Procesador", "Turbo agresivo",
       "El procesador sube de frecuencia antes.",
       [(PROCESSOR, "be337238-0d82-4146-a960-4f3749d470c7", 2)], evidence="pc", tags=FPS)
_power("CPU performance preference", "Procesador", "Preferir rendimiento a ahorro",
       "Valor EPP a 0 para procesadores modernos.",
       [(PROCESSOR, "36687f9e-e3a5-4dbf-b1dc-15eb381c6863", 0)], evidence="pc", tags=BOTH)
_power("CPU idle states off", "Procesador", "Sin reposo del procesador (C-states)",
       "La latencia más baja posible. Calienta mucho: solo en sobremesa bien refrigerado.",
       [(PROCESSOR, "5d76a2ca-e8c0-402f-a133-2158492d58ad", 1)],
       evidence="pc", tags=LAG, manual=True)
_power("Keep USB, PCIe and disk awake", "Energía", "Sin ahorro en USB, PCIe y disco",
       "Evita cortes de mandos y periféricos. Gasta algo más de energía.",
       [("2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226", 0),
        ("501a4d13-42af-4429-9fd1-a8218c268e20", "ee12f906-d277-404b-b6da-e5fa1a576df5", 0),
        ("0012ee47-9041-4b5d-9b77-535fba8b1442", "6738e2c4-e8a5-4a42-b16a-e040e769756e", 0)],
       evidence="pc", tags=LAG)
_power("USB 3 link power off", "Energía", "USB 3 sin ahorro de enlace",
       "Los periféricos USB 3 no duermen el enlace.",
       [("2a737441-1930-4402-8d77-b2bebba308a3", "d4e98f31-5ffe-4ce1-be31-1b38b384c009", 0)],
       evidence="pc", tags=LAG)
_power("Wi-Fi max performance", "Red", "Wi-Fi a máximo rendimiento",
       "Menos picos de ping por ahorro de energía del Wi-Fi.",
       [("19cbb8fa-5279-450e-9fac-8a3d5fedd0c1", "12bbebe6-58d6-4636-95bb-3217ef867c1a", 0)],
       evidence="pc", tags=LAG)


# -- tarjeta de red ------------------------------------------------------------------

def _adapters(**wanted):
    """Solo las opciones que el driver de cada adaptador ya ofrece."""
    def values():
        return [("HKLM", path, name, value)
                for path in _subkeys(NET_CLASS)
                for name, value in ((k.replace("_", "*", 1) if k.startswith("_") else k, v)
                                    for k, v in wanted.items())
                if _read(winreg.HKEY_LOCAL_MACHINE, path, name) is not None]
    return values


def _nic(key, title, desc, values):
    tweak(key, "Red", title, desc + " Requiere reiniciar.", values, evidence="pc", tags=LAG)


_nic("NIC interrupt moderation off", "Sin moderación de interrupciones",
     "Cada paquete se atiende al llegar; algo más de CPU.", _adapters(_InterruptModeration="0"))
_nic("NIC flow control off", "Sin control de flujo",
     "La tarjeta no pausa el envío.", _adapters(_FlowControl="0"))
_nic("NIC large send offload off", "Sin envío en bloques grandes",
     "Desactiva LSO, que puede agrupar y retrasar paquetes.",
     _adapters(_LsoV2IPv4="0", _LsoV2IPv6="0"))
_nic("NIC receive coalescing off", "Sin agrupar paquetes recibidos",
     "Desactiva RSC.", _adapters(_RscIPv4="0", _RscIPv6="0"))
_nic("NIC receive side scaling", "Repartir la red entre núcleos",
     "Activa RSS donde esté apagado.", _adapters(_RSS="1"))
_nic("NIC green ethernet off", "Tarjeta de red sin modos de ahorro",
     "Green Ethernet, Ultra Low Power y ahorro del driver.",
     _adapters(EnableGreenEthernet="0", PowerSavingMode="0", ULPMode="0",
               AdvancedEEE="0", GigaLite="0"))


def _nic_never_sleeps():
    physical = ("*InterruptModeration", "*FlowControl", "*EEE")
    return [("HKLM", path, "PnPCapabilities", 24) for path in _subkeys(NET_CLASS)
            if any(_read(winreg.HKEY_LOCAL_MACHINE, path, n) is not None for n in physical)]


_nic("NIC never powers off", "Windows no apaga la tarjeta de red",
     "Quita «Permitir que el equipo apague este dispositivo».", _nic_never_sleeps)


# -- graficos, entrada y juegos instalados ------------------------------------------------

def _gpu_devices():
    return [("HKLM",
             instance + r"\Device Parameters\Interrupt Management"
                        r"\MessageSignaledInterruptProperties",
             "MSISupported", 1)
            for device in _subkeys(PCI) for instance in _subkeys(device)
            if str(_read(winreg.HKEY_LOCAL_MACHINE, instance, "ClassGUID")).lower() == GPU_GUID]


def _no_fullscreen_optimizations():
    flag = "DISABLEDXMAXIMIZEDWINDOWEDMODE"
    out = []
    for path in tweaks.installed_game_paths():
        current = str(_read(winreg.HKEY_CURRENT_USER, LAYERS, path) or "~").split()
        if flag not in current:
            current.append(flag)
        out.append(("HKCU", LAYERS, path, " ".join(current)))
    return out


def _game_priority():
    names = dict.fromkeys(p.replace("/", "\\").rsplit("\\", 1)[-1]
                          for p in tweaks.installed_game_paths())
    return [("HKLM", fr"{IFEO}\{exe}\PerfOptions", "CpuPriorityClass", 3) for exe in names]


def _auto_hdr_off():
    current = _read(winreg.HKEY_CURRENT_USER, DX_KEY, DX_GLOBAL) or ""
    return [("HKCU", DX_KEY, DX_GLOBAL, with_setting(current, "AutoHDREnable", 0))]


tweak("GPU MSI mode", "Gráficos", "GPU con interrupciones MSI",
      "Las gráficas modernas ya lo usan; arregla instalaciones que no. Requiere reiniciar.",
      _gpu_devices, evidence="pc", tags=LAG)
tweak("Disable fullscreen optimizations", "Gráficos", "Pantalla completa exclusiva",
      "Quita las «optimizaciones de pantalla completa» a tus juegos instalados.",
      _no_fullscreen_optimizations, evidence="pc", tags=LAG, manual=True)
tweak("High priority for installed games", "Rendimiento", "Prioridad alta para tus juegos",
      "Los juegos de Steam y Epic instalados arrancan con prioridad de CPU alta.",
      _game_priority, evidence="pc", tags=BOTH)
tweak("Disable Auto HDR", "Gráficos", "Sin Auto HDR",
      "Ahorra el coste de convertir juegos SDR a HDR.", _auto_hdr_off,
      evidence="pc", tags=FPS, manual=True)
tweak("Foreground priority boost", "Rendimiento", "Más CPU para lo que está en pantalla",
      "El programa en primer plano recibe turnos más largos de procesador.",
      hklm(r"SYSTEM\CurrentControlSet\Control\PriorityControl", Win32PrioritySeparation=38),
      evidence="pc", tags=BOTH)
tweak("Global timer resolution", "Rendimiento", "Temporizador global",
      "Devuelve el comportamiento antiguo del temporizador de Windows. Requiere reiniciar.",
      hklm(r"SYSTEM\CurrentControlSet\Control\Session Manager\kernel",
           GlobalTimerResolutionRequests=1), evidence="no", tags=LAG, manual=True)
tweak("Disable memory integrity", "Rendimiento", "Sin integridad de memoria ni VBS",
      "Microsoft indica que puede dar FPS. REDUCE LA SEGURIDAD de Windows y algunos "
      "anti-cheat la exigen. Requiere reiniciar.",
      hklm(r"SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios"
           r"\HypervisorEnforcedCodeIntegrity", Enabled=0)
      + hklm(r"SYSTEM\CurrentControlSet\Control\DeviceGuard",
             EnableVirtualizationBasedSecurity=0),
      evidence="doc", tags=FPS, manual=True)
tweak("Fast keyboard repeat", "Comodidad", "Teclado con repetición rápida",
      "La tecla mantenida empieza a repetir antes. Se nota tras cerrar sesión.",
      hkcu(r"Control Panel\Keyboard", KeyboardDelay="0", KeyboardSpeed="31"))


# -- segundo plano -------------------------------------------------------------------------

def _startup_entries(words):
    """(colmena, nombre) de las entradas de inicio que contienen alguna palabra."""
    found = []
    for hive, root in (("HKCU", winreg.HKEY_CURRENT_USER), ("HKLM", winreg.HKEY_LOCAL_MACHINE)):
        try:
            key = winreg.OpenKey(root, fr"{CURRENT}\Run")
        except OSError:
            continue
        try:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name = winreg.EnumValue(key, i)[0]
                if any(w in name.lower() for w in words):
                    found.append((hive, name))
        finally:
            winreg.CloseKey(key)
    return found


def _no_startup(key, title, desc, *words):
    approved = fr"{CURRENT}\Explorer\StartupApproved\Run"
    roots = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}

    def values():
        # lo mismo que hace "Deshabilitar" en el Administrador de tareas
        return [(hive, approved, name, b"\x03" + bytes(11))
                for hive, name in _startup_entries(words)]

    def applied(core):
        entries = _startup_entries(words)
        states = [_read(roots[h], approved, n) for h, n in entries]
        return bool(entries) and all(s and s[0] & 1 for s in states)

    tweak(key, "Segundo plano", title, desc, values, applied=applied, evidence="pc", tags=FPS,
          manual=True)


_no_startup("No startup for game launchers", "Launchers sin arranque automático",
            "Steam, Epic, EA, Ubisoft, Battle.net, GOG y Riot se abren cuando tú quieras.",
            "steam", "epic", "eadm", "origin", "electronic arts", "ubisoft", "uplay",
            "battle.net", "gog", "riot")
_no_startup("No startup for chat and music", "Chat y música sin arranque automático",
            "Discord, Spotify, Teams y Skype.", "discord", "spotify", "teams", "skype")
_no_startup("No startup for cloud and browsers", "Nube y navegadores sin arranque automático",
            "OneDrive, Dropbox, Google Drive, Edge y Chrome.",
            "onedrive", "dropbox", "googledrive", "google drive", "edge", "chrome")


def _service(key, title, desc, *names, **options):
    options.setdefault("manual", False)
    tweak(key, "Segundo plano", title, desc, services=names, evidence="no", **options)


_service("Disable error reporting service", "Sin informes de errores",
         "Windows no recopila ni envía fallos.", "WerSvc")
_service("Disable compatibility assistant", "Sin asistente de compatibilidad",
         "No vigila programas al abrirse.", "PcaSvc")
_service("Disable maps service", "Sin descarga de mapas", "Para la app Mapas sin conexión.",
         "MapsBroker")
_service("Disable location service", "Sin ubicación", "Apps y web no sabrán dónde estás.",
         "lfsvc", manual=True)
_service("Disable print spooler", "Sin cola de impresión", "NO PODRÁS IMPRIMIR.", "Spooler",
         manual=True)
_service("Disable Xbox services", "Sin servicios de Xbox",
         "No uses esto si juegas con Game Pass o la app Xbox.",
         "XblAuthManager", "XblGameSave", "XboxNetApiSvc", manual=True)
_service("Disable Bluetooth service", "Sin Bluetooth",
         "Mandos, auriculares y teclados Bluetooth dejan de funcionar.", "bthserv", manual=True)

tweak("Limit Defender scan CPU", "Segundo plano", "Análisis de Defender más suaves",
      "Los análisis usan como mucho el 25 % del procesador. La protección sigue activa.",
      hklm(fr"{POLICIES} Defender\Scan".replace("Microsoft Defender", "Windows Defender"),
           AvgCPULoadFactor=25), evidence="doc", tags=FPS)
tweak("Disable automatic maintenance", "Segundo plano", "Sin mantenimiento automático",
      "No arranca solo mientras juegas. Tendrás que hacer TRIM y desfragmentar tú.",
      hklm(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Schedule\Maintenance",
           MaintenanceDisabled=1), evidence="no", manual=True)


tweak("Purge standby memory", "Mantenimiento", "Vaciar la memoria en espera",
      "Libera la caché de RAM justo antes de jugar. Se vuelve a llenar sola.",
      run=lambda core, log: core.purge_standby_list(log), evidence="no", tags=FPS, manual=True)
