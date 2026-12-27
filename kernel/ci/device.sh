#!/bin/bash
# Only read the kernel artifact and pristine ACK sources. Use a new scratch directory.
set -euo pipefail
export LC_ALL=C
root=$(cd "$(dirname "$0")/../.." && pwd)
here=$root/kernel/modules/82ma
dist=$(realpath "$1")
ack=$(realpath "$2")
C=$(realpath "$3")
export PSYS_INTEL_SRC=$(realpath "$4")
mkdir "$5"
cd "$5"
t=$PWD
export PATH="$C/bin:$PATH" LD_LIBRARY_PATH="$C/lib:${LD_LIBRARY_PATH:-}"
(cd "$dist" && sha256sum -c SHA256SUMS)
rel=6.18.21-gbos-whl
tar -xf "$dist/kheaders-$rel.tar.xz"
cmp "$dist/Module.symvers" out/Module.symvers
cmp "$dist/config" out/.config
grep -x CONFIG_HID_MULTITOUCH=m out/.config
test "$(cat out/include/config/kernel.release)" = "$rel"
mkdir stock result
tar -xf "$dist/modules-$rel.tar.xz" -C stock
tree=$t/stock/lib/modules/$rel
cmp "$tree/gbos-build-id" "$dist/gbos-build-id"
sh "$root/kernel/module_build_id.sh" "$dist/BOOTX64.EFI" "$tree" | cmp - "$dist/gbos-build-id"
# The exported SDK contains the generic kernel headers. Add driver-private sources
# from the original common commit, before the generic display and Dell patches.
(cd "$ack" && cp -a --parents drivers/{gpu/drm/{i915,xe},hid,media/{pci/intel,i2c/ov5675.c},platform/x86/intel/int3472,net/wireless/intel/iwlwifi} net/bluetooth "$t/src/")
for group in camera connectivity wifi; do
    bash "$here/stage.sh" "$ack" "$t/$group" "$group"
done
cmp camera/drivers/platform/x86/intel/int3472/int3472.h src/include/linux/platform_data/x86/int3472.h
python3 "$here/tests/gc5035-faults.py"
python3 "$here/tests/ov5675-modes.py" camera/sensors/ov5675.c
python3 "$root/kernel/isa_emu_patch/bt_user_phy_test.py" connectivity/net/bluetooth/hci_sock.c
bash "$root/tools/ipu6hal/psys/stage.sh" "$t/src" "$t/psys" tail
python3 "$root/kernel/isa_emu_patch/hid_lenovo_duet7_bt.py" "$t/src"
mkdir hid
cp src/drivers/hid/{hid-multitouch.c,hid-ids.h,hid-duet7-map.h,hid-haptic.h} hid/
echo 'obj-m := hid-multitouch.o' > hid/Kbuild
gcc -std=c11 -Wall -Werror "$root/kernel/hid_duet7/test-map.c" -o test-map
./test-map
build() {
    local dir=$1
    shift
    make -s -C "$t/src" O="$t/out" M="$t/$dir" ARCH=x86_64 LLVM=1 HOSTCC=gcc CC=clang-22 -j"${JOBS:-$(nproc)}" "$@" modules
    while IFS= read -r ko; do
        dst=result/$(basename "$ko")
        test ! -e "$dst"
        llvm-strip --strip-debug -o "$dst" "$ko"
    done < <(find "$dir" -name '*.ko')
}
for group in camera connectivity wifi psys hid; do build "$group"; done
p=$root/kernel/isa_emu_patch
xe=drivers/gpu/drm/xe
for change in plane lut-tail stable recovery auxccs; do
    patch --batch --fuzz=0 --forward -d src -p1 < "$here/patches/xe-$change.patch"
done
python3 "$here/tests/xe-lut-tail.py" src/drivers/gpu/drm/i915/display/intel_color.c src/include/drm/drm_color_mgmt.h
for change in i915_edp_colorspace i915_edp_no_colorspace i915_edp_full_range; do
    grep -Fxq 'cd /build/src/drivers/gpu/drm/i915/display' "$p/$change.sh"
    sed "s|^cd /build/src/|cd $t/src/|" "$p/$change.sh" | sh
done
mkdir -p mod/drivers/gpu/drm
cp -a "src/$xe" "mod/$xe"
ln -s "$t/src/drivers/gpu/drm/i915" mod/drivers/gpu/drm/i915
echo "obj-m := $xe/" > mod/Kbuild
python3 "$p/xe_tgl_s2idle_rc6.py" "mod/$xe/xe_gt.c"
build mod KCFLAGS="-fmacro-prefix-map=$t/src/= -fmacro-prefix-map=$t/mod/= -fdebug-prefix-map=$t=/gbos-k68 -fdebug-compilation-dir=/gbos-k68"
for object in xe xe.mod; do
    grep -Eq 'objtool/objtool .*--cfi .*--orc .*--link +--module ' "mod/$xe/.$object.o.cmd"
done
python3 "$here/verify-device.py" "$tree" "$here"
cp "$dist/gbos-build-id" result/
sha256sum < "$dist/Module.symvers" > result/symvers.sha256
(cd result && sha256sum *.ko *.tsv gbos-build-id symvers.sha256 > SHA256SUMS && sha256sum -c SHA256SUMS)
tar -C result --sort=name --mtime=@0 --owner=0 --group=0 -czf device-modules.tar.gz .
