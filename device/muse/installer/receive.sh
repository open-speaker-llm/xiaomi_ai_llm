# 接收器内置 pair.tar 的布局和摘要 @ARCHIVE@
# 无参数时从本次安装包读取。有参数时只允许同一批构建的完整 lx06-pair.run。
mkdir bundle
receive() {
    case "$#" in
        0) "$installer/stream" 3>radio ;;
        3)
            echo "$w" | grep -Eq '^/tmp/muse-pair\.[A-Za-z0-9]{6}$' || return 18
            "$installer/stream" --fifo && [ -p upload ] || return 18
            echo "请在电脑另一个终端进入同一份解压目录。将 lx06-test 换成已核对指纹的音箱别名，在 120 秒内传完。不要关闭当前窗口。" >&2
            printf 'ssh -T -o StrictHostKeyChecking=yes root@lx06-test "cd %s && test -p upload && timeout -t 90 dd of=upload bs=65536" < lx06-pair.run\n' "$w" >&2
            # 把阻塞的打开操作也放在超时保护内。第二条 SSH 连接只写入这个临时管道。
            timeout -t 120 sh -c 'exec "$@" <upload' receive "$installer/stream" "$@" 3>radio ;;
        *) return 18 ;;
    esac
}
# 管道末端成功并不代表上游收到了完整数据。两者都成功才能使用文件。
( receive "$@" && : >verified ) | (umask 022; tar -xzf - -C bundle) || exit 18
[ -f verified ] && [ "$(sha256sum radio | cut -d' ' -f1)" = "@RADIO@" ] ||
    { echo "传输中断或版本不匹配。请重新核对同版安装包。" >&2; exit 18; }
rm -f upload verified
chmod 700 radio
idle && radio_free && [ "$(gateway_state)" = "$gateway" ] || exit 20
