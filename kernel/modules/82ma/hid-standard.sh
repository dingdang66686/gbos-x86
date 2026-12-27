#!/usr/bin/env bash
# Disposable AOSP source and output trees only. Never install a module on stock #68.
set -euo pipefail
root=$(cd "$(dirname "$0")/../../.." && pwd)
src=$(realpath "$1")
out=$(realpath -m "$2")
mode=${3:-object}
case "$mode" in object|module) ;; *) exit 2;; esac
mkdir -p "$out"
make_kernel() {
    make -s -C "$src" O="$out" ARCH=x86_64 LLVM=1 CC="${CC:-clang}" HOSTCC=gcc -j4 "$@"
}
cfg=$out/.config
python3 "$root/tools/extract_ikconfig.py" "$root/usb/out/BOOTX64.EFI" > "$cfg"
echo "189d9da0700c8a475ca929b45459ac9e09dcc29601675e752967a0267a73e81e  $cfg" | sha256sum -c -
make_kernel olddefconfig
cp "$cfg" "$out/baseline"
grep -qx CONFIG_HID_MULTITOUCH=y "$out/baseline"
"$src/scripts/config" --file "$cfg" -m HID_MULTITOUCH
make_kernel olddefconfig
"$src/scripts/diffconfig" "$out/baseline" "$cfg" | tee "$out/hid.diff"
[[ $(xargs < "$out/hid.diff") == 'HID_MULTITOUCH y -> m' ]]
grep -qx '# CONFIG_SYSVIPC is not set' "$cfg"
python3 "$root/kernel/isa_emu_patch/hid_lenovo_duet7_bt.py" "$src"
grep -Eq '\.report_fixup[[:space:]]*=[[:space:]]*mt_report_fixup,' "$src/drivers/hid/hid-multitouch.c"
if [[ $mode == module ]]; then
    # Offline only. Use an already prepared #68 tree with its own modpost and objtool.
    test -s "$out/Module.symvers"
    make_kernel syncconfig
    ext=$out/duet7-external
    mkdir -p "$ext"
    cp "$src/drivers/hid/"{hid-multitouch.c,hid-ids.h,hid-duet7-map.h,hid-haptic.h} "$ext/"
    echo 'obj-$(CONFIG_HID_MULTITOUCH) += hid-multitouch.o' > "$ext/Makefile"
    make_kernel M="$ext" modules
    file=$ext/hid-multitouch.ko
    modinfo -F vermagic "$file" | grep -Fx '6.18.21-gbos-whl SMP preempt mod_unload modversions '
    modprobe --show-modversions "$file" > "$out/hid.versions"
    awk 'NR==FNR {crc[$2]=$1;next} {n++} crc[$2]!=$1 {bad++} END {print n,"imports,",bad+0,"mismatches";exit bad || !n}' \
        "$out/Module.symvers" "$out/hid.versions"
else
    make_kernel drivers/hid/hid-multitouch.o
    file=$out/drivers/hid/hid-multitouch.o
fi
grep -qx CONFIG_HID_MULTITOUCH=m "$out/include/config/auto.conf"
nm "$file" > "$out/hid.symbols"
grep -E ' [tT] mt_report_fixup$' "$out/hid.symbols"
grep -E ' [rR] duet7_bt_tail$' "$out/hid.symbols"
sha256sum "$file"
