#!/bin/bash
set -euo pipefail
source /host/kernel/ci/env.sh
cd /build
rel=$(cat out/include/config/kernel.release)
test "$rel" = 6.18.21-gbos-whl
tree=modules/lib/modules/$rel
hid=kernel/drivers/hid/hid-multitouch.ko
grep -F "$hid:" "$tree/modules.dep"
! grep -Fx "$hid" "$tree/modules.builtin" || exit 1
rm -f "$tree/build" "$tree/source"
sh /host/kernel/module_build_id.sh dist/BOOTX64.EFI "$tree" > "$tree/gbos-build-id"
cp "$tree/gbos-build-id" dist/
python3 /host/tools/extract_ikconfig.py dist/BOOTX64.EFI > dist/config
cmp out/.config dist/config
cp out/Module.symvers dist/
# Keep source and generated headers separate. No certs, keys or kernel objects.
mkdir -p sdk/{src,out}
(cd src && tar cf - Makefile Kbuild include scripts arch/x86/{Makefile,include,tools} arch/x86/Makefile* tools/include) | tar xf - -C sdk/src
(cd out && tar cf - .config Module.symvers include scripts arch/x86/include arch/x86/tools tools/objtool/objtool .module-common.o) | tar xf - -C sdk/out
ln -s ../src sdk/out/source
echo 'include $(CURDIR)/source/Makefile' > sdk/out/Makefile
if find sdk -type f \( -name '*.pem' -o -name '*.key' \) | grep .; then exit 1; fi
tar -C sdk -cJf "dist/kheaders-$rel.tar.xz" src out
mkdir -p verify/ext
tar -C verify -xf "dist/kheaders-$rel.tar.xz"
cp src/drivers/hid/{hid-multitouch.c,hid-ids.h,hid-duet7-map.h,hid-haptic.h} verify/ext/
echo 'obj-m += hid-multitouch.o' > verify/ext/Makefile
make -s -C "$PWD/verify/src" O="$PWD/verify/out" M="$PWD/verify/ext" ARCH=x86_64 LLVM="$C/bin/" CC="$C/bin/clang-22" modules
for ko in "$tree/$hid" verify/ext/hid-multitouch.ko; do
    [[ $(modinfo -F vermagic "$ko") == "$rel "* ]]
    nm "$ko" > symbols
    grep -E ' [tT] mt_report_fixup$' symbols
    grep -E ' [rR] duet7_bt_tail$' symbols
    modprobe --show-modversions "$ko" > imports
    awk 'NR==FNR {crc[$2]=$1;next} {n++} crc[$2]!=$1 {bad++} END {print n,"imports,",bad+0,"mismatches";exit bad || !n}' out/Module.symvers imports
done
tar -C modules -cJf "dist/modules-$rel.tar.xz" lib
cd dist
sha256sum * > SHA256SUMS
sha256sum -c SHA256SUMS
