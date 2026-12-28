# 由 .run 入口在私有工作目录中加载。只处理本次运行的标准文件名。
. ./resources.sh
flash_setup=/data/lx06-setup
setup=/tmp/lx06-setup
probe=$setup/lx06-memory-check.sh

private_setup() {
    if [ "$setup" = "$flash_setup" ]; then
        flash_mount || return 1
    else
        [ ! -L /tmp ] || return 1
    fi
    [ -d "$setup" ] && [ ! -L "$setup" ] &&
        [ "$(ls -ldn "$setup" | awk '{print $1,$3}')" = 'drwx------ 0' ]
}
# 持有原安装包的文件锁直至删除。复查 inode、权限、链接数、大小和完整内容。
snapshot() {
    [ -f "$1" ] && [ ! -L "$1" ] || return 1
    meta=$(ls -ildn "$1" | awk '$1~/^[0-9]+$/ && $2=="-rw-------" &&
        $3==1 && $4==0 && $6~/^[0-9]+$/ {print $1,$6}') || return 1
    [ -n "$meta" ] || return 1
    hash=$(checksum <"$1" | cut -d' ' -f1) || return 1
    [ "${#hash}" -eq 64 ] || return 1
    echo "$meta $hash"
}
remember_upload() {
    case "$run" in
        "$flash_setup/$1"|"$flash_setup/./$1")
            setup=$flash_setup
            if [ "$2" != full ] || ! private_setup; then
                echo "仅可在独立可写的 /data 卷、root 所有且权限 700 的 lx06-setup 目录运行标准完整包。" >&2
                exit 5
            fi
            echo "完整包暂存在 /data，取消或失败时保留。重启后请先核对文件再继续。" ;;
        /data/*)
            echo "请按预检结果选择目录，保留安装包原名。" >&2
            exit 5 ;;
    esac
    case "$2" in full|base|pair|voice) ;; *) return 0 ;; esac
    package=$setup/$1
    initial=
    initial_probe=
    case "$run" in "$package"|"$setup/./$1") ;; *) return 0 ;; esac
    private_setup || return 0
    initial=$(snapshot "$package") || return 0
    [ "$setup" != "$flash_setup" ] || return 0
    case "$2" in full|voice)
        if info=$(snapshot "$probe") && [ "${info##* }" = "$3" ]; then initial_probe=$info; fi ;;
    esac
}
remove_unchanged() {
    [ -n "$2" ] && private_setup && current=$(snapshot "$1") && [ "$current" = "$2" ] ||
        return 1
    rm "$1" || return 1
    set -- $current
    removed=$((removed+$2))
}
cleanup_upload() {
    # 取消、失败、只查状态和普通维护不产生完成标记。基础包也允许显式确认清理。
    case "$1" in full|base|pair|voice) ;; *) return 0 ;; esac
    [ -f .installed ] && [ "$(cat .installed)" = "$1" ] || return 0
    removed=0
    if ! remove_unchanged "$package" "$initial"; then
        echo "本阶段已完成。未能安全清理当前安装包，请核对目录、文件名和权限。" >&2
        return 0
    fi
    case "$1" in full|voice)
        if [ "$setup" != "$flash_setup" ] && { [ -e "$probe" ] || [ -L "$probe" ]; }; then
            remove_unchanged "$probe" "$initial_probe" ||
                echo "预检脚本未通过复查或无法删除，已保留。" >&2
        fi ;;
    esac
    printf '已自动清理本次安装文件，共 %s 字节（约 %s KiB）。\n' "$removed" "$(((removed+512)/1024))"
    case "$1" in full|voice) echo "需要维护时请上传 lx06-manage.run。" ;; esac
    # 最后关闭锁，替换读取 .run 的 shell。此后读取内存，避免仍打开的文件占用 /tmp。
    report=$(cat ./resources.sh) || return 0
    cd /
    rm -rf "$work"
    trap - EXIT
    exec 7<&-
    exec /bin/sh -c "$report
resources || :"
}
