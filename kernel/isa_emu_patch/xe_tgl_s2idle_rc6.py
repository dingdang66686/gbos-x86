#!/usr/bin/env python3
"""Patch drivers/gpu/drm/xe/xe_gt.c so integrated Intel GPUs (e.g. Tiger Lake 9a49)
hand RC6 back from GuC and enter GT_C6 immediately (0 ms, matching i915 intel_rc6_park)
during s2idle (PM_SUSPEND_TO_IDLE) instead of disabling coarse power gating and leaving
GT stuck in GT_C0.

Usage: python3 xe_tgl_s2idle_rc6.py <path/to/drivers/gpu/drm/xe/xe_gt.c>

NOTE when relinking xe.ko manually outside kbuild against CONFIG_CFI=y /
CONFIG_FINEIBT=y / CONFIG_UNWINDER_ORC=y (e.g. kernel #60):
  1. Run ./tools/objtool/objtool --hacks=jump_label --hacks=noinstr \
       --hacks=skylake --ibt --cfi --orc --retpoline --rethunk \
       --static-call --uaccess --link --module on BOTH xe.o and xe.mod.o
     (omitting objtool leaves .cfi_sites empty and panics on first kCFI call).
  2. Run modpost with -M -m -b -x (basic + extended modversions) and no -e
     so intree=Y, __versions, and __version_ext_* match the kernel build.
  3. Strip debug (--strip-debug) and sign with scripts/sign-file sha1.
"""
import sys

path = sys.argv[1]
src = open(path).read()

if "s2idle: host-RC6" in src:
    print("xe_tgl_s2idle_rc6: already applied")
    sys.exit(0)

# 1. Add headers needed for pm_suspend_target_state and GT_CORE_STATUS/RC_* regs
inc_target = '#include "xe_gt_idle.h"'
inc_add = (
    '#include <linux/delay.h>\n'
    '#include <linux/suspend.h>\n'
    '#include "regs/xe_gt_regs.h"\n'
    '#include "xe_gt_idle.h"'
)
assert inc_target in src, "xe_gt_idle.h include not found"
src = src.replace(inc_target, inc_add, 1)

# 2. In xe_gt_suspend_prepare(), hand RC6 back to host while GuC CT is still alive
prep_target = "\txe_uc_suspend_prepare(&gt->uc);"
prep_new = (
    "\tif (!IS_DGFX(gt_to_xe(gt)) && pm_suspend_target_state == PM_SUSPEND_TO_IDLE)\n"
    "\t\txe_uc_gucrc_disable(&gt->uc);\n\n"
    "\txe_uc_suspend_prepare(&gt->uc);"
)
assert prep_target in src, "xe_uc_suspend_prepare not found"
src = src.replace(prep_target, prep_new, 1)

# 3. In xe_gt_suspend(), preserve PG and park GT directly into RC6 (0 ms to GT_C6)
susp_target = (
    "\txe_gt_idle_disable_pg(gt);\n\n"
    "\txe_gt_disable_host_l2_vram(gt);\n\n"
    "\txe_force_wake_put(gt_to_fw(gt), fw_ref);"
)
susp_new = (
    "\tif (!IS_DGFX(gt_to_xe(gt)) && pm_suspend_target_state == PM_SUSPEND_TO_IDLE) {\n"
    "\t\tu32 pg_en = xe_mmio_read32(&gt->mmio, POWERGATE_ENABLE);\n"
    "\t\tu32 core_st = 0;\n"
    "\t\tstruct xe_hw_engine *hwe;\n"
    "\t\tenum xe_hw_engine_id id;\n"
    "\t\tint poll;\n\n"
    "\t\t/* Program host RC6 thresholds + i915 intel_rc6_park() (0 ms to GT_C6) */\n"
    "\t\txe_mmio_write32(&gt->mmio, XE_REG(0xa09c), (54 << 16) | 85);\n"
    "\t\txe_mmio_write32(&gt->mmio, XE_REG(0xa0a0), 150);\n"
    "\t\txe_mmio_write32(&gt->mmio, XE_REG(0xa0a8), 125000);\n"
    "\t\txe_mmio_write32(&gt->mmio, RC_IDLE_HYSTERSIS, 25);\n"
    "\t\tfor_each_hw_engine(hwe, gt, id)\n"
    "\t\t\txe_mmio_write32(&gt->mmio, XE_REG(hwe->mmio_base + 0x54), 10);\n"
    "\t\txe_mmio_write32(&gt->mmio, XE_REG(0xc3e4), 0xA);\n"
    "\t\txe_mmio_write32(&gt->mmio, XE_REG(0xa0b0), 0);\n"
    "\t\txe_mmio_write32(&gt->mmio, XE_REG(0xa0b8), 50000);\n"
    "\t\txe_mmio_write32(&gt->mmio, RC_CONTROL, RC_CTL_RC6_ENABLE);\n"
    "\t\txe_mmio_write32(&gt->mmio, RC_STATE, 0x4 << 16);\n"
    "\t\t(void)xe_mmio_read32(&gt->mmio, RC_CONTROL);\n\n"
    "\t\txe_gt_disable_host_l2_vram(gt);\n"
    "\t\txe_force_wake_put(gt_to_fw(gt), fw_ref);\n\n"
    "\t\tfor (poll = 0; poll < 40; poll++) {\n"
    "\t\t\tcore_st = xe_mmio_read32(&gt->mmio, GT_CORE_STATUS);\n"
    "\t\t\tif (REG_FIELD_GET(RCN_MASK, core_st) == GT_C6)\n"
    "\t\t\t\tbreak;\n"
    "\t\t\tudelay(500);\n"
    "\t\t}\n"
    "\t\txe_gt_info(gt, \"s2idle: host-RC6 PG=0x%x GT_CORE_STATUS=0x%x rcn=%lu (polls=%d)\\n\",\n"
    "\t\t\t   pg_en, core_st, (unsigned long)REG_FIELD_GET(RCN_MASK, core_st), poll);\n"
    "\t\treturn 0;\n"
    "\t}\n\n"
    "\txe_gt_idle_disable_pg(gt);\n\n"
    "\txe_gt_disable_host_l2_vram(gt);\n\n"
    "\txe_force_wake_put(gt_to_fw(gt), fw_ref);"
)
assert susp_target in src, "xe_gt_idle_disable_pg block not found"
src = src.replace(susp_target, susp_new, 1)

open(path, "w").write(src)
print("xe_tgl_s2idle_rc6: patched", path)
