C=/build/inputs/clang-r584948b
export PATH=$C/bin:$PATH LD_LIBRARY_PATH=$C/lib:${LD_LIBRARY_PATH:-}
export KBUILD_BUILD_USER=gbos KBUILD_BUILD_HOST=actions
km() {
    make -s -C /build/src O=/build/out ARCH=x86_64 LLVM="$C/bin/" CC="$C/bin/clang-22" -j"$(nproc)" "$@"
}
