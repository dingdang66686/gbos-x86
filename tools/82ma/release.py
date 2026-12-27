#!/usr/bin/env python3
"""Local 82MA payload revisions. Only materialize fresh offline directories."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

TARGET = dict(model="LENOVO-82MA", kernel="6.18.21-gbos-whl", build=68, google=17068098)
MODULES = "modules/lib/modules/" + TARGET["kernel"] + "/"
REQUIRED = {"gbos.cfg.default", "hook.sh", "hwdetect.sh", "sensor_vendor_overlay.sh",
            "display/gbos-82ma-rotation.apk", "display/gbos-82ma-brightness.apk",
            "sensors/android.hardware.sensors@2.1-trogdor-subhal.so",
            "ipu6/camera.tgz", "ipu6/ipu6-camera.sh", MODULES + "updates/intel-ipu6-psys.ko"}
FACE = {"gbos_face", "face/libonnxruntime.so", "face/yunet.onnx", "face/w600k_mbf.onnx"}
CFG = "gbos.cfg"  # Local settings always follow the source, in both directions.


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def identity(record):
    return hashlib.sha256(encode(record)).hexdigest()


def validate(m):
    require(isinstance(m, dict) and set(m) == {"schema", "target", "revision", "files"}
            and m["schema"] == 1 and m["target"] == TARGET, "incompatible package")
    require(type(m["revision"]) is int and m["revision"] > 0, "invalid revision")
    files = m["files"]
    require(isinstance(files, dict) and REQUIRED <= files.keys(), "incomplete payload")
    require(not FACE.intersection(files) or FACE <= files.keys(), "partial face payload")
    require(len({p.lower() for p in files}) == len(files), "case collision")
    for p, sha in files.items():
        require(p in REQUIRED or p in FACE or p.startswith(MODULES), f"unmanaged path: {p}")
        require(all(re.fullmatch(r"[a-zA-Z0-9_@+.-]+", part) and not part.endswith(".")
                    for part in p.split("/")), f"unsafe path: {p}")
        require(isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha), f"bad digest: {p}")


def inventory(base):
    require(base.is_dir() and not base.is_symlink(), "expected plain gbos directory")
    files = {}
    for p in base.rglob("*"):
        require(not p.is_symlink(), f"symlink: {p}")
        if not p.is_dir():
            require(p.is_file(), f"not a file: {p}")
            files[p.relative_to(base).as_posix()] = digest(p)
    return files


def write_index(root, m):
    validate(m)
    (root / "release.json").write_bytes(encode(m))
    entries = {"gbos/" + p: h for p, h in m["files"].items()}
    entries["release.json"] = identity(m)
    (root / "SHA256SUMS").write_text("".join(f"{entries[p]}  {p}\n" for p in sorted(entries)))


def seal(root, rev):
    require(not (root / "release.json").exists(), "already versioned")
    base = root / "gbos"
    files = inventory(base)
    require(CFG in files, "missing local config")
    files.pop(CFG)
    write_index(root, dict(schema=1, target=TARGET, revision=rev, files=files))


def verify(root):
    raw = (root / "release.json").read_bytes()
    m = json.loads(raw)
    validate(m)
    require(raw == encode(m), "noncanonical release.json")
    actual = inventory(root / "gbos")
    require(actual.pop(CFG, None), "missing local config")
    require(actual == m["files"], "managed files have drifted")
    return m


def changes(a, b):
    return sorted(p for p, h in b["files"].items() if h != a["files"].get(p))


def make_delta(src, dst, out):
    a, b = verify(src), verify(dst)
    require(a["revision"] < b["revision"], "revision must increase")
    with tempfile.TemporaryDirectory(dir=out.parent) as work:
        stage = Path(work) / "pair"
        stage.mkdir()
        for direction, old, new, tree in (("upgrade", a, b, dst), ("rollback", b, a, src)):
            paths = changes(old, new)
            meta = dict(direction=direction, base=identity(old), target=new)
            archive = stage / (direction + ".zip")
            with zipfile.ZipFile(archive, "x") as z:
                z.writestr(zipfile.ZipInfo("delta.json"), encode(meta), zipfile.ZIP_DEFLATED)
                for p in paths:
                    with (tree / "gbos" / p).open("rb") as f, z.open(zipfile.ZipInfo(p), "w") as w:
                        shutil.copyfileobj(f, w)
            sha = digest(archive)
            # Replay against the actual source before publishing either direction.
            source = src if direction == "upgrade" else dst
            apply(source, archive, Path(work) / direction, direction, sha)
            with (stage / "SHA256SUMS").open("a") as f:
                f.write(f"{sha}  {archive.name}\n")
            removed = old["files"].keys() - new["files"].keys()
            print(direction, len(paths), "writes,", len(removed), "removals,", archive.stat().st_size, "bytes")
        stage.rename(out)


def apply(src, archive, out, direction, sha):
    require(digest(archive) == sha, "archive digest mismatch")
    old = verify(src)
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory(dir=out.parent) as work:
        meta = json.loads(z.read("delta.json"))
        require(meta["base"] == identity(old) and meta["direction"] == direction,
                "wrong source or direction")
        new = meta["target"]
        validate(new)
        require((new["revision"] - old["revision"]) * (1 if direction == "upgrade" else -1) > 0,
                "revision direction mismatch")
        paths = changes(old, new)
        require(z.namelist() == ["delta.json", *paths], "unexpected delta contents")
        stage = Path(work) / "result"
        base = stage / "gbos"
        base.mkdir(parents=True)
        shutil.copyfile(src / "gbos" / CFG, base / CFG)
        for p in new["files"]:
            dst = base / p
            dst.parent.mkdir(parents=True, exist_ok=True)
            if p in paths:
                with z.open(p) as f, dst.open("xb") as w:
                    shutil.copyfileobj(f, w)
            else:
                shutil.copyfile(src / "gbos" / p, dst)
        write_index(stage, new)
        verify(stage)
        require(digest(base / CFG) == digest(src / "gbos" / CFG), "local config changed")
        stage.rename(out)


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for name in ("seal", "verify", "delta", "upgrade", "rollback"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        if name == "seal":
            cmd.add_argument("revision", type=int)
        elif name != "verify":
            cmd.add_argument("input", type=Path)
            cmd.add_argument("output", type=Path)
            if name != "delta":
                cmd.add_argument("--sha256", required=True)
    args = cli.parse_args()
    if hasattr(args, "output"):
        require(not args.output.exists() and not args.output.is_symlink(), "output must be new")
        for src in (args.source, args.input):
            require(not args.output.resolve().is_relative_to(src.resolve()), "nested output")
    if args.action == "delta":
        make_delta(args.source, args.input, args.output)
        return
    if args.action == "seal":
        seal(args.source, args.revision)
    elif args.action in ("upgrade", "rollback"):
        apply(args.source, args.input, args.output, args.action, args.sha256)
    m = verify(getattr(args, "output", args.source))
    print("82MA revision", m["revision"], identity(m), len(m["files"]), "managed files")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"82MA: {exc}")
