#!/usr/bin/env bash
# Reconstruct the flat #68 tree before applying the selected feature series.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
kernel=$1
dest=$2
profile=$3
case $profile in
    baseline|lifetime|direct|tail) ;;
    *) echo "Unknown PSYS profile: $profile" >&2; exit 2 ;;
esac
mkdir "$dest"
apply_change() {
    patch --batch --fuzz=0 --forward -d "$dest" -p1 < "$here/patches/$1.patch"
}
intel=${PSYS_INTEL_SRC:-$root/build/intel/ipu6-drivers-e52f5e8}
if [[ ! -d $intel ]]; then
    echo "Missing Intel ipu6-drivers e52f5e8. See $here/README.md" >&2
    exit 1
fi
echo "PSYS: reconstructing from $intel and the pinned kernel"
mkdir -p "$dest/uapi/linux"
while read -r digest name source; do
    case $source in
        intel/*) input=$intel/${source#intel/} ;;
        kernel/*) input=$kernel/${source#kernel/} ;;
        *) exit 2 ;;
    esac
    cp "$input" "$dest/$name"
done < "$here/sources.sha256"
(cd "$dest" && awk '{print $1 "  " $2}' "$here/sources.sha256" | sha256sum -c --quiet)
apply_change 0001-external-kbuild
apply_change 0002-k68-ctrl
apply_change 0003-kppg-unlink
(cd "$dest" && sha256sum --check --quiet "$root/kernel/modules/82ma/psys.sha256")
if [[ $profile != baseline ]]; then apply_change 0004-dma-lifetime; fi
if [[ $profile == direct || $profile == tail ]]; then apply_change 0005-gem-direct; fi
if [[ $profile == tail ]]; then apply_change 0006-image-tail; fi
