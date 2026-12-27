"""Compare the staged driver's ordered PLL and mode writes to both #68 drivers."""
from hashlib import sha256
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import sys

src = Path(sys.argv[1]).read_text()


def section(begin, end):
    start = src.index(begin)
    return src[start:src.index(end, start)]


# Each entry hashes [address high, address low, data] in original write order.
golden = {
    (5675, 0): "d454029328424f0cfe810ff4a0534ca165d82cda9770efc796570b0e3badae69",
    (5675, 1): "be839ae80d3d1b1ed15726d1a396a1a1cbe6f6720a2fb7f87ad234202440c6be",
    (5678, 0): "bb961d24b5cbb838896a6f879c3252771d34fab818cebc345a202e0762734447",
    (5678, 1): "86c502868b7d8a94bdc3178d96d1db7658f76c61e3b7d61bba4445a56c33ebf5",
}
c = """
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof(*(a)))
#define OV5675_LINK_FREQ_900MBPS 0
#define dev_err_ratelimited(...) ((void)0)
#define dev_err(...) ((void)0)
#define devm_kmemdup(dev, data, n, flags) memcpy(malloc(n), data, n)
#include <errno.h>
"""
c += ''.join(line + '\n' for line in src.splitlines()
             if line.startswith(('#define OV5675_VTS_', '#define OV5675_REG_VTS')))
c += section('struct ov5675_reg {', 'static const char * const ov5675_test_pattern_menu')
c += section('static const struct ov5675_link_freq_config link_freq_configs', 'struct ov5675 {')
c += """
struct ov5675 {
    const struct ov5675_variant *variant;
    const struct ov5675_mode *modes, *cur_mode;
};
static int ov5675_write_reg(struct ov5675 *sensor, u16 addr, int length, u8 value)
{
    assert(length == 1);
    putchar(addr >> 8);
    putchar(addr & 255);
    putchar(value);
    return 0;
}
"""
c += section('static int ov5675_write_reg_list(', 'static int ov5675_update_digital_gain')
c += """
int main(int argc, char **argv)
{
    struct ov5675 sensor = {0}, *ov5675 = &sensor;
    const struct ov5675_reg_list *reg_list;
    int link_freq_index, ret;
    int variant = atoi(argv[1]) == 5678, index = atoi(argv[2]);
    if (variant) sensor.variant = &ov5678_variant;
"""
c += section('ov5675->modes = supported_modes;', 'ret = ov5675_get_hwcfg(')
c += """
    sensor.cur_mode = &sensor.modes[index];
    assert(sensor.cur_mode->vts_def == (variant ? (index ? 1014 : 2000) : 2020));
    assert(sensor.cur_mode->vts_min == sensor.cur_mode->vts_def);
"""
c += section('link_freq_index = ov5675->cur_mode->link_freq_index;', 'ret = __v4l2_ctrl_handler_setup')
c += """
    if (variant) free((void *)sensor.modes);
    return 0;
}
"""
with TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'registers'
    run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', exe], input=c, text=True, check=True)
    for (model, mode), digest in golden.items():
        data = run([exe, str(model), str(mode)], check=True, capture_output=True).stdout
        if sha256(data).hexdigest() != digest:
            sys.exit(f'OV{model} mode {mode}: register sequence changed')
        print(f'OV{model} mode {mode}: {len(data)//3} writes matched')
