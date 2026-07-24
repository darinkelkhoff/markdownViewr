#!/usr/bin/env python3
import argparse
import dataclasses
import pathlib
import re
import subprocess
import sys


RELEASE_NOTES_BASE_URL = "https://darinkelkhoff.github.io/markdownViewr/releases"


@dataclasses.dataclass(frozen=True)
class PreflightResult:
    version: str
    build_number: int
    release_notes_path: pathlib.Path
    release_notes_url: str


@dataclasses.dataclass(frozen=True)
class ProjectMetadata:
    version: str
    build_number: int


def project_metadata(root: pathlib.Path) -> ProjectMetadata:
    project_yml = root / "project.yml"
    match = re.search(
        r'MARKETING_VERSION:\s*"([^"]+)"',
        project_yml.read_text(encoding="utf-8"),
    )
    if not match:
        raise SystemExit(f"Could not read MARKETING_VERSION from {project_yml}")
    version = match.group(1)
    try:
        major, minor, patch = (int(part) for part in version.split("."))
    except ValueError as error:
        raise SystemExit(
            f"MARKETING_VERSION must use major.minor.patch format, got {version}"
        ) from error
    return ProjectMetadata(
        version=version,
        build_number=(major * 10000) + (minor * 100) + patch,
    )


def release_notes_url(version: str) -> str:
    return f"{RELEASE_NOTES_BASE_URL}/{version}.html"


def require_clean_worktree(root: pathlib.Path) -> None:
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    if result.stdout.strip():
        raise SystemExit(
            "Working tree is not clean. Commit or stash changes before releasing."
        )


def require_no_local_tag(root: pathlib.Path, version: str) -> None:
    result = subprocess.run(
        ["git", "rev-parse", "-q", "--verify", f"refs/tags/v{version}"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        raise SystemExit(
            f"local tag v{version} already exists. Bump MARKETING_VERSION or delete the stale tag."
        )


def require_no_remote_tag(root: pathlib.Path, version: str) -> None:
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", "--tags", "origin", f"refs/tags/v{version}"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        raise SystemExit(
            f"remote tag v{version} already exists. Bump MARKETING_VERSION or delete the stale tag."
        )
    if result.returncode not in (0, 2):
        message = result.stderr.strip() or result.stdout.strip()
        raise SystemExit(f"Could not check remote tags for v{version}: {message}")


def preflight(root: pathlib.Path, check_git: bool = True) -> PreflightResult:
    metadata = project_metadata(root)
    version = metadata.version
    notes_path = root / "docs" / "releases" / f"{version}.html"
    if not notes_path.is_file():
        raise SystemExit(
            f"Missing release notes for v{version}: {notes_path.relative_to(root)}"
        )
    if check_git:
        require_clean_worktree(root)
        require_no_local_tag(root, version)
        require_no_remote_tag(root, version)
    return PreflightResult(
        version=version,
        build_number=metadata.build_number,
        release_notes_path=notes_path,
        release_notes_url=release_notes_url(version),
    )


def add_release_notes_link(appcast_path: pathlib.Path, version: str) -> None:
    text = appcast_path.read_text(encoding="utf-8")
    url = release_notes_url(version)
    link_line = f"            <sparkle:releaseNotesLink>{url}</sparkle:releaseNotesLink>"

    item_match = re.search(
        rf"(?P<item><item>\s*<title>{re.escape(version)}</title>.*?</item>)",
        text,
        flags=re.DOTALL,
    )
    if not item_match:
        raise SystemExit(f"Could not find appcast item for v{version} in {appcast_path}")

    item = item_match.group("item")
    if "<sparkle:releaseNotesLink>" in item:
        updated_item = re.sub(
            r"\s*<sparkle:releaseNotesLink>.*?</sparkle:releaseNotesLink>",
            "\n" + link_line,
            item,
            count=1,
            flags=re.DOTALL,
        )
    else:
        updated_item = re.sub(
            r"(\n\s*<sparkle:minimumSystemVersion>)",
            "\n" + link_line + r"\1",
            item,
            count=1,
        )
        if updated_item == item:
            raise SystemExit(
                f"Could not find minimumSystemVersion for v{version} in {appcast_path}"
            )

    text = text[: item_match.start("item")] + updated_item + text[item_match.end("item") :]
    appcast_path.write_text(text, encoding="utf-8")


def cmd_preflight(args: argparse.Namespace) -> int:
    result = preflight(args.root.resolve(), check_git=not args.skip_git_check)
    print(f"Release version: v{result.version}")
    print(f"Build number: {result.build_number}")
    print(f"Release notes: {result.release_notes_path.relative_to(args.root.resolve())}")
    print(f"Release notes URL: {result.release_notes_url}")
    return 0


def cmd_version(args: argparse.Namespace) -> int:
    print(project_metadata(args.root.resolve()).version)
    return 0


def cmd_build_number(args: argparse.Namespace) -> int:
    print(project_metadata(args.root.resolve()).build_number)
    return 0


def cmd_add_release_notes_link(args: argparse.Namespace) -> int:
    add_release_notes_link(args.appcast.resolve(), args.version)
    print(f"Added release notes link for v{args.version} to {args.appcast}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="markdownViewr release helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    preflight_parser = subparsers.add_parser("preflight")
    preflight_parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path.cwd())
    preflight_parser.add_argument("--skip-git-check", action="store_true")
    preflight_parser.set_defaults(func=cmd_preflight)

    version_parser = subparsers.add_parser("version")
    version_parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path.cwd())
    version_parser.set_defaults(func=cmd_version)

    build_number_parser = subparsers.add_parser("build-number")
    build_number_parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path.cwd())
    build_number_parser.set_defaults(func=cmd_build_number)

    appcast_parser = subparsers.add_parser("add-release-notes-link")
    appcast_parser.add_argument("version")
    appcast_parser.add_argument("--appcast", type=pathlib.Path, default=pathlib.Path("appcast.xml"))
    appcast_parser.set_defaults(func=cmd_add_release_notes_link)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
