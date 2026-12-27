#!/usr/bin/env python3
"""Install the Duet 7 BLE fix in the normal hid-multitouch report_fixup."""
import hashlib
import sys
from pathlib import Path

source = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/src")
path = source / "drivers/hid/hid-multitouch.c"
header = Path(__file__).resolve().parents[1] / "hid_duet7/hid-duet7-map.h"
anchor = '\treturn rdesc;\n}\n\nstatic void mt_report(struct hid_device *hid, struct hid_report *report)'
include = '#include "hid-duet7-map.h"'
fix = """\tif (hdev->bus == BUS_BLUETOOTH &&
	    duet7_map_truncated(hdev->vendor, hdev->product, rdesc, *size)) {
		__u8 *fixed = devm_kmalloc(&hdev->dev, DUET7_MAP_SIZE, GFP_KERNEL);

		if (!fixed)
			return rdesc;
		memcpy(fixed, rdesc, *size);
		memcpy(fixed + *size, duet7_bt_tail, sizeof(duet7_bt_tail));
		*size = DUET7_MAP_SIZE;
		hid_info(hdev, "completed Duet 7 Bluetooth report map (%u bytes)\\n", *size);
		return fixed;
	}

"""
original = path.read_text()
s = original
if s.count(anchor) != 1 or s.count('#include "hid-ids.h"') != 1:
    sys.exit("Unexpected hid-multitouch source layout")
if fix not in s:
    # A reused build volume can contain the old inline table.
    if "duet7_bt_tail" in s:
        start = s.index("\tif (hdev->bus == BUS_BLUETOOTH &&", s.index("static const __u8 *mt_report_fixup"))
        end = s.index(anchor)
        if hashlib.sha256(s[start:end].encode()).hexdigest() != "f57b70c67838a99bdfe95aac14df0442d7b53e45f18405f9c8c40e259bd1329d":
            sys.exit("Unknown Duet 7 fixup, refusing to replace it")
        s = s[:start] + s[end:]
    s = s.replace(anchor, fix + anchor)
if include not in s:
    s = s.replace('#include "hid-ids.h"', '#include "hid-ids.h"\n' + include)
target = path.with_name(header.name)
if not target.exists() or target.read_bytes() != header.read_bytes():
    target.write_bytes(header.read_bytes())
if s != original:
    path.write_text(s)
