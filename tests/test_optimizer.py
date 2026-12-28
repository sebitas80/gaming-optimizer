"""
Pruebas sobre un Windows simulado: registro, servicios, energia y borrado
son falsos, asi que no cambian nada en el PC.

    python -B -m unittest discover -s tests
"""
import copy
import importlib.util
import json
import os
import sys
import tempfile
import time
import types
import unittest
import unittest.mock
import xml.dom.minidom
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "optimizer.py"


class FakeRegistry(types.ModuleType):
    HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER, HKEY_USERS = "HKLM", "HKCU", "HKU"
    REG_SZ, REG_BINARY, REG_DWORD, KEY_SET_VALUE = 1, 3, 4, 2

    def __init__(self):
        super().__init__("winreg")
        self.data = {}

    def put(self, hive, path, name, value, typ=4):
        self.data.setdefault((hive, path.lower()), {})[name.lower()] = (value, typ)

    def values(self):
        return {(*key, name): v for key, vals in self.data.items() for name, v in vals.items()}

    def OpenKey(self, hive, path, *_):
        if (hive, path.lower()) not in self.data and not any(
                h == hive and p.startswith(path.lower() + "\\") for h, p in self.data):
            raise FileNotFoundError(path)
        return (hive, path.lower())

    def CreateKeyEx(self, hive, path, *_):
        self.data.setdefault((hive, path.lower()), {})
        return (hive, path.lower())

    def CloseKey(self, key):
        pass

    def QueryValueEx(self, key, name):
        try:
            return self.data[key][name.lower()]
        except KeyError:
            raise FileNotFoundError(name)

    def SetValueEx(self, key, name, _, typ, value):
        self.data[key][name.lower()] = (value, typ)

    def DeleteValue(self, key, name):
        try:
            del self.data[key][name.lower()]
        except KeyError:
            raise FileNotFoundError(name)

    def _children(self, key):
        hive, path = key
        return sorted({p[len(path) + 1:].split("\\")[0]
                       for h, p in self.data if h == hive and p.startswith(path + "\\")})

    def QueryInfoKey(self, key):
        return (len(self._children(key)), len(self.data.get(key, {})), 0)

    def EnumValue(self, key, i):
        name, (value, typ) = list(self.data[key].items())[i]
        return name, value, typ

    def EnumKey(self, key, i):
        return self._children(key)[i]


class FakeNvidia(types.ModuleType):
    """Panel de NVIDIA en memoria: las pruebas nunca tocan el driver."""

    def __init__(self):
        super().__init__("nvidia")
        self.settings: dict = {}

    def available(self):
        return True

    def get(self, ident):
        return self.settings.get(ident)

    def put(self, ident, value):
        if value is None:
            self.settings.pop(ident, None)
        else:
            self.settings[ident] = value


REG = FakeRegistry()
sys.modules["winreg"] = REG
NV = sys.modules["nvidia"] = FakeNvidia()
spec = importlib.util.spec_from_file_location("optimizer", SCRIPT)
opt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opt)
import games      # noqa: E402  (el programa ya agrego la carpeta al path)
import webui      # noqa: E402
import apps       # noqa: E402
import benchmark  # noqa: E402
import diagnostics  # noqa: E402
import tweaks     # noqa: E402
import tweaks_perf  # noqa: E402

BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
REAL_CLEAR_FOLDER = opt.clear_folder


