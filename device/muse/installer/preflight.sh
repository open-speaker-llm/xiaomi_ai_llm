# 仅拼入打包时生成的独立预检文件。不解包、不写入音箱、不读取账号。
[ "$#" -le 1 ] || exit 2
resources || exit 2
echo "LX06 持久安装版 V@VERSION@ 修订 @REVISION@ 纯语音版。上传前估算。请确认上一步的 .run 已清理。安装时还会复查。"
direct_fit() {
    limits direct @MANAGE@
    fits "直传配对（lx06-manage.run）"
}
single_fit() {
    # 单文件跨重启安装。只给控制文件留 1 MiB 内存，把 .run 计入持久空间。
    flash_mount || return 1
    limits new 1024
    min_data=$((min_data+@FULL@-1024))
    fits "完整包暂存 /data" || return 1
    echo "建议上传 @NAME@ 到 /data/lx06-setup/。此文件会保留到安装成功，断电后可继续。"
}
case "${1:-new}" in
    single)
        if single_fit; then exit 0; fi
        echo "无法确认单文件跨重启安装条件。请省略 single 参数重新预检。" >&2
        exit 1 ;;
    new)
        limits new @FULL@
        if fits 完整包; then
            echo "建议上传 @NAME@ 到 /tmp/lx06-setup/。"
            exit 0
        fi
        # 对每个分步文件分别预算。只在第一步预留整套持久文件的总空间。
        enough=yes
        new_data=$min_data
        if single_fit; then exit 0; fi
        limits base @BASE@
        min_data=$new_data
        fits 基础包 || enough=no
        limits pair @PAIR@
        route=pair
        if ! fits 配对包; then
            route=direct
            direct_fit || enough=no
        fi
        limits voice @VOICE@
        fits 语音包 || enough=no
        if [ "$enough" = yes ]; then
            echo "建议分步安装。先上传 lx06-base.run，下一步前重新预检。"
            if [ "$route" = direct ]; then echo "配对时建议用 lx06-manage.run 选 8 直传。"; fi
            exit 0
        fi ;;
    base|pair|voice)
        case "$1" in
            base) limits base @BASE@ ;;
            pair) limits pair @PAIR@ ;;
            voice) limits voice @VOICE@ ;;
        esac
        if fits "lx06-$1.run"; then echo "可上传 lx06-$1.run。"; exit 0; fi ;;
    direct) ;;
    *) echo "参数可选 single、base、pair、direct 或 voice。全新安装请省略参数。" >&2; exit 2 ;;
esac
case "${1:-new}" in
    pair|direct)
        if direct_fit; then
            echo "可上传 lx06-manage.run，选 8 直传配对。将 lx06-pair.run 留在电脑上。"
            exit 0
        fi ;;
esac
echo "可用内存、临时空间或持久空间不足。请暂缓上传，勿停用原厂服务或删除已有程序。" >&2
exit 1
