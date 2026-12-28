"""
Ventana de la aplicacion: la interfaz es ui/ (HTML, CSS y JS locales) dentro
de WebView2, y `Api` es lo unico que esa interfaz puede pedirle a Python.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import apps
import benchmark
import diagnostics
from games import cover_data_uri, installed_appids
from tweaks import TWEAKS

UI_DIR = Path(__file__).resolve().parent / "ui"
TITLE = "Gaming Optimizer"

# modulo -> (grupo, titulo, descripcion). Las claves son las que guardan las configs.
MODULE_INFO = {
    "Enable Windows Game Mode": ("Rendimiento", "Modo de juego de Windows",
        "Prioriza el juego y evita que Windows Update interrumpa."),
    "Windowed games optimizations (Win11)": ("Gráficos", "Juegos en ventana optimizados",
        "Menos latencia en DirectX 10 y 11 en ventana o sin bordes (Windows 11)."),
    "Games Multimedia Task (High prio)": ("Rendimiento", "Prioridad multimedia para juegos",
        "Microsoft documenta que parte de estos valores no se usa."),
    "GTA V / FiveM EXE CPU priority": ("Rendimiento", "GTA V y FiveM en prioridad alta",
        "Sus procesos arrancan con prioridad de CPU alta."),
    "Ultimate Performance power plan": ("Rendimiento", "Plan de máximo rendimiento",
        "Activa un plan de energía propio. Gasta más batería en portátiles."),
    "Full Multimedia Profile (all tasks)": ("Rendimiento", "Perfil multimedia completo",
        "Ajusta todas las tareas multimedia del sistema."),
    "Disable Power Throttling": ("Rendimiento", "Sin limitación de energía",
        "Evita que Windows frene procesos en segundo plano."),
    "NVIDIA Performance (Dynamic Pstate)": ("Gráficos", "NVIDIA siempre al máximo",
        "Desactiva los P-States dinámicos. Solo en GPUs NVIDIA; más calor."),
    "Disable HAGS (para GPUs antiguas)": ("Gráficos", "Desactivar HAGS",
        "Para GPUs antiguas que tartamudean con la programación por hardware."),
    "Disable Multi-Plane Overlay (MPO)": ("Gráficos", "Desactivar MPO",
        "Corrige parpadeos en algunas configuraciones multimonitor."),
    "Visual Effects for Performance": ("Gráficos", "Menos efectos visuales",
        "Quita transparencias y animaciones de Windows."),
    "Red Gaming Pro (TCP No Delay por iface)": ("Red", "Latencia TCP",
        "Envía los paquetes sin esperar (sin Nagle). Requiere reiniciar."),
    "Disable Game Bar / Game DVR": ("Sistema", "Sin Game Bar ni grabación",
        "Desactiva la captura en segundo plano de Xbox Game Bar."),
    "Disable Windows Notifications": ("Sistema", "Sin notificaciones",
        "Ninguna ventana emergente, tampoco fuera de los juegos."),
    "Disable SysMain / Superfetch (SSD)": ("Sistema", "Desactivar SysMain",
        "Solo recomendable si Windows está en un SSD."),
    "Disable Windows Search Indexing": ("Sistema", "Desactivar indexado",
        "Menos uso de disco; la búsqueda de Windows será más lenta."),
    "Mostrar 'Frecuencia maxima CPU' (solo visibilidad)": ("Sistema", "Mostrar frecuencia máxima",
        "Solo hace visible la opción en Energía. No cambia el rendimiento."),
    "Mostrar aparcado de nucleos (solo visibilidad)": ("Sistema", "Mostrar aparcado de núcleos",
        "Solo hace visible la opción en Energía. No cambia el rendimiento."),
    "Flush DNS + Clear Temp files": ("Limpieza", "DNS y archivos temporales",
        "Vacía la caché DNS y borra temporales que no estén en uso."),
    "Clear FiveM cache": ("Limpieza", "Caché de FiveM",
        "Conserva el juego descargado y tus ajustes."),
    "Clean Old GPU Installer Cache": ("Limpieza", "Instaladores de GPU antiguos",
        "Borra las carpetas C:\\NVIDIA y C:\\AMD."),
    "Delete Windows Update Cache": ("Limpieza", "Descargas de Windows Update",
        "Se conserva el historial de actualizaciones."),
    "Clear Windows Event Logs": ("Limpieza", "Registros de eventos",
        "Borra el historial que sirve para diagnosticar fallos."),
    "Delete Log Files (rutas seguras)": ("Limpieza", "Archivos .log",
        "Solo en carpetas del sistema y temporales."),
}
GROUPS = ["Rendimiento", "NVIDIA", "Gráficos", "Procesador", "Energía", "Red", "Sistema",
          "Segundo plano", "Comodidad", "Privacidad", "Limpieza", "Mantenimiento"]

# Cuanto respaldo tiene cada ajuste de velocidad: "doc" lo documenta Microsoft,
# "pc" solo ayuda en algunos equipos, "no" no tiene mediciones. Lo demas (limpieza
# y visibilidad) no promete velocidad y no lleva etiqueta.
EVIDENCE = {
    "Enable Windows Game Mode": "doc",
    "Windowed games optimizations (Win11)": "doc",
    "Ultimate Performance power plan": "pc",
    "GTA V / FiveM EXE CPU priority": "pc",
    "Disable Power Throttling": "pc",
    "NVIDIA Performance (Dynamic Pstate)": "pc",
    "Disable HAGS (para GPUs antiguas)": "pc",
    "Disable Multi-Plane Overlay (MPO)": "pc",
    "Visual Effects for Performance": "pc",
    "Disable Game Bar / Game DVR": "pc",
    "Disable Windows Notifications": "pc",
    "Disable Windows Search Indexing": "pc",
    "Games Multimedia Task (High prio)": "no",
    "Full Multimedia Profile (all tasks)": "no",
    "Red Gaming Pro (TCP No Delay por iface)": "no",
    "Disable SysMain / Superfetch (SSD)": "no",
}
# Arreglos para un problema concreto: "Completo" no los activa
FIXES = {"Disable HAGS (para GPUs antiguas)", "Disable Multi-Plane Overlay (MPO)"}

for _t in TWEAKS:
    MODULE_INFO[_t["key"]] = (_t["group"], _t["title"], _t["desc"])
    if _t["evidence"]:
        EVIDENCE[_t["key"]] = _t["evidence"]
    if _t["manual"]:
        FIXES.add(_t["key"])
# a que apunta cada modulo: "lag" menos input lag, "fps" mas FPS
TAGS = {
    "Enable Windows Game Mode": ("fps",),
    "Windowed games optimizations (Win11)": ("lag",),
    "Disable background recording": ("lag", "fps"),
    "Disable Game Bar / Game DVR": ("fps",),
    "Ultimate Performance power plan": ("lag", "fps"),
    "Disable Power Throttling": ("fps",),
    "NVIDIA Performance (Dynamic Pstate)": ("lag", "fps"),
    "Red Gaming Pro (TCP No Delay por iface)": ("lag",),
    "Visual Effects for Performance": ("fps",),
    **{_t["key"]: _t["tags"] for _t in TWEAKS if _t["tags"]},
}
# marcar uno desmarca el otro
CONFLICTS = {"Enable HAGS": "Disable HAGS (para GPUs antiguas)",
             "Disable HAGS (para GPUs antiguas)": "Enable HAGS"}

# lo unico que la interfaz puede pedir que se abra
TARGETS = {
    "display": "ms-settings:display-advanced",
    "graphics": "ms-settings:display-advancedgraphics",
    "power": "ms-settings:powersleep",
    "storage": "ms-settings:storagesense",
    "startup": "ms-settings:startupapps",
    **diagnostics.DRIVER_URLS,
}


def profile_summary(game: dict) -> list[dict]:
    """Lo que hace un perfil, en palabras. `reboot` = actua tras reiniciar."""
    out = [
        ("Prioridad alta de CPU y disco para el juego", False),
        ("Prioridad de GPU y reparto de CPU para primer plano", False),
        ("Game Bar y grabación desactivadas", False),
        ("Plan de energía propio sin aparcado de núcleos", False),
    ]
    for flag, text, reboot in (
        ("hags", "Programación de GPU por hardware (HAGS)", True),
        ("pstates", "GPU NVIDIA sin cambios de estado de energía", True),
        ("memory", "El núcleo de Windows se mantiene en RAM", True),
        ("workers", "Más hilos de trabajo del sistema", True),
        ("nagle", "Red sin retardo de Nagle", True),
        ("mouse", "Sin aceleración del ratón", False),
        ("usb", "USB siempre activo (volantes y mandos)", False),
        ("cpperf", "Todos los núcleos de rendimiento activos", False),
    ):
        if game[flag]:
            out.append((text, reboot))
    if game.get("extra_reg"):
        out.append(("Sin limitación de red multimedia", True))
    out.append(("Vacía las cachés de shaders (se regeneran solas)", False))
    return [{"text": text, "reboot": reboot} for text, reboot in out]


class Api:
    """Los metodos sin guion bajo se pueden llamar desde la interfaz."""

    def __init__(self, core):
        self._core = core
        self._lock = threading.Lock()
        self._lines: list[str] = []
        self._job = {"busy": False, "title": "", "status": "", "result": None}
        self._games = {g["id"]: g for g in core.GAMES_CATALOG}

    # -- lectura ----------------------------------------------------------------
    def state(self) -> dict:
        core = self._core
        installed = self._safe(
            lambda: installed_appids(g["steam"] for g in core.GAMES_CATALOG), set())
        modules = []
        for label, func in core.OPTIMIZATIONS:
            group, title, desc = MODULE_INFO.get(label, ("Sistema", label, ""))
            modules.append({
                "label": label, "group": group, "title": title, "desc": desc,
                "recommended": label in core.RECOMMENDED,
                "applied": core.is_applied(func) is True,
                "available": core.is_available(func),
                "tags": list(TAGS.get(label, ())),
                "conflicts": CONFLICTS.get(label, ""),
                "evidence": EVIDENCE.get(label, ""),
                "fix": label in FIXES,
                "irreversible": label in core.IRREVERSIBLE,
            })
        games = [{
            "id": g["id"], "name": g["name"], "category": g["category"], "new": g["new"],
            "reboot": core.needs_reboot(g), "tweaks": profile_summary(g),
            "installed": g["steam"] in installed,
        } for g in core.GAMES_CATALOG]
        return {
            "version": core.VERSION,
            "groups": GROUPS,
            "modules": modules,
            "games": games,
            "session": core.get_active_game_name(),
            "has_original": bool(self._safe(core.original_items, {})),
            "backups": self._backups(),
            "configs": self._configs(),
        }

    @staticmethod
    def _safe(func, fallback):
        try:
            return func()
        except (OSError, ValueError, AttributeError):
            return fallback

    def _backups(self) -> list[dict]:
        core, out = self._core, []
        for path in reversed(core.numbered_backups()):
            data = self._safe(lambda: core.read_json(path), None)
            out.append({
                "number": int(path.stem[len("back_up"):]),
                "created": (data or {}).get("created", ""),
                "label": (data or {}).get("label", "") if data else "Archivo dañado",
                "count": len(core.payload_items(data)) if data else 0,
            })
        return out

    def _configs(self) -> list[dict]:
        out = []
        for path in sorted(self._core.CONFIGS_DIR.glob("*.json")):
            data = self._safe(lambda: self._core.read_json(path), None)
            if isinstance(data, dict) and not path.name.startswith("_"):
                out.append({"name": path.stem, "modules": data.get("selected", [])})
        return out

    def cover(self, game_id: str):
        game = self._games.get(game_id)
        return cover_data_uri(game) if game else None

    def poll(self, since: int = 0) -> dict:
        with self._lock:
            return {**self._job, "lines": self._lines[since:], "total": len(self._lines)}

    def diagnose(self) -> dict:
        return diagnostics.run(self._core)

    def live(self) -> dict:
        return diagnostics.live()

    def open_target(self, key: str) -> bool:
        if key not in TARGETS:
            return False
        os.startfile(TARGETS[key])
        return True

    def apps(self) -> dict:
        return {"winget": bool(apps.winget()), "apps": [
            {"id": i, "name": n, "group": g, "desc": d} for i, n, g, d in apps.APPS]}

    def running_apps(self) -> list[dict]:
        core = self._core
        known = {e.lower() for g in core.GAMES_CATALOG for e in g["exes"]}
        return benchmark.running_apps(known)

    def measurements(self) -> list[dict]:
        return list(reversed(benchmark.history()))

    def delete_measurement(self, entry_id: str) -> bool:
        benchmark.delete(str(entry_id))
        return True

    # -- trabajos -----------------------------------------------------------------
    def _log(self, line: str):
        with self._lock:
            self._lines.append(str(line))

    def _status(self, text: str):
        with self._lock:
            self._job["status"] = text

    def _start(self, title: str, work) -> bool:
        """Un solo trabajo a la vez. `work()` retorna (ok, mensaje)."""
        with self._lock:
            if self._job["busy"]:
                return False
            self._job = {"busy": True, "title": title, "status": "", "result": None}
            self._lines = []

        def runner():
            try:
                ok, message = work()
            except Exception as e:
                self._log(f"ERR {e}")
                ok, message = False, "Algo falló. Revisa el registro."
            with self._lock:
                self._job.update(busy=False, status="", result={"ok": ok, "message": message})

        threading.Thread(target=runner, daemon=True).start()
        return True

    def _run(self, title: str, tasks: list, label: str, done: str) -> bool:
        def work():
            errors = self._core.run_tasks(tasks, label, self._log, self._status)
            if errors:
                return False, f"Terminado con {errors} errores. Revisa el registro."
            return True, done
        return self._start(title, work)

    def run_modules(self, labels: list) -> bool:
        tasks = [(func, label) for label, func in self._core.OPTIMIZATIONS if label in labels]
        if not tasks:
            return False
        names = ", ".join(label for _, label in tasks[:3])
        if len(tasks) > 3:
            names += f" (+{len(tasks) - 3} más)"
        return self._run("Optimizando", tasks, names,
                         "Listo. Algunos cambios se notan al reiniciar el PC.")

    def restore_original(self) -> bool:
        core = self._core
        return self._run("Restaurando", [(core.restore_defaults_wrap, "Configuración original")],
                         "", "Configuración original restaurada. Reinicia el PC.")

    def restore_backup(self, number: int) -> bool:
        core = self._core
        path = core.BACKUPS_DIR / f"back_up{int(number)}.json"

        def task(log):
            if core.restore_items(core.payload_items(core.read_json(path)), log):
                raise RuntimeError("algunos valores no se pudieron restaurar")

        return self._run("Restaurando", [(task, path.stem)], "",
                         "Back up restaurado. Reinicia el PC.")

    def create_backup(self) -> bool:
        core = self._core

        def task(log):
            log("-- Leyendo el estado actual --")
            path = core.save_numbered_backup(core.snapshot_full_system(), label="manual")
            log(f"[BAK] Back up guardado -> {path.name}")

        return self._run("Creando back up", [(task, "Back up manual")], "", "Back up creado.")

    def activate_game(self, game_id: str) -> bool:
        game = self._games.get(game_id)
        if not game:
            return False

        def work():
            if not self._core.activate_game(game, self._log):
                return False, "No se pudo activar el perfil. Revisa el registro."
            if self._core.needs_reboot(game):
                return True, ("Perfil activo. Reinicia para activarlo todo; "
                              "se revierte solo en el segundo reinicio.")
            return True, "Perfil activo. Se revierte solo al reiniciar el PC."

        return self._start(f"Activando {game['name']}", work)

    def revert_game(self) -> bool:
        core = self._core
        return self._run("Revirtiendo", [(core.revert_game_session_now, "Sesión de juego")],
                         "", "Sesión revertida.")

    def install_app(self, app_id: str) -> bool:
        name = next((a[1] for a in apps.APPS if a[0] == app_id), None)
        if not name:
            return False

        def work():
            self._log(f"-- Instalando {name} --")
            if apps.install(app_id, self._log):
                return True, f"{name} está instalado."
            return False, f"No se pudo instalar {name}. Revisa el registro."

        return self._start(f"Instalando {name}", work)

    def measure(self, exe: str, seconds: int = 60, delay: int = 10) -> bool:
        seconds = min(max(int(seconds), 10), 300)
        delay = min(max(int(delay), 0), 60)

        def work():
            benchmark.download(self._log)
            for left in range(delay, 0, -1):
                self._status(f"Vuelve al juego… empieza en {left} s")
                time.sleep(1)
            self._status(f"Midiendo {seconds} s. Juega con normalidad.")
            self._log(f"-- Midiendo {exe} --")
            result = benchmark.capture(exe, seconds, self._log)
            benchmark.save(exe, self._core.get_active_game_name(), result)
            self._log(f"OK  {result['frames']} fotogramas")
            return True, f"{result['fps']} FPS de media · 1 % low {result['low1']}"

        return self._start("Midiendo FPS", work)

    # -- archivos -----------------------------------------------------------------
    def delete_backup(self, number: int) -> bool:
        (self._core.BACKUPS_DIR / f"back_up{int(number)}.json").unlink(missing_ok=True)
        return True

    def save_config(self, name: str, labels: list) -> bool:
        safe = "".join(c for c in str(name).strip() if c.isalnum() or c in " -()")[:60].strip()
        if not safe or not labels:
            return False
        self._core.write_json(self._core.CONFIGS_DIR / f"{safe}.json",
                              {"name": safe, "selected": list(labels)})
        return True

    def delete_config(self, name: str) -> bool:
        for path in self._core.CONFIGS_DIR.glob("*.json"):
            if path.stem == name:            # solo archivos que ya estan en la carpeta
                path.unlink()
                return True
        return False


# -- ventana -------------------------------------------------------------------

def _message_box(text: str, flags: int = 0x40) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


def _load_webview():
    """Importa pywebview; si falta, ofrece instalarlo."""
    try:
        import webview
        return webview
    except ImportError:
        if _message_box("Falta el componente de la interfaz (pywebview).\n\n"
                        "¿Instalarlo ahora con pip?", 0x24) != 6:
            return None
    code = subprocess.call(
        [str(Path(sys.executable).with_name("python.exe")), "-m", "pip", "install", "pywebview"],
        creationflags=subprocess.CREATE_NEW_CONSOLE)
    if code:
        _message_box("No se pudo instalar. Ejecuta: pip install pywebview", 0x10)
        return None
    import importlib
    importlib.invalidate_caches()
    return importlib.import_module("webview")


def _set_icon(hwnd):
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = ctypes.c_void_p
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    for which, size in ((0, 16), (1, 48)):                  # barra de titulo y barra de tareas
        handle = user32.LoadImageW(None, str(UI_DIR / "icon.ico"), 1, size, size, 0x10)
        if handle:
            user32.SendMessageW(hwnd, 0x0080, which, handle)


def _dress_window():
    """Icono propio y barra de titulo oscura."""
    try:
        hwnd = ctypes.windll.user32.FindWindowW(None, TITLE)
        _set_icon(hwnd)
        dwm = ctypes.windll.dwmapi
        for attribute, value in ((20, 1), (35, 0x00140C0A), (36, 0x00F0ECEC)):
            data = ctypes.c_int(value)          # modo oscuro, fondo y texto (BGR)
            dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), 4)
    except (AttributeError, OSError):
        pass


def run(core):
    webview = _load_webview()
    if not webview:
        return
    api = Api(core)
    window = webview.create_window(
        TITLE, url=(UI_DIR / "index.html").as_uri(), js_api=api,
        width=1280, height=840, min_size=(1024, 680), background_color="#0a0c14")

    def closing():
        if api.poll(0)["busy"]:
            return _message_box(
                "Hay un proceso en marcha. Lo ya cambiado tiene back up.\n\n"
                "¿Cerrar de todos modos?", 0x34) == 6
        return True

    window.events.closing += closing
    window.events.shown += _dress_window
    try:
        # para que la barra de tareas use este icono y no el de Python
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GamingOptimizer")
    except (AttributeError, OSError):
        pass
    try:
        webview.start(gui="edgechromium")
    except Exception as e:
        _message_box(f"No se pudo abrir la ventana.\n\n{e}\n\n"
                     "Comprueba que Microsoft Edge WebView2 esté instalado.", 0x10)
