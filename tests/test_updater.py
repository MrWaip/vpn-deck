"""Unit tests for in-app plugin updater and auto-update."""

from __future__ import annotations

import asyncio
import json
import os
import unittest
import zipfile
from typing import Any, List

from tests.fakes import FakeBinaries, FakeRunner, tmpdir
from tests.test_tunnels import FakeBackend, make_configs
from unittest import mock
from vpn_deck.models import ConfigKind
from vpn_deck import Diagnostics, ServiceManager, Settings, SingBoxManager
from vpn_deck.runner import CommandResult
from vpn_deck.singbox_manager import SingBoxPaths
from vpn_deck.updater import (
    PluginUpdater,
    extract_validated_zip,
    is_newer,
    parse_version,
    replace_plugin_dir,
)

from main import Deps, Plugin


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def make_plugin_zip(path: str, version: str = "4.0.0", wrap_dir: str = "vpn-deck",
                    extra_entries: dict[str, str] | None = None,
                    omit_main: bool = False,
                    omit_singbox: bool = False) -> str:
    prefix = f"{wrap_dir}/" if wrap_dir else ""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(f"{prefix}plugin.json", json.dumps({"name": "vpn-deck"}))
        zf.writestr(f"{prefix}package.json", json.dumps({"name": "vpn-deck", "version": version}))
        if not omit_main:
            zf.writestr(f"{prefix}main.py", f"# version {version}\n")
        zf.writestr(f"{prefix}dist/index.js", "// bundle\n")
        zf.writestr(f"{prefix}py_modules/vpn_deck/__init__.py", "")
        zf.writestr(f"{prefix}bin/awg-quick", "#!/bin/sh\n")
        zf.writestr(f"{prefix}bin/awg", "#!/bin/sh\n")
        zf.writestr(f"{prefix}bin/amneziawg-go", "#!/bin/sh\n")
        if not omit_singbox:
            zf.writestr(f"{prefix}bin/sing-box", "#!/bin/sh\n")
        if extra_entries:
            for name, content in extra_entries.items():
                zf.writestr(name, content)
    return path


class VersionCompareTest(unittest.TestCase):
    def test_parse_and_compare_semver(self):
        self.assertEqual(parse_version("v3.1.0"), (3, 1, 0))
        self.assertEqual(parse_version("4.2.10"), (4, 2, 10))
        self.assertIsNone(parse_version("not-a-version"))
        self.assertTrue(is_newer("v3.2.0", "3.1.0"))
        self.assertTrue(is_newer("4.0.0", "3.9.9"))
        self.assertTrue(is_newer("4.0.0", "4.0.0-rc.1"))
        self.assertTrue(is_newer("4.0.0-rc.2", "4.0.0-rc.1"))
        self.assertFalse(is_newer("4.0.0-rc.1", "4.0.0"))
        self.assertFalse(is_newer("v3.1.0", "3.1.0"))
        self.assertFalse(is_newer("v3.0.9", "3.1.0"))


