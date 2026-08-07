#!/usr/bin/env python3
"""Convert native gmqfaktc/mfaktc results.txt factor lines to GMNet JSON.

Only factor one-liners are imported. Informational/report lines such as
"no factor..." and "N factors found..." are ignored without error.

Each factor is verified with modular arithmetic and classified as GM, GQ or
BOTH. A factor line alone never proves that the whole TF interval completed,
so generated records always use coverage_complete=false.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

VERSION = "1.0.0"

# Accepts examples such as:
# 2^15466109+2^7733055+1 has a factor : 585... [TF:67:69:mfaktc 0.24.1 ...]
# (2^15466109+2^7733055+1)/5 has a factor: 585... [TF:67:69*:mfaktc ...]
FACTOR_LINE_RE = re.compile(
    r"""
    (?P<expression>
        \(*
        \s*2\s*\^\s*(?P<exponent>\d+)
        \s*(?P<sign>[+-])\s*
        2\s*\^\s*(?P<half_exponent>\d+)
        \s*\+\s*1\s*
        \)*
        (?:\s*/\s*(?P<divisor>\d+))?
        \s*\)*
    )
    \s*has\s+a\s+factor\s*:?\s*
    (?P<factor>\d+)
    \s*
    \[
        \s*TF\s*:\s*
        (?P<from_bits>\d+)\s*:\s*
        (?P<to_bits>\d+)\s*(?P<partial>\*)?\s*:
        \s*(?P<tool>[A-Za-z0-9_.+-]+)
        (?:\s+(?P<tool_version>[0-9][A-Za-z0-9_.+-]*))?
        (?P<details>[^\]]*)
    \]
    """,
    re.IGNORECASE | re.VERBOSE,
)

IGNORABLE_REPORT_RE = re.compile(
    r"""
    ^\s*(?:
        no\s+factor\b
        |
        \d+\s+factors?\s+found\b
        |
        found\s+\d+\s+factors?\b
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)


@dataclass(frozen=True)
class ParsedFactor:
    exponent: int
    expression_sign: int
    half_exponent: int
    divisor: int
    factor: int
    from_bits: int
    to_bits: int
    partial_marker: bool
    source_tool: str
    source_version: str
    details: str
    line_number: int
    source_line: str


def clean_text(text: str) -> str:
    """Remove invisible formatting characters while keeping ordinary spacing."""
    return "".join(
        char
        for char in text.replace("\u00a0", " ")
        if unicodedata.category(char) != "Cf"
    )


def parse_factor_line(line: str, line_number: int) -> Optional[ParsedFactor]:
    cleaned = clean_text(line).strip()
    match = FACTOR_LINE_RE.search(cleaned)
    if not match:
        return None

    exponent = int(match.group("exponent"))
    half_exponent = int(match.group("half_exponent"))
    factor = int(match.group("factor"))
    from_bits = int(match.group("from_bits"))
    to_bits = int(match.group("to_bits"))
    divisor = int(match.group("divisor") or "1")

    if exponent < 3 or exponent % 2 == 0:
        raise ValueError(f"line {line_number}: exponent must be odd and at least 3")
    if half_exponent != (exponent + 1) // 2:
        raise ValueError(
            f"line {line_number}: second exponent {half_exponent} is not (p+1)/2"
        )
    if factor <= 1 or factor % 2 == 0:
        raise ValueError(f"line {line_number}: factor must be an odd integer > 1")
    if not 1 <= from_bits < to_bits <= 96:
        raise ValueError(f"line {line_number}: invalid TF range {from_bits}:{to_bits}")
    if divisor <= 0:
        raise ValueError(f"line {line_number}: invalid expression divisor")
    if math.gcd(factor, divisor) != 1:
        raise ValueError(
            f"line {line_number}: factor is not coprime with expression divisor"
        )

    return ParsedFactor(
        exponent=exponent,
        expression_sign=1 if match.group("sign") == "+" else -1,
        half_exponent=half_exponent,
        divisor=divisor,
        factor=factor,
        from_bits=from_bits,
        to_bits=to_bits,
        partial_marker=bool(match.group("partial")),
        source_tool=match.group("tool"),
        source_version=match.group("tool_version") or "",
        details=(match.group("details") or "").strip(),
        line_number=line_number,
        source_line=cleaned,
    )


