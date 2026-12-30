# V8 model selection is fixed for one installation. Keep keys out of the
# supervisor environment. Read just one credential when a new dialogue starts.
lx06_selected_models() {
    local file=/data/lx06-full/models rest digit
    lx06_full_file "$file" && [ "$(wc -c < "$file")" -le 6 ] || return 1
    LX06_MODELS=$(cat "$file") || return 1
    case "$LX06_MODELS" in ''|*[!1-6]*) return 1;; esac
    [ "$(wc -c < "$file")" -eq "${#LX06_MODELS}" ] || return 1
    rest=$LX06_MODELS
    LX06_DEFAULT=
    while [ -n "$rest" ]; do
        digit=${rest%"${rest#?}"}
        rest=${rest#?}
        case "$rest" in *"$digit"*) return 1;; esac
        case "$digit" in
            [1-4]) [ -n "$LX06_DEFAULT" ] || LX06_DEFAULT=$digit
                file=$(lx06_text_file "$digit") || return 1
                lx06_full_file "$file" && [ -s "$file" ] && [ "$(wc -c < "$file")" -le 256 ] || return 1 ;;
            5) lx06_full_dir /data/lx06-doubao && lx06_full_file /data/lx06-doubao/voice.key &&
                [ -s /data/lx06-doubao/voice.key ] || return 1 ;;
        esac
    done
}
lx06_text_file() {
    case "$1" in
        1) echo /data/lx06-full/api_key ;;
        2) echo /data/lx06-full/api_key.minimax ;;
        3) echo /data/lx06-full/api_key.glm ;;
        4) echo /data/lx06-full/api_key.kimi ;;
        *) return 1 ;;
    esac
}
lx06_text_turn() {
    local model=$1 file result=0
    local BACKEND LLM_API_BASE LLM_MODEL LLM_WEB_SEARCH=off
    local LLM_API_KEY LLM_AUTH_HEADER_FILE="$LX06_FULL_RUN/auth.headers"
    case "$model" in
        1) BACKEND=deepseek LLM_API_BASE=https://api.deepseek.com LLM_MODEL=deepseek-flash LLM_WEB_SEARCH=auto ;;
        2) BACKEND=minimax LLM_API_BASE=https://api.minimaxi.com/v1 LLM_MODEL=MiniMax-M2.7 ;;
        3) BACKEND=glm LLM_API_BASE=https://open.bigmodel.cn/api/paas/v4 LLM_MODEL=glm-5.3-flash ;;
        4) BACKEND=kimi LLM_API_BASE=https://api.moonshot.cn/v1 LLM_MODEL=kimi-k2.6 ;;
        *) return 1 ;;
    esac
    case "$LX06_MODELS" in *"$model"*) ;; *) return 1;; esac
    file=$(lx06_text_file "$model") && lx06_full_file "$file" &&
        [ "$(wc -c < "$file")" -le 256 ] && LLM_API_KEY=$(cat "$file") &&
        [ "${#LLM_API_KEY}" -ge 16 ] && [ "$(wc -c < "$file")" -eq "${#LLM_API_KEY}" ] || return 1
    case "$LLM_API_KEY" in *[!A-Za-z0-9_.-]*) return 1;; esac
    [ "$BACKEND" != deepseek ] || llm_web_init || return 1
    (umask 077; set -C; printf 'Authorization: Bearer %s\n' "$LLM_API_KEY" >"$LLM_AUTH_HEADER_FILE") || return 1
    if [ "$FOLLOWUP_ENABLED" = 1 ]; then
        lx06_route_followup "lx06-$BACKEND-$LX06_ROUTE_DIALOG" "$2" || result=$?
    else
        lx06_route_play_turn "lx06-$BACKEND-$LX06_ROUTE_DIALOG" "$2" || result=$?
    fi
    rm -f "$LLM_AUTH_HEADER_FILE" || return 1
    return "$result"
}
