#!/usr/bin/env python3
"""Apply the LE Coded quirk to HCI user channels in a gbOS kernel tree."""
import hashlib
import sys
from pathlib import Path


def replace_once(source, old, new, label):
    if source.count(new) == 1 and old not in source:
        return source
    if source.count(old) != 1 or new in source:
        sys.exit(f"Unexpected {label} anchor in hci_sock.c")
    return source.replace(old, new)


RX_OLD = """\t\t\t/* Put type byte before the data */
\t\t\tmemcpy(skb_push(skb_copy, 1), &hci_skb_pkt_type(skb), 1);
\t\t}

\t\tnskb = skb_clone(skb_copy, GFP_ATOMIC);"""

RX_NEW = """\t\t\t/* Put type byte before the data */
\t\t\tmemcpy(skb_push(skb_copy, 1), &hci_skb_pkt_type(skb), 1);

\t\t\t/* gbOS: Hide broken LE Coded PHY feature from HCI_CHANNEL_USER
\t\t\t * (e.g. Android Fluoride on Intel AX201/AX200/9560/9260).
\t\t\t */
\t\t\tif (hci_test_quirk(hdev, HCI_QUIRK_BROKEN_LE_CODED) &&
\t\t\t    hci_dev_test_flag(hdev, HCI_USER_CHANNEL) &&
\t\t\t    hci_skb_pkt_type(skb) == HCI_EVENT_PKT &&
\t\t\t    skb_copy->len >= 15 && !skb_is_nonlinear(skb_copy)) {
\t\t\t\tu8 *d = skb_copy->data;

\t\t\t\tif (d[1] == HCI_EV_CMD_COMPLETE &&
\t\t\t\t    d[2] >= 12 &&
\t\t\t\t    get_unaligned_le16(&d[4]) == HCI_OP_LE_READ_LOCAL_FEATURES &&
\t\t\t\t    d[6] == 0 && (d[8] & HCI_LE_PHY_CODED)) {
\t\t\t\t\td[8] &= ~HCI_LE_PHY_CODED;
\t\t\t\t\tbt_dev_info(hdev,
\t\t\t\t\t\t    "gbos: masking broken LE Coded PHY for HCI_CHANNEL_USER");
\t\t\t\t}
\t\t\t}
\t\t}

\t\tnskb = skb_clone(skb_copy, GFP_ATOMIC);"""

TX_OLD = """\t\t    hci_skb_pkt_type(skb) != HCI_DRV_PKT) {
\t\t\terr = -EINVAL;
\t\t\tgoto drop;
\t\t}

\t\tskb_queue_tail(&hdev->raw_q, skb);
\t\tqueue_work(hdev->workqueue, &hdev->tx_work);"""

TX_NEW = """\t\t    hci_skb_pkt_type(skb) != HCI_DRV_PKT) {
\t\t\terr = -EINVAL;
\t\t\tgoto drop;
\t\t}

\t\t/* gbOS: Strip broken LE Coded PHY from HCI_CHANNEL_USER commands
\t\t * (Android LeScanningManagerImpl still sends 0x2041 with scanning_phys=0x05
\t\t * even when 0x2003 has LE Coded PHY cleared).
\t\t */
\t\tif (hci_test_quirk(hdev, HCI_QUIRK_BROKEN_LE_CODED) &&
\t\t    hci_skb_pkt_type(skb) == HCI_COMMAND_PKT &&
\t\t    skb->len >= 6 && !skb_is_nonlinear(skb)) {
\t\t\tu8 *d = skb->data;
\t\t\tu16 opcode = get_unaligned_le16(d);

\t\t\tif (opcode == HCI_OP_LE_SET_EXT_SCAN_PARAMS &&
\t\t\t    d[2] + 3 == skb->len) {
\t\t\t\tif (d[5] == 0x05 && d[2] == 13) {
\t\t\t\t\td[5] = 0x01;
\t\t\t\t\td[2] = 8;
\t\t\t\t\tskb_trim(skb, 11);
\t\t\t\t} else if (d[5] == 0x04 && d[2] == 8) {
\t\t\t\t\terr = -EOPNOTSUPP;
\t\t\t\t\tgoto drop;
\t\t\t\t}
\t\t\t} else if (opcode == HCI_OP_LE_EXT_CREATE_CONN &&
\t\t\t\t   skb->len >= 13 && d[2] + 3 == skb->len &&
\t\t\t\t   (d[12] & 0x04)) {
\t\t\t\tif ((d[12] & ~0x07) ||
\t\t\t\t    d[2] != 10 + 16 * hweight8(d[12])) {
\t\t\t\t\terr = -EINVAL;
\t\t\t\t\tgoto drop;
\t\t\t\t}
\t\t\t\tif (d[12] & 0x03) {
\t\t\t\t\td[12] &= ~0x04;
\t\t\t\t\td[2] -= 16;
\t\t\t\t\tskb_trim(skb, skb->len - 16);
\t\t\t\t} else {
\t\t\t\t\terr = -EOPNOTSUPP;
\t\t\t\t\tgoto drop;
\t\t\t\t}
\t\t\t}
\t\t}

\t\tskb_queue_tail(&hdev->raw_q, skb);
\t\tqueue_work(hdev->workqueue, &hdev->tx_work);"""

LEGACY_DIGEST = "4adae9d082aa3dad91121ee543cb35384c85f301d43335e43772e0d75075ffda"


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "/build/src")
    path = root / "net/bluetooth/hci_sock.c"
    original = path.read_text()
    source = replace_once(original, RX_OLD, RX_NEW, "LE features")

    # Existing gbOS build volumes may contain the original fallback to 1M.
    # Upgrade only the exact old block. Never overwrite a downstream variant.
    if "/* gbOS: Strip broken LE Coded PHY" in source and TX_NEW not in source:
        start = source.index(TX_OLD.splitlines()[0], source.index("int hci_sock_sendmsg("))
        end = source.index(TX_OLD.splitlines()[-1], start) + len(TX_OLD.splitlines()[-1])
        block = source[start:end]
        if hashlib.sha256(block.encode()).hexdigest() != LEGACY_DIGEST:
            sys.exit("Unknown LE Coded command filter in hci_sock.c")
        source = source[:start] + TX_OLD + source[end:]
    source = replace_once(source, TX_OLD, TX_NEW, "user commands")
    if source != original:
        path.write_text(source)


if __name__ == "__main__":
    main()
