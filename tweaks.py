"""
Catalogo de modulos adicionales. Casi todos son datos: valores de registro que
el programa guarda antes de cambiar y puede restaurar.

Los que hacen algo mas (limpiar, reparar, energia) reciben `core`, el programa
principal, para usar su back up, su registro y sus comandos.
"""
from __future__ import annotations

import os
import winreg

from games import installed_game_paths

NET_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e972-e325-11ce-bfc1-08002be10318}"
CURRENT = r"Software\Microsoft\Windows\CurrentVersion"
POLICIES = r"SOFTWARE\Policies\Microsoft"
DX_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"
DX_GLOBAL = "DirectXUserGlobalSettings"
OWN_DEVICES_SCHEME = "7d0f1a52-6b3e-4c19-9a41-6f7074000003"

TWEAKS: list[dict] = []


def tweak(key, group, title, desc, values=None, *, evidence="", services=(), run=None,
          applied=None, after="", recommended=False, irreversible=False, manual=False):
    """manual: "Completo" no lo activa (arregla algo concreto o tarda mucho)."""
    TWEAKS.append(dict(key=key, group=group, title=title, desc=desc, values=values,
                       evidence=evidence, services=services, run=run, applied=applied,
                       after=after, recommended=recommended, irreversible=irreversible,
                       manual=manual))


def hkcu(path, **pairs):
    return [("HKCU", path, name, value) for name, value in pairs.items()]


def hklm(path, **pairs):
    return [("HKLM", path, name, value) for name, value in pairs.items()]


def _read(hive, path, name):
    try:
        key = winreg.OpenKey(hive, path)
        try:
            return winreg.QueryValueEx(key, name)[0]
        finally:
            winreg.CloseKey(key)
    except OSError:
        return None


def _subkeys(path: str) -> list[str]:
    out = []
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path)
    except OSError:
        return out
    try:
        for i in range(winreg.QueryInfoKey(key)[0]):
            out.append(f"{path}\\{winreg.EnumKey(key, i)}")
    finally:
        winreg.CloseKey(key)
    return out


def with_setting(current: str, name: str, value: int) -> str:
    """Cambia una entrada de una cadena "a=1;b=2;" sin tocar las demas."""
    parts = [p for p in current.split(";") if p and p.split("=")[0] != name]
    return ";".join([*parts, f"{name}={value}"]) + ";"


# -- valores que dependen del equipo -----------------------------------------------

def _gpu_preference():
    """"Alto rendimiento" (Configuracion > Graficos) para cada juego instalado."""
    return [("HKCU", DX_KEY, path,
             with_setting(_read(winreg.HKEY_CURRENT_USER, DX_KEY, path) or "", "GpuPreference", 2))
            for path in installed_game_paths()]


def _vrr():
    current = _read(winreg.HKEY_CURRENT_USER, DX_KEY, DX_GLOBAL) or ""
    return [("HKCU", DX_KEY, DX_GLOBAL, with_setting(current, "VRROptimizeEnable", 1))]


def _energy_efficient_ethernet():
    """Solo los adaptadores cuyo driver ya tiene la opcion."""
    return [("HKLM", path, "*EEE", "0") for path in _subkeys(NET_CLASS)
            if _read(winreg.HKEY_LOCAL_MACHINE, path, "*EEE") is not None]


# -- acciones ----------------------------------------------------------------------

def _clear(*folders):
    def action(core, log):
        for pattern in folders:
            folder = os.path.expandvars(pattern)
            if "%" in folder or not os.path.isdir(folder):
                continue
            deleted, skipped = core.clear_folder(folder)
            log(f"  {folder}  ->  {deleted} eliminados, {skipped} en uso")
        log("OK  Limpieza terminada")
    return action


def _command(args, done):
    def action(core, log):
        log("    Puede tardar varios minutos…")
        code, out = core.run(args)
        if code != 0:
            raise RuntimeError(f"{args[0]} terminó con código {code}")
        log(f"OK  {done}")
    return action


