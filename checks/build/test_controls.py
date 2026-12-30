"""In-memory fault fixtures for the build checks. Does not modify files."""

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("local_build_review", Path(__file__).with_name("verify.py"))
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)
MANIFEST = json.loads((CHECK.DOCS / "artifacts.json").read_bytes())


class ReleaseControls(unittest.TestCase):
    def test_one_byte_change(self):
        original = Path.read_bytes

        def altered(path):
            blob = original(path)
            if path.name == "react.production.min.js":
                return blob[:-1] + bytes([blob[-1] ^ 1])
            return blob

        with patch.object(Path, "read_bytes", altered), self.assertRaisesRegex(ValueError, "sha256"):
            CHECK.frontend(MANIFEST["umd"], None)

    def test_missing_license(self):
        records = deepcopy(MANIFEST["umd"])
        del records[0]["members"]["web/vendor/react.LICENSE.txt"]
        with self.assertRaisesRegex(ValueError, "paths"):
            CHECK.frontend(records, None)

    def test_lower_version(self):
        lock = (CHECK.ROOT / "requirements.txt").read_text(encoding="utf-8")
        changed = lock.replace("fastapi==0.170.4", "fastapi==0.170.3")
        with patch.object(Path, "read_text", return_value=changed), self.assertRaisesRegex(ValueError, "pins"):
            CHECK.check_pins(MANIFEST["python"], None, False)

    def test_mislabeled_exception(self):
        packages = deepcopy(MANIFEST["python"])
        next(row for row in packages if row["name"] == "typing-extensions")["license"] = "MIT"
        with self.assertRaisesRegex(ValueError, "license inventory"):
            CHECK.check_pins(packages, None, False)

    def test_unrestricted_host(self):
        original = Path.read_text

        def alter(path, *args, **kwargs):
            text = original(path, *args, **kwargs)
            if path.name == "compose.yaml":
                return text.replace('127.0.0.1:8765:8765', '0.0.0.0:8765:8765')
            return text

        with patch.object(Path, "read_text", alter), self.assertRaisesRegex(ValueError, "host binding"):
            CHECK.build_plan()


if __name__ == "__main__":
    unittest.main(verbosity=2)

