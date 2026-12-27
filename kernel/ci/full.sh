#!/bin/bash
# Fresh source and output trees on the hosted runner only.
set -euo pipefail
cd /build/src
export P=/host/kernel/isa_emu_patch
sh "$P/apply.sh"
P=/host/kernel/ashmem_shim sh /host/kernel/ashmem_shim/apply.sh
for s in i915_color_pipeline i915_edp_colorspace i915_edp_no_colorspace i915_edp_full_range \
         i915_ignore_gamma amdgpu_edp_colorspace debug_selinux surface_sl7_sam alc269_hp_envy13_aq alc269_infinix_inbook_x3 speakup_say_from_to; do
    sh "$P/$s.sh" >/dev/null
done
for s in sdw_sl7 sdw_link_skip camera_7320 hid_lenovo_duet7_bt; do
    python3 "$P/$s.py" /build/src
done
for s in kernelsu surface max98390; do
    P=/host/kernel/$s sh /host/kernel/$s/apply.sh
done
# The larger supply-name arrays affect exported structure CRCs and every consumer.
sed 's|drivers/platform/x86/intel/int3472/int3472.h|include/linux/platform_data/x86/int3472.h|g' \
    /host/kernel/modules/82ma/patches/int3472-discrete.patch | patch -p1 --batch --fuzz=0 --forward
source /host/kernel/ci/env.sh
cfg=/build/out/.config
python3 /host/tools/extract_ikconfig.py /host/usb/out/BOOTX64.EFI > "$cfg"
echo "189d9da0700c8a475ca929b45459ac9e09dcc29601675e752967a0267a73e81e  $cfg" | sha256sum -c -
cp "$cfg" /build/base
scripts/config --file "$cfg" --set-str INITRAMFS_SOURCE ""
km olddefconfig
cp "$cfg" /build/normalized
scripts/config --file "$cfg" -m HID_MULTITOUCH
km olddefconfig
scripts/diffconfig /build/normalized "$cfg" | tee /build/dist/hid.diff
[[ $(xargs < /build/dist/hid.diff) == 'HID_MULTITOUCH y -> m' ]]
for sym in KSU KSU_X86_PATCH_SYSCALL_DISPATCHER MEMFD_ASHMEM_SHIM EFI_STUB MODVERSIONS; do
    grep -x "CONFIG_$sym=y" "$cfg"
done
grep -x '# CONFIG_SYSVIPC is not set' "$cfg"
km bzImage modules
km modules_install INSTALL_MOD_PATH=/build/modules INSTALL_MOD_STRIP=1
sh /host/kernel/make_stage0_initramfs.sh /build/modules /build/out/gbos_stage0.cpio
scripts/config --file "$cfg" --set-str INITRAMFS_SOURCE /build/out/gbos_stage0.cpio
km olddefconfig
scripts/diffconfig /build/base "$cfg" | tee /build/dist/kernel.diff
km bzImage
cp /build/out/arch/x86/boot/bzImage /build/dist/BOOTX64.EFI
