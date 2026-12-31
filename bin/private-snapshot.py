#!/usr/bin/env python3
"""Build and verify a local ELPA snapshot from reviewed package artifacts."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
from urllib.parse import urlsplit

from packages import ROOT, lisp

PRIVATE = ROOT / ".private-snapshots"
INDEX = "archive-contents"
MANIFEST = "manifest.json"
NAME = re.compile(r"[a-z][a-z0-9+_-]*")
SNAPSHOT = re.compile(r"[a-z0-9][a-z0-9-]*")
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))*")
DIGEST = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
FINGERPRINT = re.compile(r"(?:[0-9A-F]{40}|[0-9A-F]{64})")
SIGNED = {"gnu", "nongnu"}


def match(pattern, value, label):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError(f"invalid {label}")
    return value


def fields(value, expected, label):
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError(f"unexpected fields in {label}")


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(data):
    return json.loads(data, object_pairs_hook=unique_fields)


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def directory(path):
    path = path.absolute()
    for parent in (*reversed(path.parents), path):
        if not stat.S_ISDIR(parent.lstat().st_mode):
            raise ValueError(f"expected a real directory: {parent}")
    return path


@contextmanager
def regular_file(path):
    path = directory(path.parent) / path.name
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"expected a regular file: {path}")
        yield stream


def file_bytes(path):
    with regular_file(path) as stream:
        return stream.read()


def file_digest(path):
    with regular_file(path) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_input(source, destination):
    with regular_file(source) as incoming, destination.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)


def validate_source(source):
    if not isinstance(source, dict):
        raise ValueError("package source must be an object")
    archive = source.get("archive")
    base = {"archive", "upstream"}
    if archive in ("gnu", "nongnu"):
        fields(source, base | {"signer"}, "signed source")
        match(FINGERPRINT, source["signer"], "signer fingerprint")
    elif archive in ("melpa-stable", "melpa-snapshot", "first-party"):
        expected = base | {"commit"}
        if archive != "first-party":
            expected.add("recipe_commit")
        if archive == "melpa-snapshot":
            expected.add("reason")
        fields(source, expected, "unsigned source")
        match(COMMIT, source["commit"], "source commit")
        if "recipe_commit" in source:
            match(COMMIT, source["recipe_commit"], "recipe commit")
        if "reason" in source and (not isinstance(source["reason"], str)
                                   or not source["reason"].strip()):
            raise ValueError("snapshot exception requires a reason")
    else:
        raise ValueError("unknown source archive")
    upstream = source["upstream"]
    if not isinstance(upstream, str) or any(c.isspace() for c in upstream):
        raise ValueError("invalid upstream URL")
    url = urlsplit(upstream)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.query or url.fragment):
        raise ValueError("upstream must be an HTTPS URL without credentials, query, or fragment")


def validate_packages(packages):
    if not isinstance(packages, list) or not packages:
        raise ValueError("expected a non-empty package list")
    names = set()
    for package in packages:
        fields(package, {"name", "version", "kind", "dependencies", "sha256", "source"}, "package")
        name = match(NAME, package["name"], "package name")
        if name in names or name in {"t", "nil", "emacs"}:
            raise ValueError(f"duplicate or reserved package name: {name}")
        names.add(name)
        match(VERSION, package["version"], "package version")
        match(DIGEST, package["sha256"], "package digest")
        if package["kind"] not in ("tar", "single"):
            raise ValueError(f"{name}: expected kind tar or single")
        if not isinstance(package["dependencies"], dict):
            raise ValueError(f"{name}: dependencies must be an object")
        for dependency, minimum in package["dependencies"].items():
            match(NAME, dependency, "dependency name")
            if dependency in {"t", "nil"}:
                raise ValueError(f"reserved dependency name: {dependency}")
            match(VERSION, minimum, "minimum version")
        validate_source(package["source"])
    return sorted(packages, key=lambda package: package["name"])


def package_filename(package):
    extension = "tar" if package["kind"] == "tar" else "el"
    return f"{package['name']}-{package['version']}.{extension}"


def lisp_version(version):
    return "(" + version.replace(".", " ") + ")"


def archive_index(packages):
    lines = ["(1"]
    for package in packages:
        name = package["name"]
        dependencies = " ".join(
            f"({dependency} {lisp_version(minimum)})"
            for dependency, minimum in sorted(package["dependencies"].items())
        )
        lines.append(f' ({name} . [{lisp_version(package["version"])} '
                     f'({dependencies}) "{name}" {package["kind"]}])')
    return ("\n".join(lines) + "\n)\n").encode()


def tar_descriptor(artifact, package):
    prefix = f"{package['name']}-{package['version']}"
    descriptor = f"{prefix}/{package['name']}-pkg.el"
    members = {}
    with regular_file(artifact) as stream, tarfile.open(fileobj=stream, mode="r:") as archive:
        for member in archive:
            parts = member.name.split("/")
            if (parts[0] != prefix or any(part in {"", ".", ".."} for part in parts)
                    or "\\" in member.name or not (member.isdir() or member.isfile())
                    or (len(parts) == 1 and not member.isdir())):
                raise ValueError(f"unsafe tar member: {member.name!r}")
            existing = members.get(member.name)
            if existing and not (existing.isdir() and member.isdir()):
                raise ValueError(f"duplicate tar member: {member.name!r}")
            members[member.name] = member
        for name in members:
            for ancestor in Path(name).parents:
                parent = members.get(ancestor.as_posix())
                if parent and not parent.isdir():
                    raise ValueError(f"tar member has a file ancestor: {name!r}")
        entry = members.get(descriptor)
        if not entry or not entry.isfile():
            raise ValueError(f"missing tar descriptor: {descriptor}")
        with archive.extractfile(entry) as metadata:
            return metadata.read()


def check_descriptor(artifact, package, temporary, emacs):
    metadata_file = artifact
    if package["kind"] == "tar":
        metadata_file = temporary / "descriptor.el"
        metadata_file.write_bytes(tar_descriptor(artifact, package))
    metadata = lisp("inspect", {"file": str(metadata_file), "kind": package["kind"]}, emacs)
    if (metadata["name"] != package["name"] or metadata["version"] != package["version"]
            or sorted(metadata["dependencies"]) != sorted(map(list, package["dependencies"].items()))):
        raise ValueError(f"reviewed metadata differs from package descriptor: {artifact.name}")


def check_signature(artifact, signature, keyring, signer, temporary):
    result = subprocess.run(
        ["gpgv", "--homedir", str(temporary), "--keyring", str(keyring),
         "--status-fd", "1", "--", str(signature), str(artifact)],
        capture_output=True, text=True, stdin=subprocess.DEVNULL,
    )
    if result.returncode == 0:
        good_key = None
        for line in result.stdout.splitlines():
            if not line.startswith("[GNUPG:] "):
                continue
            _, status, *details = line.split()
            if status in {"NEWSIG", "BADSIG", "ERRSIG", "EXPSIG", "EXPKEYSIG", "REVKEYSIG"}:
                good_key = None
            elif status == "GOODSIG":
                good_key = details[0]
            elif status == "VALIDSIG" and good_key and details[0] == signer and signer.endswith(good_key):
                return
    raise ValueError(f"detached signature did not verify with the pinned signer: {artifact.name}")


def snapshot_path(name):
    return PRIVATE / match(SNAPSHOT, name, "snapshot name")


def verify(name, digest):
    match(DIGEST, digest, "pinned manifest digest")
    path = directory(snapshot_path(name))
    data = file_bytes(path / MANIFEST)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("manifest digest does not match the independent pin")
    manifest = read_json(data)
    fields(manifest, {"format", "index_sha256", "packages"}, "manifest")
    if type(manifest["format"]) is not int or manifest["format"] != 1:
        raise ValueError("unsupported manifest format")
    packages = validate_packages(manifest["packages"])
    index = archive_index(packages)
    if hashlib.sha256(index).hexdigest() != manifest["index_sha256"]:
        raise ValueError("manifest index digest disagrees with package metadata")
    expected = {INDEX, MANIFEST, *(package_filename(package) for package in packages)}
    if {entry.name for entry in path.iterdir()} != expected:
        raise ValueError("snapshot has missing or extra files")
    if file_bytes(path / INDEX) != index:
        raise ValueError("archive index differs from the verified manifest")
    for package in packages:
        artifact = path / package_filename(package)
        if file_digest(artifact) != package["sha256"]:
            raise ValueError(f"artifact digest does not match: {artifact.name}")
        if package["kind"] == "tar":
            tar_descriptor(artifact, package)
    return packages


def check_replacements(packages, previous):
    prior = {package["name"]: package for package in previous}
    for package in packages:
        old = prior.get(package["name"])
        if old is None:
            continue
        # package.el compares versions with trailing zero components ignored.
        previous_version = re.sub(r"(?:\.0)+$", "", old["version"])
        candidate_version = re.sub(r"(?:\.0)+$", "", package["version"])
        same = previous_version == candidate_version
        if same and old["sha256"] != package["sha256"]:
            raise ValueError(f"same-version artifact replacement: {package['name']}")


def build(args):
    destination = snapshot_path(args.name)
    review = read_json(file_bytes(args.review))
    fields(review, {"packages"}, "review input")
    packages = validate_packages(review["packages"])
    inputs = directory(args.artifacts)
    if (args.previous is None) != (args.previous_digest is None):
        raise ValueError("provide both the previous snapshot and its pinned digest")
    if args.keyring is None and any(p["source"]["archive"] in SIGNED for p in packages):
        raise ValueError("signed inputs require an explicit keyring")
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    directory(PRIVATE)
    fd = os.open(PRIVATE, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        if os.fstat(fd).st_mode & 0o077:
            raise ValueError("private snapshot directory must have mode 0700")
        if destination.exists() or destination.is_symlink():
            raise ValueError("snapshot already exists")
        if args.previous is not None:
            check_replacements(packages, verify(args.previous, args.previous_digest))
        elif any(SNAPSHOT.fullmatch(path.name) for path in PRIVATE.iterdir()):
            raise ValueError("subsequent snapshots require the previous snapshot and its pin")
        with tempfile.TemporaryDirectory(dir=PRIVATE, prefix=".build-") as work:
            temporary = Path(work)
            staged = temporary / "snapshot"
            staged.mkdir(mode=0o700)
            keyring = temporary / "review-keyring.gpg"
            if args.keyring is not None:
                copy_input(args.keyring, keyring)
            for package in packages:
                artifact = staged / package_filename(package)
                copy_input(inputs / artifact.name, artifact)
                if file_digest(artifact) != package["sha256"]:
                    raise ValueError(f"artifact differs from reviewed digest: {artifact.name}")
                if package["source"]["archive"] in SIGNED:
                    signature = temporary / "package.sig"
                    copy_input(inputs / (artifact.name + ".sig"), signature)
                    check_signature(artifact, signature, keyring, package["source"]["signer"], temporary)
                    signature.unlink()
                check_descriptor(artifact, package, temporary, args.emacs)
            index = archive_index(packages)
            (staged / INDEX).write_bytes(index)
            manifest = json_bytes({"format": 1, "index_sha256": hashlib.sha256(index).hexdigest(),
                                   "packages": packages})
            (staged / MANIFEST).write_bytes(manifest)
            staged.rename(destination)
        return hashlib.sha256(manifest).hexdigest()
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("build")
    create.add_argument("--review", required=True, type=Path)
    create.add_argument("--artifacts", required=True, type=Path)
    create.add_argument("--name", required=True)
    create.add_argument("--keyring", type=Path)
    create.add_argument("--emacs", default="emacs")
    create.add_argument("--previous")
    create.add_argument("--previous-digest")
    check = commands.add_parser("verify")
    check.add_argument("--name", required=True)
    check.add_argument("--digest", required=True)
    args = parser.parse_args()
    try:
        if args.command == "build":
            print(build(args))
        else:
            verify(args.name, args.digest)
            print(f"Verified {args.name}")
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