class ZipAndReplaceTest(unittest.TestCase):
    def test_extracts_wrapped_zip_and_sets_bin_executable(self):
        base = tmpdir("updater-zip")
        zpath = make_plugin_zip(os.path.join(base, "vpn-deck.zip"), version="4.1.0")
        staging = os.path.join(base, "stage")
        extract_validated_zip(zpath, staging)
        self.assertTrue(os.path.isfile(os.path.join(staging, "main.py")))
        self.assertTrue(os.path.isfile(os.path.join(staging, "dist", "index.js")))
        mode = os.stat(os.path.join(staging, "bin", "awg-quick")).st_mode
        self.assertTrue(bool(mode & 0o111))

    def test_rejects_zip_slip(self):
        base = tmpdir("updater-slip")
        zpath = make_plugin_zip(
            os.path.join(base, "evil.zip"),
            extra_entries={"vpn-deck/../../etc/evil": "boom"},
        )
        with self.assertRaises(ValueError):
            extract_validated_zip(zpath, os.path.join(base, "stage"))

    def test_rejects_incomplete_archive(self):
        base = tmpdir("updater-bad")
        for label, kwargs in (("no-main", {"omit_main": True}), ("no-singbox", {"omit_singbox": True})):
            with self.subTest(case=label):
                zpath = make_plugin_zip(os.path.join(base, f"{label}.zip"), **kwargs)
                with self.assertRaises(ValueError):
                    extract_validated_zip(zpath, os.path.join(base, f"stage-{label}"))

    def test_replace_plugin_dir_swaps_cleanly(self):
        base = tmpdir("updater-swap")
        target = os.path.join(base, "vpn-deck")
        staging = os.path.join(base, "staging")
        os.makedirs(target)
        with open(os.path.join(target, "marker.txt"), "w") as f:
            f.write("old")
        os.makedirs(staging)
        with open(os.path.join(staging, "marker.txt"), "w") as f:
            f.write("new")
        replace_plugin_dir(staging, target)
        with open(os.path.join(target, "marker.txt")) as f:
            self.assertEqual(f.read(), "new")
        self.assertFalse(os.path.exists(staging))

    def test_replace_plugin_dir_rolls_back_partial_copytree_failure(self):
        from unittest import mock

        base = tmpdir("updater-rollback")
        target = os.path.join(base, "vpn-deck")
        staging = os.path.join(base, "staging")
        os.makedirs(target)
        with open(os.path.join(target, "marker.txt"), "w") as f:
            f.write("original")
        os.makedirs(staging)
        with open(os.path.join(staging, "marker.txt"), "w") as f:
            f.write("broken-new")

        real_rename = os.rename

        def rename_exdev(src: str, dst: str) -> None:
            if src == staging:
                raise OSError("EXDEV")
            real_rename(src, dst)

        def partial_copytree(src: str, dst: str) -> str:
            os.makedirs(dst, exist_ok=True)
            with open(os.path.join(dst, "partial.txt"), "w") as f:
                f.write("half")
            raise OSError("ENOSPC")

        with mock.patch("vpn_deck.updater.os.rename", side_effect=rename_exdev), \
             mock.patch("vpn_deck.updater.shutil.copytree", side_effect=partial_copytree):
            with self.assertRaises(OSError):
                replace_plugin_dir(staging, target)

        with open(os.path.join(target, "marker.txt")) as f:
            self.assertEqual(f.read(), "original")
        self.assertFalse(os.path.exists(os.path.join(target, "partial.txt")))

    def test_rejects_corrupt_zip(self):
        base = tmpdir("updater-corrupt")
        bad_zip = os.path.join(base, "not-a-zip.zip")
        with open(bad_zip, "wb") as f:
            f.write(b"not a zip archive")
        with self.assertRaises(ValueError):
            extract_validated_zip(bad_zip, os.path.join(base, "stage"))


class UpdaterPluginTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = tmpdir("updater-plugin")
        self.plugin_dir = os.path.join(self.base, "plugin")
        os.makedirs(os.path.join(self.plugin_dir, "dist"))
        os.makedirs(os.path.join(self.plugin_dir, "bin"))
        with open(os.path.join(self.plugin_dir, "package.json"), "w") as f:
            json.dump({"name": "vpn-deck", "version": "3.1.0"}, f)
        with open(os.path.join(self.plugin_dir, "plugin.json"), "w") as f:
            json.dump({"name": "vpn-deck"}, f)
        with open(os.path.join(self.plugin_dir, "main.py"), "w") as f:
            f.write("# old\n")

        self.zip_fixture = make_plugin_zip(os.path.join(self.base, "release.zip"), version="4.0.0")
        release_json = json.dumps({
            "tag_name": "v4.0.0",
            "html_url": "https://github.com/MrWaip/vpn-deck/releases/tag/v4.0.0",
            "body": "QR import and VLESS ping",
            "assets": [
                {
                    "name": "vpn-deck.zip",
                    "browser_download_url": "https://github.com/MrWaip/vpn-deck/releases/download/v4.0.0/vpn-deck.zip",
                },
            ],
        })

        def handle_curl(argv: Any) -> CommandResult:
            if "-o" in argv:
                out_path = argv[argv.index("-o") + 1]
                with open(self.zip_fixture, "rb") as src, open(out_path, "wb") as dst:
                    dst.write(src.read())
                return CommandResult(0, "", "")
            return CommandResult(0, release_json, "")

        binaries = FakeBinaries({"awg": "/bin/awg", "awg-quick": None, "sing-box": None})
        self.runner = FakeRunner({
            ("/bin/awg", "show", "interfaces"): CommandResult(0, "", ""),
            ("curl",): handle_curl,
        })
        self.restarted: List[bool] = []
        self.plugin = Plugin(Deps(
            binary_manager=binaries,
            config_manager=make_configs(),
            service_manager=ServiceManager(binaries, self.runner),
            singbox_manager=SingBoxManager(binaries, SingBoxPaths(run_dir=f"{self.base}/run", log_dir=self.base),
                                           self.runner),
            settings=Settings(f"{self.base}/settings.json"),
            runner=self.runner,
            diagnostics=Diagnostics(),
        ))
        self.plugin.updater = PluginUpdater(
            runner=self.runner,
            plugin_dir=self.plugin_dir,
            restart_fn=lambda: self.restarted.append(True),
            report_restart_error=self.plugin.updater.report_restart_error,
        )

    def test_check_and_install_update(self):
        info = run(self.plugin.check_for_updates(True))
        self.assertTrue(info["success"], info)
        self.assertTrue(info["update_available"])
        self.assertEqual(info["current_version"], "3.1.0")
        self.assertEqual(info["latest_version"], "4.0.0")

        # Cached second call does not re-hit curl.
        calls_before = len(self.runner.called("curl"))
        cached = run(self.plugin.check_for_updates(False))
        self.assertEqual(len(self.runner.called("curl")), calls_before)
        self.assertEqual(cached["latest_version"], "4.0.0")

        # Install downloads, validates, replaces plugin_dir, preserves .prev backup, and triggers restart.
        res = run(self.plugin.install_update())
        self.assertTrue(res["success"], res)
        self.assertEqual(res["version"], "4.0.0")
        self.assertEqual(self.restarted, [True])
        with open(os.path.join(self.plugin_dir, "package.json")) as f:
            self.assertEqual(json.load(f)["version"], "4.0.0")
        from vpn_deck.updater import prev_backup_dir
        self.assertTrue(os.path.isdir(prev_backup_dir(self.plugin_dir)))
        self.plugin.updater.cleanup_previous_backup()
        self.assertFalse(os.path.exists(prev_backup_dir(self.plugin_dir)))

    def _connect_home(self) -> List[str]:
        log: List[str] = []
        controller = self.plugin.controller
        controller.backends[ConfigKind.AWG] = FakeBackend(log)
        controller.configs.write("home", "[Interface]\n[Peer]\n")
        self.assertTrue(controller.connect("home").success)
        log.clear()
        return log

    def test_permission_failure_before_suspend(self):
        log = self._connect_home()
        with mock.patch("vpn_deck.updater._ensure_bin_executable", side_effect=PermissionError("chmod")):
            res = run(self.plugin.install_update())
        self.assertFalse(res["success"])
        self.assertEqual(log, [])
        self.assertEqual(self.plugin.updater.current_version(), "3.1.0")

    def test_swap_failure_reconnects_even_without_boot_restore(self):
        log = self._connect_home()
        self.plugin.settings.set("restore_on_boot", False)
        with mock.patch("vpn_deck.updater.replace_plugin_dir", side_effect=OSError("disk full")):
            res = run(self.plugin.install_update())
        self.assertFalse(res["success"])
        self.assertEqual(log, ["stop vd-home", "start home"])
        self.assertEqual(self.restarted, [])

    def test_restart_failure_rolls_back_before_reconnecting(self):
        log = self._connect_home()
        self.plugin.updater.restart_fn = mock.Mock(side_effect=RuntimeError("restart failed"))
        res = run(self.plugin.install_update())
        self.assertFalse(res["success"])
        self.assertEqual(self.plugin.updater.current_version(), "3.1.0")
        self.assertEqual(log, ["stop vd-home", "start home"])

    def test_delayed_restart_failure_respects_user_disconnect(self):
        log = self._connect_home()
        self.plugin.updater.restart_fn = None
        self.runner.on("systemctl", rc=1, stderr="restart failed")
        with mock.patch("vpn_deck.updater.threading.Thread") as thread, \
             mock.patch("vpn_deck.updater.time.sleep"):
            res = self.plugin._install_update()
            self.assertTrue(res["success"])
            self.assertFalse(self.plugin._install_update()["success"])
            self.plugin.controller.disconnect("home")
            thread.call_args.kwargs["target"]()
        self.assertEqual(self.plugin.updater.current_version(), "3.1.0")
        self.assertNotIn("start home", log)
        self.assertIn("restart failed", self.plugin.errors[-1]["message"])
        self.assertFalse(self.plugin.updater._restart_pending.is_set())

    def test_rejects_untrusted_download_url_and_flag_injection(self):
        for bad_url in (
            "-o /tmp/pwn",
            "file:///etc/passwd",
            "http://github.com/MrWaip/vpn-deck/releases/latest/download/vpn-deck.zip",
            "https://evil.example/vpn-deck.zip",
            "https://github.com/OtherUser/vpn-deck/releases/latest/download/vpn-deck.zip",
        ):
            with self.subTest(url=bad_url):
                res = self.plugin.updater.install(download_url=bad_url)
                self.assertFalse(res["success"], res)

    def test_handles_non_dict_release_json(self):
        bad_runner = FakeRunner({("curl",): CommandResult(0, "[]", "")})
        upd = PluginUpdater(runner=bad_runner, plugin_dir=self.plugin_dir)
        info = upd.check(force=True)
        self.assertFalse(info["success"])

    def test_concurrent_install_rejected(self):
        self.plugin.updater._install_lock.acquire()
        try:
            res = self.plugin.updater.install()
            self.assertFalse(res["success"])
            self.assertIn("already in progress", res["error"])
        finally:
            self.plugin.updater._install_lock.release()

    def test_rejects_archive_version_mismatch(self):
        self.zip_fixture = make_plugin_zip(os.path.join(self.base, "wrong-ver.zip"), version="3.9.9")
        res = run(self.plugin.install_update())
        self.assertFalse(res["success"])
        self.assertIn("does not match", res["error"])
        self.assertEqual(self.restarted, [])
        with open(os.path.join(self.plugin_dir, "package.json")) as f:
            self.assertEqual(json.load(f)["version"], "3.1.0")

    def test_aborts_if_stop_vpn_fails(self):
        from vpn_deck.models import OpResult

        res = self.plugin.updater.install(stop_vpn_fn=lambda: OpResult.fail("busy"))
        self.assertFalse(res["success"])
        self.assertIn("busy", res["error"])
        self.assertEqual(self.restarted, [])
        with open(os.path.join(self.plugin_dir, "package.json")) as f:
            self.assertEqual(json.load(f)["version"], "3.1.0")

    def test_rejects_broken_python_syntax_before_swapping(self):
        bad_zip = os.path.join(self.base, "syntax-err.zip")
        make_plugin_zip(bad_zip, version="4.0.0", omit_main=True, extra_entries={"vpn-deck/main.py": "def broken(:\n"})
        self.zip_fixture = bad_zip
        res = run(self.plugin.install_update())
        self.assertFalse(res["success"])
        self.assertIn("syntax", res["error"].lower())
        self.assertEqual(self.restarted, [])

    def test_auto_update_aborts_if_vpn_starts_during_download_without_restore(self):
        from unittest import mock

        self.plugin.settings.set("auto_update", True)
        self.plugin.settings.set("restore_on_boot", False)
        # First check (before download): no VPN running; inside stop_vpn_fn (after download): VPN active!
        running_seq = iter([[], [], ["vd-fin"]])

        with mock.patch.object(self.plugin, "_online", return_value=True), \
             mock.patch.object(self.plugin.controller, "running_interfaces", side_effect=lambda: next(running_seq, ["vd-fin"])):
            self.plugin._maybe_auto_update()

        self.assertEqual(self.restarted, [])
        self.assertEqual(self.plugin.errors, [])
        with open(os.path.join(self.plugin_dir, "package.json")) as f:
            self.assertEqual(json.load(f)["version"], "3.1.0")

    def test_install_sh_fails_fast_without_decky_loader(self):
        import subprocess

        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        fake_home = os.path.join(self.base, "no-decky-home")
        os.makedirs(fake_home, exist_ok=True)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": fake_home}
        proc = subprocess.run(
            ["bash", os.path.join(repo_root, "install.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("github.com/SteamDeckHomebrew/decky-loader", proc.stderr)
        self.assertNotIn("decky.xyz", proc.stderr)


if __name__ == "__main__":
    unittest.main()
