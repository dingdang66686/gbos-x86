#!/bin/bash
# Finalize a single matching EFI, signed module tree and SDK after the ABI checks.
set -euo pipefail
source /host/kernel/ci/env.sh
cd /build
rel=$(cat out/include/config/kernel.release)
tree=modules/lib/modules/$rel
(cd device/result && sha256sum -c SHA256SUMS)
sh /host/kernel/module_build_id.sh dist/BOOTX64.EFI "$tree" | cmp - device/result/gbos-build-id
sha256sum < out/Module.symvers | cmp - device/result/symvers.sha256
python3 /host/kernel/ci/merge.py "$tree" device/result out
(cd "$tree" && sha256sum -c gbos-82ma.sha256)
grep -qi '^alias pci:v00008086d00009a49.* xe$' "$tree/modules.alias"
(cd /host && sh tools/test_82ma_display.sh "/build/$tree/kernel/drivers/gpu/drm/xe/xe.ko")
sh /host/kernel/make_stage0_initramfs.sh /build/modules /build/out/gbos_stage0.cpio
km bzImage
cp out/arch/x86/boot/bzImage dist/BOOTX64.EFI
python3 /host/tools/extract_ikconfig.py dist/BOOTX64.EFI | cmp - dist/config
cmp out/Module.symvers dist/Module.symvers
sh /host/kernel/module_build_id.sh dist/BOOTX64.EFI "$tree" > "$tree/gbos-build-id"
cp "$tree"/{gbos-build-id,gbos-82ma.sha256} device/result/abi.tsv dist/
tar -C modules -cJf "dist/modules-$rel.tar.xz" lib
mkdir dist/boot-scripts
cp /host/usb/{hwdetect,hook}.sh dist/boot-scripts/
cd dist
rm SHA256SUMS
find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
sha256sum -c SHA256SUMS
