#!/bin/sh
# Independent static overlays. Keep the signed outputs stable across boots.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
case ${1:-} in
  --check) mode=verify ;;
  '') mode=build ;;
  *) echo "usage: $0 [--check]" >&2; exit 2 ;;
esac
overlay() {
    python3 -I "$root/tools/build_static_rro.py" "$mode" \
        --package "android.overlay.gbos.lenovo82ma.$1" --priority "$2" \
        --values "$root/sensors/trogdor/$3-policy/res/values/config.xml" \
        "$root/usb/display/gbos-82ma-$1.apk"
}
overlay rotation 100 display
overlay brightness 101 brightness