class FakeSystem:
    """sc, powercfg y schtasks."""

    def __init__(self):
        self.schemes = {BALANCED, opt.HIGH_PERF_SCHEME}
        self.active = BALANCED
        self.running = {"SysMain", "WSearch"}
        self.task = False

    def run(self, args):
        cmd, rest = args[0], args[1:]
        if cmd == "powercfg":
            action = rest[0].lstrip("-/")
            if action == "getactivescheme":
                return 0, f"GUID: {self.active}"
            if action == "list":
                return 0, "\n".join(self.schemes)
            if action == "setacvalueindex":
                REG.put("HKLM", "\\".join((tweaks_perf.SCHEMES, *rest[1:4])), "ACSettingIndex",
                        int(rest[4]))
            if action == "duplicatescheme":
                self.schemes.add(rest[2])
            elif action == "setactive":
                if rest[1] not in self.schemes:
                    return 1, "no existe"
                self.active = rest[1]
            elif action == "delete":
                self.schemes.discard(rest[1])
                prefix = f"{tweaks_perf.SCHEMES}\\{rest[1]}\\".lower()
                for key in [k for k in REG.data if k[1].startswith(prefix)]:
                    del REG.data[key]
            return 0, ""
        if cmd == "sc":
            action, name = rest[0], rest[1]
            if action == "query":
                return 0, "STATE : 4 RUNNING" if name in self.running else "STATE : 1 STOPPED"
            if action == "stop":
                self.running.discard(name)
            elif action == "start":
                self.running.add(name)
            elif action == "config":
                start = {"auto": 2, "delayed-auto": 2, "demand": 3, "disabled": 4}[rest[3]]
                REG.put("HKLM", fr"{opt.SERVICES_KEY}\{name}", "Start", start)
            return 0, ""
        if cmd == "schtasks":
            self.task = "/create" in args
        return 0, ""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.sys = FakeSystem()
        self.boot = 1000.0
        patches = dict(
            BACKUPS_DIR=root, BASELINE_FILE=root / "original.json",
            GAME_SESSION_FILE=root / "game_session.json", RESTORE_LOG=root / "restore.log",
            run=self.sys.run, boot_time=lambda: self.boot,
            clear_folder=lambda *a, **k: (0, 0), apply_mouse_settings=lambda: None,
            subprocess=None, installed_exes=lambda appid: [],
            CONFIGS_DIR=root / "configs",
        )
        (root / "configs").mkdir()
        for name, value in patches.items():
            self.addCleanup(setattr, opt, name, getattr(opt, name))
            setattr(opt, name, value)

        REG.data.clear()
        REG.put("HKCU", opt.MOUSE_KEY, "MouseSpeed", "1", REG.REG_SZ)
        REG.put("HKLM", opt.PRIORITY_KEY, "Win32PrioritySeparation", 2)
        REG.put("HKLM", opt.TCP_IFACES + r"\{a}", "DhcpIPAddress", "1.2.3.4", REG.REG_SZ)
        REG.put("HKLM", opt.GPU_CLASS + r"\0000", "ProviderName", "NVIDIA", REG.REG_SZ)
        REG.put("HKLM", opt.GPU_CLASS + r"\0001", "ProviderName", "Intel", REG.REG_SZ)
        REG.put("HKLM", opt.SERVICES_KEY + r"\SysMain", "Start", 2)
        REG.put("HKLM", opt.SERVICES_KEY + r"\WSearch", "Start", 2)
        REG.put("HKLM", opt.SERVICES_KEY + r"\WSearch", "DelayedAutostart", 1)
        REG.put("HKLM", opt.SERVICES_KEY + r"\DiagTrack", "Start", 2)
        for name in ("WerSvc", "PcaSvc", "MapsBroker", "lfsvc", "Spooler", "XblAuthManager",
                     "XblGameSave", "XboxNetApiSvc", "bthserv"):
            REG.put("HKLM", opt.SERVICES_KEY + "\\" + name, "Start", 3)
        NV.settings.clear()
        self.addCleanup(setattr, opt, "purge_standby_list", opt.purge_standby_list)
        opt.purge_standby_list = lambda log: log("OK  memoria (simulada)")
        self.logs = []

    def state(self):
        return (copy.deepcopy(REG.values()), self.sys.active,
                set(self.sys.schemes), set(self.sys.running))

    def apply_reversible(self):
        with opt.recording():
            for label, func in opt.OPTIMIZATIONS:
                if label not in opt.IRREVERSIBLE:
                    func(self.logs.append)

    def game(self, game_id):
        return next(g for g in opt.GAMES_CATALOG if g["id"] == game_id)


