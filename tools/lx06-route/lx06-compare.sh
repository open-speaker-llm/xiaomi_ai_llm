#!/bin/sh
# Standalone read-only LX06 comparison. Only fixed labels leave the speaker.
# The trial reads this same list to check the stock files before upload.
set -eu
export LC_ALL=C
report_identity() {
    if [ "$(micocfg_model 2>/dev/null || :)" != LX06 ]; then
        echo 'model=other'
        exit 1
    fi
    rom=$(uci -c /usr/share/mico get version.version.ROM 2>/dev/null || :)
    board=$(fw_env -g board_id 2>/dev/null || :)
    slot=$(fw_env -g boot_part 2>/dev/null || :)
    case "$rom" in 1.94.13|1.94.14) ;; *) rom=other ;; esac
    case "$board" in [0-9]) ;; *) board=other ;; esac
    case "$slot" in boot0|boot1) ;; *) slot=other ;; esac
    root=other
    if awk '$2=="/"{n++;ok=($1=="/dev/mtdblock4" && $3=="squashfs" &&
         (","$4",")~/,ro,/ && (","$4",")!~/,rw,/)} END{exit !(n==1 && ok)}' /proc/mounts 2>/dev/null; then
        root=mtdblock4-ro
    fi
    printf 'LX06_COMPARE_V1\nmodel=LX06 rom=%s board=%s boot=%s root=%s\n' "$rom" "$board" "$slot" "$root"
}

compare_file() {
    if awk -v file="$1" '$2==file{found=1} END{exit !found}' /proc/mounts 2>/dev/null; then
        result=mounted
    elif ! sum=$(sha256sum "$1" 2>/dev/null); then
        result=unreadable
    elif [ "${sum%% *}" = "$2" ]; then
        result=same
    else
        result=different
    fi
    printf '%s=%s\n' "$1" "$result"
}
report_identity
compare_file /usr/bin/mipns-xiaomi 45d5f4d42da1b701e58f8a4b7d9542938f1ddb0af9999852f07523ac16d006c7
compare_file /usr/bin/mico_aivs_lab e7d03a1ddc5cd95caabfe6b87b0114236d2f54de07fd66b4e1f738252132f606
compare_file /usr/lib/libxaudio_engine.so ae3f7ca5502f74eb88d2001253cb0c3cd4fdb9d6e860c902b44964f0aa2dc65c
compare_file /usr/lib/libmdspeech.so d8b48a1fc0f5032cae47801ff2e265dfddef2e7e50e870b64e48aeff64cc2e4a
compare_file /usr/lib/libaivs_sdk.so 6ba3668e9fc39d5580bfd0ee79bee1b54e1f6ee76a13dee805a3c945e4a5eb45
compare_file /usr/lib/libaivs-message-util.so c0fc1b551e20962e6dceeb4b1a24b3d8a454e19bec8fd692f2229241691a0c31
compare_file /etc/init.d/pns 911e6326b7862f832fc037e04eb2236b1ed38968b417647ae00cbdad0052d0ac
compare_file /etc/init.d/mico_aivs_lab cc17eb3e7b4981098aa145c88804be57dbd931fb0cf7dd9ea19fafd7a432c819
echo 'END_LX06_COMPARE'
