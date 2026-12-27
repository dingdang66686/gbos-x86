"""Use the EFI's own BusyBox, module indexes and drivers with a test-only init."""
from pathlib import Path
import subprocess
import sys
import tempfile
from run_isa_qemu import cpio

init = b"""#!/bin/busybox sh
export PATH=/bin
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sys /sys
set -e
cd /lib/modules/$(uname -r)
test -s /gbos-xe.note
grep '[.]ko$' /gbos-82ma.sha256 > /check.sha256
test "$(wc -l < /check.sha256)" -eq 10
sha256sum -c /check.sha256
modprobe hid-multitouch
grep '^hid_multitouch ' /proc/modules
modprobe bluetooth
grep '^bluetooth ' /proc/modules
modprobe gc5035
grep '^gc5035 ' /proc/modules
echo GBOS_82MA_STAGE0_PASS
poweroff -f
"""
with tempfile.TemporaryDirectory() as temp:
    rd = Path(temp) / 'probe.cpio'
    rd.write_bytes(cpio([('init', 0o100755, init)]))
    result = subprocess.run(['qemu-system-x86_64', '-machine', 'q35', '-cpu', 'Skylake-Client',
                             '-m', '1536', '-smp', '2', '-nographic', '-no-reboot', '-nic', 'none',
                             '-kernel', sys.argv[1], '-initrd', rd, '-append',
                             'console=ttyS0 8250.nr_uarts=1 panic=-1 loglevel=4 rdinit=/init'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
    print(result.stdout.decode(errors='replace')[-3000:])
    if result.returncode or b'GBOS_82MA_STAGE0_PASS' not in result.stdout.splitlines():
        sys.exit('embedded driver test failed')
