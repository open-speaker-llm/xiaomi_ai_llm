"""Add the two LX06 commands to an isolated export of the installed v9 sources."""
import hashlib
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent


def change(path, before, after):
    text = path.read_text()
    if text.count(before) != 1:
        raise ValueError(f"unexpected source layout in {path.name}")
    path.write_text(text.replace(before, after))


def stage_sources(stage):
    """Copy only verified inputs from this checkout, including source ZIPs."""
    root = HERE.parents[2]
    manifest = HERE.parent / "releases" / "duplex10-route.sha256"
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ", 1)
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("invalid route input path")
        data = (root / relative).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"LX06 route input mismatch: {name}")
        target = stage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def prepare(stage):
    device = stage / "device"
    native = device / "native_asr"
    events = native / "lx06_route_events.h"
    client = device / "native_first_client.sh"
    ctl = native / "native_asr_ctl.c"
    if hashlib.sha256(client.read_bytes()).hexdigest() != "4cc612a4575a0ed1d75e313955aef7aa0f7a143390b10d2c47c91b3924941697":
        raise ValueError("expected the installed LX06 v9 client")
    shutil.copyfile(HERE / "invocation.h", native / "invocation.h")
    for path in (events, ctl):
        change(path, '#include "lx06_intent.h"', '#include "invocation.h"')
    # Give the event its own type. User text must never be an execution flag.
    change(events, '"LX06_ROUTE_V1 %u %s %u\\n", owner, id, final_ms',
           '"%s %u %s %u\\n", !strcmp(reason,"doubao") ? "LX06_DOUBAO_V1" : "LX06_ROUTE_V1", owner, id, final_ms')
    anchor = '    enum lx06_intent intent = lx06_classify(text, owner.backend, !strcmp(owner.web, "auto"));'
    change(events, anchor, '''    if (doubao_invocation(text)) {
        lx06_commit_locked(id, "doubao", final_ms, owner.pid, "doubao");
        goto done;
    }
''' + anchor)
    anchor = "    struct lx06_prompt question ="
    change(ctl, anchor, '''    if (mode == ROUTE_INTENT && doubao_invocation(input))
        return puts("doubao") < 0;
''' + anchor)
    change(client, "lx06_route_handle() {", (HERE / "dispatch.sh").read_text() + "\nlx06_route_handle() {")
    change(client, '    [ "$magic" = LX06_ROUTE_V1 ] && [ "$owner" = "$$" ]',
           '''    case "$magic" in LX06_ROUTE_V1|LX06_DOUBAO_V1) ;; *) return 0;; esac
    [ "$owner" = "$$" ]''')
    anchor = '''        if [ "$FOLLOWUP_ENABLED" = 1 ]; then
            lx06_route_followup "lx06-$LX06_ROUTE_DIALOG" "$text"'''
    change(client, anchor, '''        if [ "$magic" = LX06_DOUBAO_V1 ]; then
            if [ "$text" != doubao ] || ! lx06_doubao_turn "$age"; then
                log '[LX06-DOUBAO] aborted'
            fi
        elif [ "$FOLLOWUP_ENABLED" = 1 ]; then
            lx06_route_followup "lx06-$LX06_ROUTE_DIALOG" "$text"''')


def seal(package):
    # The executable embeds the payload digest. Pin it in the outer manager
    # after linking, so the two artifacts do not depend on their own digest.
    binary = package / "doubao-voice"
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    anchor = '    CONFIG_FILE="$R/full.env" "$R/client_supervisor"'
    change(package / "manager.sh", anchor,
           f'    LX06_DOUBAO_SHA={digest} ' + anchor.lstrip())
    names = ("core.tar.xz", "doubao-voice", "manager.sh", "payload.sha256", "shared.sha256")
    (package / "install.sha256").write_text("".join(
        f"{hashlib.sha256((package / name).read_bytes()).hexdigest()}  {name}\n"
        for name in names))


if __name__ == "__main__":
    {"stage": stage_sources, "prepare": prepare, "seal": seal}[sys.argv[1]](Path(sys.argv[2]))
