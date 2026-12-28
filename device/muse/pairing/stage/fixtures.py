"""从固定版本提取未修改的 SDK 模块及官方测试夹具。仅用于离线测试。"""

import ast
import pathlib
import shutil

P = pathlib.Path
src = P("sdk/linux")
root = P("replay")
root.mkdir(exist_ok=True)
for name in [
    "__init__",
    "ble_framing",
    "ble_setup",
    "config",
    "identity",
    "pairing",
    "server_hosts",
]:
    d = root / "musegadget"
    d.mkdir(exist_ok=True)
    n = name + ".py"
    shutil.copyfile(src / "src/musegadget" / n, d / n)


def subset(name, stops, drop):
    data = (src / "tests" / (name + ".py")).read_text()
    out = []
    for node in ast.parse(data).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == stops:
            break
        if isinstance(node, ast.Import) and node.names[0].name in drop:
            continue
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "musegadget"
            and node.names[0].name == "pair"
        ):
            continue
        if isinstance(node, ast.Expr):
            continue
        out.append(ast.get_source_segment(data, node))
    assert any("class " in x for x in out)
    return "\n\n".join(out) + "\n"


(root / "test_pairing.py").write_text(
    subset("test_pairing", "confirmed_device", {"pytest"})
)
(root / "fixture.py").write_text(
    subset(
        "test_ble_setup",
        "test_device_info_matches_the_pairing_transcript_fields",
        {"pytest", "socket"},
    )
)
(root / "vectors").mkdir(exist_ok=True)
shutil.copyfile(
    src / "tests/vectors/link_pairing_v5.json", root / "vectors/link_pairing_v5.json"
)
shutil.copyfile(P(__file__).with_name("replay.py"), root / "replay.py")
