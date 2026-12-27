#!/usr/bin/env bash
# Stage selected external modules in a fresh external tree.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src=$(realpath "$1")
case $3 in camera|connectivity|hid|wifi|all) ;; *) exit 2 ;; esac
mkdir "$2"
cd "$2"
work=$PWD
media=drivers/media/pci/intel
wifi=drivers/net/wireless/intel/iwlwifi
if [[ $3 == camera || $3 == all ]]; then
    (cd "$src" && cp --parents -r "$media"/{ipu-bridge.c,ipu6} "$work")
    for change in ipu-bridge ipu6-isys-queue; do
        patch --batch --fuzz=0 --forward -p1 < "$here/patches/$change.patch"
    done
    # Keep the #68 regulator layout local to the discrete driver.
    pmic=drivers/platform/x86/intel/int3472
    mkdir -p "$pmic"
    cp "$src/$pmic"/{discrete,discrete_quirks,clk_and_regulator,led}.c "$pmic/"
    cp "$src/include/linux/platform_data/x86/int3472.h" "$pmic/"
    patch --batch --fuzz=0 --forward -p1 < "$here/patches/int3472-discrete.patch"
    sed -i 's|^#include <linux/platform_data/x86/int3472.h>$|#include "int3472.h"|' "$pmic"/*.c
    printf 'obj-m := intel_skl_int3472_discrete.o\n' > "$pmic/Kbuild"
    sed -n '/^intel_skl_int3472_discrete-y/,/led\.o$/p' "$src/$pmic/Makefile" >> "$pmic/Kbuild"
    printf 'obj-m += %s/\n' "$pmic" >> Kbuild
    mkdir sensors
    cp "$here/sensors/gc5035.c" "$src/drivers/media/i2c/ov5675.c" sensors/
    patch --batch --fuzz=0 --forward -d sensors -p4 < "$here/patches/ov5675-ov5678.patch"
    printf 'obj-m := ov5675.o gc5035.o\n' > sensors/Kbuild
    printf 'obj-m := ipu-bridge.o ipu6/\n' > "$media/Kbuild"
    sed -n '/^intel-ipu6-isys-y/,$p' "$media/ipu6/Makefile" > "$media/ipu6/Kbuild"
    printf 'obj-m += sensors/ %s/\n' "$media" >> Kbuild
fi
if [[ $3 == connectivity || $3 == all ]]; then
    (cd "$src" && cp --parents -r net/bluetooth "$work")
    python3 "$here/../../isa_emu_patch/bt_user_mask_le_coded.py" "$PWD"
    sed '/^obj-/ { /+= bluetooth.o$/!d; }' net/bluetooth/Makefile > net/bluetooth/Kbuild
    printf 'obj-m += net/bluetooth/\n' >> Kbuild
fi
if [[ $3 == wifi ]]; then
    (cd "$src" && cp --parents -r "$wifi" "$work")
    patch --batch --fuzz=0 --forward -p1 < "$here/patches/iwlmvm-nvm.patch"
    printf 'obj-m += %s/mvm/\n' "$wifi" >> Kbuild
fi

if [[ $3 == hid || $3 == all ]]; then
    mkdir hid
    cp "$here"/../../hid_duet7/{Makefile,gbos-duet7-hid.c,hid-duet7-map.h} hid/
    printf 'obj-m += hid/\n' >> Kbuild
fi
