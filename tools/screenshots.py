"""
Regenera las capturas del README en docs/img (Windows, requiere Pillow).

    python -B tools/screenshots.py

Solo abre pantallas: no ejecuta ningun modulo. Los back ups que se ven son
de ejemplo y se crean en una carpeta temporal.
"""
import ctypes
import importlib.util
import tempfile
import time
import tkinter as tk
from pathlib import Path

from PIL import ImageGrab

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "img"

spec = importlib.util.spec_from_file_location("optimizer", ROOT / "optimizer.py")
opt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opt)


def sample_backups(folder: Path):
    examples = [
        ("2026-01-10 18:02:11", "manual", 248),
        ("2026-01-10 18:05:40", "Games Multimedia Task (High prio), Disable Game Bar", 21),
        ("2026-01-12 21:14:03", "game-session:ac", 34),
    ]
    for n, (created, label, count) in enumerate(examples, 1):
        opt.write_json(folder / f"back_up{n}.json", {
            "created": created, "label": label,
            "items": {str(i): {} for i in range(count)}})


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


def capture(app, name: str):
    for _ in range(10):
        app.update()
        time.sleep(0.05)
    hwnd = ctypes.windll.user32.GetParent(app.winfo_id())
    ImageGrab.grab(window=hwnd).save(OUT / f"{name}.png", optimize=True)
    print(f"docs/img/{name}.png")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        opt.BACKUPS_DIR = opt.CONFIGS_DIR = folder
        opt.BASELINE_FILE = folder / "original.json"
        opt.GAME_SESSION_FILE = folder / "game_session.json"
        sample_backups(folder)

        app = opt.App()
        app.attributes("-topmost", True)
        for widget in widgets(app):          # no mostrar rutas de este PC
            if isinstance(widget, tk.Label) and widget.cget("text") == str(folder):
                widget.configure(text="back_ups\\")

        capture(app, "menu")

        app.show("optimize_menu")
        capture(app, "optimizar")

        app.show("selection", mode="recommended", back_to="optimize_menu",
                 title="Optimizacion Recomendada", color=opt.ACCENT)
        capture(app, "modulos")

        app.show("games")
        games = app.screens["games"]
        index = next(i for i, g in enumerate(opt.GAMES_CATALOG) if g["id"] == "ac")
        games._listbox.selection_set(index)
        games._on_game_select()
        capture(app, "juegos")

        app.show("backup")
        app.screens["backup"].listbox.selection_set(0)
        app.screens["backup"]._on_select()
        capture(app, "backup")
        app.destroy()


if __name__ == "__main__":
    main()
