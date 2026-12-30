# 仅用于按需安装。未选择豆包时，持久目录和临时运行目录均不保留该程序。
unpack_doubao() {
    local bin=$1/doubao-voice
    absent "$bin" || return 1
    if model_has_doubao; then
        "$XZ" "$V/doubao.xz" >"$bin" && hash_is "$bin" @DOUBAO@ && chmod 700 "$bin" || return 1
    fi
}
