"""各版本独立的只读清单。按本地程序包选择，拒绝把旧版启动文件用于新版。"""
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


MODELS_DOUBAO = "e60d6f47ec8e3a0b9878159a49c697d542475775deffcb426844e3804f1e46e6"
MODELS_LAUNCHER = "2c5255f3b114c98ef23849d68d81f66965e76ce0cdc7328f668ce8a975d9d354"
MODELS_VOICE = "ce0f0b8657c2fb1c6252d68463bfec45ff82711d3c8d485e83dfd70731a6d043"
PUBLIC_LAUNCHER = "229a2b0aa598f0f71f591ad25fe6849fdcef4997dc65176fa50021737158341b"
PUBLIC_VOICE = "5663233029f98bee5fd91ee43abb27a865fd14607fc26867442ab8a1133a772d"


def optional_doubao():
    """目录和常规清单仍逐一核验。按模型清单校验独立可选文件。"""
    return r"""
model_selection() {
    local file=/data/lx06-full/models rest digit
    [ -f "$file" ] && [ ! -L "$file" ] &&
        [ "$(ls -ln "$file" | awk '{print $1,$2,$3,$4}')" = '-rw------- 1 0 0' ] &&
        [ "$(wc -c <"$file")" -le 6 ] &&
        chosen_models=$(cat "$file") && [ "$(wc -c <"$file")" -eq "${#chosen_models}" ] || return 1
    case "$chosen_models" in ''|*[!1-6]*) return 1;; esac
    rest=$chosen_models
    while [ -n "$rest" ]; do
        digit=${rest%"${rest#?}"}
        rest=${rest#?}
        case "$rest" in *"$digit"*) return 1;; esac
    done
}
model_selection || exit 40
model_has_doubao() {
    case "$chosen_models" in *5*) return 0;; *) return 1;; esac
}
model_file() {
    if model_has_doubao; then
        [ ! -L "$1" ] && [ -f "$1" ] && [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]
    else
        [ ! -e "$1" ] && [ ! -L "$1" ]
    fi
}
model_file /data/lx06-route/doubao-voice """ + MODELS_DOUBAO + " || exit 40\n"


def launcher_guard(layout):
    if layout is LEGACY:
        return ""
    return f"""
[ ! -L "$M/boot.sh" ] && [ -f "$M/boot.sh" ] &&
    [ "$(ls -ln "$M/boot.sh" | awk '{{print $1,$2,$3,$4}}')" = '-rwx------ 1 0 0' ] &&
    [ "$(sha256sum "$M/boot.sh" | cut -d' ' -f1)" = {MODELS_LAUNCHER if layout is MODELS else PUBLIC_LAUNCHER} ] || exit 40
""" + (optional_doubao() if layout is MODELS else "")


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


MODELS = Layout(
    "/data/lx06-voice/voice-start.sh",
    "1be56620fd52aa689f525009e23fb459318216e9109aceca56812ab547938e74",
    "b1ee9b9bd9ed10d2edc63f1cd4d8c61b87afd72615e5cb6261c82952d0a2aa39",
    "590d62798e8cd1702e8e2e52e5fcb13bfa476bb585073ab36fc40cbb18d02fec",
    "1f1b386d5d9ce97a9f235ae0733987a138c3e568f3a1bcf3688c105cc391472e",
    "beda221ff4f3c61576ee5536702bfef099902039ba376e83774b8d0b170b6d42",
    "9a826ec18ea453d76cbdc02edb6f4ab274e63e78354eac4d15695406dcb22290",
)


def select(manifest_hash):
    for layout in (PUBLIC, LEGACY, MODELS):
        if layout.voice == manifest_hash:
            return layout
    raise ValueError("语音程序清单不是已知的 LX06 版本")


def installed_kit(folder):
    path = folder / "voice/install.sha256"
    if path.is_symlink() or not path.is_file():
        raise ValueError("请用安装工具包里的配对和管理程序")
    return select(hashlib.sha256(path.read_bytes()).hexdigest())
