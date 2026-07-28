#!/usr/bin/env python3
"""GMRelay: client léger pour GMNet et PrMers Gaussian Mersenne.

Bibliothèque standard uniquement. Compatible Python 3.9+ sur Linux, macOS et Windows.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import platform
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

VERSION = "1.4.0"
USER_AGENT = f"GMRelay/{VERSION} Python/{platform.python_version()}"
WORK_TYPES = ("ANY", "GMPROTH", "GMPRP", "GMPMINUS1", "GMECM", "GMCHAIN")
RESULT_LIMIT = 16 * 1024
DEFAULT_INTERVAL = 60
DEFAULT_SERVER = "https://gmnet.gaussianmersenne.workers.dev"
REQUEST_TYPE_ALIASES = {
    "p1": "GMPMINUS1",
    "p-1": "GMPMINUS1",
    "pm1": "GMPMINUS1",
    "ecm": "GMECM",
    "prp": "GMPRP",
    "exact": "GMPROTH",
    "proth": "GMPROTH",
}


def default_config_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "gmrelay" / "config.json"


def log(message: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


def atomic_json(path: Path, value: Any, private: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        if private and os.name != "nt":
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
        if private and os.name != "nt":
            path.chmod(0o600)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass


def load_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Unable to read {path}: {exc}") from exc


def normalize_server(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.netloc or parsed.path not in ("", "/"):
        raise ValueError("Expected URL format: https://site-name")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Unencrypted HTTP is refused outside local development")
    return value


def api_call(config: Dict[str, Any], path: str, method: str = "GET", payload: Any = None) -> Dict[str, Any]:
    url = config["server"] + path
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    data = None
    if payload is not None:
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    api_key = config.get("api_key")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    context = ssl.create_default_context()
    try:
        with urllib.request.urlopen(request, timeout=45, context=context) as response:
            raw = response.read(1024 * 1024)
            result = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read(1024 * 1024)
        try:
            result = json.loads(raw.decode("utf-8"))
            message = result.get("error", {}).get("message", str(exc))
        except Exception:
            message = str(exc)
        raise RuntimeError(f"API {exc.code}: {message}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"API connection failed: {exc}") from exc
    if not isinstance(result, dict) or result.get("ok") is False:
        raise RuntimeError(result.get("error", {}).get("message", "Invalid API response"))
    return result


def has_leading_zero_bits(digest: bytes, difficulty: int) -> bool:
    full_bytes, remaining = divmod(difficulty, 8)
    if any(digest[index] != 0 for index in range(full_bytes)):
        return False
    if remaining == 0:
        return True
    return digest[full_bytes] >> (8 - remaining) == 0


def solve_registration_challenge(challenge: str, difficulty: int) -> str:
    if not 16 <= difficulty <= 26:
        raise RuntimeError("Unsupported registration challenge difficulty")
    started = time.monotonic()
    nonce = 0
    while True:
        candidate = str(nonce)
        digest = hashlib.sha256(f"{challenge}:{candidate}".encode("utf-8")).digest()
        if has_leading_zero_bits(digest, difficulty):
            log(f"Registration proof solved in {time.monotonic() - started:.1f}s")
            return candidate
        nonce += 1
        if nonce % 250000 == 0:
            log(f"Creating secure profile... {nonce:,} attempts")


def quick_join(config_path: Path, nickname: str, workdir: Optional[Path] = None) -> Dict[str, Any]:
    nickname = nickname.strip()
    if not nickname:
        raise ValueError("A public nickname is required")
    if config_path.exists():
        raise RuntimeError(f"Configuration already exists: {config_path}. Use --loop or --setup.")
    target_dir = (workdir or Path.cwd()).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    bootstrap = {"server": DEFAULT_SERVER}
    query = urllib.parse.urlencode({"public_name": nickname})
    challenge_data = api_call(bootstrap, f"/api/contributors/bootstrap-challenge?{query}")
    challenge = challenge_data["challenge"]
    difficulty = int(challenge_data["difficulty_bits"])
    nonce = solve_registration_challenge(challenge, difficulty)
    registration = api_call(bootstrap, "/api/contributors/bootstrap", "POST", {
        "public_name": nickname,
        "challenge_id": challenge_data["challenge_id"],
        "nonce": nonce,
        "device_id": str(uuid.uuid4()),
    })
    config = {
        "server": DEFAULT_SERVER,
        "api_key": registration["api_key"],
        "workdir": str(target_dir),
        "work_file": "worktodo.txt",
        "work_type": "ANY",
        "cache": 4,
        "interval": DEFAULT_INTERVAL,
        "device_id": str(uuid.uuid4()),
        "client_name": "GMRelay",
        "client_version": VERSION,
    }
    atomic_json(config_path, config, private=True)
    me = api_call(config, "/api/me")
    log(f"Profile ready: {me['contributor']['public_name']}")
    log(f"Configuration saved to {config_path}")
    return config


class SingleInstance:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.fd: Optional[int] = None

    def __enter__(self) -> "SingleInstance":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            age = time.time() - self.path.stat().st_mtime
            if age > 6 * 3600:
                self.path.unlink(missing_ok=True)
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            else:
                raise RuntimeError(f"Another instance appears to be active: {self.path}")
        os.write(self.fd, f"{os.getpid()}\n".encode("ascii"))
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
        self.path.unlink(missing_ok=True)


def setup(config_path: Path) -> None:
    current = load_json(config_path, {})
    print("GMRelay configuration")
    server_default = current.get("server", DEFAULT_SERVER)
    server = input(f"GMNet address [{server_default}]: ").strip() or server_default
    server = normalize_server(server)
    workdir_default = current.get("workdir", str(Path.cwd()))
    workdir = Path(input(f"PrMers directory [{workdir_default}]: ").strip() or workdir_default).expanduser().resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    work_type_default = current.get("work_type", "ANY")
    work_type = (input(f"Preferred work type {WORK_TYPES} [{work_type_default}]: ").strip() or work_type_default).upper()
    if work_type not in WORK_TYPES:
        raise ValueError("Invalid work type")
    cache_default = int(current.get("cache", 4))
    cache = int(input(f"Active assignments to keep [{cache_default}]: ").strip() or cache_default)
    if cache < 1 or cache > 4:
        raise ValueError("Cache must be between 1 and 4")
    key = getpass.getpass("API key gm_live_: ").strip() or current.get("api_key", "")
    if not key.startswith("gm_live_") or len(key) < 48:
        raise ValueError("Invalid API key")
    config = {
        "server": server,
        "api_key": key,
        "workdir": str(workdir),
        "work_file": current.get("work_file", "worktodo.txt"),
        "work_type": work_type,
        "cache": cache,
        "interval": int(current.get("interval", DEFAULT_INTERVAL)),
        "device_id": current.get("device_id", str(uuid.uuid4())),
        "client_name": "GMRelay",
        "client_version": VERSION,
    }
    atomic_json(config_path, config, private=True)
    api_call(config, "/api/me")
    print(f"Configuration saved to {config_path}")
    if os.name != "nt":
        print("File permissions: 600")


def state_path(config: Dict[str, Any]) -> Path:
    return Path(config["workdir"]) / ".gmrelay-state.json"


def load_state(config: Dict[str, Any]) -> Dict[str, Any]:
    state = load_json(state_path(config), {"assignments": {}, "sent": []})
    state.setdefault("assignments", {})
    state.setdefault("sent", [])
    return state


def save_state(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    state["sent"] = list(dict.fromkeys(state.get("sent", [])))[-20000:]
    atomic_json(state_path(config), state, private=True)


def append_worktodo(config: Dict[str, Any], line: str) -> None:
    path = Path(config["workdir"]) / config.get("work_file", "worktodo.txt")
    existing = []
    if path.exists():
        existing = path.read_text(encoding="utf-8", errors="strict").splitlines()
    if line in (item.strip() for item in existing):
        return
    content = "\n".join(existing + [line]) + "\n"
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
    log(f"Added to {path.name}: {line}")


def remove_worktodo_line(config: Dict[str, Any], line: str) -> None:
    path = Path(config["workdir"]) / config.get("work_file", "worktodo.txt")
    if not path.exists():
        return
    lines = path.read_text(encoding="utf-8", errors="strict").splitlines()
    filtered = [item for item in lines if item.strip() != line.strip()]
    if len(filtered) == len(lines):
        return
    content = "\n".join(filtered)
    if content:
        content += "\n"
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
    log(f"Removed completed work from {path.name}: {line}")


def sync_assignments(
    config: Dict[str, Any],
    state: Dict[str, Any],
    append_active: bool = True,
) -> List[Dict[str, Any]]:
    response = api_call(config, "/api/work/mine")
    assignments = response.get("assignments", [])
    state["assignments"] = {item["assignment_id"]: item for item in assignments}
    if append_active:
        for item in assignments:
            if item.get("status") == "active" and not assignment_has_local_result(config, item):
                append_worktodo(config, item["worktodo_line"])
    return assignments


def request_work(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    active = [a for a in state["assignments"].values() if a.get("status") == "active"]
    target = min(4, max(1, int(config.get("cache", 1))))
    while len(active) < target:
        payload = {
            "work_type": config.get("work_type", "ANY"),
            "client_name": "GMRelay",
            "client_version": VERSION,
            "device_id": config["device_id"],
        }
        if config.get("min_exponent") is not None:
            payload["min_exponent"] = int(config["min_exponent"])
        if config.get("max_exponent") is not None:
            payload["max_exponent"] = int(config["max_exponent"])
        try:
            response = api_call(config, "/api/work/request", "POST", payload)
        except RuntimeError as exc:
            message = str(exc)
            if (
                "No work" in message
                or "No compatible work is available" in message
            ):
                log("No compatible work is currently available")
                return
            raise
        item = response["assignment"]
        state["assignments"][item["assignment_id"]] = {**item, "status": "active"}
        active.append(item)
        append_worktodo(config, item["worktodo_line"])
        log(f"Work assigned: {item['assignment_id']} check {item['check_number']}/{item['required_runs']}")


def request_specific_work(
    config: Dict[str, Any],
    request_type: str,
    exponent: Optional[int] = None,
    exponent_range: Optional[List[int]] = None,
    count: int = 1,
) -> None:
    canonical = REQUEST_TYPE_ALIASES.get(request_type.lower())
    if canonical is None:
        raise ValueError("Unknown request type. Use p1, ecm, prp, exact, or proth.")
    if exponent is not None and exponent_range is not None:
        raise ValueError("Use --exponent or --range, not both.")
    if exponent is not None and not 3 <= exponent <= 2_147_483_647:
        raise ValueError("--exponent must be between 3 and 2147483647")
    if exponent_range is not None:
        minimum, maximum = exponent_range
        if minimum < 3 or maximum > 2_147_483_647 or minimum > maximum:
            raise ValueError("Invalid exponent range")
    if count < 1 or count > 4:
        raise ValueError("--count must be between 1 and 4")
    if exponent is not None and count != 1:
        raise ValueError("An exact exponent request accepts only --count 1")

    workdir = Path(config["workdir"])
    workdir.mkdir(parents=True, exist_ok=True)
    with SingleInstance(workdir / ".gmrelay.lock"):
        state = load_state(config)
        sync_assignments(config, state, append_active=False)
        submit_results(config, state)
        checkin(config, state)
        sync_assignments(config, state, append_active=True)

        assigned = 0
        for _ in range(count):
            payload: Dict[str, Any] = {
                "work_type": canonical,
                "generate_if_missing": True,
                "client_name": "GMRelay",
                "client_version": VERSION,
                "device_id": config["device_id"],
            }
            if exponent is not None:
                payload["exact_exponent"] = exponent
            elif exponent_range is not None:
                payload["min_exponent"], payload["max_exponent"] = exponent_range
            try:
                response = api_call(config, "/api/work/request", "POST", payload)
            except RuntimeError as exc:
                if "No compatible work is available" in str(exc):
                    log("No additional compatible work is available for this request")
                    break
                raise
            item = response["assignment"]
            state["assignments"][item["assignment_id"]] = {**item, "status": "active"}
            append_worktodo(config, item["worktodo_line"])
            assigned += 1
            log(
                f"Requested {request_type}: {item['assignment_id']} "
                f"p={item['exponent']} check {item['check_number']}/{item['required_runs']}"
            )
        save_state(config, state)
        if assigned == 0:
            raise RuntimeError("No work was assigned for the requested type and exponent range")


def parse_worktodo_signature(line: str) -> Dict[str, Any]:
    try:
        work_type, payload = line.strip().split("=", 1)
        parts = [part.strip() for part in payload.split(",")]
        exponent = int(parts[0])
    except (ValueError, IndexError):
        return {}
    signature: Dict[str, Any] = {"work_type": work_type.upper(), "exponent": exponent}
    if signature["work_type"] == "GMPMINUS1" and len(parts) >= 3:
        signature.update({"B1": parts[1], "B2": parts[2]})
    elif signature["work_type"] == "GMECM" and len(parts) >= 4:
        signature.update({"B1": parts[1], "B2": parts[2], "curves": int(parts[3])})
        if len(parts) >= 5:
            signature["sigma"] = parts[4]
    return signature


def optional_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value)


def assignment_matches_result(assignment: Dict[str, Any], result: Dict[str, Any]) -> bool:
    try:
        exponent = int(result.get("exponent"))
    except (TypeError, ValueError):
        return False
    mode = str(result.get("mode", ""))
    if int(assignment.get("exponent", -1)) != exponent:
        return False
    if not compatible(str(assignment.get("work_type")), mode):
        return False

    signature = parse_worktodo_signature(str(assignment.get("worktodo_line", "")))
    if not signature:
        return True
    if signature.get("work_type") in ("GMPROTH", "GMPRP"):
        return True
    if signature.get("B1") != optional_text(result.get("B1")):
        return False
    result_b2 = optional_text(result.get("B2"))
    if result_b2 is not None and signature.get("B2") != result_b2:
        return False
    if signature.get("work_type") == "GMECM":
        try:
            if int(signature.get("curves")) != int(result.get("curves")):
                return False
        except (TypeError, ValueError):
            return False
        requested_sigma = optional_text(signature.get("sigma"))
        actual_sigma = optional_text(result.get("sigma"))
        if requested_sigma not in (None, "0") and actual_sigma is not None and requested_sigma != actual_sigma:
            return False
    return True


def assignment_has_local_result(config: Dict[str, Any], assignment: Dict[str, Any]) -> bool:
    workdir = Path(config["workdir"])
    for path in result_files(workdir):
        try:
            if path.stat().st_size > RESULT_LIMIT:
                continue
            result = json.loads(path.read_text(encoding="utf-8"))
            if assignment_matches_result(assignment, result):
                return True
        except (OSError, ValueError, json.JSONDecodeError):
            continue
    return False


def compatible(work_type: str, mode: str) -> bool:
    return {
        "GMPROTH": mode == "gm-proth",
        "GMPRP": mode == "gm-prp",
        "GMPMINUS1": mode == "gm-pm1",
        "GMECM": mode == "gm-ecm",
        "GMCHAIN": mode in ("gm-pm1", "gm-ecm"),
    }.get(work_type, False)


def result_files(workdir: Path) -> Iterable[Path]:
    for path in sorted(workdir.rglob("*.json")):
        name = path.name.lower()
        if name.startswith("gm_") and name.endswith("_result.json"):
            yield path


def submit_results(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    sent = set(state.get("sent", []))
    workdir = Path(config["workdir"])
    for path in result_files(workdir):
        try:
            if path.stat().st_size > RESULT_LIMIT:
                log(f"Skipped oversized file: {path}")
                continue
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in sent:
                continue
            result = json.loads(raw.decode("utf-8"))
            exponent = int(result.get("exponent"))
            mode = str(result.get("mode", ""))
            same_mode = [a for a in state["assignments"].values()
                         if a.get("status") == "active"
                         and int(a.get("exponent", -1)) == exponent
                         and compatible(str(a.get("work_type")), mode)]
            matches = [a for a in same_mode if assignment_matches_result(a, result)]
            if len(matches) > 1:
                log(f"Submission deferred because multiple assignments match {path}")
                continue
            if same_mode and not matches:
                log(f"Submission deferred because no active assignment has matching bounds for {path}")
                continue
            envelope: Dict[str, Any] = {"result": result}
            if matches:
                envelope["assignment_id"] = matches[0]["assignment_id"]
            response = api_call(config, "/api/submit", "POST", envelope)
            sent.add(digest)
            state["sent"] = list(sent)
            assignment = response.get("assignment")
            if assignment and assignment.get("completed"):
                aid = assignment["assignment_id"]
                if aid in state["assignments"]:
                    completed_item = state["assignments"][aid]
                    completed_item["status"] = "completed"
                    remove_worktodo_line(config, str(completed_item.get("worktodo_line", "")))
                log(f"Result submitted, assignment completed: {aid}")
                if assignment.get("required_runs") == 2:
                    log(f"Double-check: {assignment.get('double_check_status')}")
            else:
                log(f"Result submitted: {path.name}")
            save_state(config, state)
        except (OSError, ValueError, json.JSONDecodeError, RuntimeError) as exc:
            log(f"Error for {path}: {exc}")


def checkin(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    for item in list(state["assignments"].values()):
        if item.get("status") != "active":
            continue
        try:
            response = api_call(config, "/api/work/checkin", "POST", {"assignment_id": item["assignment_id"]})
            item["lease_expires_at"] = response["lease_expires_at"]
        except RuntimeError as exc:
            log(f"Check-in failed for {item['assignment_id']}: {exc}")


def run_cycle(config: Dict[str, Any]) -> None:
    workdir = Path(config["workdir"])
    workdir.mkdir(parents=True, exist_ok=True)
    with SingleInstance(workdir / ".gmrelay.lock"):
        state = load_state(config)
        sync_assignments(config, state, append_active=False)
        submit_results(config, state)
        checkin(config, state)
        sync_assignments(config, state, append_active=True)
        request_work(config, state)
        save_state(config, state)


def print_status(config: Dict[str, Any]) -> None:
    assignments = api_call(config, "/api/work/mine").get("assignments", [])
    if not assignments:
        print("No assigned work")
        return
    for item in assignments:
        print(f"{item['status']:9} {item['assignment_id']} {item['worktodo_line']} "
              f"check {item['check_number']}/{item['required_runs']} expires {item['lease_expires_at']}")


def return_assignment(config: Dict[str, Any], assignment_id: str) -> None:
    assignments = api_call(config, "/api/work/mine").get("assignments", [])
    item = next((row for row in assignments if row.get("assignment_id") == assignment_id), None)
    api_call(config, "/api/work/return", "POST", {"assignment_id": assignment_id})
    if item:
        remove_worktodo_line(config, str(item.get("worktodo_line", "")))
    print(f"Work returned: {assignment_id}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Get GMNet worktodo assignments and submit PrMers results",
        epilog=(
            "Examples: --request p1 --exponent 15317251 | "
            "--request ecm --range 15317251 15400000 --count 4 | "
            "--request prp --exponent 15317251 | "
            "--request exact --exponent 15317251"
        ),
    )
    p.add_argument("--version", action="version", version=f"GMRelay {VERSION}")
    p.add_argument("--config", type=Path, default=default_config_path())
    p.add_argument("--setup", action="store_true", help="advanced interactive configuration")
    p.add_argument("--join", metavar="NICKNAME", help="create a GMNet profile using only a nickname")
    p.add_argument("--start", nargs="?", const="", metavar="NICKNAME", help="join when needed, then run continuously")
    p.add_argument("--request", choices=tuple(REQUEST_TYPE_ALIASES), help="explicitly request P-1, ECM, PRP, or exact Proth work")
    scope = p.add_mutually_exclusive_group()
    scope.add_argument("--exponent", type=int, metavar="P", help="request work for one prime exponent")
    scope.add_argument("--range", nargs=2, type=int, metavar=("MIN", "MAX"), dest="exponent_range", help="request work inside an exponent range")
    p.add_argument("--count", type=int, default=1, help="number of assignments to request, from 1 to 4")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="synchronize once and exit")
    mode.add_argument("--loop", action="store_true", help="synchronize continuously")
    mode.add_argument("--status", action="store_true", help="show assigned work")
    mode.add_argument("--return-work", metavar="ASSIGNMENT_ID", help="return an assignment")
    return p


def run_loop(config: Dict[str, Any]) -> None:
    interval = max(60, int(config.get("interval", DEFAULT_INTERVAL)))
    while True:
        try:
            run_cycle(config)
        except Exception as exc:
            log(f"Cycle error: {exc}")
        time.sleep(interval)


def main() -> int:
    args = parser().parse_args()
    config_path = args.config.expanduser()
    try:
        if args.setup:
            setup(config_path)
            return 0
        if args.join:
            quick_join(config_path, args.join)
            return 0
        config = load_json(config_path, None)
        if args.start is not None:
            if not config:
                if not args.start.strip():
                    raise ValueError("First start requires a nickname: python3 gmrelay.py --start YOUR_NICKNAME")
                config = quick_join(config_path, args.start)
            config["server"] = normalize_server(config.get("server", DEFAULT_SERVER))
            run_loop(config)
            return 0
        if not config:
            print("Quick start: python3 gmrelay.py --start YOUR_NICKNAME", file=sys.stderr)
            print("Advanced setup: python3 gmrelay.py --setup", file=sys.stderr)
            return 2
        config["server"] = normalize_server(config.get("server", DEFAULT_SERVER))
        if args.request:
            request_specific_work(
                config,
                args.request,
                exponent=args.exponent,
                exponent_range=args.exponent_range,
                count=args.count,
            )
            return 0
        if args.exponent is not None or args.exponent_range is not None or args.count != 1:
            raise ValueError("--exponent, --range, and --count require --request")
        if args.status:
            print_status(config)
            return 0
        if args.return_work:
            return_assignment(config, args.return_work)
            return 0
        if args.loop:
            run_loop(config)
            return 0
        run_cycle(config)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
