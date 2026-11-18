"""Guard the frozen model bytes independently of the semantic oracle."""

import hashlib
from pathlib import Path
import unittest


class ModelFingerprint(unittest.TestCase):
    def test_frozen_model(self):
        root = Path(__file__).resolve().parents[2]
        spec = root / "docs/implementation/fuel-v1.md"
        model = root / "cost_model.mbt"
        serialized = model.read_text(encoding="utf-8") + "\0" + spec.read_text(encoding="utf-8")
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        self.assertEqual(digest, spec.with_suffix(".sha256").read_text(encoding="ascii").strip())
