#!/bin/sh
# Exercise the shipping code with a fake PCI tree and the real pinned module.
set -eu
cd "$(dirname "$0")/.."
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
SYSFS=$t/sys
GBOS_SYSFS_ROOT=$SYSFS
pci=0000:00:02.0
dev=$SYSFS/bus/pci/devices/$pci
dmi=$SYSFS/class/dmi/id
note=$SYSFS/module/xe/notes/.note.gnu.build-id
mkdir -p "$dev" "$dmi" "$SYSFS/bus/pci/drivers/xe" "$(dirname "$note")"
ln -s "$dev" "$SYSFS/bus/pci/drivers/xe/$pci"
echo LENOVO > "$dmi/sys_vendor"
echo 82MA > "$dmi/product_name"
echo 0x8086 > "$dev/vendor"
echo 0x9a49 > "$dev/device"
modules=$t/modules
mkdir -p "$modules/kernel/drivers/gpu/drm/xe"
if [ "$#" = 1 ]; then
  cp "$1" "$modules/kernel/drivers/gpu/drm/xe/xe.ko"
  echo 'alias pci:v00008086d00009A49sv*sd*bc03sc*i* xe' > "$modules/modules.alias"
else
  set -- usb/modules/lib/modules/*/kernel/drivers/gpu/drm/xe/xe.ko
  [ "$#" = 1 ] && [ -f "$1" ] || exit 1
  cp "$1" "$modules/kernel/drivers/gpu/drm/xe/xe.ko"
  cp "${1%/kernel/*}/modules.alias" "$modules/"
fi
objcopy --dump-section ".note.gnu.build-id=$note" "$modules/kernel/drivers/gpu/drm/xe/xe.ko" "$t/xe"
cp "$note" "$t/gbos-xe.note"
(cd "$modules" && sha256sum kernel/drivers/gpu/drm/xe/xe.ko modules.alias > gbos-82ma.sha256)
cp "$modules/gbos-82ma.sha256" "$t/gbos-82ma.sha256"
sed -n '/^gbos_tree_matches() {/,/^}/p; /^gbos_xe_82ma_opts() {/,/^}/p' usb/hwdetect.sh | sed 's|_xe_dir=/lib/modules/.*|_xe_dir=$modules|;s| /gbos-82ma.sha256| "$t/gbos-82ma.sha256"|g' > "$t/opts"
. "$t/opts"
log() { :; }

XE_82MA=1
expected=$(printf 'options xe force_probe=9a49\nblacklist i915')
[ "$(gbos_xe_82ma_opts)" = "$expected" ]
[ -z "$(XE_82MA=0 gbos_xe_82ma_opts)" ]
[ -z "$(LOAD_I915=1 gbos_xe_82ma_opts)" ]
[ -z "$(MODOPTS='blacklist=xe' gbos_xe_82ma_opts)" ]
[ -z "$(MODOPTS='xe.force_probe=!9a49' gbos_xe_82ma_opts)" ]
[ -z "$(XE_PARAMS='force_probe=1234' gbos_xe_82ma_opts)" ]
echo changed >> "$modules/gbos-82ma.sha256"
[ -z "$(gbos_xe_82ma_opts)" ]
cp "$t/gbos-82ma.sha256" "$modules/gbos-82ma.sha256"
cp "$modules/kernel/drivers/gpu/drm/xe/xe.ko" "$t/orig"
echo changed >> "$modules/kernel/drivers/gpu/drm/xe/xe.ko"
[ -z "$(gbos_xe_82ma_opts)" ]
mv "$t/orig" "$modules/kernel/drivers/gpu/drm/xe/xe.ko"
[ -z "$(modules=$t/missing gbos_xe_82ma_opts)" ]
sed -n '/^DROP=/,/^} > \/tmp\/vendor.build.prop/p' usb/hook.sh |
  sed 's|/gbos-xe.note|"$t/gbos-xe.note"|g; s|/new/vendor/build.prop|"$t/vendor"|g; s/^} > .*/}/' > "$t/prop"
cat > "$t/vendor" <<'PROPS'
vendor.hwc.drm.ctm=DRM_OR_GPU
vendor.hwc.drm.force_color_mode=13
vendor.hwc.use_log_gamma_lut=true
vendor.hwc.drm.enable_color_pipeline=true
debug.renderengine.backend=
debug.renderengine.graphite_desktop_optin=true
debug.renderengine.vulkan=true
PROPS
GPU_SW=0 DENSITY= DEVICE_MODEL= DEVICE_SERIAL=
check() {
  ( . "$t/prop" ) > "$t/out"
  grep '^debug.renderengine[.]' "$t/vendor" > "$t/native"
  grep '^debug.renderengine[.]' "$t/out" > "$t/actual"
  cmp "$t/native" "$t/actual"
  awk -F= 'NF && seen[$1]++ {print "duplicate " $1; exit 1}' "$t/out"
  for pair in "$@"; do
    grep -Fxq "$pair" "$t/out" || { echo "missing $pair"; cat "$t/out"; exit 1; }
  done
  ! grep -Eq 'hole_punching|debug.sf.isolate_display_refresh|disable_client_composition_cache' "$t/out" || exit 1
}
plane=vendor.hwc.drm.enable_color_pipeline
ctm=vendor.hwc.drm.ctm
re=debug.renderengine.graphite_desktop_optin
mode=vendor.hwc.drm.force_color_mode
check "$plane=true" "$ctm=DRM_OR_IGNORE" "$re=true" "$mode=0" debug.renderengine.backend= vendor.hwc.use_log_gamma_lut=false
RENDERENGINE_GANESH=1 check "$plane=true" "$ctm=DRM_OR_IGNORE" "$re=true"
XE_82MA_COLOR=compat check "$plane=false" "$ctm=DRM_OR_GPU" "$re=true"
XE_82MA_COLOR=vendor check "$plane=true" "$ctm=DRM_OR_GPU" "$mode=13" "$re=true"
echo other > "$dmi/product_name"
[ -z "$(gbos_xe_82ma_opts)" ]
check "$ctm=DRM_OR_GPU" "$mode=13" "$re=true"
echo 82MA > "$dmi/product_name"
echo 0x9999 > "$dev/device"
[ -z "$(gbos_xe_82ma_opts)" ]
check "$mode=13" "$re=true"
echo 0x9a49 > "$dev/device"
echo unknown > "$note"
check "$plane=false" "$ctm=DRM_OR_GPU" "$mode=0"
rm "$note"
check "$plane=false" "$ctm=DRM_OR_GPU" "$mode=0"
echo 82MA_DISPLAY_TEST_PASS
