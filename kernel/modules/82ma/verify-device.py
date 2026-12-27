"""Run after external Kbuild in a fresh workspace. Reject partial and stale sets."""
import hashlib
from pathlib import Path
import subprocess
import sys

tree, here = map(Path, sys.argv[1:])
out = Path('result')


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def check(ok, msg):
    if not ok:
        raise SystemExit(msg)


def symbols(path, flag):
    rows = run('modprobe', flag, path).splitlines()
    return {name: int(crc, 16) for crc, name in map(str.split, rows)}


def code(path):
    run('objcopy', '-O', 'binary', '-j', '.text', path, 'code.bin')
    return hashlib.sha256(Path('code.bin').read_bytes()).hexdigest()


expected = {}
for group in ('camera', 'connectivity', 'wifi'):
    for line in (here / (group + '.sha256')).read_text().splitlines():
        digest, file = line.split()
        expected[file.removesuffix('.text')] = digest
expected['xe.ko'] = 'c6fce37966b48f8a3af913464380a084485ad38893102d0cd048b72909493e75'
hid = tree / 'kernel/drivers/hid/hid-multitouch.ko'
expected[hid.name] = code(hid)
check(len(expected) == 10 and set(expected) == {p.name for p in out.glob('*.ko')}, 'wrong module set')
vermagic = run('modinfo', '-F', 'vermagic', hid)
check(vermagic.split()[0] == tree.name and 'modversions' in vermagic, 'bad reference')
versions = {}
exports = {}
for line in Path('out/Module.symvers').read_text().splitlines():
    crc, symbol, owner, *rest = line.split()
    versions[symbol] = int(crc, 16)
    exports.setdefault(Path(owner).name + '.ko', {})[symbol] = int(crc, 16)
report = ['module\timports\texports\ttext_sha256\tvermagic']
for name, digest in sorted(expected.items()):
    path = out / name
    check(run('modinfo', '-F', 'vermagic', path) == vermagic, name + ' vermagic')
    imports = symbols(path, '--show-modversions')
    check(imports and 'module_layout' in imports, name + ' lacks versions')
    bad = [s for s, v in imports.items() if not v or versions.get(s) != v]
    check(not bad, f'{name} import CRC mismatch {bad}')
    published = symbols(path, '--show-exports') if '__ksymtab' in run('readelf', '-SW', path) else {}
    check(published == exports.get(name, {}), name + ' export set or CRC mismatch')
    actual = code(path)
    check(actual == digest, f'{name} .text mismatch {actual} vs {digest}')
    report.append(f'{name}\t{len(imports)}\t{len(published)}\t{actual}\t{vermagic}')
    print(report[-1], flush=True)
(out / 'abi.tsv').write_text('\n'.join(report) + '\n')
