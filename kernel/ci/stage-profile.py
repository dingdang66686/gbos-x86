"""Add profile drivers and their hard dependencies to the stock early boot subset."""
from pathlib import Path
import shutil
import subprocess
import sys

tree, dest = map(Path, sys.argv[1:])
root = dest.parents[2]
manifest = tree/'gbos-82ma.sha256'
deps = {}
for line in (tree/'modules.dep').read_text().splitlines():
    module, required = line.split(':')
    deps[module] = required.split()
pending = [str(p.relative_to(dest)) for p in dest.rglob('*.ko')]
pending.extend(line.split()[1] for line in manifest.read_text().splitlines() if line.endswith('.ko'))
seen = set()
while pending:
    module = pending.pop()
    if module in seen:
        continue
    seen.add(module)
    pending.extend(deps[module])
    (dest/module).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(tree/module, dest/module)
for name in ('modules.builtin', 'modules.builtin.modinfo'):
    shutil.copyfile(tree/name, dest/name)
(dest/'modules.order').write_text(''.join(
    p+'\n' for p in (tree/'modules.order').read_text().splitlines() if p in seen))
subprocess.run(['depmod', '-b', root, tree.name], check=True)
if {line.split(':')[0] for line in (dest/'modules.dep').read_text().splitlines()} != seen:
    sys.exit('inconsistent stage0 dependency index')
shutil.copyfile(manifest, root/manifest.name)
subprocess.run(['objcopy', '--dump-section', '.note.gnu.build-id='+str(root/'gbos-xe.note'),
                dest/'kernel/drivers/gpu/drm/xe/xe.ko', '/dev/null'], check=True)
if not (root/'gbos-xe.note').stat().st_size:
    sys.exit('missing xe build note')
print(f'stage0: {len(seen)} indexed modules')
