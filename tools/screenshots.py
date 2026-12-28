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
import games      # noqa: E402
import webui      # noqa: E402

SHOTS = {
    "inicio": "",
    "optimizar": "go('optimize'); selected = new Set(presets.Recomendado().map(m => m.label)); render();",
    "juegos": "go('games');",
    "perfil": "go('games'); openGame(state.games.find(g => g.id === 'fh6'));",
    "backups": "go('backups');",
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
    with ThreadPoolExecutor(8) as pool:
        covers = dict(zip((g["id"] for g in opt.GAMES_CATALOG),
                          pool.map(games.cover_data_uri, opt.GAMES_CATALOG)))
    missing = [k for k, v in covers.items() if not v]
    if missing:
        print("sin portada:", ", ".join(missing))

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        data = {"state": sample_state(tmp), "covers": covers}
        for name in ("style.css", "app.js"):
            shutil.copy(ROOT / "ui" / name, tmp / name)
        html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        html = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>\n', "", html)
        (tmp / "data.js").write_text("const DEMO = " + json.dumps(data) + ";", encoding="utf-8")

        for name, action in SHOTS.items():
            demo = ('<script src="data.js"></script>\n<script>window.pywebview = {api: {'
                    "state: async () => DEMO.state, cover: async (id) => DEMO.covers[id]}};"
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