def component_residue(exponent: int, sign: int, factor: int) -> int:
    half_exponent = (exponent + 1) // 2
    return (
        pow(2, exponent, factor)
        + sign * pow(2, half_exponent, factor)
        + 1
    ) % factor


def classify_factor(parsed: ParsedFactor) -> str:
    """Verify the divisor and return GM, GQ or BOTH."""
    if parsed.divisor > 1:
        numerator_mod_divisor = component_residue(
            parsed.exponent, parsed.expression_sign, parsed.divisor
        )
        if numerator_mod_divisor != 0:
            raise ValueError(
                f"line {parsed.line_number}: displayed quotient is not integral"
            )

    expression_residue = component_residue(
        parsed.exponent, parsed.expression_sign, parsed.factor
    )
    if expression_residue != 0:
        raise ValueError(
            f"line {parsed.line_number}: {parsed.factor} does not divide "
            f"the displayed expression"
        )

    gm_sign = 1 if parsed.exponent % 8 in (3, 5) else -1
    gm = component_residue(parsed.exponent, gm_sign, parsed.factor) == 0
    gq = component_residue(parsed.exponent, -gm_sign, parsed.factor) == 0

    if gm and gq:
        return "BOTH"
    if gm:
        return "GM"
    if gq:
        return "GQ"
    raise ValueError(
        f"line {parsed.line_number}: factor divides neither GM nor GQ component"
    )


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def result_filename(parsed: ParsedFactor, family: str) -> str:
    prefix = "gq" if family == "GQ" else "gm"
    digest = hashlib.sha256(parsed.source_line.encode("utf-8")).hexdigest()[:12]
    return (
        f"{prefix}_mfaktc_p{parsed.exponent}_{parsed.from_bits}_"
        f"{parsed.to_bits}_{parsed.factor}_{digest}_result.json"
    )


def make_result(parsed: ParsedFactor, family: str, source_name: str) -> dict:
    backend = "CUDA" if "cuda" in parsed.details.lower() else "mfaktc"
    return {
        "schema_version": 2,
        "program": "gmqfaktc",
        "program_version": parsed.source_version or "unknown",
        "family": "gaussian-pair",
        "mode": "gm-tf",
        "outcome": "factor",
        "stage": None,
        "exponent": parsed.exponent,
        "target_family": family,
        "tf_from_bits": parsed.from_bits,
        "tf_to_bits": parsed.to_bits,
        "factor": str(parsed.factor),
        "factors": [{"family": family, "factor": str(parsed.factor)}],
        "coverage_complete": False,
        "backend": backend,
        "device": parsed.details or None,
        "run_timestamp": utc_now(),
        "source_engine": "gmqfaktc-results-txt",
    }


def iter_input_files(paths: Iterable[Path]) -> Iterable[Path]:
    for path in paths:
        path = path.expanduser().resolve()
        if path.is_file():
            yield path
        elif path.is_dir():
            for candidate in sorted(path.rglob("results*.txt")):
                if candidate.is_file():
                    yield candidate
        else:
            raise FileNotFoundError(path)


def load_config(config_path: Path) -> dict:
    with config_path.expanduser().open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict) or not value.get("workdir"):
        raise ValueError(f"invalid GMRelay config: {config_path}")
    return value


def default_output_dir(
    sources: list[Path], config_path: Optional[Path]
) -> Path:
    if config_path is not None and config_path.expanduser().exists():
        config = load_config(config_path)
        return Path(config["workdir"]).expanduser() / "imported-gmqfaktc"
    first = sources[0].expanduser().resolve()
    base = first.parent if first.is_file() else first
    return base / "gmnet-import"


