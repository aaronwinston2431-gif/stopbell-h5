"""Offline release check for the embedded UMD files and optional FastAPI lock."""

from __future__ import annotations

import argparse
import base64
from email import message_from_bytes
import hashlib
import importlib.metadata as installed
import io
import json
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs/build"
ALLOWED = {"MIT", "BSD-3-Clause", "BSD-2-Clause", "Apache-2.0", "PostgreSQL"}
EXCEPTION = ("typing-extensions", "4.16.0", "PSF-2.0")
TRUSTED_NPM = {
    "react": "sha512-wS+hAgJShR0KhEvPJArfuPVN1+Hz1t0Y6n5jLrGQbkb4urgPE/0Rve+1kMB1v/oWgHgm4WIcV+i7F2pTVj+2iQ==",
    "react-dom": "sha512-5m4nQKp+rZRb09LNH59GM4BxTh9251/ylbKIbpe7TpGxfJ+9kv6BLkLBXIjjspbgbnIBNqlI23tRnTWT0snUIw==",
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def payload(raw, spec, name):
    require(len(raw) == spec["bytes"], f"size: {name}")
    require(hashlib.sha256(raw).hexdigest() == spec["sha256"], f"sha256: {name}")


def frontend(records, npm):
    require(sorted(x["name"] for x in records) == sorted(TRUSTED_NPM), "UMD list")
    expected = set()
    for item in records:
        name = item["name"]
        require(item["version"] == "18.3.1" and item["license"] == "MIT", name)
        require(item["integrity"] == TRUSTED_NPM[name], name + " integrity")
        filename = name + "-18.3.1.tgz"
        require(item["url"] == f"https://registry.npmjs.org/{name}/-/{filename}", filename)
        paths = {
            "web/vendor/" + name + ".LICENSE.txt": "package/LICENSE",
            "web/vendor/" + name + ".production.min.js": "package/umd/" + name + ".production.min.js",
        }
        require(set(item["members"]) == set(paths), name + " paths")
        for path, member in paths.items():
            spec = item["members"][path]
            require(spec["member"] == member, path)
            path_object = ROOT / path
            require(path_object.is_file() and not path_object.is_symlink(), path)
            payload(path_object.read_bytes(), spec, path)
            expected.add(path_object.name)
        if npm:
            blob = (npm / filename).read_bytes()
            integrity = "sha512-" + base64.b64encode(hashlib.sha512(blob).digest()).decode("ascii")
            require(integrity == TRUSTED_NPM[name], name + " npm sha512")
            with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as archive:
                for path, member in paths.items():
                    entry = archive.getmember(member)
                    require(entry.isfile(), member)
                    require(archive.extractfile(entry).read() == (ROOT / path).read_bytes(), member)
    actual = {p.name for p in (ROOT / "web/vendor").iterdir()}
    require(actual == expected, "incorrect or extra vendor files")
    print("PASS  UMD 18.3.1 + two local MIT notices (4 files)")
    if npm:
        print("PASS  npm SRI SHA-512 and original archive members (2 packages)")


def license_of(meta):
    return meta.get("License-Expression") or meta.get("License")


def normalize(name):
    return re.sub(r"[-_.]+", "-", name.lower())


def inspect_archive(directory, spec, item):
    fn = spec["filename"]
    path = directory / fn
    require(path.is_file() and not path.is_symlink(), fn)
    payload(path.read_bytes(), spec, fn)
    with ZipFile(path) as wheel:
        require(wheel.testzip() is None, fn + " CRC")
        names = wheel.namelist()
        require(not any(p.endswith(".pth") for p in names), fn + " unexpected .pth")
        metadata, = [p for p in names if p.endswith(".dist-info/METADATA")]
        meta = message_from_bytes(wheel.read(metadata))
        require(normalize(meta["Name"]) == item["name"], fn + " distribution")
        require(meta["Version"] == item["version"], fn + " version")
        require(license_of(meta) == item["license"], fn + " license")
        require(all(p in names and wheel.read(p) for p in spec["notices"]), fn + " notices")
        actual = [dep.replace("'", '"') for dep in meta.get_all("Requires-Dist", []) if "extra" not in dep]
        expected = [dep.replace("'", '"') for dep in item["declared_dependencies"]]
        require(actual == expected, fn + " runtime dependencies")


def inspect_install(item):
    dist = installed.distribution(item["name"])
    require(dist.version == item["version"], item["name"] + " installed version")
    require(license_of(dist.metadata) == item["license"], item["name"] + " installed license")
    for notice in item["wheels"][0]["notices"]:
        require(dist.locate_file(notice).is_file(), item["name"] + " local license file")


def check_pins(records, cache, active):
    pins = {}
    names = set()
    exceptions = []
    direct_users = set()
    for item in records:
        name, version, license_id = item["name"], item["version"], item["license"]
        require(re.fullmatch("[a-z0-9-]+", name) and re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version), name)
        require(item["registry"] == f"https://pypi.org/pypi/{name}/{version}/json", name + " registry")
        require(name not in pins, "duplicate package")
        if license_id not in ALLOWED:
            exceptions.append((name, version, license_id))
        for dep in item["declared_dependencies"]:
            if dep.startswith(("typing_extensions", "typing-extensions")):
                direct_users.add(name)
        hashes = []
        for spec in item["wheels"]:
            fn = spec["filename"]
            require(fn not in names and re.fullmatch(r"[\w.-]+\.whl", fn), "wheel path")
            require(fn.startswith(name.replace("-", "_") + "-" + version + "-"), fn + " prefix")
            require(re.fullmatch("[a-f0-9]{64}", spec["sha256"]) and bool(spec["notices"]), fn)
            hashes.append("--hash=sha256:" + spec["sha256"])
            names.add(fn)
            if cache:
                inspect_archive(cache, spec, item)
        pins[name] = name + "==" + version + " " + " ".join(hashes)
        if active:
            inspect_install(item)
    require(len(pins) == 14 and len(names) == 16, "wheel inventory")
    require(exceptions == [EXCEPTION], "license inventory changed")
    require(len(direct_users) == 7 and {"fastapi", "pydantic"} <= direct_users, "PSF-2.0 dependency graph")
    text = (ROOT / "requirements.txt").read_text(encoding="utf-8").replace("\\\n", " ")
    actual = [" ".join(x.split()) for x in text.splitlines() if x.strip() and not x.startswith("#")]
    wanted = ["--only-binary :all:", "--require-hashes", *pins.values()]
    require(actual == wanted, "requirements.txt pins, switches or wheel hashes")
    print("PASS  14 locked Python distributions, 16 wheel hashes, no source builds")
    if cache:
        print("PASS  16 local wheel archives, compiled-platform tags as recorded, METADATA and LICENSE")
    if active:
        print("PASS  14 installed versions, declared licenses and local notices")
    print("REVIEW  FastAPI option needs PSF-2.0 approval for typing-extensions 4.16.0")
    print("        direct dependents: " + ", ".join(sorted(direct_users)))


