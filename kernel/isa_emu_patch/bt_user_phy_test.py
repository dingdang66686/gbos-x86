"""Compile the actual staged HCI snippets with simple packet stand-ins."""
import sys
import subprocess
import tempfile
from pathlib import Path

source = Path(sys.argv[1]).read_text()
rx = source.split('/* gbOS: Hide broken', 1)[1].split('*/', 1)[1].split('\n\t\t}\n\n\t\tnskb =', 1)[0]
tx = source.split('/* gbOS: Strip broken', 1)[1].split('*/', 1)[1].split('skb_queue_tail(', 1)[0]
code = r"""
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
struct packet { unsigned len; u8 data[80]; };
#define hci_test_quirk(d,q) broken
#define hci_dev_test_flag(d,q) user
#define hci_skb_pkt_type(s) type
#define HCI_EVENT_PKT 4
#define HCI_COMMAND_PKT 1
#define HCI_EV_CMD_COMPLETE 14
#define HCI_OP_LE_READ_LOCAL_FEATURES 0x2003
#define HCI_LE_PHY_CODED 8
#define HCI_OP_LE_SET_EXT_SCAN_PARAMS 0x2041
#define HCI_OP_LE_EXT_CREATE_CONN 0x2043
#define bt_dev_info(...) ((void)0)
#define get_unaligned_le16(p) ((p)[0] + 256 * (p)[1])
#define skb_is_nonlinear(s) 0
#define skb_trim(s,n) ((s)->len = (n))
#define hweight8(x) __builtin_popcount(x)
static void receive(struct packet *skb_copy, int broken, int user, int type) {
""" + rx + r"""
}
static int send_cmd(struct packet *skb, int broken, int type) {
    int err;
""" + tx + r"""
    return 0;
drop:
    return err;
}
static void check(int scan, int mask, int bytes, int expected, int trim) {
    int pos = scan ? 5 : 12;
    struct packet p = {bytes+3, {scan ? 0x41 : 0x43, 0x20, bytes}};
    p.data[pos] = mask;
    for (unsigned i = pos+1; i < p.len; ++i) p.data[i] = i;
    struct packet orig = p;
    assert(!send_cmd(&p, 0, 1) && !memcmp(&p, &orig, sizeof p));
    assert(!send_cmd(&p, 1, 2) && !memcmp(&p, &orig, sizeof p));
    assert(send_cmd(&p, 1, 1) == expected);
    if (trim) {
        orig.data[pos] &= ~4;
        orig.data[2] -= trim;
        orig.len -= trim;
    }
    assert(!memcmp(&p, &orig, sizeof p));
}
int main(void) {
    struct packet e = {15, {4,14,12,1,3,32,0,0,255}};
    receive(&e, 1, 0, 4);
    receive(&e, 0, 1, 4);
    assert(e.data[8] == 255);
    receive(&e, 1, 1, 4);
    assert(e.data[8] == 247);
    check(1,1,8,0,0);
    check(1,5,13,0,5);
    check(1,4,8,-EOPNOTSUPP,0);
    for (int mask=1; mask<=7; ++mask)
        check(0,mask,10+16*hweight8(mask),mask==4 ? -EOPNOTSUPP : 0,mask>4 ? 16 : 0);
    check(0,5,26,-EINVAL,0);
    check(0,7,42,-EINVAL,0);
    check(0,13,58,-EINVAL,0);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / "bt-phy"
    subprocess.run(["cc", "-Wall", "-Werror", "-x", "c", "-", "-o", exe],
                   input=code, text=True, check=True)
    subprocess.run([exe], check=True)
print("HCI LE PHY tests passed")