def _powershell(script, done):
    return _command(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                     f"$ErrorActionPreference='Stop'; {script}"], done)


_DEVICE_SETTINGS = (
    ("2a737441-1930-4402-8d77-b2bebba308a3", "48e6b7a6-50f5-4782-a5d4-53bb8f07e226"),  # USB
    ("501a4d13-42af-4429-9fd1-a8218c268e20", "ee12f906-d277-404b-b6da-e5fa1a576df5"),  # PCIe
    ("0012ee47-9041-4b5d-9b77-535fba8b1442", "6738e2c4-e8a5-4a42-b16a-e040e769756e"),  # disco
)


def _devices_always_on(core, log):
    """Copia del plan activo sin ahorro en USB, PCIe ni disco."""
    core.use_own_scheme(OWN_DEVICES_SCHEME, [], "Gaming Optimizer - sin ahorro en dispositivos")
    for sub, setting in _DEVICE_SETTINGS:
        core.run_checked(["powercfg", "-setacvalueindex", OWN_DEVICES_SCHEME, sub, setting, "0"])
    core.run_checked(["powercfg", "-setactive", OWN_DEVICES_SCHEME])
    log("OK  USB, PCIe y disco sin ahorro de energía (con el cargador puesto)")


# -- rendimiento y graficos ----------------------------------------------------------
tweak("Disable background recording", "Rendimiento", "Sin grabación en segundo plano",
      "Deja de grabar continuamente los últimos minutos. Game Bar sigue funcionando.",
      hkcu(fr"{CURRENT}\GameDVR", HistoricalCaptureEnabled=0),
      evidence="doc", recommended=True)
tweak("High performance GPU for games", "Gráficos", "Gráfica potente para tus juegos",
      "Marca tus juegos de Steam y Epic como «Alto rendimiento». Útil con dos gráficas.",
      _gpu_preference, evidence="doc", recommended=True)
tweak("Variable refresh rate in windowed games", "Gráficos", "Frecuencia variable en ventana",
      "G-Sync / FreeSync también en juegos en ventana. Solo con monitor compatible.",
      _vrr, evidence="doc")
