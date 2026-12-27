"""Run the actual patched pre-CSC loop against a recording register sink."""
from pathlib import Path
import subprocess
import sys
import tempfile

color, header = (Path(arg).read_text() for arg in sys.argv[1:])
start = color.index('xelpd_program_plane_pre_csc_lut(')
start = color.index('if (pre_csc_lut) {', start)
end = color.index('} else {', start) + 1
extract = header.index('static inline u32 drm_color_lut32_extract(')
program = """
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define DIV_ROUND_CLOSEST_ULL(n,d) (((n)+(d)/2)/(d))
#define PLANE_PRE_CSC_GAMC_DATA_ENH(p,n,i) 1
#define intel_de_write_dsb(d,b,r,x) do { assert((r)==1 && count<131); out[count++]=(x); } while (0)
""" + header[extract:header.index('\n}', extract)+2] + """
int main(void) {
    struct { u32 green; } samples[128], *pre_csc_lut = samples;
    u32 i, lut_size = 128, out[131];
    const u32 endpoints[] = {0, 0x12345678, 0x80000000, 0xfb6700ff, UINT32_MAX};
    for (unsigned n = 0; n < sizeof(endpoints)/sizeof(*endpoints); n++) {
        unsigned count = 0;
        for (i=0; i<128; i++)
            samples[i].green = (u64)endpoints[n]*i/127;
""" + color[start:end] + """
        assert(count == 131);
        for (i=0; i<count; i++) {
            const u64 x = samples[i<128 ? i : 127].green;
            assert(out[i] == (x*0xffffff + 0x7fffffff)/0xffffffff);
        }
        printf("endpoint %08x -> %06x, %u writes OK\\n", endpoints[n], out[130], count);
    }
}
"""
with tempfile.TemporaryDirectory() as tmp:
    binary = Path(tmp) / 'check'
    subprocess.run(['cc', '-Wall', '-Werror', '-x', 'c', '-', '-o', binary],
                   input=program, text=True, check=True)
    subprocess.run([binary], check=True)
