"""
Regenera las capturas del README en docs/img (Windows con Microsoft Edge).

    python -B tools/screenshots.py

Dibuja la interfaz real (ui/) en Edge sin ventana, con datos de ejemplo: no
ejecuta ningun modulo. La primera vez descarga las portadas en covers/.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"
sys.path.insert(0, str(ROOT))

spec = importlib.util.spec_from_file_location("optimizer", ROOT / "optimizer.py")
opt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opt)
import apps       # noqa: E402
import diagnostics  # noqa: E402
import games      # noqa: E402
import webui      # noqa: E402

# datos inventados: las capturas no muestran el equipo ni los juegos de nadie
webui.installed_appids = lambda appids: set()
opt.is_applied = lambda func: None          # ni lo que tiene activado
opt.is_available = lambda func: True        # ni su hardware

SHOTS = {
    "inicio": "",
    "optimizar": "go('optimize'); selected = new Set(presets.Recomendado().map(m => m.label)); render();",
    "juegos": "go('games');",
    "perfil": "go('games'); openGame(state.games.find(g => g.id === 'fh6'));",
    "backups": "go('backups');",
    "diagnostico": "go('diagnose');",
    "medir": "go('measure');",
    "instalar": "go('apps');",
}

CHECK = diagnostics._check
SAMPLE = {
    "diagnose": {
        "cpu": "Procesador de ejemplo", "gpu": "Gráfica de ejemplo", "ok": 5, "total": 7,
        "checks": [
            CHECK("display1", "warn", "La pantalla 1 va por debajo de sus Hz",
                  "Está en 60 Hz y admite 165 Hz a 2560×1440.", ("open", "display"), "Cambiar Hz"),
            CHECK("ram", "warn", "La memoria parece ir a su velocidad base",
                  "32 GB DDR5 en 2 módulo(s) a 4800 MT/s. Si tu kit es más rápido, activa "
                  "XMP o EXPO en la BIOS."),
            CHECK("gamemode", "ok", "Modo de juego", "Activado."),
            CHECK("driver", "ok", "Driver de vídeo al día", "Instalado hace poco."),
            CHECK("power", "ok", "Plan de energía", "Sin limitaciones conocidas."),
            CHECK("disk", "ok", "Espacio en disco", "412 GB libres en C:\\"),
            CHECK("startup", "ok", "Programas de inicio", "5 programas arrancan con Windows."),
        ]},
    "live": {"cpu": 23, "ram": 46, "ram_gb": 14.7, "disk": 58, "gpu": {"load": 37, "temp": 54}},
    "apps": {"winget": True,
             "apps": [{"id": i, "name": n, "group": g, "desc": d} for i, n, g, d in apps.APPS]},
    "running_apps": [{"exe": "cs2.exe", "title": "Counter-Strike 2", "game": True}],
    "measurements": [
        {"id": "2", "date": "2026-01-12 21:30", "exe": "cs2.exe", "profile": "Counter-Strike 2",
         "fps": 318.4, "low1": 196.2, "low01": 141.0},
        {"id": "1", "date": "2026-01-12 21:05", "exe": "cs2.exe", "profile": "",
         "fps": 301.7, "low1": 171.5, "low01": 118.3},
    ],
}


def edge() -> str:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        path = Path(base or "", "Microsoft", "Edge", "Application", "msedge.exe")
        if path.is_file():
            return str(path)
    raise SystemExit("No se encontro Microsoft Edge")


def sample_state(folder: Path) -> dict:
    opt.BACKUPS_DIR = folder
    opt.CONFIGS_DIR = folder / "configs"
    opt.CONFIGS_DIR.mkdir()
    opt.BASELINE_FILE = folder / "original.json"
    opt.GAME_SESSION_FILE = folder / "game_session.json"
    examples = [
        ("2026-01-10 18:02:11", "manual", 248),
        ("2026-01-10 18:05:40", "Games Multimedia Task (High prio), Disable Game Bar", 21),
        ("2026-01-12 21:14:03", "game-session:ac", 34),
    ]
    for n, (created, label, count) in enumerate(examples, 1):
        opt.write_json(folder / f"back_up{n}.json", {
            "created": created, "label": label,
            "items": {str(i): {} for i in range(count)}})
    return webui.Api(opt).state()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    everything = opt.GAMES_CATALOG
    fresh = [g for g in everything if g["new"] or g["id"] == "fivem"][:12]
    first = sorted(everything, key=lambda g: g["name"].lower())[:30]
    shown = list({g["id"]: g for g in [*fresh, *first, *(g for g in everything if g["id"] == "fh6")]
                  }.values())
    with ThreadPoolExecutor(8) as pool:
        covers = dict(zip((g["id"] for g in shown), pool.map(games.cover_data_uri, shown)))
    missing = [k for k, v in covers.items() if not v]
    if missing:
        print("sin portada:", ", ".join(missing))

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        data = {"state": sample_state(tmp), "covers": covers, **SAMPLE}
        for name in ("style.css", "app.js"):
            shutil.copy(ROOT / "ui" / name, tmp / name)
        html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        html = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>\n', "", html)
        (tmp / "data.js").write_text("const DEMO = " + json.dumps(data) + ";", encoding="utf-8")

        for name, action in SHOTS.items():
            demo = ('<script src="data.js"></script>\n<script>window.pywebview = {api: {'
                    "state: async () => DEMO.state, cover: async (id) => DEMO.covers[id],"
                    + ",".join(f"{k}: async () => DEMO.{k}" for k in SAMPLE) + "}};"
                    "</script>\n")
            run = ("<script>addEventListener('load', async () => {"
                   "window.dispatchEvent(new Event('pywebviewready'));"
                   "await new Promise(r => setTimeout(r, 200));" + action + "});</script>\n")
            page = html.replace('<script src="app.js"></script>',
                                demo + '<script src="app.js"></script>\n' + run)
            (tmp / f"{name}.html").write_text(page, encoding="utf-8")
            target = OUT / f"{name}.png"
            subprocess.run([
                edge(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                f"--user-data-dir={tmp / 'profile'}", "--force-prefers-reduced-motion",
                "--window-size=1280,840", "--virtual-time-budget=6000",
                f"--screenshot={target}", (tmp / f"{name}.html").as_uri(),
            ], check=True, capture_output=True, timeout=90)
            print(f"docs/img/{name}.png")


if __name__ == "__main__":
    main()
