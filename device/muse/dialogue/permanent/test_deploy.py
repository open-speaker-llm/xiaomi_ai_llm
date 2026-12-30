"""在隔离临时目录回放启动、切换及失败恢复。没有设备访问和网络访问。"""
import io
import lzma
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy

KIT = None


MOCK = r"""
T=./tmp/sw; R=./tmp/current; N=./tmp/voice; V=./data/voice
PREV=./data/prev
M=./data/maintenance; S=$M/boot; A=./tmp/native; O=./data/old
D=./data/muse; OFF=$V/boot.before; ON=$V/boot.voice; FLAG=$N/dialogue.enabled
MODE=$3
private() { test -d "$1" && test ! -L "$1"; }
hash_is() { test -f "$1" && test ! -L "$1" && test "$(shasum -a 256 "$1" | cut -d' ' -f1)" = "$2"; }
flock() { :; }
now() { echo 123; }
sync() { :; }
idle() { test ! -f ./busy; }
native_audio() { :; }
stock_ready() { :; }
account() { :; }
installation() { hash_is "$OFF" @BOOT@ && hash_is "$V/voice.tar.xz" @PACK@; }
preview() { hash_is "$1/install.sha256" @NEW_INSTALL@; }
package() { hash_is "$1/install.sha256" "$2"; }
unpack() { mkdir "$1" && cp -R ./seed/. "$1"; }
pause_keys() { rm ./keys; }
launch_keys() { touch ./keys; }
pidof() { return 1; }
env_alloc_failed() { return 1; }
wait_ready() { ready "$1" "$2"; }
timeout() { test "$MODE" != failed_inspect; }
remove_stopped() { grep -qx RESTORED "$1/stopped" && rm -rf "$1"; }
sh() {
    case "$1 $2" in
        "./data/muse/standby.sh status") if test -e ./keys; then echo STANDBY_RUNNING; echo WAITING_FOR_KEYS; fi ;;
        *"manager.sh status") test -s "$R/run/ready" && echo FULL_READY ;;
        *"manager.sh stop") rm "$R/run/ready" && echo RESTORED >"$R/stopped" ;;
        "./tmp/voice/manager.sh start")
            test "$MODE" != failed_start || return 1
            if [ "$MODE" = failed_update ] && preview "$N"; then return 1; fi
            rm -f "$R/stopped"
            mkdir -p "$R/run" "$R/runtime" && echo "$TRIAL" >"$R/package.id" &&
            echo '@NEW_PAYLOAD@' >"$R/run/ready" && echo demo >"$R/runtime/test" &&
            (cd "$R/runtime" && shasum -a 256 test >manifest.sha256) ;;
        "./data/old/manager.sh start")
            mkdir -p "$R/run"; rm -f "$R/stopped"; echo "$STABLE" >"$R/package.id"; echo old >"$R/run/ready" ;;
        "-n "*) /bin/sh "$@" ;;
        *) return 99 ;;
    esac
}
sha256sum() { shasum -a 256 "$@"; }
"""


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if KIT is None:
            cls.files, cls.values = deploy.build()
            return
        import kit
        kit.check_kit(KIT)
        cls.files, cls.values = kit.assemble(KIT, (KIT / "voice-start.sh").read_bytes())

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.boot = self.root / "data/maintenance/boot"
        for name in ["tmp", "data/voice", "data/old", "data/maintenance", "data/muse", "seed"]:
            (self.root / name).mkdir(parents=True)
        for name, data in self.files.items():
            (self.root / "data/voice" / name).write_bytes(data)
        with tarfile.open(fileobj=io.BytesIO(lzma.decompress(self.files["voice.tar.xz"]))) as arch:
            self.assertEqual(set(arch.getnames()), set(deploy.manage.FILES))
            arch.extractall(self.root / "seed", filter="data")
        self.keys = self.root / "keys"
        self.flag = self.root / "tmp/voice/dialogue.enabled"
        if KIT is not None:
            for command in (b"pause_keys", b"launch_keys", b"standby.sh", b"WAITING_FOR_KEYS"):
                self.assertNotIn(command, self.files["voice.sh"])
        self.boot.write_bytes(self.files["boot.before"])
        self.shell = self.files["voice.sh"].decode().replace("/tmp/", "./tmp/").replace(
            "export PATH=/bin:/usr/bin:/sbin:/usr/sbin", "").replace(
            'ACTION=$1', deploy.template(MOCK, self.values) + '\nACTION=$1')

    def invoke(self, action, mode="ok", code=0):
        ret = subprocess.run(["/bin/sh", "-c", self.shell, "voice", action, self.values["AFTER"], mode],
                             cwd=self.root, text=True, capture_output=True, timeout=12)
        self.assertEqual(ret.returncode, code, (ret.stdout, ret.stderr))
        return ret.stdout

    def start_old(self):
        if KIT is None:
            self.keys.touch()
        runtime = self.root / "tmp/current"
        (runtime / "run").mkdir(parents=True)
        (runtime / "package.id").write_text("LX06_ROUTE_PERSISTENT_V1 " + self.values["OLD_PAYLOAD"] + "\n")
        (runtime / "run/ready").write_text("old")

    def check_previous(self):
        self.assertEqual(self.boot.read_bytes(), self.files["boot.before"])
        self.assertEqual(self.keys.exists(), KIT is None)
        self.assertFalse(self.flag.exists())
        self.assertTrue((self.root / "tmp/current/run/ready").exists())


