#!/usr/bin/env python3
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gmrelay", ROOT / "gmrelay.py")
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)

payload = module.campaign_request_payload("tf", {
    "tf_from_bits": 40,
    "tf_to_bits": 52,
    "target_family": "BOTH",
    "tf_chunk_candidates": 4_194_304,
    "tf_sieve_prime": 65_536,
})
assert payload == {
    "work_type": "GMTF",
    "generate_if_missing": True,
    "request_profile": "tf",
    "tf_from_bits": 40,
    "tf_to_bits": 52,
    "target_family": "BOTH",
    "tf_chunk_candidates": 4_194_304,
    "tf_sieve_prime": 65_536,
}

line = "GMTF=15317251,40,52,BOTH,4194304,65536"
signature = module.parse_worktodo_signature(line)
assert signature["work_type"] == "GMTF"
assert signature["target_family"] == "BOTH"

assignment = {
    "exponent": 15317251,
    "work_type": "GMTF",
    "worktodo_line": line,
}
result = {
    "schema_version": 2,
    "mode": "gm-tf",
    "exponent": 15317251,
    "target_family": "BOTH",
    "tf_from_bits": 40,
    "tf_to_bits": 52,
    "tf_chunk_candidates": 4_194_304,
    "tf_sieve_prime": 65_536,
}
assert module.assignment_matches_result(assignment, result)
assert not module.assignment_matches_result(assignment, {**result, "tf_to_bits": 53})
assert not module.assignment_matches_result(assignment, {**result, "target_family": "GM"})

print("GMRelay Gaussian pair GPU TF tests passed")
