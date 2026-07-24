import importlib.util
import pathlib
import subprocess
import tempfile
import textwrap
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
HELPER_PATH = ROOT / "scripts" / "release.py"

spec = importlib.util.spec_from_file_location("release_helper", HELPER_PATH)
release_helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_helper)


class ReleaseWorkflowTests(unittest.TestCase):
    def test_project_metadata_reads_version_and_build_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "project.yml").write_text(
                'MARKETING_VERSION: "2.1.3"\n',
                encoding="utf-8",
            )

            metadata = release_helper.project_metadata(root)

            self.assertEqual(metadata.version, "2.1.3")
            self.assertEqual(metadata.build_number, 20103)

    def test_preflight_requires_release_notes_for_project_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "project.yml").write_text(
                'MARKETING_VERSION: "2.1.0"\n',
                encoding="utf-8",
            )
            (root / "docs" / "releases").mkdir(parents=True)

            with self.assertRaisesRegex(SystemExit, "Missing release notes"):
                release_helper.preflight(root, check_git=False)

            (root / "docs" / "releases" / "2.1.0.html").write_text(
                "<!doctype html>\n<title>2.1.0</title>\n",
                encoding="utf-8",
            )

            result = release_helper.preflight(root, check_git=False)

            self.assertEqual(result.version, "2.1.0")
            self.assertEqual(
                result.release_notes_url,
                "https://darinkelkhoff.github.io/markdownViewr/releases/2.1.0.html",
            )

    def test_add_release_notes_link_updates_matching_appcast_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            appcast = pathlib.Path(tmp) / "appcast.xml"
            appcast.write_text(
                textwrap.dedent(
                    """\
                    <?xml version="1.0" encoding="utf-8" standalone="yes"?>
                    <rss xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle" version="2.0">
                        <channel>
                            <title>markdownViewr</title>
                            <item>
                                <title>2.1.0</title>
                                <sparkle:version>20100</sparkle:version>
                                <sparkle:shortVersionString>2.1.0</sparkle:shortVersionString>
                                <sparkle:minimumSystemVersion>13.0</sparkle:minimumSystemVersion>
                                <enclosure url="https://example.com/markdownViewr-2.1.0.zip"/>
                            </item>
                        </channel>
                    </rss>
                    """
                ),
                encoding="utf-8",
            )

            release_helper.add_release_notes_link(appcast, "2.1.0")
            updated = appcast.read_text(encoding="utf-8")

            self.assertIn(
                "<sparkle:releaseNotesLink>https://darinkelkhoff.github.io/markdownViewr/releases/2.1.0.html</sparkle:releaseNotesLink>",
                updated,
            )
            self.assertLess(
                updated.index("<sparkle:releaseNotesLink>"),
                updated.index("<sparkle:minimumSystemVersion>"),
            )

            release_helper.add_release_notes_link(appcast, "2.1.0")
            updated_again = appcast.read_text(encoding="utf-8")

            self.assertEqual(updated_again.count("<sparkle:releaseNotesLink>"), 1)

    def test_preflight_rejects_existing_local_version_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / "project.yml").write_text(
                'MARKETING_VERSION: "2.1.0"\n',
                encoding="utf-8",
            )
            (root / "docs" / "releases").mkdir(parents=True)
            (root / "docs" / "releases" / "2.1.0.html").write_text(
                "<!doctype html>\n<title>2.1.0</title>\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.email=test@example.com",
                    "-c",
                    "user.name=Test",
                    "commit",
                    "-m",
                    "initial",
                ],
                cwd=root,
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "tag", "v2.1.0"], cwd=root, check=True)

            with self.assertRaisesRegex(SystemExit, "local tag v2.1.0 already exists"):
                release_helper.preflight(root, check_git=True)

    def test_preflight_rejects_existing_remote_version_tag(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            root = base / "work"
            remote = base / "remote.git"
            root.mkdir()
            (root / "project.yml").write_text(
                'MARKETING_VERSION: "2.1.0"\n',
                encoding="utf-8",
            )
            (root / "docs" / "releases").mkdir(parents=True)
            (root / "docs" / "releases" / "2.1.0.html").write_text(
                "<!doctype html>\n<title>2.1.0</title>\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "init", "--bare", remote], check=True, capture_output=True)
            subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(
                [
                    "git",
                    "-c",
                    "user.email=test@example.com",
                    "-c",
                    "user.name=Test",
                    "commit",
                    "-m",
                    "initial",
                ],
                cwd=root,
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "remote", "add", "origin", remote], cwd=root, check=True)
            subprocess.run(["git", "tag", "v2.1.0"], cwd=root, check=True)
            subprocess.run(
                ["git", "push", "origin", "v2.1.0"],
                cwd=root,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "tag", "-d", "v2.1.0"],
                cwd=root,
                check=True,
                capture_output=True,
            )

            with self.assertRaisesRegex(SystemExit, "remote tag v2.1.0 already exists"):
                release_helper.preflight(root, check_git=True)


if __name__ == "__main__":
    unittest.main()