class Deployment(Fixture):
    def test_swap_and_rollback(self):
        self.start_old()
        self.invoke("verify")
        self.check_previous()
        self.assertIn("VOICE_COMMITTED", self.invoke("install"))
        self.assertEqual(self.boot.read_bytes(), self.files["boot.voice"])
        self.assertFalse(self.keys.exists())
        self.assertEqual(self.flag.read_bytes(), b"LX06_MUSE_DIALOGUE_V1\n")
        self.assertIn("VOICE_STANDBY_READY", self.invoke("boot"))
        self.assertIn("ORIGINAL_READY", self.invoke("rollback"))
        self.check_previous()

    def test_clean_boot_and_duplicate(self):
        self.boot.write_bytes(self.files["boot.voice"])
        self.assertIn("VOICE_COMMITTED", self.invoke("boot"))
        self.assertNotIn("VOICE_COMMITTED", self.invoke("boot"))
        self.assertTrue(self.flag.exists())

    def test_start_failure(self):
        self.start_old()
        self.assertIn("ORIGINAL_READY", self.invoke("install", "failed_start", 27))
        self.check_previous()

    def test_inspection_failure(self):
        self.start_old()
        self.assertIn("ORIGINAL_READY", self.invoke("install", "failed_inspect", 27))
        self.check_previous()

    def test_modified_boot(self):
        self.start_old()
        self.boot.write_bytes(b"other")
        self.invoke("install", code=21)
        self.assertEqual(self.keys.exists(), KIT is None)
        self.assertEqual(self.boot.read_bytes(), b"other")

    def test_busy(self):
        self.start_old()
        (self.root / "busy").touch()
        self.invoke("install", code=21)
        self.check_previous()

    def test_reject_legacy_upgrade_in_public_kit(self):
        if KIT is not None:
            for op in ("upgrade", "verify-upgrade", "resume-upgrade", "replace-live", "check-live"):
                with self.assertRaises(ValueError):
                    deploy.command(op, self.files, self.values)

    def test_cold_boot_inspection_failure(self):
        self.boot.write_bytes(self.files["boot.voice"])
        self.assertIn("ORIGINAL_READY", self.invoke("boot", "failed_inspect", 27))
        self.assertTrue((self.root / "tmp/current/run/ready").exists())
        self.assertFalse(self.flag.exists())
        self.assertEqual(self.keys.exists(), KIT is None)

    def test_boot_preserves_maintenance(self):
        before, after = self.files["boot.before"], self.files["boot.voice"]
        injected = deploy.template(deploy.HOOK, self.values).encode()
        self.assertEqual(after.replace(injected, b""), before)
        self.assertEqual(after.count(injected), 1)
        if self.values["NEW_INSTALL"] == deploy.speaker_layout.PUBLIC.voice:
            self.assertNotIn(b"ssh-start.sh", after)
            self.assertLess(after.index(injected), after.index(b'route=/data/lx06-route'))
        else:
            self.assertGreater(after.index(injected), after.index(b'/bin/sh "$core"'))
        actions = ["stage", "install", "verify", "rollback", "status", "recover", "boot-test"]
        # 只有原维护机具有四、六版归档。公开工具包不提供这两种原地替换操作。
        if KIT is None:
            actions.extend(["check-live", "replace-live", "verify-upgrade", "upgrade", "resume-upgrade"])
        for action in actions:
            deploy.command(action, self.files, self.values)



