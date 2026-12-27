"""Install one complete, signed 82MA profile into a disposable modules_install tree."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys

tree, drivers, obj = map(Path, sys.argv[1:])
paths = {
    'bluetooth': 'net/bluetooth',
    'iwlmvm': 'drivers/net/wireless/intel/iwlwifi/mvm',
    'xe': 'drivers/gpu/drm/xe',
    'hid-multitouch': 'drivers/hid',
    'intel_skl_int3472_discrete': 'drivers/platform/x86/intel/int3472',
    'ov5675': 'drivers/media/i2c',
    'gc5035': 'drivers/media/i2c',
    'ipu-bridge': 'drivers/media/pci/intel',
    'intel-ipu6-isys': 'drivers/media/pci/intel/ipu6',
    'intel-ipu6-psys': 'drivers/media/pci/intel/ipu6',
}
if {p.stem for p in drivers.glob('*.ko')} != paths.keys():
    sys.exit('unexpected driver set')
if (tree/'gbos-build-id').read_bytes() != (drivers/'gbos-build-id').read_bytes():
    sys.exit('wrong base tree')
for name in ('gbos-duet7-hid', 'gbos-s0ix-quirks', 'ov5678'):
    if list(tree.rglob(name + '.ko')):
        sys.exit('obsolete module ' + name)
order = (tree/'modules.order').read_text().splitlines()
for name, folder in paths.items():
    target = tree/'kernel'/folder/(name + '.ko')
    existing = list(tree.rglob(target.name))
    if existing != ([] if name in ('intel-ipu6-psys', 'gc5035') else [target]):
        sys.exit(f'unsafe replacement for {name}: {existing}')
    shutil.copyfile(drivers/target.name, target)
    subprocess.run([obj/'scripts/sign-file', 'sha1', obj/'certs/signing_key.pem',
                    obj/'certs/signing_key.x509', target], check=True)
    if not subprocess.check_output(['modinfo', '-F', 'signer', target]).strip():
        sys.exit('unsigned module ' + name)
    rel = str(target.relative_to(tree))
    if rel not in order:
        order.append(rel)
(tree/'modules.order').write_text(''.join(p+'\n' for p in order))
subprocess.run(['depmod', '-b', tree.parents[2], tree.name], check=True)
files = ['modules.dep', 'modules.alias', 'modules.softdep', 'modules.order']
files += ['kernel/'+folder+'/'+name+'.ko' for name, folder in paths.items()]
(tree/'gbos-82ma.sha256').write_text(''.join(
    sha256((tree/f).read_bytes()).hexdigest()+'  '+f+'\n' for f in sorted(files)))
