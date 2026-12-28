"""两套只读版本清单。按本地程序包选择，拒绝把旧版启动文件用于新版。"""
from dataclasses import dataclass
import hashlib


@dataclass(frozen=True)
class Layout:
    entry: str
    boot: str
    route: str
    payload: str
    manager: str
    voice: str
    client: str

    @property
    def directory(self):
        return self.entry.rsplit("/", 1)[0]

    def render(self, script):
        """只展开程序内的模板。不会替换机主上传的文件内容。"""
        return (script.replace("/data/lx06-maintenance", self.directory)
                .replace("ssh-start.sh", self.entry.rsplit("/", 1)[1]))


PUBLIC_LAUNCHER = "d48819220a72da55369f2ebcc1fb1072bd49c5a7a44d2ebf3286becb2053120d"
PUBLIC_KEYS = "5038ac5b4c9aa274210971f74858a5012422cba8373729acc560762a48855ede"
PUBLIC_VOICE = "a74ab29a88b82695f157c3014f2460a5d56951b963405ecc85041f065a098c50"


def launcher_guard(layout):
    if layout is LEGACY:
        return ""
    return f"""
[ ! -L "$M/boot.sh" ] && [ -f "$M/boot.sh" ] &&
    [ "$(ls -ln "$M/boot.sh" | awk '{{print $1,$2,$3,$4}}')" = '-rwx------ 1 0 0' ] &&
    [ "$(sha256sum "$M/boot.sh" | cut -d' ' -f1)" = {PUBLIC_LAUNCHER} ] || exit 40
"""


LEGACY = Layout(
    "/data/lx06-maintenance/ssh-start.sh",
    "93368589222f79e346fea1cf7d1100ff677e1ee61d0e58d1ba3587c5f349b67d",
    "6e4c5578576105b71dfa03ebff38ed564af4b5bd95168ddec96edd571c3bd8a8",
    "4be61f8e14a060fc77746831559fbc9d4cea1c380c9e481fad61fcfa74387c91",
    "aa62e8fe70fb2757b9ce232ea739ed2435f37ae0606bc3122d6f461acd954196",
    "6b05860d8ab863e924a73a550b36eafe4f211ea8131deb19e5ef11cd934bfabd",
    "cc9eae2fa87d97c20b73a30769674e154c47e20142fd6c284c27654708328e93",
)
PUBLIC = Layout(
    "/data/lx06-voice/voice-start.sh",
    "0a0072bf8b73f6664d88ce691ecbaa87487ba1c7fcbfa75abca928c3876fbd6f",
    "d5ba6a2bbeb247bbfd2ab8c151b59e2d23b1429e28c4250a50443b1444c1bf9e",
    "ff1f2186b0400db4b3c5f08ece1a08079e613cb778ff5e294ae36ba341d405ec",
    "7c2a4c4706c4f730f74a4f03689947f5e8236e729be80f4852ddf3c2bc22ccb7",
    "af99757fa5e2e525d75edc76e2c876d481115a803c89368a432ab92a091cffad",
    "1021423cb2e1191dfd11e9300a15a23608de98d04f82ddba8e031fb2c1641578",
)


def select(manifest_hash):
    for layout in (PUBLIC, LEGACY):
        if layout.voice == manifest_hash:
            return layout
    raise ValueError("语音程序清单不是已知的 LX06 版本")


def installed_kit(folder):
    path = folder / "voice/install.sha256"
    if path.is_symlink() or not path.is_file():
        raise ValueError("请用安装工具包里的配对和管理程序")
    return select(hashlib.sha256(path.read_bytes()).hexdigest())
