"""Sign the container images that were built here, and check the signature before start (plan task 27-U.2).

The images live only in the local Docker store, so there is no registry to sign into. Instead a small manifest lists
each image name with its image ID (the SHA-256 of its configuration), and the manifest is signed with an ed25519 key
using OpenSSH's own `ssh-keygen -Y sign` and `-Y verify` (nothing to install). Verifying checks two things: the
manifest is signed by a key in `allowed_signers`, and every image now in Docker has the ID the manifest names. A
rebuilt image has a new ID, so a build is "unsigned" until the manifest is signed again.

Docker itself does not check this; a wrapper script runs it before `docker compose up`
(scripts/runtime/start_verified.sh). No ROS imports; `ssh-keygen` and `docker` are called as programs.
"""

import argparse
import datetime
import subprocess
import sys
from pathlib import Path

NAMESPACE = "vlm-images"
PRINCIPAL = "release"
HEADER = "vlm-images-manifest v1"
IMAGES = ("vlm-workshop-ros:local", "vlm-workshop-search:local", "vlm-workshop-audio:local")

OK, BAD_SIGNATURE, CHANGED, MISSING = 0, 2, 3, 4


class SigningError(RuntimeError):
    """The manifest could not be made, signed or read."""


def image_ids(names=IMAGES, docker="docker"):
    """{name: image ID} for the images that exist in the local Docker store; a missing image is left out."""
    found = {}
    for name in names:
        done = subprocess.run([docker, "image", "inspect", "-f", "{{.Id}}", name], capture_output=True, text=True)
        if done.returncode == 0 and done.stdout.strip().startswith("sha256:"):
            found[name] = done.stdout.strip()
    return found


def build_manifest(ids, created=None):
    """The text that is signed: a header, the time, and `name id` lines in name order."""
    if not ids:
        raise SigningError("no images to sign")
    stamp = created or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [HEADER, f"created: {stamp}"] + [f"{name} {ids[name]}" for name in sorted(ids)]
    return "\n".join(lines) + "\n"


def parse_manifest(text):
    """{name: image ID} from manifest text; anything that is not the exact format is refused."""
    lines = text.splitlines()
    if len(lines) < 3 or lines[0] != HEADER or not lines[1].startswith("created: "):
        raise SigningError("not a manifest of this project")
    ids = {}
    for line in lines[2:]:
        parts = line.split(" ")
        if len(parts) != 2 or not parts[1].startswith("sha256:") or parts[0] in ids:
            raise SigningError(f"bad manifest line: {line[:60]!r}")
        ids[parts[0]] = parts[1]
    return ids


def _ssh_keygen(args, stdin=None):
    return subprocess.run(["ssh-keygen", *args], input=stdin, capture_output=True, text=True)


def sign(manifest_path, key_path):
    """Write `<manifest>.sig`, an SSH signature made with the private key (an ed25519 key is expected)."""
    old = Path(str(manifest_path) + ".sig")
    old.unlink(missing_ok=True)  # ssh-keygen asks before it overwrites a signature, and nothing can answer it here
    done = _ssh_keygen(["-Y", "sign", "-f", str(key_path), "-n", NAMESPACE, str(manifest_path)])
    if done.returncode != 0:
        raise SigningError("signing failed: " + done.stderr.strip()[:200])
    return Path(str(manifest_path) + ".sig")


def signature_valid(manifest_text, signature_path, allowed_signers):
    """True when the signature over the manifest text was made by a key listed in `allowed_signers`."""
    done = _ssh_keygen(
        ["-Y", "verify", "-f", str(allowed_signers), "-I", PRINCIPAL, "-n", NAMESPACE, "-s", str(signature_path)],
        stdin=manifest_text,
    )
    return done.returncode == 0


def verify(manifest_path, signature_path, allowed_signers, ids):
    """(code, message): OK, or why the images may not be started. `ids` is what Docker has now."""
    try:
        text = Path(manifest_path).read_text(encoding="utf-8")
    except OSError as error:
        return BAD_SIGNATURE, f"cannot read the manifest: {error}"
    if not Path(signature_path).is_file() or not signature_valid(text, signature_path, allowed_signers):
        return BAD_SIGNATURE, "the manifest is not signed by an allowed key"
    try:
        signed = parse_manifest(text)
    except SigningError as error:
        return BAD_SIGNATURE, str(error)
    for name, wanted in sorted(signed.items()):
        if name not in ids:
            return MISSING, f"{name} is not in Docker but the manifest names it"
        if ids[name] != wanted:
            return CHANGED, f"{name} changed since it was signed (now {ids[name][:19]}, signed {wanted[:19]})"
    return OK, f"{len(signed)} images match the signed manifest"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("sign", help="write the manifest of the current images and sign it")
    make.add_argument("--key", required=True, help="private key file (kept outside the repository)")
    make.add_argument("--out", default="release/images.manifest")
    check = commands.add_parser("verify", help="check the signature and the images; exit code 0 means start is allowed")
    check.add_argument("--manifest", default="release/images.manifest")
    check.add_argument("--allowed", default="release/allowed_signers")
    args = parser.parse_args(argv)
    if args.command == "sign":
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_manifest(image_ids()), encoding="utf-8")
        sig = sign(out, args.key)
        print(f"signed {out} -> {sig}")
        return OK
    code, message = verify(args.manifest, args.manifest + ".sig", args.allowed, image_ids())
    print(("OK: " if code == OK else "REFUSED: ") + message, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
