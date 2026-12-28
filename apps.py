"""Instalador de launchers y utilidades con winget (los paquetes oficiales de cada uno)."""
from __future__ import annotations

import shutil
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# (id de winget, nombre, grupo, descripcion)
APPS = [
    ("Valve.Steam", "Steam", "Launchers", "La tienda y biblioteca de Valve."),
    ("EpicGames.EpicGamesLauncher", "Epic Games", "Launchers", "Fortnite, Rocket League y juegos gratis."),
    ("ElectronicArts.EADesktop", "EA app", "Launchers", "Juegos de Electronic Arts."),
    ("Ubisoft.Connect", "Ubisoft Connect", "Launchers", "Juegos de Ubisoft."),
    ("Blizzard.BattleNet", "Battle.net", "Launchers", "Call of Duty, Overwatch y Diablo."),
    ("GOG.Galaxy", "GOG Galaxy", "Launchers", "Juegos sin DRM."),
    ("Discord.Discord", "Discord", "Chat y directos", "Voz y chat para jugar en grupo."),
    ("OBSProject.OBSStudio", "OBS Studio", "Chat y directos", "Grabar y transmitir."),
    ("Guru3D.Afterburner", "MSI Afterburner", "Hardware", "FPS y temperaturas en pantalla, overclock."),
    ("REALiX.HWiNFO", "HWiNFO", "Hardware", "Sensores y temperaturas al detalle."),
    ("TechPowerUp.GPU-Z", "GPU-Z", "Hardware", "Datos de la tarjeta gráfica."),
    ("CPUID.CPU-Z", "CPU-Z", "Hardware", "Datos del procesador y la memoria."),
    ("CrystalDewWorld.CrystalDiskInfo", "CrystalDiskInfo", "Hardware", "Salud de los discos."),
    ("CXWorld.CapFrameX", "CapFrameX", "Hardware", "Análisis de fotogramas."),
    ("Intel.IntelDriverAndSupportAssistant", "Intel Driver Assistant", "Drivers", "Drivers de Intel."),
    ("Wagnardsoft.DisplayDriverUninstaller", "DDU", "Drivers", "Borra un driver de vídeo para reinstalar limpio."),
    ("7zip.7zip", "7-Zip", "Utilidades", "Abrir archivos comprimidos."),
    ("VideoLAN.VLC", "VLC", "Utilidades", "Reproductor de vídeo."),
]
IDS = {app[0] for app in APPS}


def winget() -> str | None:
    return shutil.which("winget")


def install(app_id: str, log) -> bool:
    if app_id not in IDS:
        raise ValueError("programa fuera de la lista")
    path = winget()
    if not path:
        raise RuntimeError("falta winget: instala «Instalador de aplicación» desde Microsoft Store")
    process = subprocess.Popen(
        [path, "install", "--id", app_id, "--exact", "--source", "winget",
         "--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
        creationflags=NO_WINDOW)
    for line in process.stdout:
        text = line.strip()
        if any(c.isalpha() for c in text) and "█" not in text:     # sin barras de progreso
            log(f"    {text}")
    code = process.wait()
    # 0x8A15002B: ya estaba instalado y no hay version nueva
    return code == 0 or (code & 0xFFFFFFFF) == 0x8A15002B
