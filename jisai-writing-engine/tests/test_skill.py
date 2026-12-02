import subprocess
import sys
import unittest
from pathlib import Path


class SkillSmokeTest(unittest.TestCase):
    def test_packaged_verification(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "scripts/verify_skill.py"],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("ALL CHECKS PASSED!", result.stdout)
