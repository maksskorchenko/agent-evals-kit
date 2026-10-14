#!/usr/bin/env python3
"""Assemble a self-contained building-evals skill in a project or personal directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


def install(destination):
    destination = destination.expanduser().absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".evals-install-", dir=destination.parent) as temp:
        stage = Path(temp) / "building-evals"
        shutil.copytree(ROOT / "methodology/building-evals", stage,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        (stage / "scripts").mkdir()
        shutil.copyfile(ROOT / "engine/codex.py", stage / "scripts/evals.py")
        shutil.copyfile(ROOT / "engine/calibrate.py", stage / "scripts/calibrate.py")
        shutil.copytree(ROOT / "suites/example", stage / "assets/example-suite")
        manifest = {"kit_version": (ROOT / "VERSION").read_text().strip(), "files": hashes(stage)}
        (stage / "installation.json").write_text(json.dumps(manifest, indent=2) + "\n")
        if destination.exists() or destination.is_symlink():
            if destination.is_dir() and hashes(destination) == hashes(stage):
                return {"status": "already_installed", "skill": str(destination)}
            raise ValueError(f"Existing skill differs; it was not replaced: {destination}. "
                             "Review or move that directory before installing a different version.")
        stage.rename(destination)
    return {"status": "installed", "skill": str(destination)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--project", type=Path, help="Existing project; install in .agents/skills/building-evals")
    target.add_argument("--personal", action="store_true", help="Install in CODEX_HOME/skills/building-evals")
    args = parser.parse_args(argv)
    try:
        if args.project is not None:
            if not args.project.is_dir():
                raise ValueError(f"Project directory does not exist: {args.project}")
            destination = args.project.resolve() / ".agents/skills/building-evals"
        else:
            destination = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "skills/building-evals"
        print(json.dumps(install(destination), ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        parser.exit(2, f"ERROR: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