class Restore(Base):
    def test_everything_returns_to_the_original_state(self):
        before = self.state()
        self.apply_reversible()
        self.assertNotEqual(self.state(), before)
        opt.restore_defaults_wrap(self.logs.append)
        self.assertEqual(self.state(), before)
        self.assertFalse([l for l in self.logs if l.startswith("ERR")])

    def test_original_survives_a_second_run(self):
        before = self.state()
        self.apply_reversible()
        self.apply_reversible()
        opt.restore_defaults_wrap(self.logs.append)
        self.assertEqual(self.state(), before)

    def test_manual_backup_covers_every_change(self):
        manual = opt.snapshot_full_system()
        self.apply_reversible()
        for game in opt.GAMES_CATALOG:
            with opt.recording():
                opt.apply_game_profile(game, self.logs.append)
        changed = {k for k in opt.read_json(opt.BASELINE_FILE)["items"]
                   if not k.startswith("power")}
        self.assertEqual(changed - set(manual), set())

    def test_backup_is_on_disk_before_the_change(self):
        with opt.recording():
            opt.set_reg("HKLM", opt.PRIORITY_KEY, "Win32PrioritySeparation", 38)
            saved = opt.read_json(opt.BASELINE_FILE)["items"]
        self.assertEqual([i["value"] for i in saved.values()], [2])

    def test_no_change_without_a_backup(self):
        before = self.state()
        ok, _ = opt.set_reg("HKLM", opt.PRIORITY_KEY, "Win32PrioritySeparation", 38)
        self.assertFalse(ok)
        self.assertEqual(self.state(), before)

    def test_v1_backups_still_restore_in_numeric_order(self):
        for n, value in ((2, 111), (10, 222)):
            key = f"HKLM||{opt.PRIORITY_KEY}||Win32PrioritySeparation"
            (opt.BACKUPS_DIR / f"back_up{n}.json").write_text(json.dumps({"registry": {key: {
                "hive": "HKLM", "path": opt.PRIORITY_KEY, "name": "Win32PrioritySeparation",
                "type": 4, "value": value, "existed": True}}}), encoding="utf-8")
        self.assertEqual([i["value"] for i in opt.original_items().values()], [111])


class Games(Base):
    def test_second_profile_keeps_the_original_values(self):
        before = self.state()
        self.assertTrue(opt.activate_game(self.game("forza"), self.logs.append))
        self.assertTrue(opt.activate_game(self.game("ac"), self.logs.append))
        opt.revert_game_session(self.logs.append)
        self.assertEqual(self.state(), before)
        self.assertFalse(opt.game_session_active())
        self.assertFalse(self.sys.task)

    def test_boot_settings_survive_one_restart_only(self):
        before = self.state()
        opt.activate_game(self.game("ac"), self.logs.append)
        session = str(opt.GAME_SESSION_FILE)
        opt._silent_restore_game(session)          # mismo arranque
        self.assertTrue(opt.game_session_active())
        self.boot += 5000
        opt._silent_restore_game(session)          # primer reinicio
        self.assertTrue(opt.game_session_active())
        self.boot += 5000
        opt._silent_restore_game(session)          # segundo reinicio
        self.assertFalse(opt.game_session_active())
        self.assertEqual(self.state(), before)

    def test_nothing_changes_if_the_task_cannot_be_created(self):
        before = self.state()
        real = opt.run
        opt.run = lambda a: (1, "denegado") if a[0] == "schtasks" else real(a)
        self.assertFalse(opt.activate_game(self.game("ac"), self.logs.append))
        self.assertEqual(self.state(), before)
        self.assertFalse(opt.game_session_active())

    def test_profiles_only_delete_cache_folders(self):
        allowed = {"cache", "dxcache", "glcache", "logs", "pipelinecaches", "webcache"}
        for game in opt.GAMES_CATALOG:
            for path in game["cache"]:
                self.assertIn(path.rsplit("\\", 1)[-1].lower(), allowed, game["name"])


