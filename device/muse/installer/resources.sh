# 预检和菜单共用同一组门槛。所有容量的单位均为 KiB。
available_kib() {
    awk '/^MemAvailable:/ {
             n++; if (NF==3 && $2~/^[0-9]+$/ && $3=="kB") value=$2
         } END {if (n!=1 || value=="") exit 1; print value}' /proc/meminfo
}
free_kib() {
    report=$(df -k "$1") || return 1
    # 设备名太长时 df 可能换行。从右侧取 Available 列。
    printf '%s\n' "$report" | awk 'END {
        if (NF<5 || $(NF-1)!~/^[0-9]+%$/ || $(NF-2)!~/^[0-9]+$/) exit 1
        print $(NF-2)
    }'
}
# 只对 LX06 已知的独立可写 UBIFS 数据卷提供单文件暂存。未知布局用原流程。
flash_mount() {
    [ ! -L /data ] && [ ! -L /data/lx06-setup ] &&
        awk '$2=="/data" {n++; ok=($3=="ubifs" && (","$4",")~/,rw,/)}
             $2=="/data/lx06-setup" {nested=1}
             END{exit !(n==1 && ok && !nested)}' /proc/mounts
}
resources() {
    ram=$(available_kib) && tmp_free=$(free_kib /tmp) && data_free=$(free_kib /data) ||
        { echo "无法确认内存或磁盘余量，请检查 /proc/meminfo 和 df -k 的结果。" >&2; return 1; }
    printf '\n当前余量 (KiB)  MemAvailable %s  /tmp %s  /data %s\n' "$ram" "$tmp_free" "$data_free"
}
limits() {
    case "$1" in
        new)     min_ram=35000 min_tmp=23001 min_data=@NEW_DATA@ ;;
        base)    min_ram=35000 min_tmp=12001 min_data=@BASE_DATA@ ;;
        start)   min_ram=35000 min_tmp=12001 min_data=1024 ;;
        pair)    min_ram=34501 min_tmp=23001 min_data=1024 ;;
        # 直传在配对门槛之外为第二条 SSH 连接估留 1 MiB。传输结束后再开广播。
        direct)  min_ram=35525 min_tmp=23001 min_data=1024 ;;
        voice)   min_ram=26001 min_tmp=12001 min_data=@VOICE_DATA@ ;;
        staged)  min_ram=26001 min_tmp=12001 min_data=0 ;;
        *) return 1 ;;
    esac
    # 只有上传前估算才需要再加上 .run 和解包预留。菜单读取已扣除它们的实际余量。
    min_ram=$((min_ram+$2))
    min_tmp=$((min_tmp+$2))
}
fits() {
    printf '%s  至少需要 (KiB)  MemAvailable %s  /tmp %s  /data %s\n' "$1" "$min_ram" "$min_tmp" "$min_data"
    [ "$ram" -ge "$min_ram" ] && [ "$tmp_free" -ge "$min_tmp" ] && [ "$data_free" -ge "$min_data" ]
}
