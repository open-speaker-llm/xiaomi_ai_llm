# 仅拼入打包时生成的独立预检文件。不解包、不写入音箱、不读取账号。
[ "$#" -le 1 ] || exit 2
resources || exit 2
echo "上传前估算。请确认上一步的 .run 已清理。安装时还会复查。"
direct_fit() {
    limits direct @MANAGE@
    fits "直传配对（lx06-manage.run）"
}
case "${1:-new}" in
    new)
        limits new @FULL@
        if fits 完整包; then
            echo "建议上传 @NAME@。"
            exit 0
        fi
        # 对每个分步文件分别预算。只在第一步预留整套持久文件的总空间。
        enough=yes
        new_data=$min_data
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
    *) echo "参数可选 base、pair、direct 或 voice。全新安装请省略参数。" >&2; exit 2 ;;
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
