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

VERSION = "1.1.0"
USER_AGENT = f"GMRelay/{VERSION} Python/{platform.python_version()}"
WORK_TYPES = ("ANY", "GMPROTH", "GMPRP", "GMPMINUS1", "GMECM", "GMCHAIN")
RESULT_LIMIT = 16 * 1024
DEFAULT_INTERVAL = 900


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
        raise RuntimeError(f"Impossible de lire {path}: {exc}") from exc


def normalize_server(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.netloc or parsed.path not in ("", "/"):
        raise ValueError("URL attendue sous la forme https://nom-du-site")
    if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("HTTP non chiffré refusé hors développement local")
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
        raise RuntimeError(f"Connexion API impossible: {exc}") from exc
    if not isinstance(result, dict) or result.get("ok") is False:
        raise RuntimeError(result.get("error", {}).get("message", "Réponse API invalide"))
    return result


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
                raise RuntimeError(f"Une autre instance semble active: {self.path}")
        os.write(self.fd, f"{os.getpid()}\n".encode("ascii"))
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
        self.path.unlink(missing_ok=True)


def setup(config_path: Path) -> None:
    current = load_json(config_path, {})
    print("Configuration GMRelay")
    server_default = current.get("server", "")
    server = input(f"Adresse GMNet [{server_default}]: ").strip() or server_default
    server = normalize_server(server)
    workdir_default = current.get("workdir", str(Path.cwd()))
    workdir = Path(input(f"Répertoire PrMers [{workdir_default}]: ").strip() or workdir_default).expanduser().resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    work_type_default = current.get("work_type", "ANY")
    work_type = (input(f"Type préféré {WORK_TYPES} [{work_type_default}]: ").strip() or work_type_default).upper()
    if work_type not in WORK_TYPES:
        raise ValueError("Type de travail invalide")
    cache_default = int(current.get("cache", 1))
    cache = int(input(f"Nombre de travaux actifs à conserver [{cache_default}]: ").strip() or cache_default)
    if cache < 1 or cache > 4:
        raise ValueError("Le cache doit être compris entre 1 et 4")
    key = getpass.getpass("Clé API gm_live_: ").strip() or current.get("api_key", "")
    if not key.startswith("gm_live_") or len(key) < 48:
        raise ValueError("Clé API invalide")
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
    print(f"Configuration enregistrée dans {config_path}")
    if os.name != "nt":
        print("Permissions du fichier: 600")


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
    log(f"Ajouté à {path.name}: {line}")


def sync_assignments(config: Dict[str, Any], state: Dict[str, Any]) -> List[Dict[str, Any]]:
    response = api_call(config, "/api/work/mine")
    assignments = response.get("assignments", [])
    state["assignments"] = {item["assignment_id"]: item for item in assignments}
    for item in assignments:
        if item.get("status") == "active":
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
        try:
            response = api_call(config, "/api/work/request", "POST", payload)
        except RuntimeError as exc:
            if "Aucun travail" in str(exc):
                log("Aucun nouveau travail compatible disponible")
                return
            raise
        item = response["assignment"]
        state["assignments"][item["assignment_id"]] = {**item, "status": "active"}
        active.append(item)
        append_worktodo(config, item["worktodo_line"])
        log(f"Travail attribué: {item['assignment_id']} check {item['check_number']}/{item['required_runs']}")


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
                log(f"Ignoré, fichier trop grand: {path}")
                continue
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in sent:
                continue
            result = json.loads(raw.decode("utf-8"))
            exponent = int(result.get("exponent"))
            mode = str(result.get("mode", ""))
            matches = [a for a in state["assignments"].values()
                       if a.get("status") == "active"
                       and int(a.get("exponent", -1)) == exponent
                       and compatible(str(a.get("work_type")), mode)]
            if len(matches) > 1:
                log(f"Soumission différée, plusieurs assignments possibles pour {path}")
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
                    state["assignments"][aid]["status"] = "completed"
                log(f"Résultat soumis, travail terminé: {aid}")
                if assignment.get("required_runs") == 2:
                    log(f"Double-check: {assignment.get('double_check_status')}")
            else:
                log(f"Résultat soumis: {path.name}")
            save_state(config, state)
        except (OSError, ValueError, json.JSONDecodeError, RuntimeError) as exc:
            log(f"Erreur pour {path}: {exc}")


def checkin(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    for item in list(state["assignments"].values()):
        if item.get("status") != "active":
            continue
        try:
            response = api_call(config, "/api/work/checkin", "POST", {"assignment_id": item["assignment_id"]})
            item["lease_expires_at"] = response["lease_expires_at"]
        except RuntimeError as exc:
            log(f"Check-in impossible pour {item['assignment_id']}: {exc}")


def run_cycle(config: Dict[str, Any]) -> None:
    workdir = Path(config["workdir"])
    workdir.mkdir(parents=True, exist_ok=True)
    with SingleInstance(workdir / ".gmrelay.lock"):
        state = load_state(config)
        sync_assignments(config, state)
        submit_results(config, state)
        checkin(config, state)
        sync_assignments(config, state)
        request_work(config, state)
        save_state(config, state)


def print_status(config: Dict[str, Any]) -> None:
    assignments = api_call(config, "/api/work/mine").get("assignments", [])
    if not assignments:
        print("Aucun travail attribué")
        return
    for item in assignments:
        print(f"{item['status']:9} {item['assignment_id']} {item['worktodo_line']} "
              f"check {item['check_number']}/{item['required_runs']} expires {item['lease_expires_at']}")


def return_assignment(config: Dict[str, Any], assignment_id: str) -> None:
    api_call(config, "/api/work/return", "POST", {"assignment_id": assignment_id})
    print(f"Travail retourné: {assignment_id}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Obtenir des worktodo GMNet et soumettre les résultats PrMers")
    p.add_argument("--version", action="version", version=f"GMRelay {VERSION}")
    p.add_argument("--config", type=Path, default=default_config_path())
    p.add_argument("--setup", action="store_true", help="configuration interactive")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="une synchronisation puis quitter")
    mode.add_argument("--loop", action="store_true", help="synchroniser en continu")
    mode.add_argument("--status", action="store_true", help="afficher les travaux")
    mode.add_argument("--return-work", metavar="ASSIGNMENT_ID", help="retourner un travail")
    return p


def main() -> int:
    args = parser().parse_args()
    try:
        if args.setup:
            setup(args.config.expanduser())
            return 0
        config = load_json(args.config.expanduser(), None)
        if not config:
            print("Lance d’abord: python3 gmrelay.py --setup", file=sys.stderr)
            return 2
        config["server"] = normalize_server(config["server"])
        if args.status:
            print_status(config)
            return 0
        if args.return_work:
            return_assignment(config, args.return_work)
            return 0
        if args.loop:
            interval = max(60, int(config.get("interval", DEFAULT_INTERVAL)))
            while True:
                try:
                    run_cycle(config)
                except Exception as exc:
                    log(f"Cycle en erreur: {exc}")
                time.sleep(interval)
        run_cycle(config)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"Erreur: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
