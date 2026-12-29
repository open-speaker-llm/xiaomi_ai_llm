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


PUBLIC_LAUNCHER = "e29b944808268e0524d4fb83ea1079c570c9c26f6eb8375ab2d22d0aeda90ea4"
PUBLIC_VOICE = "7aaf7f6db46c6e82726a93636ab3c7d06f9f7b8efe86a496b57188933a884f1c"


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
    "86bc79d42d9f3917ccaa244269e3bed066a397737c23cc242b5755d2f3b40e1f",
    "7028f388eb7a55fa0df02d7da4b9dc43655ad99670bc14c9663612332c009066",
    "ff1f2186b0400db4b3c5f08ece1a08079e613cb778ff5e294ae36ba341d405ec",
    "f29cb5b6a5616f9e6e3b574bbd45dc9c4e1ac8c83d21dacd0cebbbbb23df1e7f",
    "2307458f13dc84434031bd55756e2e4d32539136e08307626426e975da2bc049",
    "53055b56e54302d46a61f01c7643276a3fc606ccc22f6269b8e09db95254ca44",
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
