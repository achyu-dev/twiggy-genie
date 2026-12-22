#!/usr/bin/env python3
"""Check that a pull request raises the project version by exactly one step and keeps uv.lock in step.

Used by .github/workflows/ci_checks.yml. From a base of MAJOR.MINOR.PATCH, the pull request's version
must be the next patch, the next minor (patch reset to 0) or the next major (minor and patch reset to 0).

Adapted from https://github.com/pesu-dev/auth (MIT License).
"""

import argparse
import re
import sys
import tomllib
from pathlib import Path

PACKAGE_NAME = "twiggy-genie"
VERSION_PATTERN = re.compile(r"(\d+)\.(\d+)\.(\d+)")

type Version = tuple[int, int, int]


def read_project_version(path: Path) -> str:
    """Read ``project.version`` from a pyproject.toml file."""
    with path.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def read_lock_version(path: Path) -> str | None:
    """Read this project's version from a uv.lock file, or None if it has no entry."""
    with path.open("rb") as handle:
        packages = tomllib.load(handle).get("package", [])
    return next((str(package["version"]) for package in packages if package["name"] == PACKAGE_NAME), None)


def parse_version(version: str) -> Version:
    """Split a MAJOR.MINOR.PATCH version into numbers.

    Raises:
        SystemExit: If the version is not three dot-separated numbers.
    """
    if not (match := VERSION_PATTERN.fullmatch(version)):
        raise SystemExit(f"❌ {version!r} is not a MAJOR.MINOR.PATCH version, such as 1.2.0.")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def next_versions(version: Version) -> dict[str, Version]:
    """List the versions exactly one step above a version, by kind of bump."""
    major, minor, patch = version
    return {
        "minor": (major, minor + 1, 0),
        "patch": (major, minor, patch + 1),
        "major": (major + 1, 0, 0),
    }


def format_version(version: Version) -> str:
    """Write a version back as a dotted string."""
    return ".".join(str(part) for part in version)


def main(argv: list[str] | None = None) -> int:
    """Compare the base and pull request versions, and report the outcome.

    Returns:
        0 if the version was raised correctly, 1 otherwise.
    """
    parser = argparse.ArgumentParser(description="Check the version bump of a pull request.")
    parser.add_argument("--base-pyproject", type=Path, required=True)
    parser.add_argument("--head-pyproject", type=Path, required=True)
    parser.add_argument("--head-lock", type=Path, required=True)
    args = parser.parse_args(argv)

    base = read_project_version(args.base_pyproject)
    head = read_project_version(args.head_pyproject)
    locked = read_lock_version(args.head_lock)
    print(f"base: {base}, this PR: {head}, uv.lock: {locked}")

    allowed = next_versions(parse_version(base))
    parsed_head = parse_version(head)
    bump = next((kind for kind, version in allowed.items() if version == parsed_head), None)
    if bump is None:
        print(f"❌ The version must go up by exactly one step from {base}. Set it in pyproject.toml to one of:")
        print(f"   {format_version(allowed['minor'])} for a feature or an issue from the plan")
        print(f"   {format_version(allowed['patch'])} for a fix")
        print(f"   {format_version(allowed['major'])} for a breaking change")
        print("   Then run `uv lock` and commit both files.")
        return 1

    if locked != head:
        print(f"❌ pyproject.toml says {head} but uv.lock says {locked}. Run `uv lock` and commit uv.lock.")
        return 1

    print(f"✅ Version raised from {base} to {head} ({bump}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
