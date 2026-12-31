import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PrivateSnapshotTest(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        (self.root / "bin").mkdir()
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        for name in ("bin/packages.py", "bin/private-snapshot.py", "package-tools.el"):
            shutil.copyfile(ROOT / name, self.root / name)
        self.review = self.root / "review.json"

    def command(self, *args, succeeds=True):
        result = subprocess.run(
            [sys.executable, self.root / "bin/private-snapshot.py", *args],
            capture_output=True, text=True,
        )
        self.assertEqual(succeeds, result.returncode == 0, result.stderr)
        return (result.stdout if succeeds else result.stderr).strip()

    def artifact(self, name="example", version="1.0", *, kind="single", payload="initial"):
        root = f"{name}-{version}"
        if kind == "single":
            path = self.inputs / (root + ".el")
            path.write_text(f';;; {name}.el --- Test package\n'
                            f';; Version: {version}\n'
                            ';; Package-Requires: ((emacs "29.1"))\n'
                            f';;; Commentary:\n;; {payload}\n;;; Code:\n'
                            '(error "Package code must not execute while building the index")\n'
                            f';;; {name}.el ends here\n')
        else:
            path = self.inputs / (root + ".tar")
            with tarfile.open(path, "w") as archive:
                body = f'(define-package "{name}" "{version}" "{payload}" \'((emacs "29.1")))'.encode()
                member = tarfile.TarInfo(f"{root}/{name}-pkg.el")
                member.size = len(body)
                archive.addfile(member, io.BytesIO(body))
        package = {"name": name, "version": version, "kind": kind,
                   "dependencies": {"emacs": "29.1"},
                   "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                   "source": {"archive": "first-party", "upstream": "https://example.test/project",
                              "commit": "a" * 40}}
        return path, package

    def build(self, packages, *args, name="trial", succeeds=True):
        self.review.write_text(json.dumps({"packages": packages}))
        return self.command("build", "--name", name, "--review", self.review, "--artifacts",
                            self.inputs, *args, succeeds=succeeds)

    def verify(self, name, digest, succeeds=True):
        return self.command("verify", "--name", name, "--digest", digest, succeeds=succeeds)

    def snapshot(self, name="trial"):
        return self.root / ".private-snapshots" / name

    def test_build_is_deterministic_for_tar_and_single_artifacts(self):
        _, single = self.artifact()
        _, tar = self.artifact("other", kind="tar")
        tar["source"] = {"archive": "melpa-snapshot", "commit": "b" * 40,
                         "recipe_commit": "c" * 40, "upstream": "https://example.test/other",
                         "reason": "No compatible stable release"}
        digest = self.build([tar, single])
        self.verify("trial", digest)
        second = self.build([single, tar], "--previous", "trial", "--previous-digest", digest,
                            name="second")
        self.assertEqual(digest, second)
        expected = {"archive-contents", "manifest.json", "other-1.0.tar", "example-1.0.el"}
        self.assertEqual(expected, {path.name for path in self.snapshot().iterdir()})
        self.assertIn('(example . [(1 0) ((emacs (29 1))) "example" single])',
                      (self.snapshot() / "archive-contents").read_text())

    def test_verify_rejects_bad_pin_tampering_missing_extra_and_linked_files(self):
        artifact, package = self.artifact()
        digest = self.build([package])
        path = self.snapshot()
        self.assertIn("independent pin", self.verify("trial", "0" * 64, succeeds=False))
        for file in ("archive-contents", "manifest.json", artifact.name):
            with self.subTest(file=file):
                entry = path / file
                original = entry.read_bytes()
                entry.write_bytes(original + b"bad")
                self.verify("trial", digest, succeeds=False)
                entry.write_bytes(original)
        entry = path / artifact.name
        entry.unlink()
        self.assertIn("missing or extra", self.verify("trial", digest, succeeds=False))
        entry.symlink_to(artifact)
        self.verify("trial", digest, succeeds=False)
        entry.unlink()
        shutil.copyfile(artifact, entry)
        (path / "extra").write_text("extra")
        self.assertIn("missing or extra", self.verify("trial", digest, succeeds=False))

    def test_build_rejects_wrong_descriptor_bad_provenance_and_input_links(self):
        path, package = self.artifact()
        package["dependencies"] = {"emacs": "28.1"}
        self.assertIn("differs from package descriptor", self.build([package], succeeds=False))
        package["dependencies"] = {"emacs": "29.1"}
        package["source"]["commit"] = "main"
        self.assertIn("source commit", self.build([package], succeeds=False))
        package["source"]["commit"] = "a" * 40
        self.assertIn("snapshot name", self.build([package], name="../docs", succeeds=False))
        renamed = path.rename(path.with_suffix(".original"))
        path.symlink_to(renamed)
        self.build([package], succeeds=False)
        self.assertFalse(self.snapshot().exists())

    def test_tar_rejects_traversal_and_links(self):
        for name, kind in (("example-1.0/../escape", tarfile.REGTYPE),
                           ("example-1.0/link", tarfile.SYMTYPE)):
            with self.subTest(name=name):
                path, package = self.artifact(kind="tar")
                with tarfile.open(path, "a") as archive:
                    member = tarfile.TarInfo(name)
                    member.type = kind
                    if kind == tarfile.SYMTYPE:
                        member.linkname = "/outside"
                    archive.addfile(member)
                package["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertIn("unsafe tar member", self.build([package], succeeds=False))

    def test_subsequent_build_requires_pin_and_rejects_same_version_replacement(self):
        _, package = self.artifact()
        digest = self.build([package])
        _, changed = self.artifact(payload="changed")
        self.assertIn("require the previous", self.build([changed], name="second", succeeds=False))
        self.assertIn("independent pin", self.build(
            [changed], "--previous", "trial", "--previous-digest", "0" * 64,
            name="second", succeeds=False))
        self.assertIn("same-version artifact replacement", self.build(
            [changed], "--previous", "trial", "--previous-digest", digest,
            name="second", succeeds=False))
        self.assertFalse(self.snapshot("second").exists())

    def test_subsequent_build_rejects_version_alias_with_repeated_zeroes(self):
        _, package = self.artifact(version="1")
        digest = self.build([package])
        _, changed = self.artifact(version="1.0.0", payload="changed")
        self.assertIn("same-version artifact replacement", self.build(
            [changed], "--previous", "trial", "--previous-digest", digest,
            name="second", succeeds=False))

    @unittest.skipUnless(shutil.which("gpg") and shutil.which("gpgv"), "requires GnuPG")
    def test_signed_build_requires_genuine_signature_and_pinned_signer(self):
        artifact, package = self.artifact()
        home = self.root / "test-gpg"
        home.mkdir(mode=0o700)

        def gpg(*args):
            return subprocess.run(
                ["gpg", "--homedir", home, "--batch", "--pinentry-mode", "loopback",
                 "--passphrase", "", *args], check=True, capture_output=True,
                env={**os.environ, "LC_ALL": "C"},
            ).stdout

        gpg("--quick-generate-key", "Fixture <fixture@example.test>", "ed25519", "sign", "1d")
        keys = gpg("--with-colons", "--list-keys").decode().splitlines()
        signer = next(line.split(":")[9] for line in keys if line.startswith("fpr:"))
        keyring = self.root / "fixture.gpg"
        keyring.write_bytes(gpg("--export", signer))
        signature = artifact.with_suffix(".el.sig")
        signature.write_bytes(gpg("--detach-sign", "--output", "-", artifact))
        package["source"].update(archive="nongnu", signer="0" * 40)
        del package["source"]["commit"]
        self.assertIn("pinned signer", self.build([package], "--keyring", keyring, succeeds=False))
        package["source"]["signer"] = signer
        authentic = signature.read_bytes()
        signature.write_bytes(b"bogus signature")
        self.assertIn("pinned signer", self.build([package], "--keyring", keyring, succeeds=False))
        signature.write_bytes(authentic)
        self.verify("trial", self.build([package], "--keyring", keyring))
