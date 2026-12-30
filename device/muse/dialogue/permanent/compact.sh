# 主机发起的升级专用。仅处理停止后可再生的文件。两版闪存归档保持完整。
complete_previous() {
    local name
    private "$T/previous" || return 1
    for name in doubao-voice core.tar.xz; do
        if absent "$T/previous/$name"; then
            preview "$N" && cp -p "$N/$name" "$T/previous/$name" || return 1
        fi
    done
    previous_package "$T/previous"
}
prepare_contiguous_memory() {
    # 仅在本次维护前五分钟内出现过固件读取分配失败时处理。
    # 只释放干净的文件页。管理器仍需重新读取固件并通过全部身份、内存检查。
    env_alloc_failed "$(($(now) - 300))" || return 0
    clean "$TRIAL" && idle && [ -w /proc/sys/vm/drop_caches ] &&
        [ -w /proc/sys/vm/compact_memory ] || return 1
    sync && echo 1 >/proc/sys/vm/drop_caches && compact_once &&
        note VOICE_CACHE_RECLAIMED
}
released_runtime() {
    [ "$ACTION" = resume-upgrade ] && private "$R/runtime" &&
        absent "$R/runtime/ettsc" && absent "$R/runtime/native_first_client.sh" &&
        hash_is "$R/runtime/manifest.sha256" @RUNTIME_LIST@ &&
        (cd "$R/runtime" && grep -vE '  (ettsc|native_first_client[.]sh)$' manifest.sha256 |
            sha256sum -c - >/dev/null)
}
intact_runtime() {
    private "$R/runtime" && hash_is "$R/runtime/manifest.sha256" @RUNTIME_LIST@ &&
        (cd "$R/runtime" && sha256sum -c manifest.sha256 >/dev/null)
}
release_runtime() {
    local name
    private "$R/runtime" || return 1
    if absent "$R/runtime/ettsc"; then released_runtime; return $?; fi
    (cd "$R/runtime" && sha256sum -c manifest.sha256 >/dev/null) || return 1
    # 这两个文件由原管理器在下次启动时清理和重新解压。提前释放，不清日志。
    for name in ettsc native_first_client.sh; do
        [ -f "$R/runtime/$name" ] && [ ! -L "$R/runtime/$name" ] &&
            grep -q "  $name\$" "$R/runtime/manifest.sha256" || return 1
    done
    rm "$R/runtime/ettsc" "$R/runtime/native_first_client.sh"
}
release_duplicates() {
    local name
    clean "$TRIAL" && idle && previous_package "$T/previous" && preview "$N" &&
        release_runtime || return 1
    for name in doubao-voice core.tar.xz; do
        hash_is "$T/previous/$name" "$(sha256sum "$N/$name" | cut -d' ' -f1)" &&
            mv -f "$T/previous/$name" "$N/$name" || return 1
    done
    preview "$N" && note OLD_RUNTIME_RELEASED && prepare_contiguous_memory
}
release_new_copy() {
    absent "$T/new" && return 0
    previous_package "$N" && preview "$T/new" && absent "$T/new/dialogue.enabled" &&
        hash_is "$V/voice.tar.xz" @PACK@ || return 1
    rm "$T/new/manager.sh" "$T/new/core.tar.xz" "$T/new/payload.sha256" \
       "$T/new/shared.sha256" "$T/new/install.sha256" "$T/new/doubao-voice" \
       "$T/new/lx06-muse-dialogue" && rmdir "$T/new"
}
resume_upgrade() {
    # 上次升级已归还旧版运行目录，但尚未能重新启动。
    installation && account && idle && native_audio && clean "$TRIAL" &&
        private "$T" && private "$PREV" && previous_package "$N" &&
        absent "$T/previous" && absent "$FLAG" && absent "$T/new/dialogue.enabled" &&
        absent /tmp/lx06-muse-trial && hash_is "$T/enabled" @FLAG@ &&
        hash_is "$S" @PREVIOUS_BOOT@ && hash_is "$ON" "$BOOT_SHA" &&
        hash_is "$PREV/voice.sh" @PREVIOUS_LOADER@ &&
        hash_is "$PREV/voice.tar.xz" @PREVIOUS_PACK@ &&
        hash_is "$PREV/boot.voice" @PREVIOUS_BOOT@ || return 70
    # 回退过程可能已释放新包的内存副本。只从校验通过的归档重新解压。
    if absent "$T/new"; then
        # 若管理器已完成解压后才被拒绝，运行文件可能也已恢复完整。
        { released_runtime || intact_runtime; } && unpack "$T/new" || return 71
    fi
    preview "$T/new" && absent "$T/new/dialogue.enabled" && idle && clean "$TRIAL" || return 71
    trap undo_upgrade EXIT
    trap 'exit 73' TERM INT
    note VOICE_RESUMING
    mv "$N" "$T/previous" || return 75
    finish_upgrade
}
