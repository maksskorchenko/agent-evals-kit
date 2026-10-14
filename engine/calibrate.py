"""Evaluate fixed good/bad outputs with the real semantic judge; no target runs."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys

spec = importlib.util.spec_from_file_location("evals", Path(__file__).with_name("evals.py" if Path(__file__).with_name("evals.py").exists() else "codex.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--bindings", type=Path)
    parser.add_argument("--samples", nargs="+")
    args = parser.parse_args()
    suite_path, suite = ev.load_suite(args.suite)
    suite = ev.apply_bindings(suite, args.bindings)
    samples = ev.read_json(suite_path.parent / "calibration.json")
    if args.samples:
        requested = set(args.samples)
        samples = [s for s in samples if s["id"] in requested]
        if {s["id"] for s in samples} != requested:
            raise ev.EvalError("Unknown calibration sample")
    cases = {c["id"]: c for c in suite["cases"] if c["split"] == "dev"}
    if not isinstance(samples, list) or not samples:
        raise ev.EvalError("Calibration requires known good and bad samples")
    seen = set()
    for sample in samples:
        ev.identifier(sample["id"])
        if sample["id"] in seen or sample["case"] not in cases:
            raise ev.EvalError("Duplicate sample ID or unknown development case")
        seen.add(sample["id"])
        checks = {c["id"] for c in cases[sample["case"]]["checks"]}
        if not sample.get("expected") or set(sample["expected"]) - checks:
            raise ev.EvalError("Calibration expectations must identify existing checks")
        if any(v not in ("pass", "fail", "uncertain") for v in sample["expected"].values()):
            raise ev.EvalError("Invalid expected verdict")
    settings = ev.effective_settings()
    args.output.mkdir(parents=True, exist_ok=True)
    identity = {"settings": settings,
                "codex_version": ev.checked_command([args.codex, "--version"]).strip(),
                "runner_sha256": ev.digest(Path(ev.__file__).read_bytes()),
                "samples_sha256": ev.digest(samples), "scenario_sha256": ev.scenario_hash(suite)}
    if (args.output / "manifest.json").exists():
        if ev.read_json(args.output / "manifest.json") != identity:
            raise ev.EvalError("Calibration inputs changed; choose a new output directory")
    ev.dump(args.output / "manifest.json", identity)
    results = []
    for sample in samples:
        out = args.output / sample["id"]
        if (out / "grading.json").exists():
            result = ev.read_json(out / "grading.json")
        else:
            print("Calibrating: " + sample["id"], flush=True)
            result = ev.judge_result(args.codex, settings, suite["disable_skills"], cases[sample["case"]],
                                     sample["answer"], "", out, suite.get("judge_timeout_s", 180))
        actual = {c["id"]: c["verdict"] for c in result["checks"]}
        matches = all(actual.get(cid) == verdict for cid, verdict in sample["expected"].items()) and not result["error"]
        row = {"sample": sample["id"], "matched": matches, "expected": sample["expected"], "actual": actual, "error": result["error"]}
        results.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        if result["error"]:
            break
    ev.dump(args.output / "CALIBRATION.json", {"passed": all(r["matched"] for r in results), "results": results})
    return 0 if all(r["matched"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