tweak("Enable HAGS", "Gráficos", "Activar HAGS",
      "Lo necesita DLSS Frame Generation. Requiere reiniciar.",
      hklm(r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers", HwSchMode=2),
      evidence="pc", manual=True)
tweak("Disable window animations", "Gráficos", "Sin animaciones de ventanas",
      "Menús y ventanas responden al instante. Se nota tras cerrar sesión.",
      hkcu(r"Control Panel\Desktop\WindowMetrics", MinAnimate="0")
      + hkcu(r"Control Panel\Desktop", MenuShowDelay="0")
      + hkcu(fr"{CURRENT}\Explorer\Advanced", TaskbarAnimations=0), evidence="pc")

# -- energia ---------------------------------------------------------------------------
tweak("Keep USB, PCIe and disk awake", "Energía", "Sin ahorro en USB, PCIe y disco",
      "Evita cortes de mandos y periféricos. Gasta algo más de energía.",
      run=_devices_always_on, evidence="pc",
      applied=lambda core: core.active_scheme() == OWN_DEVICES_SCHEME)
tweak("Disable fast startup", "Energía", "Sin inicio rápido",
      "Cada apagado es un arranque limpio. El PC tarda un poco más en encender.",
      hklm(r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", HiberbootEnabled=0),
      evidence="pc")

# -- red -------------------------------------------------------------------------------
tweak("Disable update sharing (P2P)", "Red", "Sin compartir actualizaciones",
      "Windows deja de subir actualizaciones a otros PCs con tu conexión.",
      hklm(fr"{POLICIES}\Windows\DeliveryOptimization", DODownloadMode=0), evidence="pc")
tweak("Disable Energy-Efficient Ethernet", "Red", "Tarjeta de red sin ahorro",
      "Apaga Energy-Efficient Ethernet donde exista. Requiere reiniciar.",
      _energy_efficient_ethernet, evidence="pc")

# -- sistema: menos cosas en segundo plano -----------------------------------------------
tweak("Disable Edge background", "Sistema", "Edge no corre en segundo plano",
      "Libera memoria con Edge cerrado. Edge tardará algo más en abrir.",
      hklm(fr"{POLICIES}\Edge", StartupBoostEnabled=0, BackgroundModeEnabled=0), evidence="pc")
tweak("Disable Widgets", "Sistema", "Sin widgets",
      "Quita el panel de noticias y el tiempo de la barra de tareas.",
      hklm(fr"{POLICIES}\Dsh", AllowNewsAndInterests=0), evidence="pc")
tweak("Disable background Store apps", "Sistema", "Apps de Store sin segundo plano",
      "Dejan de ejecutarse cerradas, y también de avisarte.",
      hklm(fr"{POLICIES}\Windows\AppPrivacy", LetAppsRunInBackground=2), evidence="pc")
tweak("Exclude drivers from Windows Update", "Sistema", "Windows Update sin drivers",
      "No reemplaza tu driver de vídeo. Los demás drivers tampoco llegan por ahí.",
      hklm(fr"{POLICIES}\Windows\WindowsUpdate", ExcludeWUDriversInQualityUpdate=1), evidence="pc")

# -- comodidad al jugar --------------------------------------------------------------------
tweak("Disable mouse acceleration", "Comodidad", "Ratón sin aceleración",
      "El cursor se mueve igual a cualquier velocidad. Mejora la puntería, no los FPS.",
      hkcu(r"Control Panel\Mouse", MouseSpeed="0", MouseThreshold1="0", MouseThreshold2="0"),
      run=lambda core, log: core.apply_mouse_settings())
tweak("Disable accessibility shortcuts", "Comodidad", "Sin atajos de teclas especiales",
      "No salta el aviso al pulsar Mayús cinco veces en plena partida.",
      hkcu(r"Control Panel\Accessibility\StickyKeys", Flags="506")
      + hkcu(r"Control Panel\Accessibility\ToggleKeys", Flags="58")
      + hkcu(r"Control Panel\Accessibility\Keyboard Response", Flags="122"),
      after="    Se nota al cerrar sesión o reiniciar.")

# -- privacidad (sin promesas de velocidad) -------------------------------------------------
tweak("Disable telemetry", "Privacidad", "Telemetría al mínimo",
      "Solo los datos obligatorios, y sin el servicio de diagnóstico.",
      hklm(fr"{POLICIES}\Windows\DataCollection", AllowTelemetry=1), services=("DiagTrack",))
tweak("Disable advertising ID", "Privacidad", "Sin identificador de publicidad",
      "Las apps no pueden usarlo para anuncios personalizados.",
      hkcu(fr"{CURRENT}\AdvertisingInfo", Enabled=0))
tweak("Disable Windows suggestions", "Privacidad", "Sin sugerencias ni apps promocionadas",
      "Quita consejos, anuncios del menú Inicio e instalaciones silenciosas.",
      hkcu(fr"{CURRENT}\ContentDeliveryManager", **{
          "SubscribedContent-338388Enabled": 0, "SubscribedContent-338389Enabled": 0,
          "SystemPaneSuggestionsEnabled": 0, "SoftLandingEnabled": 0,
          "SilentInstalledAppsEnabled": 0}))
tweak("Disable web search in Start", "Privacidad", "Inicio sin búsquedas en internet",
      "La búsqueda del menú Inicio solo mira tu PC.",
      hkcu(r"Software\Policies\Microsoft\Windows\Explorer", DisableSearchBoxSuggestions=1))
tweak("Disable activity history", "Privacidad", "Sin historial de actividad",
      "Windows no registra ni sube lo que abres.",
      hklm(fr"{POLICIES}\Windows\System", PublishUserActivities=0, UploadUserActivities=0))
tweak("Disable Recall snapshots", "Privacidad", "Sin capturas de Recall",
      "Impide que Windows guarde capturas para Recall.",
      hklm(fr"{POLICIES}\Windows\WindowsAI", DisableAIDataAnalysis=1))
tweak("Disable feedback prompts", "Privacidad", "Sin peticiones de opinión",
      "Windows deja de preguntarte qué te parece.",
      hkcu(r"Software\Microsoft\Siuf\Rules", NumberOfSIUFInPeriod=0))

# -- limpieza (borra archivos) -----------------------------------------------------------
tweak("Clear shader caches", "Limpieza", "Cachés de shaders",
      "DirectX, NVIDIA y AMD. Se regeneran; la primera partida puede tirar un poco.",
      run=_clear(r"%LOCALAPPDATA%\D3DSCache", r"%LOCALAPPDATA%\NVIDIA\DXCache",
                 r"%LOCALAPPDATA%\NVIDIA\GLCache", r"%LOCALAPPDATA%\AMD\DxCache",
                 r"%LOCALAPPDATA%\AMD\DxcCache", r"%LOCALAPPDATA%\AMD\GLCache"),
      irreversible=True)
tweak("Clear crash dumps", "Limpieza", "Volcados y reportes de errores",
      "Archivos que quedan tras un cuelgue.",
      run=_clear(r"%LOCALAPPDATA%\CrashDumps", r"%SystemRoot%\Minidump",
                 r"%ProgramData%\Microsoft\Windows\WER\ReportQueue",
                 r"%ProgramData%\Microsoft\Windows\WER\ReportArchive"), irreversible=True)
tweak("Clear Discord cache", "Limpieza", "Caché de Discord",
      "No borra tu sesión. Cierra Discord antes.",
      run=_clear(r"%APPDATA%\discord\Cache", r"%APPDATA%\discord\Code Cache",
                 r"%APPDATA%\discord\GPUCache"), irreversible=True)
tweak("Clear Steam web cache", "Limpieza", "Caché web de Steam",
      "Arregla la tienda en blanco o lenta. Cierra Steam antes.",
      run=_clear(r"%LOCALAPPDATA%\Steam\htmlcache"), irreversible=True)
tweak("Clear Delivery Optimization cache", "Limpieza", "Caché de Delivery Optimization",
      "Copias de actualizaciones guardadas para compartir.",
      run=_powershell("Delete-DeliveryOptimizationCache -Force", "Caché borrada"),
      irreversible=True)
tweak("Component store cleanup", "Limpieza", "Versiones viejas de Windows Update",
      "Libera espacio con DISM. Ya no podrás desinstalar esas actualizaciones.",
      run=_command(["dism", "/Online", "/Cleanup-Image", "/StartComponentCleanup"],
                   "Componentes antiguos eliminados"), irreversible=True, manual=True)

# -- mantenimiento -------------------------------------------------------------------------
tweak("Create restore point", "Mantenimiento", "Crear punto de restauración",
      "Una copia de Windows aparte de los back ups de la app.",
      run=_powershell("Checkpoint-Computer -Description 'Gaming Optimizer' "
                      "-RestorePointType MODIFY_SETTINGS", "Punto de restauración creado"),
      manual=True)
tweak("TRIM system drive", "Mantenimiento", "TRIM del disco del sistema",
      "Ayuda a que un SSD siga rápido. No borra archivos.",
      run=_powershell("Optimize-Volume -DriveLetter $env:SystemDrive[0] -ReTrim", "TRIM hecho"),
      manual=True)
tweak("System file check", "Mantenimiento", "Revisar archivos de Windows (SFC)",
      "Busca y repara archivos del sistema dañados.",
      run=_command(["sfc", "/scannow"], "Revisión terminada"), manual=True)
tweak("Repair Windows image", "Mantenimiento", "Reparar la imagen de Windows (DISM)",
      "Para cuando SFC no puede arreglar algo. Usa internet.",
      run=_command(["dism", "/Online", "/Cleanup-Image", "/RestoreHealth"], "Imagen reparada"),
      manual=True)
