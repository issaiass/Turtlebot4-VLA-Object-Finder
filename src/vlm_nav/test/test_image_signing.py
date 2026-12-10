"""Plan 27-U.2: a signed manifest of image IDs, verified before start."""
import shutil
import subprocess

import pytest

from vlm_nav import image_signing as signing

pytestmark = pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs OpenSSH's ssh-keygen")
IDS = {"vlm-workshop-ros:local": "sha256:" + "a" * 64, "vlm-workshop-audio:local": "sha256:" + "b" * 64}


def make_key(folder, name="key"):
    path = folder / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(path)], check=True)
    return path


def allow(folder, key, name="allowed_signers"):
    public = key.with_suffix(".pub").read_text().split()
    path = folder / name
    path.write_text(f"{signing.PRINCIPAL} {public[0]} {public[1]}\n")
    return path


def signed(tmp_path, ids=None, key_name="key"):
    key = make_key(tmp_path, key_name)
    manifest = tmp_path / "images.manifest"
    manifest.write_text(signing.build_manifest(ids or IDS, created="2026-12-08T00:00:00Z"))
    return manifest, signing.sign(manifest, key), allow(tmp_path, key)


def test_the_manifest_is_deterministic_and_reads_back():
    text = signing.build_manifest(IDS, created="2026-12-08T00:00:00Z")
    assert text.splitlines()[:2] == ["vlm-images-manifest v1", "created: 2026-12-08T00:00:00Z"]
    assert signing.parse_manifest(text) == IDS


BAD_MANIFESTS = [
    "", "other\ncreated: x\na sha256:1\n", "vlm-images-manifest v1\ncreated: x\nname id\n",
    "vlm-images-manifest v1\ncreated: x\na sha256:1\na sha256:2\n",
]


@pytest.mark.parametrize("text", BAD_MANIFESTS)
def test_a_manifest_that_is_not_exact_is_refused(text):
    with pytest.raises(signing.SigningError):
        signing.parse_manifest(text)


def test_signed_images_that_are_unchanged_may_start(tmp_path):
    manifest, sig, allowed = signed(tmp_path)
    assert signing.verify(manifest, sig, allowed, IDS)[0] == signing.OK


def test_an_image_rebuilt_after_signing_is_refused(tmp_path):
    manifest, sig, allowed = signed(tmp_path)
    code, message = signing.verify(manifest, sig, allowed, {**IDS, "vlm-workshop-ros:local": "sha256:" + "c" * 64})
    assert code == signing.CHANGED and "vlm-workshop-ros:local" in message


def test_an_image_that_is_gone_is_refused(tmp_path):
    manifest, sig, allowed = signed(tmp_path)
    assert signing.verify(manifest, sig, allowed, {"vlm-workshop-ros:local": IDS["vlm-workshop-ros:local"]})[0] \
        == signing.MISSING


def test_an_edited_manifest_fails_the_signature(tmp_path):
    manifest, sig, allowed = signed(tmp_path)
    manifest.write_text(manifest.read_text().replace("a" * 64, "d" * 64))
    forged = {**IDS, "vlm-workshop-ros:local": "sha256:" + "d" * 64}
    assert signing.verify(manifest, sig, allowed, forged)[0] == signing.BAD_SIGNATURE  # matching ids do not help


def test_a_signature_by_another_key_is_refused(tmp_path):
    manifest, sig, _ = signed(tmp_path)
    other = make_key(tmp_path, "other")
    assert signing.verify(manifest, sig, allow(tmp_path, other, "others"), IDS)[0] == signing.BAD_SIGNATURE


def test_a_missing_signature_is_refused(tmp_path):
    manifest, sig, allowed = signed(tmp_path)
    sig.unlink()
    assert signing.verify(manifest, sig, allowed, IDS)[0] == signing.BAD_SIGNATURE


def test_a_signature_for_another_namespace_is_refused(tmp_path):
    key = make_key(tmp_path)
    manifest = tmp_path / "images.manifest"
    manifest.write_text(signing.build_manifest(IDS, created="2026-12-08T00:00:00Z"))
    subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key), "-n", "something-else", str(manifest)],
                   check=True, capture_output=True)
    assert signing.verify(manifest, str(manifest) + ".sig", allow(tmp_path, key), IDS)[0] == signing.BAD_SIGNATURE


def test_with_no_images_there_is_nothing_to_sign():
    with pytest.raises(signing.SigningError):
        signing.build_manifest({})


def test_signing_again_replaces_the_old_signature_without_asking(tmp_path):
    manifest, sig, allowed = signed(tmp_path)
    key = tmp_path / "key"
    ids = {"vlm-workshop-ros:local": "sha256:" + "e" * 64}
    manifest.write_text(signing.build_manifest(ids, created="2026-12-09T00:00:00Z"))
    assert signing.sign(manifest, key) == sig
    assert signing.verify(manifest, sig, allowed, ids)[0] == signing.OK
