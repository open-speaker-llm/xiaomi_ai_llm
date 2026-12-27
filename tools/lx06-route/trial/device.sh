#!/bin/sh
# Sent by install.sh over SSH. Only the trial package uses this directory.
set +x
set -eu
umask 077
export LC_ALL=C
pkg=/tmp/lx06-route-package
full=/tmp/lx06-full
data=/data/lx06-full
key=$data/api_key
die() { echo "$*" >&2; exit 1; }
exists() { [ -e "$1" ] || [ -L "$1" ]; }
hash() { sha256sum "$1" | awk '{print $1}'; }
private_dir() {
    [ -d "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ldn "$1" | awk '{print $1,$3,$4}')" = 'drwx------ 0 0' ]
}
private_file() {
    [ -f "$1" ] && [ ! -L "$1" ] &&
        [ "$(ls -ln "$1" | awk '{print $1,$2,$3,$4}')" = "${2:--rw-------} 1 0 0" ]
}
unmounted() {
    awk -v p="$1" '$5==p || index($5,p"/")==1 {bad=1} END{exit bad}' /proc/self/mountinfo
}
expect() {
    [ "$2" = "$3" ] || die "$1 不匹配。实际为 [$2]，要求 [$3]。请核对设备。"
}
minimum() {
    case "$2" in ''|*[!0-9]*) die "无法读取 $1，请检查设备状态。" ;; esac
    [ "$2" -ge "$3" ] || die "$1 仅有 $2 KiB，需要至少 $3 KiB。请释放空间后重试。"
}
identity() {
    expect 用户编号 "$(id -u)" 0
    [ ! -L /tmp ] && [ ! -L /data ] || die "设备目录异常，请检查 /tmp 和 /data。"
    expect 型号 "$(micocfg_model)" LX06
    expect 固件 "$(uci -c /usr/share/mico get version.version.ROM)" 1.94.14
    expect 板号 "$(fw_env -g board_id)" 3
    expect 启动分区 "$(fw_env -g boot_part)" boot0
    expect 根分区 "$(awk '$2=="/"{print $1,$3,((","$4",")~/,ro,/?"ro":"rw")}' /proc/mounts)" '/dev/mtdblock4 squashfs ro'
}
verify_package() {
    private_dir "$pkg" && unmounted "$pkg" &&
        private_file "$pkg/trial.id" && grep -qx '@INSTALL_SHA@' "$pkg/trial.id" &&
        private_file "$pkg/install.sha256" && [ "$(hash "$pkg/install.sha256")" = '@INSTALL_SHA@' ] &&
        private_file "$pkg/manager.sh" -rwx------ && private_file "$pkg/xzdec" -rwx------ &&
        private_file "$pkg/core.tar.xz" && private_file "$pkg/payload.sha256" &&
        (cd "$pkg" && sha256sum -c install.sha256 >/dev/null) ||
        die "试用包不匹配。请使用安装时的原包，切勿覆盖现有文件。"
}
idle() {
    if exists "$full"; then
        private_dir "$full" && unmounted "$full" && private_file "$full/package.id" &&
            [ "$(cat "$full/package.id")" = 'LX06_ROUTE_PACKAGE_V1 @PAYLOAD_SHA@' ] &&
            ! exists "$full/manager.lock" && private_file "$full/stopped" &&
            grep -qx RESTORED "$full/stopped" ||
            die "已有服务或未确认恢复。请用原安装包检查状态并停止，勿覆盖。"
    fi
}
key_state() {
    if exists "$data"; then
        private_dir "$data" && unmounted "$data" || die "密钥目录异常，请核对目录所有者和权限。"
    fi
    if exists "$key"; then
        private_file "$key" && [ "$(wc -c < "$key")" -le 256 ] &&
            [ "$(wc -c < "$key")" -ge 16 ] && [ "$(wc -l < "$key")" -eq 0 ] &&
            ! grep -q '[^A-Za-z0-9_-]' "$key" || die "已有密钥格式或权限异常，未覆盖。"
        echo EXISTING_KEY
    else
        minimum /data "$(df -k /data | awk 'NR==2{print $4}')" 8
        echo NEW_KEY
    fi
}
check_stock() {
    n=0
    while read -r expected file; do
        [ "$(hash "$file")" = "$expected" ] || die "原厂文件校验失败 $file。请保留现有固件。"
        n=$((n + 1))
    done
    [ "$n" = 8 ] || die "原厂文件清单不完整。"
}
preflight() {
    idle
    for item in /tmp/native_followup /tmp/xiaomi_native_wake_probe /tmp/xiaomi_neural_shadow; do
        if exists "$item"; then die "发现已有运行目录 $item。请先用原包检查状态。"; fi
    done
    if exists "$pkg"; then verify_package; fi
    minimum 可用内存 "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" 35000
    minimum /tmp "$(df -k /tmp | awk 'NR==2{print $4}')" @SPACE_KIB@
    key_state
}
stage() {
    preflight >/dev/null
    if exists "$pkg"; then
        cat >/dev/null
        verify_package
        return
    fi
    mkdir -m 700 "$pkg" || die "创建试用目录失败。"
    # Only touch the fixed filenames in the directory just created.
    trap 'rm -f "$pkg/upload.tar" "$pkg/install.sha256" "$pkg/payload.sha256" "$pkg/manager.sh" "$pkg/core.tar.xz" "$pkg/xzdec" "$pkg/trial.id"; rmdir "$pkg" 2>/dev/null || :' EXIT
    cat > "$pkg/upload.tar"
    [ "$(hash "$pkg/upload.tar")" = '@TAR_SHA@' ] || die "传输不完整，请重试。"
    tar -xf "$pkg/upload.tar" -C "$pkg"
    rm "$pkg/upload.tar"
    echo '@INSTALL_SHA@' > "$pkg/trial.id"
    verify_package
    trap - EXIT
}
start() {
    idle
    if ! IFS= read -r secret; then die "密钥传输中断，请重试。"; fi
    state=$(key_state)
    if [ "$state" = NEW_KEY ]; then
        case "$secret" in *[!A-Za-z0-9_-]*) die "密钥格式错误。" ;; esac
        [ "${#secret}" -ge 16 ] && [ "${#secret}" -le 256 ] || die "密钥长度错误。"
        if ! exists "$data"; then mkdir -m 700 "$data"; fi
        # Refuse replacement even if another installer just created the key.
        if exists "$pkg/new-key.sha256"; then die "原有密钥已被移除，请先核对试用目录。"; fi
        (set -C; printf '%s' "$secret" > "$key") || die "密钥写入失败，请检查磁盘或已有密钥。"
        (set -C; hash "$key" > "$pkg/new-key.sha256") || die "密钥已写入，但未能登记归属。请人工核对。"
    else
        [ -z "$secret" ] || die "音箱密钥已变化，请重新检查。"
    fi
    unset secret
    sh "$pkg/manager.sh" start || die "启动请求失败。请检查状态，或运行 clean 结束试用。"
    n=0
    while [ "$n" -lt 60 ]; do
        if ready=$(sh "$pkg/manager.sh" status 2>/dev/null) &&
            printf '%s\n' "$ready" | grep -qx FULL_READY; then
            echo FULL_READY
            return
        fi
        sleep 1
        n=$((n + 1))
    done
    die "60 秒内未就绪。请用 status 查看状态，必要时用 stop 停止。"
}
stop() {
    if exists "$full/manager.lock"; then
        sh "$pkg/manager.sh" stop || die "停止失败，保留文件。请查看运行状态。"
    fi
    idle
    echo "已停止试用。请确认小爱能报时。"
}
clean() {
    idle
    if exists "$pkg/new-key.sha256"; then
        private_dir "$data" && unmounted "$data" &&
            private_file "$pkg/new-key.sha256" && private_file "$key" &&
            [ "$(hash "$key")" = "$(cat "$pkg/new-key.sha256")" ] ||
            die "密钥状态有变化，未清理。请人工核对。"
        rm "$key" "$pkg/new-key.sha256"
    fi
    rm "$pkg/manager.sh" "$pkg/payload.sha256" "$pkg/install.sha256" "$pkg/xzdec" "$pkg/core.tar.xz" "$pkg/trial.id"
    rmdir "$pkg/.operation"
    trap - EXIT
    rmdir "$pkg" || die "试用目录中还有其他文件，已保留。"
    echo "已移除试用包及本次新建的密钥。已有密钥保留。"
}

identity
case "$1" in
    check) preflight; check_stock; echo "设备检查通过，未写入文件。" >&2; exit 0 ;;
    stage) stage; exit 0 ;;
esac
verify_package
case "$1" in
    status) sh "$pkg/manager.sh" status || die "服务尚未就绪或已停止。请查看运行日志。" ;;
    start|stop|clean)
        mkdir "$pkg/.operation" || die "另一个操作尚未完成，请先检查状态。"
        trap 'rmdir "$pkg/.operation" 2>/dev/null || :' EXIT
        case "$1" in
            start) start ;;
            stop) stop ;;
            clean) clean ;;
        esac ;;
    *) exit 2 ;;
esac