def build_plan():
    """Check deployment invariants without claiming to run a YAML or Docker parser."""
    base = json.loads((DOCS / "base-image.json").read_bytes())
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    require(re.fullmatch("sha256:[0-9a-f]{64}", base["index"]), "base digest")
    reference = base["reference"] + "@" + base["index"]
    require(reference.startswith("docker.io/library/python:3.12.16-slim-bookworm@"), "base source")
    require(f"FROM {reference} AS base" in dockerfile, "pinned base")
    standard, fastapi = dockerfile.split("FROM base AS fastapi")
    require("\nRUN " not in standard and "requirements.txt" not in standard, "demo install")
    for stage in (standard, fastapi):
        for item in ("COPY server/ ./server/", "COPY web/ ./web/", "USER 10001:10001"):
            require(item in stage, item)
    for switch in ("--only-binary=:all:", "--require-hashes", "--index-url https://pypi.org/simple"):
        require(switch in fastapi, switch)
    commands = [json.loads(s[4:]) for s in dockerfile.splitlines() if s.startswith("CMD ")]
    require(commands[0] == ["python", "-B", "-S", "-m", "server.local", "--port", "8765", "--container"],
            "stdlib entry")
    require(commands[1][:5] == ["python", "-B", "-m", "uvicorn", "server.app:app"], "uvicorn entry")
    require("--no-access-log" in commands[1] and "8765" in commands[1], "uvicorn flags")
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    override = (DOCS / "fastapi.compose.yaml").read_text(encoding="utf-8")
    require('      - "127.0.0.1:8765:8765"' in compose, "host binding")
    require("target: demo" in compose and "target: fastapi" in override, "stages")
    probe, = [line.strip()[2:] for line in compose.splitlines() if "import http.client" in line]
    source = json.loads(probe)
    require("127.0.0.1" in source and "/openapi.json" in source, "readiness URL")
    compile(source, "<healthcheck>", "exec")
    print("PASS  static build settings and health command syntax (no Docker execution)")


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--npm", type=Path, help="local cache with both original npm .tgz files")
    cmd.add_argument("--wheels", type=Path, help="local cache with all 16 wheel archives")
    cmd.add_argument("--installed", action="store_true", help="also verify the active FastAPI environment")
    cmd.add_argument("--strict-fastapi", action="store_true", help="exit 2 if the lock exceeds the four licenses")
    args = cmd.parse_args()
    manifest = json.loads((DOCS / "artifacts.json").read_bytes())
    frontend(manifest["umd"], args.npm)
    build_plan()
    check_pins(manifest["python"], args.wheels, args.installed)
    if args.strict_fastapi:
        print("BLOCK  PSF-2.0 is outside the stated application license allowlist")
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, installed.PackageNotFoundError) as error:
        sys.exit(f"FAIL  {error}")

