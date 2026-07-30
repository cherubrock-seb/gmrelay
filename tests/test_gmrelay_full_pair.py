#!/usr/bin/env python3
import importlib.util
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gmrelay", ROOT / "gmrelay.py")
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

cases = {
    "GMPROTH=19,0,BOTH": ("GMPROTH", "BOTH"),
    "GMPRP=19,0,GQ": ("GMPRP", "GQ"),
    "GMPMINUS1=19,1000,1000,3,0,262144,BOTH": ("GMPMINUS1", "BOTH"),
    "GMECM=19,2000,10000,2,0,0,131072,BOTH": ("GMECM", "BOTH"),
    "GMCHAIN=19,1000,1000,BOTH": ("GMCHAIN", "BOTH"),
    "GMCHAIN=19,1000,10000,2000,50000,2,0,131072,factor,BOTH": ("GMCHAIN", "BOTH"),
}
for line, expected in cases.items():
    signature = module.parse_worktodo_signature(line)
    assert signature["work_type"] == expected[0], (line, signature)
    assert signature["target_family"] == expected[1], (line, signature)

assignment = {
    "exponent": 19,
    "work_type": "GMPROTH",
    "worktodo_line": "GMPROTH=19,0,BOTH",
}
for family in ("GM", "GQ"):
    assert module.assignment_matches_result(assignment, {
        "schema_version": 2,
        "mode": "gm-proth",
        "exponent": 19,
        "target_family": family,
        "outcome": "composite",
    })
assert not module.assignment_matches_result(assignment, {
    "mode": "gm-proth", "exponent": 19, "target_family": "BOTH"
})

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    (root / "gm_proth_p19_result.json").write_text(json.dumps({}), encoding="utf-8")
    (root / "gq_proth_p19_result.json").write_text(json.dumps({}), encoding="utf-8")
    names = [path.name for path in module.result_files(root)]
    assert names == ["gm_proth_p19_result.json", "gq_proth_p19_result.json"], names

print("GMRelay full Gaussian pair pipeline tests passed")

# A BOTH assignment is not locally complete after only one family.
import tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    workdir = Path(tmp)
    config = {"workdir": str(workdir)}
    assignment = {
        "exponent": 19,
        "work_type": "GMPROTH",
        "worktodo_line": "GMPROTH=19,0,BOTH",
    }
    (workdir / "gm_proth_p19_result.json").write_text(json.dumps({
        "mode": "gm-proth", "exponent": 19, "target_family": "GM",
        "outcome": "prime"
    }))
    assert not module.assignment_has_local_result(config, assignment)
    (workdir / "gq_proth_p19_result.json").write_text(json.dumps({
        "mode": "gm-proth", "exponent": 19, "target_family": "GQ",
        "outcome": "composite"
    }))
    assert module.assignment_has_local_result(config, assignment)

chain = module.parse_worktodo_signature(
    "GMCHAIN=19,1000,10000,2000,50000,2,0,131072,proth,BOTH"
)
assert not module.result_completes_assignment_family(chain, {
    "mode": "gm-pm1", "outcome": "no-factor", "stage": 2
})
assert not module.result_completes_assignment_family(chain, {
    "mode": "gm-ecm", "outcome": "no-factor", "stage": 2
})
assert module.result_completes_assignment_family(chain, {
    "mode": "gm-proth", "outcome": "composite", "stage": None
})
