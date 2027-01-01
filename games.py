"""
Catalogo de juegos, portadas y deteccion de ejecutables.

Para agregar un juego basta una llamada a _game() en GAMES_CATALOG.
Las portadas se descargan de Steam o de Microsoft Store y se guardan en
covers/. Para usar una propia, copia covers/<id>.jpg o .png.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import winreg
from pathlib import Path

from games_more import MORE_GAMES

COVERS_DIR = Path(__file__).resolve().parent / "covers"

FLAGS = ("hags", "pstates", "memory", "workers", "nagle", "mouse", "usb", "cpperf")

_NVIDIA = [r"%LOCALAPPDATA%\NVIDIA\DXCache", r"%LOCALAPPDATA%\NVIDIA\GLCache"]
_AMD_GL = [r"%LOCALAPPDATA%\AMD\GLCache"]


def _game(game_id, name, category, exes, on="", *, steam=None, store=None,
          new=False, cache=(), **extra) -> dict:
    enabled = set(on.split())
    unknown = enabled - set(FLAGS)
    if unknown:
        raise ValueError(f"{game_id}: ajustes desconocidos {unknown}")
    return {
        "id": game_id, "name": name, "category": category, "exes": exes,
        "steam": steam, "store": store, "new": new,
        "cache": _NVIDIA + list(cache),
        **{flag: flag in enabled for flag in FLAGS},
        **extra,
    }


# ajustes habituales
_ONLINE = "hags nagle mouse"
_SINGLE = "hags"
_RACING = "hags usb"

SHOOTER, COMPETITIVE, RACING = "Shooters", "Competitivos", "Carreras"
SPORTS, ADVENTURE, SURVIVAL = "Deportes", "Aventura y RPG", "Supervivencia"

# ajustes de los juegos de games_more.py, segun su categoria
_BY_CATEGORY = {
    SHOOTER: _ONLINE, COMPETITIVE: _ONLINE, "MMO": _ONLINE, RACING: _RACING,
    SPORTS: "hags usb nagle", "Lucha": "hags usb nagle", ADVENTURE: _SINGLE,
    "Terror": _SINGLE, "Indie": _SINGLE, SURVIVAL: "hags nagle",
    "Estrategia": "hags memory", "Simulación": "hags memory",
}

GAMES_CATALOG: list[dict] = [
    # -- shooters ---------------------------------------------------------------
    _game("cs2", "Counter-Strike 2", SHOOTER, ["cs2.exe"], _ONLINE, steam=730),
    _game("valorant", "Valorant", SHOOTER, ["VALORANT-Win64-Shipping.exe"], _ONLINE,
          store="9N1NLJK9SKRN"),
    _game("fortnite", "Fortnite", SHOOTER,
          ["FortniteClient-Win64-Shipping.exe", "FortniteClient-Win64-Shipping_EAC.exe",
           "FortniteLauncher.exe"],
          "hags pstates nagle mouse", store="BT5P2X999VH2",
          cache=[r"%LOCALAPPDATA%\FortniteGame\Saved\PipelineCaches",
                 r"%LOCALAPPDATA%\Epic Games\Fortnite\Saved\WebCache", *_AMD_GL],
          extra_reg=[("HKLM",
                      r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Multimedia\SystemProfile",
                      "NetworkThrottlingIndex", 0xffffffff)]),
    _game("bf6", "Battlefield 6", SHOOTER, ["bf6.exe"], _ONLINE, steam=2807960),
    _game("mw4", "Call of Duty: Modern Warfare 4", SHOOTER, ["cod.exe"], _ONLINE,
          steam=4435490, new=True),
    _game("arc", "ARC Raiders", SHOOTER, ["PioneerGame.exe"], _ONLINE, steam=1808500),
    _game("marvel", "Marvel Rivals", SHOOTER, ["Marvel-Win64-Shipping.exe"], _ONLINE,
          steam=2767030),
    _game("apex", "Apex Legends", SHOOTER, ["r5apex.exe", "r5apex_dx12.exe"], _ONLINE,
          steam=1172470, cache=_AMD_GL),
    _game("r6", "Rainbow Six Siege", SHOOTER, ["RainbowSix.exe", "RainbowSix_DX11.exe"],
          _ONLINE, steam=359550),
    _game("ow2", "Overwatch", SHOOTER, ["Overwatch.exe"], _ONLINE, steam=2357570,
          cache=[r"%LOCALAPPDATA%\Battle.net\Cache"]),
    _game("deltaforce", "Delta Force", SHOOTER, ["DeltaForceClient-Win64-Shipping.exe"],
          _ONLINE, steam=2507950),
    _game("pubg", "PUBG", SHOOTER, ["TslGame.exe", "TslGame_BE.exe"], _ONLINE, steam=578080,
          cache=[r"%LOCALAPPDATA%\TslGame\Saved\PipelineCaches"]),
    _game("marathon", "Marathon", SHOOTER, ["Marathon.exe"], _ONLINE, steam=3065800, new=True),
    _game("tf2", "Team Fortress 2", SHOOTER, ["tf_win64.exe", "tf.exe"], "nagle mouse",
          steam=440, cache=_AMD_GL),
    _game("destiny2", "Destiny 2", SHOOTER, ["destiny2.exe", "destiny2launcher.exe"], _ONLINE,
          steam=1085660, cache=_AMD_GL),

    # -- competitivos -----------------------------------------------------------
    _game("lol", "League of Legends", COMPETITIVE,
          ["League of Legends.exe", "LeagueClient.exe", "LeagueClientUx.exe",
           "RiotClientServices.exe"], _ONLINE, store="9PB301R051CQ"),
    _game("dota2", "Dota 2", COMPETITIVE, ["dota2.exe"], _ONLINE, steam=570),
    _game("deadlock", "Deadlock", COMPETITIVE, ["deadlock.exe"], _ONLINE, steam=1422450),
    _game("rocketleague", "Rocket League", COMPETITIVE, ["RocketLeague.exe"], _ONLINE,
          steam=252950),
    _game("roblox", "Roblox", COMPETITIVE,
          ["RobloxPlayerBeta.exe", "RobloxPlayer.exe", "RobloxStudio.exe"], "nagle",
          store="9PMF91N3LZ3M", cache=[r"%LOCALAPPDATA%\Roblox\logs"]),
    _game("fallguys", "Fall Guys", COMPETITIVE, ["FallGuysClient.exe", "FallGuysEAC.exe"],
          steam=1097150),
    _game("minecraft", "Minecraft", COMPETITIVE,
          ["Minecraft.Windows.exe", "MinecraftLauncher.exe"], "memory",
          store="9NXP44L49SHJ", cache=[r"%APPDATA%\.minecraft\cache"]),

    # -- carreras ---------------------------------------------------------------
    _game("fh6", "Forza Horizon 6", RACING, ["forzahorizon6.exe"], _RACING,
          steam=2483190, new=True),
    _game("forza", "Forza Horizon 4/5", RACING, ["ForzaHorizon5.exe", "ForzaHorizon4.exe"],
          "hags pstates memory", steam=1551360),
    _game("f1", "F1 23 / 24 / 25", RACING, ["F1_25.exe", "F1_24.exe", "F1_23.exe"],
          "hags pstates memory workers nagle usb cpperf", steam=3059520),
    _game("ac1", "Assetto Corsa", RACING, ["acs.exe", "acs_x86.exe"],
          "hags pstates memory workers nagle mouse usb cpperf", steam=244210, cache=_AMD_GL),
    # "ac" sigue siendo Competizione: su portada ya descargada y el historial usan ese id
    _game("ac", "Assetto Corsa Competizione", RACING,
          ["AC2-Win64-Shipping.exe", "acc.exe", "AssettoCorsaCompetizione.exe"],
          "hags pstates memory workers nagle mouse usb cpperf", steam=805550, cache=_AMD_GL),
    _game("acevo", "Assetto Corsa EVO", RACING, ["AssettoCorsaEVO.exe"],
          "hags pstates memory usb cpperf", steam=3058630),
    _game("acrally", "Assetto Corsa Rally", RACING, ["acr.exe", "acr-Win64-Shipping.exe"],
          "hags pstates memory usb cpperf", steam=3917090),
    _game("carx", "CarX Drift Racing", RACING, ["Drift Racing Online.exe"], "hags nagle",
          steam=635260),
    _game("beamng", "BeamNG.drive", RACING, ["BeamNG.drive.x64.exe", "BeamNG.drive.exe"],
          "hags pstates memory workers cpperf", steam=284160,
          cache=[r"%LOCALAPPDATA%\BeamNG.drive\cache"]),
    _game("ets2", "Euro Truck Simulator 2", RACING, ["eurotrucks2.exe", "eurotrucks2_x64.exe"],
          "hags memory mouse", steam=227300,
          cache=[r"%USERPROFILE%\Documents\Euro Truck Simulator 2\cache"]),

    # -- deportes ---------------------------------------------------------------
    _game("eafc", "EA Sports FC 24-27", SPORTS,
          ["FC27.exe", "FC26.exe", "FC25.exe", "FC24.exe"], "hags workers nagle", steam=4080220,
          new=True),
    _game("nba2k", "NBA 2K25-27", SPORTS, ["NBA2K27.exe", "NBA2K26.exe", "NBA2K25.exe"],
          _ONLINE, steam=4356430, new=True),

    # -- aventura y rpg ---------------------------------------------------------
    _game("fivem", "GTA V / FiveM", ADVENTURE, ["GTA5.exe", "GTA5_Enhanced.exe"], _ONLINE,
          steam=3240220, fivem=True),
    _game("rdr2", "Red Dead Redemption 2", ADVENTURE, ["RDR2.exe"],
          "hags memory workers mouse", steam=1174180),
    _game("cyberpunk", "Cyberpunk 2077", ADVENTURE, ["Cyberpunk2077.exe"],
          "hags pstates memory workers nagle", steam=1091500,
          cache=[r"%LOCALAPPDATA%\CD Projekt Red\Cyberpunk 2077\cache"]),
    _game("eldenring", "Elden Ring", ADVENTURE, ["eldenring.exe"], "hags memory nagle mouse",
          steam=1245620),
    _game("nightreign", "Elden Ring Nightreign", ADVENTURE, ["nightreign.exe"], _ONLINE,
          steam=2622380),
    _game("re9", "Resident Evil Requiem", ADVENTURE, ["re9.exe"], _SINGLE,
          steam=3764200, new=True),
    _game("crimson", "Crimson Desert", ADVENTURE, ["CrimsonDesert.exe"], _SINGLE,
          steam=3321460, new=True),
    _game("007", "007 First Light", ADVENTURE, ["007FirstLight.exe"], _SINGLE,
          steam=3768760, new=True),
    _game("gears", "Gears of War: E-Day", ADVENTURE, [], _ONLINE, steam=3010850, new=True),
    _game("phantom", "Phantom Blade Zero", ADVENTURE, ["PBZ.exe", "PBZ-Win64-Shipping.exe"],
          _SINGLE, steam=4115450, new=True),
    _game("mhwilds", "Monster Hunter Wilds", ADVENTURE, ["MonsterHunterWilds.exe"], _ONLINE,
          steam=2246340),
    _game("poe2", "Path of Exile 2", ADVENTURE, ["PathOfExileSteam.exe", "PathOfExile.exe"],
          _ONLINE, steam=2694490),
    _game("warframe", "Warframe", ADVENTURE, ["Warframe.x64.exe"], _ONLINE, steam=230410),
    _game("genshin", "Genshin Impact", ADVENTURE, ["GenshinImpact.exe"], "hags nagle",
          store="9N7TFFRRZCC9"),
    _game("silksong", "Hollow Knight: Silksong", ADVENTURE, ["Hollow Knight Silksong.exe"],
          steam=1030300),
    _game("sts2", "Slay the Spire 2", ADVENTURE, ["SlayTheSpire2.exe"], steam=2868840,
          new=True),
    _game("dow4", "Dawn of War IV", ADVENTURE, ["DawnOfWar4.exe"], "hags memory",
          steam=2272360, new=True),
    _game("sims4", "The Sims 4", ADVENTURE, ["TS4_x64.exe", "TS4.exe", "Sims4Launcher.exe"],
          "memory", steam=1222670,
          cache=[r"%USERPROFILE%\Documents\Electronic Arts\The Sims 4\cache"]),
    _game("msfs", "Microsoft Flight Simulator", ADVENTURE,
          ["FlightSimulator2024.exe", "FlightSimulator.exe"], "hags pstates memory workers",
          steam=2537590),

    # -- supervivencia y cooperativo --------------------------------------------
    _game("rust", "Rust", SURVIVAL, ["RustClient.exe", "Rust.exe"], _ONLINE, steam=252490),
    _game("helldivers2", "Helldivers 2", SURVIVAL, ["helldivers2.exe"], _ONLINE, steam=553850),
    _game("peak", "PEAK", SURVIVAL, ["PEAK.exe"], "nagle", steam=3527290),
    _game("repo", "R.E.P.O.", SURVIVAL, ["REPO.exe"], "nagle", steam=3241660),
    _game("schedule1", "Schedule I", SURVIVAL, ["Schedule I.exe"], steam=3164500),
    _game("dayz", "DayZ", SURVIVAL, ["DayZ_x64.exe", "DayZ_BE.exe", "DayZLauncher.exe"],
          "hags memory nagle", steam=221100),
    _game("7d2d", "7 Days to Die", SURVIVAL, ["7DaysToDie.exe", "7DaysToDie_EAC.exe"],
          "hags memory workers", steam=251570),
]

GAMES_CATALOG += [
    _game(ident, name, category, exes, _BY_CATEGORY[category], steam=appid, new=new)
    for ident, name, category, exes, appid, new in MORE_GAMES
]


# -- juegos de Steam instalados ------------------------------------------------

_NOT_THE_GAME = re.compile(
    r"launcher|crash|unins|setup|install|redist|anticheat|protected|helper|report|"
    r"server|cef|prereq|benchmark|editor|tool", re.IGNORECASE)


def steam_libraries() -> list[Path]:
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam")
        try:
            root = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        finally:
            winreg.CloseKey(key)
        text = (root / "steamapps" / "libraryfolders.vdf").read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return found or [root]


def _epic_game_paths() -> list[str]:
    folder = Path(os.environ.get("ProgramData", r"C:\ProgramData"),
                  "Epic", "EpicGamesLauncher", "Data", "Manifests")
    out = []
    for item in folder.glob("*.item"):
        try:
            data = json.loads(item.read_text(encoding="utf-8", errors="replace"))
            exe = Path(data["InstallLocation"], data["LaunchExecutable"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if exe.suffix.lower() == ".exe" and exe.is_file():
            out.append(str(exe))
    return out


_paths_cache: list = [0.0, []]


def installed_game_paths() -> list[str]:
    """Rutas de los ejecutables de todos los juegos de Steam y Epic instalados."""
    if time.monotonic() - _paths_cache[0] < 30:          # varios modulos lo piden a la vez
        return _paths_cache[1]
    found = []
    for library in steam_libraries():
        for manifest in (library / "steamapps").glob("appmanifest_*.acf"):
            try:
                text = manifest.read_text(encoding="utf-8", errors="replace")
                folder = re.search(r'"installdir"\s+"([^"]+)"', text).group(1)
                exes = [(p.stat().st_size, str(p))
                        for p in (library / "steamapps" / "common" / folder).rglob("*.exe")
                        if not _NOT_THE_GAME.search(p.name)]
            except (OSError, AttributeError):
                continue
            found += [p for size, p in sorted(exes, reverse=True)[:2] if size > 8_000_000]
    _paths_cache[:] = [time.monotonic(), list(dict.fromkeys([*found, *_epic_game_paths()]))]
    return _paths_cache[1]


def installed_appids(appids) -> set[int]:
    """Cuales de estos juegos de Steam estan instalados."""
    libraries = steam_libraries()
    return {a for a in appids if a and any(
        (lib / "steamapps" / f"appmanifest_{a}.acf").exists() for lib in libraries)}


def installed_exes(appid: int | None) -> list[str]:
    """Nombres de los .exe grandes de un juego de Steam instalado."""
    if not appid:
        return []
    for library in steam_libraries():
        try:
            manifest = (library / "steamapps" / f"appmanifest_{appid}.acf").read_text(
                encoding="utf-8", errors="replace")
            folder = re.search(r'"installdir"\s+"([^"]+)"', manifest).group(1)
            exes = [(p.stat().st_size, p.name)
                    for p in (library / "steamapps" / "common" / folder).rglob("*.exe")
                    if not _NOT_THE_GAME.search(p.name)]
        except (OSError, AttributeError):
            continue
        return [name for size, name in sorted(exes, reverse=True) if size > 8_000_000][:3]
    return []


# -- portadas ------------------------------------------------------------------

_MAX_BYTES = 6_000_000
_DOWNLOADS = threading.Semaphore(6)


def _fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "GamingOptimizer"})
    with urllib.request.urlopen(request, timeout=12) as response:
        data = response.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("archivo demasiado grande")
    return data


def _image_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    return None


def _steam_cover_url(appid: int) -> str:
    query = {"ids": [{"appid": appid}],
             "context": {"language": "english", "country_code": "US"},
             "data_request": {"include_assets": True}}
    url = ("https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?"
           + urllib.parse.urlencode({"input_json": json.dumps(query)}))
    assets = json.loads(_fetch(url))["response"]["store_items"][0]["assets"]
    name = assets.get("library_capsule") or assets["header"]
    return ("https://shared.akamai.steamstatic.com/store_item_assets/"
            + assets["asset_url_format"].replace("${FILENAME}", name))


def _store_cover_url(product: str) -> str:
    url = ("https://displaycatalog.mp.microsoft.com/v7.0/products?"
           + urllib.parse.urlencode({"bigIds": product, "market": "US", "languages": "en-us"}))
    images = json.loads(_fetch(url))["Products"][0]["LocalizedProperties"][0]["Images"]
    poster = next(i["Uri"] for i in images if i["ImagePurpose"] == "Poster")
    return f"https:{poster}?w=600&h=900" if poster.startswith("//") else poster


def cover_file(game: dict) -> Path | None:
    """Portada en disco; la descarga la primera vez. None si no hay."""
    for extension in ("jpg", "png"):
        path = COVERS_DIR / f"{game['id']}.{extension}"
        if path.is_file():
            return path
    try:
        with _DOWNLOADS:
            if game.get("steam"):
                url = _steam_cover_url(game["steam"])
            elif game.get("store"):
                url = _store_cover_url(game["store"])
            else:
                return None
            data = _fetch(url)
        kind = _image_type(data)
        if not kind:
            return None
        COVERS_DIR.mkdir(exist_ok=True)
        path = COVERS_DIR / f"{game['id']}.{'jpg' if kind == 'jpeg' else 'png'}"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return path
    except (OSError, ValueError, KeyError, IndexError, StopIteration):
        return None


def cover_data_uri(game: dict) -> str | None:
    path = cover_file(game)
    if not path:
        return None
    try:
        data = path.read_bytes()
    except OSError:
        return None
    kind = _image_type(data)
    if not kind:
        return None
    return f"data:image/{kind};base64," + base64.b64encode(data).decode("ascii")
