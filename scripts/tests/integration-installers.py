"""Exercise archive installers with scratch data retained across init retries."""
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        command = [
            "helm", "template", "installer-test",
            str(ROOT / "charts/kube4ha/charts/homeassistant"),
            "--set", "customComponents.remote[0].name=fixture",
            "--set", "customComponents.remote[0].url=https://example.invalid/fixture.tar.gz",
            "--set", "customComponents.remote[0].sha256=" + "0" * 64,
            "--set", "customComponents.remote[0].archivePath=fixture",
        ]
        rendered = subprocess.check_output(command, text=True)
        block = rendered.split("- name: custom-fixture\n", 1)[1]
        script = block.split("            - |\n", 1)[1].split("          env:\n", 1)[0]
        cls.script = re.sub(r"^              ", "", script, flags=re.M)

        def render_reconciler(tag):
            rendered = subprocess.check_output(command + ["--set-string", "image.tag=" + tag], text=True)
            block = rendered.split("- name: custom-components-reconcile\n", 1)[1]
            script = block.split("            - |\n", 1)[1].split("          volumeMounts:", 1)[0]
            return re.sub(r"^              ", "", script, flags=re.M).replace("/config", "./config")

        cls.legacy_reconcile = render_reconciler("2026.10.4")
        cls.marketplace_reconcile = render_reconciler("2026.11.0")

    def test_retired_hacs_installer(self):
        for kind in ("release", "checkout", "symlink", "unmanaged"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                config = root / "config"
                components = config / "custom_components"
                components.mkdir(parents=True)
                hacs = components / "hacs"
                if kind == "symlink":
                    checkout = root / "checkout"
                    checkout.mkdir()
                    hacs.symlink_to(checkout, target_is_directory=True)
                else:
                    hacs.mkdir()
                if kind == "checkout":
                    (hacs / ".git").mkdir()
                (hacs / "manifest.json").write_text('{"domain":"hacs"}')
                old_state = config / ".kube4ha" / "managed-custom-components"
                old_state.parent.mkdir()
                old_state.write_text("" if kind == "unmanaged" else "hacs\n")
                repositories = config / ".storage" / "hacs.repositories"
                repositories.parent.mkdir()
                repositories.write_text("repository metadata")
                subprocess.run(["sh", "-ec", self.legacy_reconcile], cwd=root,
                               check=True, capture_output=True, timeout=10)
                self.assertTrue(hacs.exists())
                self.assertEqual("hacs" in old_state.read_text().splitlines(), kind != "unmanaged")
                for _ in range(2):
                    subprocess.run(["sh", "-ec", self.marketplace_reconcile],
                                   cwd=root, check=True, capture_output=True, timeout=10)
                    self.assertEqual(hacs.exists(), kind != "release")
                    self.assertNotIn("hacs", old_state.read_text().splitlines())
                    self.assertEqual(repositories.read_text(), "repository metadata")

    def test_remote_component_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "bin").mkdir()
            # Keep the real checksum and extraction tools; replace only network I/O.
            wget = root / "bin/wget"
            wget.write_text('#!/bin/sh\ncp "$FIXTURE_ARCHIVE" "$3"\n')
            wget.chmod(0o755)
            domain = "fixture"
            archive = root / "fixture.tar.gz"

            def pack(manifest=True):
                files = {"component.py": b"verified source"}
                if manifest:
                    files["manifest.json"] = b'{}'
                with tarfile.open(archive, "w:gz") as handle:
                    for path, data in files.items():
                        info = tarfile.TarInfo("fixture/" + path)
                        info.size = len(data)
                        handle.addfile(info, io.BytesIO(data))

            pack()
            env = dict(os.environ, PATH=f'{root / "bin"}:{os.environ["PATH"]}',
                       FIXTURE_ARCHIVE=str(archive), COMPONENT_NAME=domain,
                       COMPONENT_ARCHIVE_PATH="fixture", COMPONENT_URL="https://example.invalid/fixture")
            script = self.script.replace("/work", "./work").replace("/config", "./config")
            target = root / "config/custom_components" / domain
            unmanaged = root / "config/custom_components/unmanaged"
            unmanaged.mkdir(parents=True)
            (unmanaged / "keep").write_text("user data")

            def run(success=True, digest=None):
                checksum = digest or hashlib.sha256(archive.read_bytes()).hexdigest()
                env["COMPONENT_SHA256"] = checksum
                result = subprocess.run(["sh", "-c", script], cwd=root, env=env,
                                        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
                self.assertEqual((unmanaged / "keep").read_text(), "user data")

            run()
            # A reboot retains emptyDir contents, including files from an earlier attempt.
            unpacked = root / "work/unpacked"
            stale = unpacked / "fixture/obsolete.py"
            stale.write_text("stale source")
            run()
            self.assertFalse((target / "obsolete.py").exists())
            self.assertEqual((target / "component.py").read_bytes(), b"verified source")
            run(success=False, digest="0" * 64)
            self.assertTrue((target / "manifest.json").exists())
            # An old manifest must not make an incomplete new archive appear valid.
            pack(manifest=False)
            run(success=False)
            self.assertTrue((target / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
