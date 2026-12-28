# 现用版本在内存继续工作。将第四版设为掉电恢复入口后才替换现用版本闪存副本。
old=/data/lx06-muse-voice-v@LIVE_VERSION@
backup=/data/lx06-muse-voice-v4
xz=/data/lx06-full/xzdec
idle_live() {
    absent "$T" && absent "$V" && absent /tmp/native_first_busy &&
        absent /tmp/native_followup/duplex.lease && absent /tmp/native_followup/route.pending &&
        absent /tmp/mipns/mute && ! pidof lx06-muse-dialogue >/dev/null &&
        ! pidof doubao-voice >/dev/null && private "$N" &&
        hash_is "$N/install.sha256" @LIVE_INSTALL@ && hash_is "$N/dialogue.enabled" @FLAG@ &&
        (cd "$N" && sha256sum -c install.sha256 >/dev/null) &&
        sh "$N/manager.sh" status 8<&- | grep -qx FULL_READY
}
saved_live() {
    private "$old" && hash_is "$old/boot.before" @BOOT@ &&
        hash_is "$old/voice.sh" @LIVE_LOADER@ && hash_is "$old/voice.tar.xz" @LIVE_PACK@ &&
        hash_is "$old/boot.voice" @LIVE_BOOT@ &&
        [ "$(ls -A "$old" | sort)" = "$(printf '%s\n' boot.before boot.voice voice.sh voice.tar.xz)" ]
}
rescue_v4() {
    private "$backup" && hash_is "$backup/boot.before" @BOOT@ &&
        hash_is "$backup/voice.sh" @PREVIOUS_LOADER@ &&
        hash_is "$backup/boot.voice" @PREVIOUS_BOOT@ &&
        hash_is "$backup/voice.tar.xz" @PREVIOUS_PACK@ &&
        sh -n "$backup/boot.voice" && sh "$backup/voice.sh" eligible 8<&- &&
        "$xz" "$backup/voice.tar.xz" >/dev/null
}
exec 8<"$M"
flock -n 8 || exit 31
idle_live && hash_is "$S" @LIVE_BOOT@ && hash_is "$xz" @XZ@ &&
    saved_live && rescue_v4 && [ "$(df -k /tmp | awk 'END{print $4}')" -gt 16000 ] &&
    [ "$(df -k /data | awk 'END{print $4}')" -ge 1350 ] &&
    awk '/MemAvailable:/{ok=$2>29000}END{exit !ok}' /proc/meminfo || exit 32
tmp=$(mktemp -d /tmp/lx06-verified.XXXXXX)
private "$tmp" || exit 33
trap 'rm -rf "$tmp"' EXIT
trap 'exit 34' HUP INT TERM
cat >"$tmp/upload"
hash_is "$tmp/upload" @UPLOAD@ && tar -xf "$tmp/upload" -C "$tmp" &&
    files_ok "$tmp" && "$xz" "$tmp/voice.tar.xz" >/dev/null || exit 35
mkdir "$tmp/test"
"$xz" "$tmp/voice.tar.xz" | tar -xf - -C "$tmp/test"
hash_is "$tmp/test/install.sha256" @NEW_INSTALL@ &&
    (cd "$tmp/test" && sha256sum -c install.sha256 >/dev/null) &&
    hash_is "$tmp/test/payload.sha256" @NEW_PAYLOAD@ &&
    (cd /data/lx06-full && sha256sum -c "$tmp/test/shared.sha256" >/dev/null) || exit 36
echo OLD_AND_NEW_PACKAGES_VERIFIED
[ "$action" = check-live ] && exit 0
[ "$action" = replace-live ] && idle_live && saved_live && rescue_v4 || exit 37
trap '' HUP
next=$(mktemp "$M/.next-voice.XXXXXX")
cp "$backup/boot.voice" "$next" && chmod 700 "$next" &&
    hash_is "$next" @PREVIOUS_BOOT@ && hash_is "$S" @LIVE_BOOT@ &&
    mv -f "$next" "$S" && sync && hash_is "$S" @PREVIOUS_BOOT@ || exit 38
echo RESCUE_BOOT_ARMED
idle_live && saved_live && hash_is "$S" @PREVIOUS_BOOT@ || exit 39
rm "$old/boot.before" "$old/boot.voice" "$old/voice.sh" "$old/voice.tar.xz"
rmdir "$old"
sync
dest=$(mktemp -d /data/.new-voice.XXXXXX)
private "$dest" && tar -xf "$tmp/upload" -C "$dest" && files_ok "$dest" &&
    absent "$V" && hash_is "$S" @PREVIOUS_BOOT@ && mv "$dest" "$V" &&
    sync && files_ok "$V" && rescue_v4 || exit 40
echo PERSISTENT_STAGED
df -k /data
