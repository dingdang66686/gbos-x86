#!/bin/bash
set -euo pipefail
mkdir -p /build/{inputs,src,out,dist}
cd /build/inputs
rev=3938c8d97142d5cf31543aa96f864a2cf832dda0
if [[ ! -d common.git ]]; then
    git init -q --bare common.git
    git -C common.git fetch --depth=1 --no-tags https://android.googlesource.com/kernel/common "$rev"
fi
git -C common.git archive "$rev" | tar -x -C /build/src
if [[ ! -d clang-r584948b ]]; then
    git clone -q --filter=blob:none --no-checkout --depth 1 --branch android-17.0.0_r1       https://android.googlesource.com/platform/prebuilts/clang/host/linux-x86 /build/prebuilts
    git -C /build/prebuilts checkout HEAD -- clang-r584948b/bin clang-r584948b/lib
    git -C /build/prebuilts rev-parse HEAD > clang.rev
    mv /build/prebuilts/clang-r584948b .
fi
if [[ ! -d KernelSU ]]; then
    git clone -q --branch v3.3.1 https://github.com/tiann/KernelSU KernelSU
fi
test "$(git -C KernelSU rev-parse HEAD)" = "$(git -C KernelSU rev-parse 'v3.3.1^{commit}')"
{
    echo "fork $GITHUB_SHA"
    echo "common $rev"
    echo "KernelSU $(git -C KernelSU rev-parse HEAD)"
    echo "clang $(cat clang.rev)"
    clang-r584948b/bin/clang-22 --version
    sha256sum /host/kernel/out/busybox
} | tee /build/dist/inputs.txt
grep -q 'r584948b' /build/dist/inputs.txt