class Catalog(Base):
    def test_games_are_not_repeated_nor_match_other_programs(self):
        appids = [g["steam"] for g in opt.GAMES_CATALOG if g["steam"]]
        self.assertEqual(len(appids), len(set(appids)))
        generic = {"game.exe", "launcher.exe", "start.exe", "setup.exe", "startup.exe", "client.exe",
                   "java.exe", "javaw.exe", "cmd.exe", "python.exe", "explorer.exe"}
        for game in opt.GAMES_CATALOG:
            self.assertFalse(generic & {e.lower() for e in game["exes"]}, game["name"])

    def test_every_game_is_complete(self):
        ids = [g["id"] for g in opt.GAMES_CATALOG]
        self.assertEqual(len(ids), len(set(ids)))
        for game in opt.GAMES_CATALOG:
            self.assertTrue(game["steam"] or game["store"], game["name"])

    def test_fivem_processes_get_priority(self):
        exes = opt.game_exes(self.game("fivem"))
        self.assertIn("FiveM_GTAProcess.exe", exes)
        self.assertIn("GTA5.exe", exes)

    def test_installed_steam_game_adds_its_executable(self):
        root = Path(self.tmp.name)
        folder = root / "steamapps" / "common" / "Gears"
        folder.mkdir(parents=True)
        (root / "steamapps" / "libraryfolders.vdf").write_text(
            '"0" { "path" "%s" }' % str(root).replace("\\", "\\\\"), encoding="utf-8")
        (root / "steamapps" / "appmanifest_3010850.acf").write_text(
            '"installdir" "Gears"', encoding="utf-8")
        for name, size in (("Gears-Win64.exe", 9_000_000), ("CrashReporter.exe", 9_000_000),
                           ("small.exe", 100)):
            with open(folder / name, "wb") as f:
                f.truncate(size)
        REG.put("HKCU", r"Software\Valve\Steam", "SteamPath", str(root), REG.REG_SZ)
        self.assertEqual(games.installed_exes(3010850), ["Gears-Win64.exe"])

    def test_covers_must_be_images(self):
        self.assertEqual(games._image_type(b"\xff\xd8\xff..."), "jpeg")
        self.assertIsNone(games._image_type(b"<html>"))


class Interface(Base):
    def test_state_describes_every_module_and_game(self):
        state = webui.Api(opt).state()
        json.dumps(state)
        self.assertEqual({label for label, _ in opt.OPTIMIZATIONS}, set(webui.MODULE_INFO))
        self.assertEqual(len(state["games"]), len(opt.GAMES_CATALOG))
        self.assertLessEqual({m["group"] for m in state["modules"]}, set(state["groups"]))

    def test_running_modules_reports_and_backs_up(self):
        api = webui.Api(opt)
        self.assertTrue(api.run_modules(["Desactivar nada", "Disable Power Throttling"]))
        for _ in range(500):
            job = api.poll(0)
            if not job["busy"]:
                break
            time.sleep(0.01)
        self.assertTrue(job["result"]["ok"], job["lines"])
        self.assertTrue(opt.BASELINE_FILE.exists())
        self.assertEqual(len(api.state()["backups"]), 1)

    def test_config_names_cannot_escape_the_folder(self):
        api = webui.Api(opt)
        self.assertTrue(api.save_config("..\\..\\evil", ["Disable Power Throttling"]))
        self.assertEqual([p.name for p in opt.CONFIGS_DIR.iterdir()], ["evil.json"])
        self.assertFalse(api.delete_config("..\\original"))
        self.assertTrue(api.delete_config("evil"))


class Recommendations(Base):
    DX = opt.DX_PREFS_KEY

    def test_windowed_setting_keeps_the_other_entries(self):
        self.assertEqual(opt.with_setting("VRROptimizeEnable=0;SwapEffectUpgradeEnable=0;",
                                          "SwapEffectUpgradeEnable", 1),
                         "VRROptimizeEnable=0;SwapEffectUpgradeEnable=1;")
        self.assertEqual(opt.with_setting("", "SwapEffectUpgradeEnable", 1),
                         "SwapEffectUpgradeEnable=1;")

    @unittest.skipUnless(sys.platform == "win32", "version de Windows")
    def test_windowed_module_is_reversible(self):
        if sys.getwindowsversion().build < 22621:
            self.skipTest("necesita Windows 11 22H2")
        REG.put("HKCU", self.DX, opt.DX_PREFS_NAME, "VRROptimizeEnable=0;", REG.REG_SZ)
        before = REG.values()
        opt.run_tasks([(opt.opt_windowed_games, opt.WINDOWED)], opt.WINDOWED, lambda _: None)
        self.assertEqual(REG.data[("HKCU", self.DX.lower())][opt.DX_PREFS_NAME.lower()][0],
                         "VRROptimizeEnable=0;SwapEffectUpgradeEnable=1;")
        opt.restore_items(opt.original_items(), lambda _: None)
        self.assertEqual({k: v for k, v in REG.values().items() if k in before}, before)

    def test_recommended_is_only_the_safe_documented_set(self):
        self.assertEqual(opt.RECOMMENDED, {
            opt.GAME_MODE, opt.WINDOWED, "Disable background recording",
            "High performance GPU for games"})
        self.assertEqual({webui.EVIDENCE[l] for l in opt.RECOMMENDED}, {"doc"})

    def test_recommended_has_nothing_without_evidence(self):
        self.assertFalse([l for l in opt.RECOMMENDED if webui.EVIDENCE.get(l) == "no"])


