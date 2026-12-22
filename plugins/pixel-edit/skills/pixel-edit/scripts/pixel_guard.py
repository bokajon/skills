"""Freeze a local edit boundary, composite a candidate, or audit a saved PNG."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import warnings

try:
    from PIL import Image, ImageChops
except ImportError:
    sys.exit("Pillow required. No pixels checked.")

warnings.simplefilter("error", Image.DecompressionBombWarning)


def read(path, role):
    raw = path.read_bytes()
    with Image.open(io.BytesIO(raw), formats=("PNG", "JPEG")) as img:
        if img.format == "PNG" and raw[24] != 8:
            raise ValueError(f"{role}: expected 8 bits per channel")
        if getattr(img, "is_animated", False) or img.getexif().get(274, 1) != 1:
            raise ValueError(f"{role}: animated or rotated input")
        if role == "mask":
            if img.format != "PNG" or img.mode != "L" or "transparency" in img.info:
                raise ValueError("use a grayscale L PNG mask without transparency")
        elif img.mode not in ("RGB", "RGBA"):
            raise ValueError(f"{role}: expected RGB or RGBA")
        elif role == "result" and (img.format != "PNG" or img.mode != "RGBA"):
            raise ValueError("result must be RGBA PNG")
        pixels = img.copy() if role == "mask" else img.convert("RGBA")
    return pixels, hashlib.sha256(raw).hexdigest()


def same_size(base, image):
    if image.size != base.size:
        raise ValueError(f"expected {base.size}, got {image.size}. No resizing allowed")


def changed(left, right):
    # Compare each channel, including RGB under zero alpha.
    diff = ImageChops.difference(left, right)
    maximum = diff.getchannel(0)
    for channel in (1, 2, 3):
        maximum = ImageChops.lighter(maximum, diff.getchannel(channel))
    return maximum.point([0] + [255] * 255)


def count(bits):
    return bits.histogram()[255]


def run(args):
    base, base_id = read(args.base, "base")
    mask, mask_id = read(args.mask, "mask")
    same_size(base, mask)
    allowed = mask.point([0] + [255] * 255)
    area = count(allowed)
    if not 0 < area < base.width * base.height:
        raise ValueError("refusing empty or full-canvas mask")
    lock = dict(base_sha256=base_id, mask_sha256=mask_id,
                size=list(base.size), allowed_pixels=area)
    if args.action == "freeze":
        with args.lock.open("x", encoding="utf-8") as file:
            json.dump(lock, file, indent=2)
        return dict(status="FROZEN", **lock)
    if json.loads(args.lock.read_text(encoding="utf-8")) != lock:
        raise ValueError("original, mask or lock changed since freeze")
    profile = base.info.get("icc_profile")
    target = args.output
    if args.action == "apply":
        candidate, _ = read(args.candidate, "candidate")
        same_size(base, candidate)
        if candidate.info.get("icc_profile") not in (None, profile):
            raise ValueError("candidate ICC profile differs from original")
        if target.suffix.lower() != ".png":
            raise ValueError("use a new .png output path")
        result = Image.composite(candidate, base, mask)
        if not count(changed(base, result)):
            raise ValueError("no effective edit inside mask")
        result.info.clear()
        with target.open("xb") as file:
            result.save(file, format="PNG", icc_profile=profile)
        del candidate, result
    saved, digest = read(target, "result")
    same_size(base, saved)
    if saved.info.get("icc_profile") != profile:
        raise ValueError("saved ICC profile differs from original")
    differences = changed(base, saved)
    inside = count(ImageChops.multiply(differences, allowed))
    outside = count(differences) - inside
    return dict(status="PASS" if inside and not outside else "FAIL",
                changed_inside=inside, changed_outside=outside,
                output_sha256=digest, **lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "apply", "verify"):
        command = modes.add_parser(action)
        for arg in ("base", "mask", "lock"):
            command.add_argument(arg, type=Path)
        if action == "apply":
            command.add_argument("candidate", type=Path)
        if action != "freeze":
            command.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        report = run(args)
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as error:
        print(json.dumps(dict(status="ERROR", reason=str(error))))
        return 2
    print(json.dumps(report))
    return int(report["status"] == "FAIL")


if __name__ == "__main__":
    sys.exit(main())
