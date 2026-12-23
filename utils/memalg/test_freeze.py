"""Unit tests for utils/memalg/freeze.py.

    python3 -m unittest discover -s utils/memalg -p 'test_*.py'
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import freeze  # noqa: E402


def _fake_vxc_run(diagnostics_for_src):
    """Return a subprocess.run fake that writes a rejected `--diagnostics-json` record."""

    def _run(cmd, **_kwargs):
        src = cmd[5]
        js = cmd[7]
        record = {
            "schema": "vx-diagnostics-v1",
            "file": src,
            "machine": cmd[2],
            "verdict": "rejected",
            "error_count": 2,
            "warning_count": 0,
            "diagnostics": diagnostics_for_src(src),
            "routes": [],
            "resident_sets": [],
            "spawn_regions": [],
        }
        with open(js, "w", encoding="utf-8") as f:
            json.dump(record, f)
        return subprocess.CompletedProcess(cmd, 1, "", "")

    return _run


class HarvestDiagnosticPaths(unittest.TestCase):
    def test_rejected_cell_is_byte_identical_across_workdirs(self):
        def make_diags(src):
            return [
                {"level": "error", "code": "E6009", "message": "tile too big", "file": src},
                {"level": "error", "code": "E6010", "message": "working set over", "file": src},
            ]

        with tempfile.TemporaryDirectory() as dir_a, tempfile.TemporaryDirectory() as dir_b:
            with mock.patch.object(freeze.subprocess, "run", side_effect=_fake_vxc_run(make_diags)):
                rec_a = freeze.harvest("fake-vxc", "fleet/h100-sxm.vx", 16384, "SMEM", dir_a)
                rec_b = freeze.harvest("fake-vxc", "fleet/h100-sxm.vx", 16384, "SMEM", dir_b)

            text_a = json.dumps(rec_a, sort_keys=True)
            text_b = json.dumps(rec_b, sort_keys=True)
            self.assertEqual(text_a, text_b)
            self.assertEqual(rec_a["file"], "probe_16384_SMEM.vx")
            self.assertEqual(
                [d["file"] for d in rec_a["diagnostics"]],
                ["probe_16384_SMEM.vx", "probe_16384_SMEM.vx"],
            )
            self.assertNotIn(dir_a, text_a)
            self.assertNotIn(dir_b, text_b)

    def test_non_probe_diagnostic_file_and_missing_file_stay_untouched(self):
        def make_diags(src):
            return [
                {"level": "error", "code": "E6009", "message": "probe error", "file": src},
                {
                    "level": "warning",
                    "code": "W1000",
                    "message": "machine warning",
                    "file": "fleet/h100-sxm.vx",
                },
                {"level": "warning", "code": "W1001", "message": "whole-program warning"},
            ]

        with tempfile.TemporaryDirectory() as workdir:
            with mock.patch.object(freeze.subprocess, "run", side_effect=_fake_vxc_run(make_diags)):
                rec = freeze.harvest("fake-vxc", "fleet/h100-sxm.vx", 16384, "SMEM", workdir)

            self.assertEqual(rec["diagnostics"][0]["file"], "probe_16384_SMEM.vx")
            self.assertEqual(rec["diagnostics"][1]["file"], "fleet/h100-sxm.vx")
            self.assertNotIn("file", rec["diagnostics"][2])

    def test_canonicalized_probe_path_in_diagnostic_is_replaced(self):
        def make_diags(src):
            alt = os.path.join(os.path.dirname(src), ".", os.path.basename(src))
            return [{"level": "error", "code": "E6009", "message": "tile too big", "file": alt}]

        with tempfile.TemporaryDirectory() as workdir:
            with mock.patch.object(freeze.subprocess, "run", side_effect=_fake_vxc_run(make_diags)):
                rec = freeze.harvest("fake-vxc", "fleet/h100-sxm.vx", 16384, "SMEM", workdir)

            self.assertEqual(rec["diagnostics"][0]["file"], "probe_16384_SMEM.vx")


if __name__ == "__main__":
    unittest.main()