class OriginalUpgrades(Fixture):
    """仅旧版机主的归档兼容性回放。"""

    def start_installed_voice(self):
        prev = self.root / "data/prev"
        prev.mkdir()
        paths = {"boot.voice": "PREVIOUS_BOOT", "voice.sh": "PREVIOUS_LOADER",
                 "voice.tar.xz": "PREVIOUS_PACK"}
        for name, key in paths.items():
            data = ("test file " + name).encode()
            (prev/name).write_bytes(data)
            self.shell = self.shell.replace(self.values[key], deploy.sha(data))
        self.boot.write_bytes((prev/"boot.voice").read_bytes())
        shutil.copytree(self.root/"seed", self.flag.parent)
        self.flag.write_bytes(b"LX06_MUSE_DIALOGUE_V1\n")
        (self.flag.parent/"install.sha256").write_bytes(b"old")
        self.shell = self.shell.replace(self.values["PREVIOUS_INSTALL"], deploy.sha(b"old"))
        run = self.root/"tmp/current/run"
        run.mkdir(parents=True)
        (run/"ready").write_text(self.values["NEW_PAYLOAD"]+"\n")
        (run.parent/"package.id").write_text("LX06_ROUTE_PACKAGE_V1 "+self.values["NEW_PAYLOAD"]+"\n")

    def check_installed_voice(self):
        self.assertEqual(self.boot.read_bytes(), (self.root/"data/prev/boot.voice").read_bytes())
        self.assertEqual((self.flag.parent/"install.sha256").read_bytes(), b"old")
        self.assertTrue(self.flag.exists())
        self.assertTrue((self.root/"tmp/current/run/ready").exists())
        self.assertFalse((self.root/"tmp/sw").exists())

    def test_upgrade(self):
        self.start_installed_voice()
        self.invoke("verify-upgrade")
        self.check_installed_voice()
        self.assertIn("VOICE_COMMITTED", self.invoke("upgrade"))
        self.assertIn("VOICE_STANDBY_READY", self.invoke("status"))
        self.assertEqual(self.boot.read_bytes(), self.files["boot.voice"])
        self.assertFalse((self.root/"tmp/sw").exists())
        self.invoke("rollback")
        self.check_previous()

    def test_upgrade_failures(self):
        self.start_installed_voice()
        (self.root/"busy").touch()
        self.invoke("upgrade", code=70)
        self.check_installed_voice()
        (self.root/"busy").unlink()
        for mode in ("failed_update", "failed_inspect"):
            self.assertIn("VOICE_PREVIOUS_RESTORED", self.invoke("upgrade", mode, 76))
            self.check_installed_voice()

    def interrupted_upgrade(self, stopped=True):
        self.shell = deploy.compact_loader(self.files, self.values).replace("/tmp/", "./tmp/").replace(
            "/proc/sys/vm/", "./tmp/mock_vm/").replace(
            "export PATH=/bin:/usr/bin:/sbin:/usr/sbin", "").replace(
            'ACTION=$1', deploy.template(MOCK, self.values) + '\nACTION=$1')
        self.start_installed_voice()
        runtime = self.root / "tmp/current/runtime"
        runtime.mkdir(exist_ok=True)
        with (runtime / "manifest.sha256").open("w") as m:
            for name in ("native_first_client.sh", "ettsc"):
                (runtime / name).write_bytes(b"test")
                m.write(deploy.sha(b"test") + "  " + name + "\n")
        if stopped:
            switch = self.root / "tmp/sw"
            shutil.copytree(self.root / "seed", switch / "new")
            self.flag.rename(switch / "enabled")
            (runtime.parent / "stopped").write_text("RESTORED\n")
            (runtime.parent / "run/ready").unlink()

    def test_resume_after_start_memory_rejection(self):
        self.interrupted_upgrade()
        (self.root / "busy").touch()
        self.invoke("resume-upgrade", code=70)
        (self.root / "busy").unlink()
        output = self.invoke("resume-upgrade")
        self.assertIn("OLD_RUNTIME_RELEASED", output)
        self.assertIn("VOICE_COMMITTED", output)
        self.assertIn("VOICE_STANDBY_READY", self.invoke("status"))

    def test_compact_upgrade(self):
        self.interrupted_upgrade(stopped=False)
        self.assertNotIn("VOICE_CACHE_RECLAIMED", self.invoke("upgrade"))
        self.assertIn("VOICE_STANDBY_READY", self.invoke("status"))

    def test_recent_fw_allocation_failure(self):
        self.interrupted_upgrade(stopped=False)
        vm = self.root / "tmp/mock_vm"
        vm.mkdir()
        for name in ("drop_caches", "compact_memory"):
            (vm / name).touch()
        self.shell = self.shell.replace("env_alloc_failed() { return 1; }",
                                        "env_alloc_failed() { return 0; }")
        output = self.invoke("upgrade")
        self.assertIn("VOICE_CACHE_RECLAIMED", output)
        for name in ("drop_caches", "compact_memory"):
            self.assertEqual((vm / name).read_text(), "1\n")
        self.assertIn("VOICE_COMMITTED", output)

    def released_new_package(self):
        self.interrupted_upgrade()
        runtime = self.root / "tmp/current/runtime"
        manifest = runtime / "manifest.sha256"
        with tarfile.open(self.root / "seed/core.tar.xz") as core:
            pin = deploy.sha(core.extractfile("manifest.sha256").read())
        with manifest.open("a") as m:
            m.write(deploy.sha(b"verified") + "  remaining\n")
        self.shell = self.shell.replace(pin, deploy.sha(manifest.read_bytes()))
        shutil.rmtree(self.root / "tmp/sw/new")
        return runtime

    def test_resume_after_failed_restore_rebuilt_runtime(self):
        runtime = self.released_new_package()
        (runtime / "remaining").write_bytes(b"verified")
        self.assertIn("VOICE_COMMITTED", self.invoke("resume-upgrade"))
        self.assertIn("VOICE_STANDBY_READY", self.invoke("status"))

    def test_resume_after_failed_restore_released_both_copies(self):
        runtime = self.released_new_package()
        for name in ("ettsc", "native_first_client.sh"):
            (runtime / name).unlink()
        (runtime / "remaining").write_bytes(b"unexpected")
        self.invoke("resume-upgrade", code=71)
        self.assertFalse((self.root / "tmp/sw/new").exists())
        self.assertEqual((self.flag.parent / "install.sha256").read_bytes(), b"old")
        (runtime / "remaining").write_bytes(b"verified")
        self.assertIn("VOICE_COMMITTED", self.invoke("resume-upgrade"))
        self.assertIn("VOICE_STANDBY_READY", self.invoke("status"))

    def test_live_version_keeps_running_until_swap(self):
        self.interrupted_upgrade(stopped=False)
        self.shell = self.shell.replace(self.values["LIVE_INSTALL"], deploy.sha(b"live"))
        current = self.flag.parent / "install.sha256"
        current.write_bytes(b"live")
        self.assertIn("EXPANSION_VERIFIED", self.invoke("verify-upgrade"))
        self.assertEqual(current.read_bytes(), b"live")
        self.assertIn("VOICE_COMMITTED", self.invoke("upgrade"))
        self.assertEqual(deploy.sha(current.read_bytes()), self.values["NEW_INSTALL"])

    def test_resume_rolls_back_without_duplicate_files(self):
        self.interrupted_upgrade()
        self.assertIn("VOICE_PREVIOUS_RESTORED", self.invoke("resume-upgrade", "failed_update", 76))
        self.check_installed_voice()
        for name in ("doubao-voice", "core.tar.xz"):
            self.assertEqual((self.flag.parent / name).read_bytes(), (self.root / "seed" / name).read_bytes())

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--kit":
        KIT = Path(sys.argv[2]).resolve()
        del sys.argv[1:]
    unittest.main(verbosity=2, defaultTest="Deployment" if KIT is not None else None)
