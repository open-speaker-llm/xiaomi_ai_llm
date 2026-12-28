"""在固定的 duplex10 导出目录内加入 Muse，不改项目的豆包源码。"""

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent


def change(path, old, new):
    raw = path.read_text()
    if raw.count(old) != 1:
        raise ValueError(f"基线与预期不符 {path.name} {old[:40]}")
    path.write_text(raw.replace(old, new))


def prepare(stage):
    native = stage / "device/native_asr"
    events = native / "lx06_route_events.h"
    ctl = native / "native_asr_ctl.c"
    client = stage / "device/native_first_client.sh"
    shutil.copyfile(HERE / "invocation.h", native / "muse_invocation.h")
    for file in (events, ctl):
        change(file, '#include "invocation.h"', '#include "muse_invocation.h"')
    change(
        events,
        '#include "muse_invocation.h"',
        '#include "muse_invocation.h"\n' + (HERE / "enabled.h").read_text(),
    )
    change(
        events,
        '!strcmp(reason,"doubao") ? "LX06_DOUBAO_V1"',
        '!strcmp(reason,"muse") ? "LX06_MUSE_V1" : !strcmp(reason,"doubao") ? "LX06_DOUBAO_V1"',
    )
    point = "    if (doubao_invocation(text)) {"
    change(
        events,
        point,
        """    if (muse_invocation(text) && muse_enabled()) {
        lx06_commit_locked(id, "muse", final_ms, owner.pid, "muse");
        goto done;
    }
"""
        + point,
    )
    point = "    if (mode == ROUTE_INTENT && doubao_invocation(input))"
    change(
        ctl,
        point,
        """    if (mode == ROUTE_INTENT && muse_invocation(input))
        return puts("muse") < 0;
"""
        + point,
    )
    change(
        client,
        "lx06_route_handle() {",
        (HERE / "dispatch.sh").read_text() + "\nlx06_route_handle() {",
    )
    change(
        client,
        "LX06_ROUTE_V1|LX06_DOUBAO_V1)",
        "LX06_ROUTE_V1|LX06_DOUBAO_V1|LX06_MUSE_V1)",
    )
    point = '        if [ "$magic" = LX06_DOUBAO_V1 ]; then'
    change(
        client,
        point,
        """        if [ "$magic" = LX06_MUSE_V1 ]; then
            if [ "$text" != muse ] || ! lx06_muse_turn "$age"; then
                log '[LX06-MUSE] stopped'
            fi
        elif [ "$magic" = LX06_DOUBAO_V1 ]; then""",
    )


def extend_doubao(stage):
    d = stage / "device/doubao"
    prep = d / "route/prepare.py"
    change(
        prep,
        'if __name__ == "__main__":',
        """if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        import extend
        prepare(Path(sys.argv[2]))
        extend.prepare(Path(sys.argv[2]))
        raise SystemExit(0)""",
    )
    header = d / "lx06_duplex.h"
    point = "static void duplex_forward(const void *out)"
    change(header, point, (HERE / "gate.h").read_text() + "\n" + point)
    change(
        header,
        "char lease[96], wake[48], route[160], extra;",
        "char lease[96], wake[48], route[160];",
    )
    change(
        header,
        'sscanf(lease,"%u %u %u %llu %c",&owner,&deadline,&pid,&when,&extra)!=4 ||',
        """!duplex_record(LX06_ROUTE_PENDING,route,sizeof(route)) ||
        !lx06_lease_scope(lease,route,&owner,&deadline,&pid,&when) ||""",
    )
    old = r"""access(DUPLEX_READY,F_OK) || !duplex_record(LX06_ROUTE_PENDING,route,sizeof(route)) ||
        strncmp(route,"LX06_DOUBAO_V1 ",15) || !strstr(route,"\ndoubao\n")"""
    change(header, old, "access(DUPLEX_READY,F_OK)")
    test = d / "test_pcm.c"
    point = "    close(fd);\n    assert(!unlink(addr.sun_path));"
    change(test, point, (HERE / "test_gate.inc").read_text() + "\n" + point)
    script = d / "build.sh"
    anchor = '        python3 route/test_route.py "$stage" "$testdir/route-ctl"'
    change(
        script,
        anchor,
        anchor
        + '\n        python3 "$DIALOGUE_SRC/test_route.py" "$stage" "$testdir/route-ctl"',
    )
    change(
        script,
        'export PATH="$(dirname "$(rustup which cargo)"):$HOME/.cargo/bin:$PATH"',
        "cargo --version",
    )
    change(
        script,
        '    python3 route/prepare.py prepare "$stage"',
        '    PYTHONPATH="$DIALOGUE_SRC" python3 route/prepare.py prepare "$stage"',
    )
