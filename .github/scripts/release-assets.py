#!/usr/bin/env python3
"""Write SHA256SUMS and attest-subjects.txt for the files a release uploads.

Reads <dist>/artifacts.json from goreleaser and picks the files that end up
on the GitHub release:

* Archive entries (tar.gz, zip, ...)
* Binary entries with extra.Format set. With archives formats: [binary],
  goreleaser lists each raw build output (type Binary, no extra.Format,
  named after the build binary) and the uploaded copy (type Binary,
  extra.Format "binary", named with the archive name_template). Only the
  uploaded copy counts, otherwise plain binary names like cu-api show up
  once per platform and collide.

If neither exists, fall back to the raw Binary entries. Entries are deduped
by path, and two different files with the same upload name is an error.

Used by release.yml and by the dry-run in goreleaser-check.yml so both
check the same thing.

usage: release-assets.py <dist>
"""
import hashlib
import json
import os
import sys


def fail(msg):
    sys.exit(f"release-assets: {msg}")


def extra_format(item):
    extra = item.get("extra")
    if isinstance(extra, dict):
        return extra.get("Format")
    return None


def main():
    if len(sys.argv) != 2:
        fail("usage: release-assets.py <dist>")
    dist = sys.argv[1]
    artifacts_path = os.path.join(dist, "artifacts.json")
    if not os.path.isfile(artifacts_path):
        fail(f"missing {artifacts_path}")

    with open(artifacts_path, encoding="utf-8") as fh:
        artifacts = json.load(fh)

    def kind(item):
        return item.get("type") or ""

    archives = [a for a in artifacts if kind(a) == "Archive" and a.get("path")]
    uploaded_binaries = [
        a for a in artifacts
        if kind(a) == "Binary" and a.get("path") and extra_format(a)
    ]
    chosen = archives + uploaded_binaries
    source = "archives and uploaded binaries"
    if not chosen:
        chosen = [a for a in artifacts if kind(a) == "Binary" and a.get("path")]
        source = "raw binaries (no archives or uploaded binaries found)"
    if not chosen:
        fail("no archive or binary artifacts to checksum")

    dist_abs = os.path.abspath(dist)
    rows = []
    subjects = []
    seen_paths = set()
    names = {}
    for item in chosen:
        path = item.get("path") or ""
        name = item.get("name") or os.path.basename(path)
        # artifacts.json paths are relative to the goreleaser working dir,
        # which is the parent of dist.
        if not os.path.isabs(path):
            path = os.path.join(os.path.dirname(dist_abs), path)
        abs_path = os.path.abspath(path)
        if abs_path in seen_paths:
            continue
        if not os.path.isfile(abs_path):
            fail(f"missing artifact {path or name}")
        rel = os.path.relpath(abs_path, dist_abs).replace("\\", "/")
        if rel.startswith("../") or rel == "..":
            fail(f"artifact {path} is outside {dist}")
        if "/" in name or name in (".", ".."):
            fail(f"bad artifact name {name}")
        if name in names:
            fail(f"duplicate artifact name {name}: {names[name]} and {rel}")
        digest = hashlib.sha256()
        with open(abs_path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        rows.append(f"{digest.hexdigest()}  {name}")
        subjects.append(rel)
        seen_paths.add(abs_path)
        names[name] = rel

    sums_path = os.path.join(dist, "SHA256SUMS")
    with open(sums_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(rows) + "\n")
    subjects.append("SHA256SUMS")
    with open(os.path.join(dist, "attest-subjects.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(subjects) + "\n")
    print(f"wrote {sums_path} ({len(rows)} files from {source})")
    for row in rows:
        print(f"  {row}")


if __name__ == "__main__":
    main()