class NewTweaks(Base):
    def setUp(self):
        super().setUp()
        nic = tweaks.NET_CLASS + r"\0001"
        for name in ("*EEE", "*InterruptModeration", "*FlowControl", "*LsoV2IPv4", "*RscIPv4",
                     "EnableGreenEthernet"):
            REG.put("HKLM", nic, name, "1", REG.REG_SZ)
        REG.put("HKLM", nic, "*RSS", "0", REG.REG_SZ)
        gpu = tweaks_perf.PCI + r"\VEN_10DE\1"
        REG.put("HKLM", gpu, "ClassGUID", tweaks_perf.GPU_GUID, REG.REG_SZ)
        run = tweaks.CURRENT + r"\Run"
        for name in ("Steam", "Discord", "OneDrive"):
            REG.put("HKCU", run, name, name + ".exe", REG.REG_SZ)
        original = tweaks.installed_game_paths
        tweaks.installed_game_paths = lambda: [r"D:\juego\game.exe"]
        self.addCleanup(setattr, tweaks, "installed_game_paths", original)

    def test_every_setting_applies_is_detected_and_is_undone(self):
        functions = dict(opt.OPTIMIZATIONS)
        for spec in tweaks.TWEAKS:
            if spec["values"] is None:
                continue
            with self.subTest(spec["key"]):
                func, before = functions[spec["key"]], REG.values()
                self.assertTrue(func.values(), "no cambia nada")
                self.assertIsNot(opt.is_applied(func), True)
                errors = opt.run_tasks([(func, spec["key"])], spec["key"], lambda _: None)
                self.assertEqual(errors, 0)
                self.assertTrue(opt.is_applied(func))
                backup = opt.read_json(opt.numbered_backups()[-1])
                self.assertEqual(opt.restore_items(opt.payload_items(backup), lambda _: None), 0)
                self.assertEqual({k: v for k, v in REG.values().items() if k in before}, before)

    def test_nvidia_settings_apply_and_are_undone(self):
        chosen = [(f, label) for label, f in opt.OPTIMIZATIONS if hasattr(f, "nvidia")]
        NV.settings[0x1057EB71] = 5                       # algo que ya tenia el usuario
        self.assertEqual(opt.run_tasks(chosen, "nvidia", lambda _: None), 0)
        self.assertTrue(all(opt.is_applied(f) for f, _ in chosen))
        self.assertEqual(opt.restore_items(opt.original_items(), lambda _: None), 0)
        self.assertEqual(NV.settings, {0x1057EB71: 5})

    def test_modules_with_nothing_to_change_are_unavailable(self):
        functions = dict(opt.OPTIMIZATIONS)
        self.assertTrue(opt.is_available(functions["No startup for game launchers"]))
        REG.data.pop(("HKCU", (tweaks.CURRENT + r"\Run").lower()))
        self.assertFalse(opt.is_available(functions["No startup for game launchers"]))

    def test_power_module_is_undone(self):
        func, before = dict(opt.OPTIMIZATIONS)["Keep USB, PCIe and disk awake"], opt.active_scheme()
        self.assertEqual(opt.run_tasks([(func, "x")], "x", lambda _: None), 0)
        self.assertTrue(opt.is_applied(func))
        opt.restore_items(opt.original_items(), lambda _: None)
        self.assertEqual(opt.active_scheme(), before)
        self.assertFalse([s for s in self.sys.schemes if s.startswith(tweaks_perf.OWN_PREFIX)])

    def test_cleanups_only_empty_their_own_folders(self):
        emptied = []
        original, opt.clear_folder = opt.clear_folder, lambda f, *a: emptied.append(f) or (1, 0)
        self.addCleanup(setattr, opt, "clear_folder", original)
        root = Path(self.tmp.name)
        (root / "D3DSCache").mkdir()
        with unittest.mock.patch.dict(os.environ, {"LOCALAPPDATA": str(root)}):
            dict(opt.OPTIMIZATIONS)["Clear shader caches"](lambda _: None)
        self.assertEqual(emptied, [str(root / "D3DSCache")])

    def test_a_failed_write_is_reported_as_an_error(self):
        original, opt.set_reg = opt.set_reg, lambda *a, **k: (False, "ERR")
        self.addCleanup(setattr, opt, "set_reg", original)
        func = dict(opt.OPTIMIZATIONS)["Disable Widgets"]
        self.assertEqual(opt.run_tasks([(func, "x")], "x", lambda _: None), 1)


