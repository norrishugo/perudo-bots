"""Local, trusted Python policy snapshots with content verification."""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
CLASS_NAMES = ("RandomAgent", "ProbabilityAgent", "BayesianAgent", "ConservativeAgent", "AggressiveAgent", "BluffAgent")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_hash(value) -> str:
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def freeze(checkpoint: str, root: Path = ROOT / "league" / "checkpoints") -> dict:
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", checkpoint):
        raise ValueError("Checkpoint ID must contain only letters, digits, underscore or hyphen")
    source = (ROOT / "perudo" / "agents.py").read_bytes()
    manifest = {"format": "perudo-policy-1", "id": checkpoint,
                "source_sha256": digest(source),
                "engine_sha256": digest((ROOT / "perudo" / "engine.py").read_bytes()),
                "classes": list(CLASS_NAMES)}
    folder = Path(root) / checkpoint
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "agents.py").write_bytes(source)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_policy(spec: dict, root: Path = ROOT / "league" / "checkpoints"):
    checkpoint = spec["checkpoint"]
    if not isinstance(checkpoint, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", checkpoint):
        raise ValueError("Invalid checkpoint ID")
    folder = Path(root) / checkpoint
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    source = (folder / "agents.py").read_bytes()
    if manifest.get("format") != "perudo-policy-1" or manifest.get("id") != checkpoint:
        raise ValueError("Invalid checkpoint manifest")
    if digest(source) != manifest["source_sha256"]:
        raise ValueError("Checkpoint source changed")
    if digest((ROOT / "perudo" / "engine.py").read_bytes()) != manifest["engine_sha256"]:
        raise ValueError("Engine changed: explicitly migrate checkpoints and version evaluation")
    if spec["class"] not in manifest["classes"] or spec["class"] not in CLASS_NAMES:
        raise ValueError("Unknown checkpoint class")
    # Relative .engine imports resolve to the verified current engine. Snapshot
    # classes never import the current agents module. Only load trusted code.
    module_name = "perudo._policy_" + manifest["source_sha256"]
    if module_name not in sys.modules:
        module_spec = importlib.util.spec_from_file_location(module_name, folder / "agents.py")
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module
        try:
            exec(compile(source, str(folder / "agents.py"), "exec"), module.__dict__)
        except Exception:
            del sys.modules[module_name]
            raise
    cls = getattr(sys.modules[module_name], spec["class"])
    parameters = spec.get("parameters", {})
    if "seed" in parameters:
        raise ValueError("Policy seeds are assigned by the schedule")
    cls(**parameters)  # Validate parameters before running any games.
    return lambda: cls(**parameters), manifest


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("id")
    print(json.dumps(freeze(parser.parse_args().id), indent=2))
