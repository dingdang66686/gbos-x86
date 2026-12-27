"""Offline update contract. No device files, signing keys or network access."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import release as r


class RoundTrip(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.a, self.b, self.pair = [self.root / name for name in ("a", "b", "pair")]
        for rev, folder in enumerate((self.a, self.b), start=1):
            for name in r.REQUIRED | {r.CFG} | (r.FACE if rev == 1 else set()):
                path = folder / "gbos" / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_text(f"{name}-{rev}" if name in ("hook.sh", r.CFG) else name)
            r.seal(folder, rev)
        (self.a / "gbos" / r.CFG).write_text("local override")
        r.make_delta(self.a, self.b, self.pair)
        self.zip = self.pair / "upgrade.zip"
        self.out = self.root / "out"

    def test_restore_deletions_and_local_settings(self):
        with zipfile.ZipFile(self.zip) as z:
            self.assertEqual(z.namelist(), ["delta.json", "hook.sh"])
            self.assertNotIn(b"local override", z.read("delta.json"))
        r.apply(self.a, self.zip, self.out, "upgrade", r.digest(self.zip))
        self.assertFalse((self.out / "gbos/face").exists())
        self.assertEqual(r.verify(self.out), r.verify(self.b))
        back = self.pair / "rollback.zip"
        restored = self.root / "restored"
        r.apply(self.out, back, restored, "rollback", r.digest(back))
        self.assertEqual(r.inventory(restored / "gbos"), r.inventory(self.a / "gbos"))

    def test_reject_wrong_source_direction_digest_and_drift(self):
        sha = r.digest(self.zip)
        for args in [(self.b, "upgrade", sha), (self.a, "rollback", sha), (self.a, "upgrade", "0"*64)]:
            with self.assertRaises(ValueError):
                r.apply(args[0], self.zip, self.out, *args[1:])
        with self.assertRaises(ValueError):
            r.make_delta(self.b, self.a, self.out)
        (self.a / "gbos/hook.sh").write_text("local change")
        with self.assertRaisesRegex(ValueError, "drifted"):
            r.apply(self.a, self.zip, self.out, "upgrade", sha)
        self.assertFalse(self.out.exists())

    def test_no_partial_result(self):
        with zipfile.ZipFile(self.zip) as z:
            meta = json.loads(z.read("delta.json"))
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("delta.json", r.encode(meta))
            z.writestr("hook.sh", "wrong data")
        with self.assertRaisesRegex(ValueError, "drifted"):
            r.apply(self.a, self.zip, self.out, "upgrade", r.digest(self.zip))
        self.assertFalse(self.out.exists())
        r.verify(self.a)

    def test_scope(self):
        for name in ["gbos.cfg", "super.img", "update/key", r.MODULES+"../other", "face/yunet.onnx"]:
            m = r.verify(self.b)
            m["files"][name] = "0"*64
            with self.assertRaises(ValueError):
                r.validate(m)
        m = r.verify(self.b)
        m["target"]["build"] += 1
        with self.assertRaises(ValueError):
            r.validate(m)
        (self.b / "gbos/extra").symlink_to("gbos.cfg")
        with self.assertRaises(ValueError):
            r.verify(self.b)


if __name__ == "__main__":
    unittest.main()