class Diagnosis(unittest.TestCase):
    def test_memory_at_base_speed_is_flagged(self):
        stick = {"speed": 4800, "type": 34, "bytes": 16 * 2**30}
        self.assertEqual(diagnostics.memory_check([stick])["level"], "warn")
        self.assertEqual(diagnostics.memory_check([{**stick, "speed": 6000}])["level"], "ok")
        self.assertIsNone(diagnostics.memory_check([]))

    def test_old_driver_and_disabled_hags_are_flagged(self):
        from datetime import date
        gpu = {"name": "NVIDIA GeForce RTX 4070", "date": "2025-01-01"}
        found = diagnostics.gpu_checks([gpu], 1, date(2026, 1, 1))
        self.assertEqual([(c["id"], c["level"]) for c in found],
                         [("driver", "warn"), ("hags", "warn")])


    def test_gpu_reading_accepts_decimals(self):
        self.assertEqual(diagnostics.parse_gpu("3, 45.59\n"), {"load": 3, "temp": 46})


class Measuring(unittest.TestCase):
    def test_average_and_lows(self):
        result = benchmark.summarize([10.0] * 99 + [50.0])
        self.assertEqual((result["fps"], result["low1"]), (96.2, 20.0))

    def test_reads_presentmon_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.csv"
            path.write_text("Application,MsBetweenPresents\ng.exe,16.6\ng.exe,NA\ng.exe,8\n",
                            encoding="utf-8")
            self.assertEqual(benchmark.parse_csv(path), [16.6, 8.0])

    def test_only_a_plain_exe_name_is_accepted(self):
        for bad in ("..\\x.exe", "cmd /c x", "C:\\a\\b.exe"):
            with self.assertRaises(ValueError):
                benchmark.command(bad, 30, Path("o.csv"))

    def test_an_altered_tool_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "PresentMon.exe"
            path.write_bytes(b"otra cosa")
            self.assertFalse(benchmark.verified(path))

    def test_only_listed_programs_are_installed_or_opened(self):
        with self.assertRaises(ValueError):
            apps.install("Otro.Programa", lambda _: None)
        api = webui.Api(opt)
        self.assertFalse(api.install_app("Otro.Programa"))
        self.assertFalse(api.open_target("C:\\Windows\\System32\\cmd.exe"))


class Misc(Base):
    def test_module_lists_are_consistent(self):
        labels = {label for label, _ in opt.OPTIMIZATIONS}
        self.assertLessEqual(opt.RECOMMENDED | opt.IRREVERSIBLE, labels)
        self.assertFalse(opt.RECOMMENDED & opt.IRREVERSIBLE)

    def test_nvidia_settings_only_touch_nvidia_cards(self):
        self.assertEqual(opt.nvidia_subkeys(), [opt.GPU_CLASS + r"\0000"])

    def test_restore_task_runs_on_battery(self):
        text = opt._task_xml(r"PC\yo", r"C:\py & co\pythonw.exe", '"a.py"', "HighestAvailable")
        xml.dom.minidom.parseString(text.encode("utf-16"))
        self.assertIn("<DisallowStartIfOnBatteries>false<", text)

    @unittest.skipUnless(sys.platform == "win32", "junctions de Windows")
    def test_clearing_a_folder_does_not_follow_junctions(self):
        import _winapi
        root = Path(self.tmp.name)
        outside, cache = root / "outside", root / "cache"
        outside.mkdir()
        cache.mkdir()
        (outside / "save.dat").write_text("x")
        (cache / "shader.bin").write_text("x")
        _winapi.CreateJunction(str(outside), str(cache / "link"))
        self.assertEqual(REAL_CLEAR_FOLDER(cache), (2, 0))
        self.assertTrue((outside / "save.dat").exists())


if __name__ == "__main__":
    unittest.main()
