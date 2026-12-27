#!/bin/sh
# Offline, pinned source build. No download and no device access.
set -eu
[ "$#" = 2 ] || { echo 'usage: build_xz_decoder.sh XZ_5_8_4_SOURCE_TAR_GZ NEW_OUTPUT_DIRECTORY' >&2; exit 2; }
[ -f "$1" ] && [ ! -L "$1" ] || exit 2
[ "$(shasum -a 256 "$1" | awk '{print $1}')" = 0014c7886930454fe8bd4228665b51af55eeae560ea135c9c4cd33f55b2591d9 ] || {
    echo SOURCE_HASH_MISMATCH >&2; exit 2;
}
[ ! -e "$2" ] && [ ! -L "$2" ] || { echo OUTPUT_EXISTS >&2; exit 2; }
archive=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
umask 077
mkdir -m 700 "$2"
out=$(cd "$2" && pwd)
tar xzf "$archive" -C "$out"
mkdir "$out/build"
cat > "$out/cc" <<'EOF'
#!/bin/sh
exec zig cc -target arm-linux-musleabihf "$@"
EOF
chmod 700 "$out/cc"
cd "$out/build"
CC="$out/cc" AR='zig ar' RANLIB='zig ranlib' CFLAGS=-Os LDFLAGS=-static \
    ../xz-5.8.4/configure --host=arm-linux-musleabihf \
    --disable-shared --enable-static --disable-encoders --disable-threads \
    --enable-small --enable-decoders=lzma1,lzma2,arm,armthumb --enable-checks=crc32 \
    --disable-nls --disable-xz --enable-xzdec --disable-lzmadec \
    --disable-lzmainfo --disable-lzma-links --disable-scripts --disable-doc \
    > "$out/configure.log" 2>&1
make -j2 > "$out/build.log" 2>&1
cp src/xzdec/xzdec "$out/xzdec"
chmod 700 "$out/xzdec"
cd "$out"
shasum -a 256 xzdec > decoder.sha256
zig version > compiler-version.txt
echo 'Decoder built. The LX06 packager checks its digest before packaging.'
