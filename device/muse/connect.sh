#!/bin/sh
# 仅向机主已固定主机密钥的 SSH 别名发送单个远程命令。
set -eu
[ "$#" = 1 ] || exit 2
exec ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes -o ForwardAgent=no \
  -o ControlPath=none -o ClearAllForwardings=yes -o ForwardX11=no -o ConnectTimeout=8 \
  -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -l root lx06-muse "$1"