def run_gmrelay_once(config_path: Path, gmrelay_path: Path) -> None:
    command = [
        sys.executable,
        str(gmrelay_path.expanduser().resolve()),
        "--config",
        str(config_path.expanduser().resolve()),
        "--once",
    ]
    subprocess.run(command, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify and convert gmqfaktc/mfaktc results.txt factors to GMNet JSON."
    )
    parser.add_argument(
        "sources",
        nargs="+",
        type=Path,
        help="results.txt file or directory containing results*.txt files",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help="output directory for gm_*_result.json and gq_*_result.json files",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path.home() / ".config" / "gmrelay" / "config.json",
        help="GMRelay config path",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="run GMRelay --once after conversion",
    )
    parser.add_argument(
        "--gmrelay",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "gmrelay.py",
        help="path to gmrelay.py used with --submit",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail when a line containing 'factor' looks malformed",
    )
    args = parser.parse_args()

    source_paths = list(iter_input_files(args.sources))
    if not source_paths:
        parser.error("no input files found")

    config_path = args.config if args.config.expanduser().exists() else None
    output_dir = (
        args.output_dir.expanduser().resolve()
        if args.output_dir
        else default_output_dir(args.sources, config_path)
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    imported = 0
    duplicates = 0
    ignored = 0
    errors: list[str] = []
    seen: set[tuple[int, int, str, int, int]] = set()
    manifest_records = []

    for source_path in source_paths:
        text = source_path.read_text(encoding="utf-8-sig", errors="replace")
        for line_number, line in enumerate(text.splitlines(), 1):
            cleaned = clean_text(line).strip()
            if not cleaned:
                continue
            try:
                parsed = parse_factor_line(cleaned, line_number)
                if parsed is None:
                    if IGNORABLE_REPORT_RE.search(cleaned):
                        ignored += 1
                        continue
                    if args.strict and "factor" in cleaned.lower():
                        raise ValueError(
                            f"{source_path}:{line_number}: unrecognized factor line"
                        )
                    ignored += 1
                    continue

                family = classify_factor(parsed)
                key = (
                    parsed.exponent,
                    parsed.factor,
                    family,
                    parsed.from_bits,
                    parsed.to_bits,
                )
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)

                result = make_result(parsed, family, source_path.name)
                destination = output_dir / result_filename(parsed, family)
                destination.write_text(
                    json.dumps(result, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                manifest_records.append(
                    {
                        "source": str(source_path),
                        "line": line_number,
                        "output": destination.name,
                        "exponent": parsed.exponent,
                        "factor": str(parsed.factor),
                        "family": family,
                        "tf_from_bits": parsed.from_bits,
                        "tf_to_bits": parsed.to_bits,
                        "coverage_complete": False,
                    }
                )
                imported += 1
                print(
                    f"OK p={parsed.exponent} factor={parsed.factor} "
                    f"family={family} TF={parsed.from_bits}:{parsed.to_bits}"
                )
            except ValueError as exc:
                errors.append(f"{source_path}:{line_number}: {exc}")

    manifest = {
        "importer": "gmqfaktc_to_gmnet",
        "importer_version": VERSION,
        "created_at": utc_now(),
        "records": manifest_records,
        "summary": {
            "imported": imported,
            "duplicates": duplicates,
            "ignored": ignored,
            "errors": len(errors),
        },
    }
    (output_dir / "gmqfaktc_import_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    for error in errors:
        print(f"ERROR {error}", file=sys.stderr)

    print(
        f"Done imported={imported} duplicates={duplicates} "
        f"ignored={ignored} errors={len(errors)} output={output_dir}"
    )

    if errors:
        return 2
    if imported == 0:
        return 1

    if args.submit:
        if config_path is None:
            parser.error("--submit requires an existing GMRelay config")
        run_gmrelay_once(config_path, args.gmrelay)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
