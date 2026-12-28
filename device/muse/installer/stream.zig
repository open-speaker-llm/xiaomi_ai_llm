// SPDX-License-Identifier: MIT
// 配对归档的边界和分块摘要由 build.py 从两份固定版本文件生成。
// stdin 为 pair.tar 或完整的 lx06-pair.run。只把校验过的内容交给解包器。
const std = @import("std");
const Sha = std.crypto.hash.sha2.Sha256;
const meta = @import("layout.zig");
extern "c" fn mkfifo([*:0]const u8, std.c.mode_t) c_int;
extern "c" fn read(c_int, [*]u8, usize) isize;
extern "c" fn write(c_int, [*]const u8, usize) isize;

var buf: [meta.block]u8 = undefined;

fn receive(n: usize, hash: *Sha) !void {
    var left = n;
    while (left > 0) {
        const len = @min(buf.len, left);
        var pos: usize = 0;
        while (pos < len) {
            const got = read(0, buf[pos..].ptr, len - pos);
            if (got <= 0) return error.Short;
            pos += @intCast(got);
        }
        hash.update(buf[0..len]);
        left -= len;
    }
}

fn forward(fd: c_int, pos: usize, end: usize, start: usize, size: usize) !void {
    var i = @max(pos, start);
    const limit = @min(end, start + size);
    while (i < limit) {
        const sent = write(fd, buf[i - pos ..].ptr, limit - i);
        if (sent <= 0) return error.Write;
        i += @intCast(sent);
    }
}

fn run(argc: c_int, argv: [*][*:0]const u8) !void {
    var outer = Sha.init(.{});
    var tail: usize = 0;
    var expected: [32]u8 = undefined;
    if (argc == 4) {
        const skip = try std.fmt.parseUnsigned(usize, std.mem.span(argv[1]), 10);
        tail = try std.fmt.parseUnsigned(usize, std.mem.span(argv[2]), 10);
        const hex = std.mem.span(argv[3]);
        if (skip > 65536 or tail > 1048576 or hex.len != 64) return error.Layout;
        _ = try std.fmt.hexToBytes(&expected, hex);
        try receive(skip, &outer);
    } else if (argc != 1) return error.Layout;

    var pos: usize = 0;
    for (meta.hashes) |digest| {
        const len = @min(buf.len, meta.total - pos);
        try receive(len, &outer);
        var actual: [32]u8 = undefined;
        Sha.hash(buf[0..len], &actual, .{});
        if (!std.mem.eql(u8, &actual, &digest)) return error.Block;
        try forward(3, pos, pos + len, meta.radio, meta.radio_size);
        try forward(1, pos, pos + len, meta.probe, meta.probe_size);
        pos += len;
    }
    if (pos != meta.total) return error.Layout;
    try receive(tail, &outer);
    if (read(0, &buf, 1) != 0) return error.Extra;
    const sum = outer.finalResult();
    if (!std.mem.eql(u8, &sum, if (argc == 4) &expected else &meta.digest)) return error.Hash;
}

pub export fn main(argc: c_int, argv: [*][*:0]const u8) c_int {
    if (argc == 2 and std.mem.eql(u8, std.mem.span(argv[1]), "--fifo")) {
        return if (mkfifo("upload", 0o600) == 0) 0 else 18;
    }
    run(argc, argv) catch return 18;
    return 0;
}
