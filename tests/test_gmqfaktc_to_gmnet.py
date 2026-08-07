#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "gmqfaktc_to_gmnet.py"
SPEC = importlib.util.spec_from_file_location("gmqfaktc_to_gmnet", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class GmqfaktcImporterTests(unittest.TestCase):
    def classify(self, line: str) -> str:
        parsed = MODULE.parse_factor_line(line, 1)
        self.assertIsNotNone(parsed)
        return MODULE.classify_factor(parsed)

    def test_batalov_examples(self) -> None:
        lines = [
            (
                "2^15466109+2^7733055+1 has a factor : "
                "585199592200239146873 "
                "[TF:67:69:mfaktc 0.24.1 barrett76_mul32_gs CUDA 12.9 arch 8.0]",
                "GM",
            ),
            (
                "2^15390343+2^7695172+1 has a factor : "
                "588302424535135256521 "
                "[TF:67:69:mfaktc 0.24.1 barrett76_mul32_gs CUDA 12.9 arch 8.0]",
                "GQ",
            ),
            (
                "2^15445739-2^7722870+1 has a factor : "
                "588212662051023721253 "
                "[TF:67:69*:mfaktc 0.24.1 barrett76_mul32_gs CUDA 12.9 arch 8.0]",
                "GQ",
            ),
        ]
        for line, expected in lines:
            with self.subTest(expected=expected):
                self.assertEqual(self.classify(line), expected)

    def test_report_lines_are_ignored(self) -> None:
        for line in ("no factor....", "1 factor found...", "12 factors found..."):
            with self.subTest(line=line):
                self.assertIsNone(MODULE.parse_factor_line(line, 1))
                self.assertIsNotNone(MODULE.IGNORABLE_REPORT_RE.search(line))

    def test_bad_factor_is_rejected(self) -> None:
        line = (
            "2^15466109+2^7733055+1 has a factor : 123456789 "
            "[TF:67:69:mfaktc 0.24.1 barrett76_mul32_gs CUDA 12.9 arch 8.0]"
        )
        parsed = MODULE.parse_factor_line(line, 1)
        self.assertIsNotNone(parsed)
        with self.assertRaises(ValueError):
            MODULE.classify_factor(parsed)

    def test_parenthesized_division_form_parses(self) -> None:
        line = (
            "((2^15390343+2^7695172+1)/5) has a factor : "
            "588302424535135256521 "
            "[TF:67:69:mfaktc 0.24.1 barrett76_mul32_gs CUDA 12.9 arch 8.0]"
        )
        parsed = MODULE.parse_factor_line(line, 1)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.divisor, 5)
        self.assertEqual(MODULE.classify_factor(parsed), "GQ")


if __name__ == "__main__":
    unittest.main()
