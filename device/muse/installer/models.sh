# 只接受 1..6 的不重复编号。顺序决定默认文字模型。
valid_models() {
    local rest=$1 digit
    case "$rest" in ''|*[!1-6]*) return 1;; esac
    while [ -n "$rest" ]; do
        digit=${rest%"${rest#?}"}
        rest=${rest#?}
        case "$rest" in *"$digit"*) return 1;; esac
    done
}
selected() { case "$models" in *"$1"*) return 0;; *) return 1;; esac; }
model_info() {
    case "$1" in
        1) model=DEEPSEEK; title=DeepSeek; kind=deepseek; dest=$F/api_key ;;
        2) model=MINIMAX; title=MiniMax; kind=minimax; dest=$F/api_key.minimax ;;
        3) model=GLM; title=GLM; kind=glm; dest=$F/api_key.glm ;;
        4) model=KIMI; title=Kimi; kind=kimi; dest=$F/api_key.kimi ;;
        5) model=DOUBAO; title=豆包实时语音; kind=doubao; dest=$B/voice.key ;;
        6) model=MUSE; title=Muse; kind=sdk; dest=$D/sdk_token ;;
        *) return 1 ;;
    esac
}
