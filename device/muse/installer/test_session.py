"""用本机伪终端和真实语音监督程序验证 SSH 挂断。只启动测试进程。"""
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
SUPERVISOR = HERE.parents[2] / "device/lx06_full/client_supervisor.c"


def compile_tool(src, out):
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Os", str(src), "-o", str(out)],
                   check=True)


class Hangup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        compile_tool(SUPERVISOR, self.d / "supervisor")
        compile_tool(HERE / "session.c", self.d / "session")
        # 模拟 manager.sh 的后台 run。监督程序会为实际客户端建立独立进程组。
        (self.d / "manager.sh").write_text("""
trap '' HUP
./supervisor /bin/sh -c 'echo ready >ready; exec sleep 12' &
owner=$!
echo "$owner" >owner
wait "$owner"
echo stopped >stopped
""")
        for name in ["device", "voice-install", "voice-rollback", "voice-recover"]:
            (self.d / (name + ".sh")).write_text("""
echo "$0 $*" >called
(trap '' HUP; exec /bin/sh ./manager.sh) </dev/null >/dev/null 2>&1 &
echo OK
""")

    def wait_for(self, marker):
        for _ in range(250):
            if (self.d / marker).exists():
                return
            time.sleep(.02)
        self.fail(marker)

    def exercise(self, command, detached):
        # 独占伪终端及其前台进程组。不会向测试进程或调用者所在的组发信号。
        pid, fd = os.forkpty()
        if not pid:
            try:
                os.chdir(self.d)
                os.execl("/bin/sh", "sh", "-c", command + " >result && read -r done")
            finally:
                os._exit(127)
        try:
            self.wait_for("ready")
            self.assertEqual((self.d / "result").read_text().strip(), "OK")
            self.assertEqual(os.getpgid(pid), pid)
            owner = int((self.d / "owner").read_text())
            group = os.getpgid(owner)
            self.assertEqual(group != pid, detached)
            # 模拟 SSH 服务端关闭交互会话时对其前台进程组发出的 HUP。
            os.killpg(pid, signal.SIGHUP)
            if detached:
                time.sleep(.3)
                self.assertFalse((self.d / "stopped").exists())
                self.assertEqual(os.getpgid(owner), group)
                os.kill(owner, signal.SIGTERM)
            self.wait_for("stopped")
        finally:
            os.close(fd)
            os.waitpid(pid, 0)

    def test_original_launch_exits_on_terminal_hangup(self):
        self.exercise("sh ./device.sh START", False)

    def test_daemon_survives_hangup_but_not_service_stop(self):
        self.exercise("./session start", True)
        self.assertEqual((self.d / "called").read_text().strip(), "./device.sh START")

    def test_install_survives_hangup(self):
        self.exercise("./session install", True)
        self.assertEqual((self.d / "called").read_text().strip(), "./voice-install.sh")

    def test_recovery_survives_hangup(self):
        self.exercise("./session recover", True)
        self.assertEqual((self.d / "called").read_text().strip(), "./voice-recover.sh")

    def test_switch_survives_hangup(self):
        self.exercise("./session rollback", True)
        self.assertEqual((self.d / "called").read_text().strip(), "./voice-rollback.sh")

    def test_rejects_other_commands_and_propagates_failure(self):
        for args in [[], ["pair"], ["start", "extra"], ["../voice-install"]]:
            p = subprocess.run(["./session", *args], cwd=self.d)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse((self.d / "called").exists())
        for command in ["recover", "install", "rollback"]:
            (self.d / f"voice-{command}.sh").write_text("if read -r input; then exit 1; fi; exit 17\n")
            p = subprocess.run(["./session", command], input=b"unrelated input\n", cwd=self.d)
            self.assertEqual(p.returncode, 17)


if __name__ == "__main__":
    unittest.main()
