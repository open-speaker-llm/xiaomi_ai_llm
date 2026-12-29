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


PUBLIC_LAUNCHER = "229a2b0aa598f0f71f591ad25fe6849fdcef4997dc65176fa50021737158341b"
PUBLIC_VOICE = "5663233029f98bee5fd91ee43abb27a865fd14607fc26867442ab8a1133a772d"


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
    "09302973527e3f0c61f1bef6abf8ae78ca31c2966bfd48080d93d7a973593389",
    "38c98dad79da3358cdf46efce3e36d12c77b4805d7598c6277d86e941d816848",
    "ff1f2186b0400db4b3c5f08ece1a08079e613cb778ff5e294ae36ba341d405ec",
    "b0ba7a14b38d82c47e806f1f12957e60beed86f2ba459d042e2abec2c1a17f19",
    "92b258149abc5dfb6f8714964a397f39b8b196f3795166026d3cc7c27b78900a",
    "04078926a11706b88f8f3a082230df8ecfe71813d9e9051108a24daac14911da",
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
