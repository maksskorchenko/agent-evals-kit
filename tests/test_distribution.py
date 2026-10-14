import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


ev = module(ROOT / "engine/codex.py", "portable_evals")
packager = module(ROOT / "scripts/package.py", "kit_packager")

# This test double exercises transport and artifact plumbing only. It is not
# a semantic grader, and its verdicts must never be reported as model evidence.
FAKE_CLI = '''#!/usr/bin/env python3
import json, os, re, sys
from pathlib import Path

if "--version" in sys.argv:
    print("fake-codex-for-packaging-test")
elif sys.argv[1:3] == ["debug", "prompt-input"]:
    common = Path(__file__).with_name("common.md")
    lines = ["### Available skills", "- helper: Test helper (file: " + str(common) + ")"]
    for skill in Path.cwd().glob(".agents/skills/*/SKILL.md"):
        name = re.search(r"^name: (.+)$", skill.read_text(), re.M).group(1)
        lines.append("- " + name + ": Test skill (file: " + str(skill) + ")")
    print(json.dumps([{"content": "\\n".join(lines)}]))
elif "exec" in sys.argv:
    prompt = sys.stdin.read()
    if "--output-schema" in sys.argv:
        rubric = json.loads(Path("rubric.json").read_text())
        answer = Path("answer.md").read_text()
        final = json.dumps({"checks": [{"id": c["id"], "verdict": "pass", "evidence": answer,
                          "reason": "Test double; not semantic evidence"} for c in rubric["checks"]]})
        if os.environ.get("EVAL_TEST_JUDGE_ERROR"):
            final = "invalid judge payload"
    else:
        if "Прочитай answer.md" in prompt or Path("rubric.json").exists() or Path("calibration.json").exists():
            raise RuntimeError("Reference leaked into target")
        output = re.search(r"сохрани итог в (.+?)\\. Исходные", prompt).group(1)
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(Path("policy.txt").read_text())
        final = "Test double completed"
    print(json.dumps({"type": "thread.started", "thread_id": str(Path.cwd())}))
    print(json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": final}}))
    print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 20, "cached_input_tokens": 5, "output_tokens": 3}}))
else:
    raise SystemExit(2)
'''


class DistributionTests(unittest.TestCase):
    def invoke(self, *args, cwd=None, env=None, expect=0):
        result = subprocess.run([sys.executable, *map(str, args)], cwd=cwd, env=env,
                                capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return result

    def test_offline_validation_needs_no_codex(self):
        result = self.invoke(ROOT / "engine/codex.py", "validate", "--suite", ROOT / "suites/example/suite.json",
                             "--variants", "no-skill", "original", "--offline", "--codex", "unavailable-cli")
        data = json.loads(result.stdout)
        self.assertTrue(data["valid"])
        self.assertFalse(data["runtime_checked"])
        self.assertEqual(len(data["variants"]), 2)

    def test_local_bindings_keep_shared_suite_portable(self):
        path, suite = ev.load_suite(ROOT / "suites/example/suite.json")
        with tempfile.TemporaryDirectory() as temp:
            bindings = Path(temp) / "bindings.local.json"
            ev.dump(bindings, {"disable_skills": ["alias/SKILL.md"]})
            bound = ev.apply_bindings(suite, bindings)
            self.assertEqual(bound["disable_skills"], [str(Path(temp).resolve() / "alias/SKILL.md")])
            self.assertEqual(suite["disable_skills"], [])
            self.assertNotEqual(ev.scenario_hash(bound), ev.scenario_hash(suite))
            ev.dump(bindings, {"model": "silently-change-model"})
            with self.assertRaises(ev.EvalError):
                ev.apply_bindings(suite, bindings)

    def test_missing_snapshot_and_duplicate_variants_rejected_offline(self):
        path, suite = ev.load_suite(ROOT / "suites/example/suite.json")
        with self.assertRaises(ev.EvalError):
            ev.validate_inputs(path, suite, ["original", "original"])
        suite["variants"]["original"]["skill"] = "absent"
        with self.assertRaises(OSError):
            ev.validate_inputs(path, suite, ["original"])

    def test_archive_is_reproducible_and_manifest_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            first = packager.build(Path(temp) / "one")
            second = packager.build(Path(temp) / "two")
            self.assertEqual(first["sha256"], second["sha256"])
            with zipfile.ZipFile(first["archive"]) as z:
                manifest = json.loads(z.read("agent-evals-kit/MANIFEST.json"))
                self.assertEqual(len(z.namelist()), len(manifest["files"]) + 1)
                for name, sha in manifest["files"].items():
                    self.assertFalse(Path(name).is_absolute())
                    self.assertNotIn("..", Path(name).parts)
                    self.assertFalse(set(Path(name).parts) & {"runs", "retired", ".git", "__pycache__"})
                    self.assertFalse(name.endswith(".local.json"))
                    self.assertEqual(hashlib.sha256(z.read("agent-evals-kit/" + name)).hexdigest(), sha)

    def test_install_is_idempotent_and_preserves_existing_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "проект с пробелами"
            project.mkdir()
            command = [ROOT / "scripts/install.py", "--project", project]
            first = json.loads(self.invoke(*command).stdout)
            self.assertEqual(first["status"], "installed")
            self.assertEqual(json.loads(self.invoke(*command).stdout)["status"], "already_installed")
            skill = Path(first["skill"])
            (skill / "SKILL.md").write_text("User edits")
            self.invoke(*command, expect=2)
            self.assertEqual((skill / "SKILL.md").read_text(), "User edits")

    def test_unpacked_installed_skill_runs_without_source_checkout(self):
        with tempfile.TemporaryDirectory(prefix="eval-distribution-") as temp:
            temp = Path(temp).resolve()
            release = packager.build(temp / "release")
            unpacked = temp / "распаковано с пробелами"
            with zipfile.ZipFile(release["archive"]) as z:
                z.extractall(unpacked)
            project = temp / "другой проект"
            project.mkdir()
            self.invoke(unpacked / "agent-evals-kit/scripts/install.py", "--project", project, cwd=temp)
            skill = project / ".agents/skills/building-evals"
            shutil.rmtree(unpacked)
            suite_dir = project / "evals/example"
            shutil.copytree(skill / "assets/example-suite", suite_dir)
            suite_path = suite_dir / "suite.json"
            suite = ev.read_json(suite_path)
            suite["cases"][0]["output"] = "nested/итог отчёт.md"
            ev.dump(suite_path, suite)
            fake = temp / "fake-codex"
            fake.write_text(FAKE_CLI)
            fake.chmod(0o755)
            (temp / "common.md").write_text("---\nname: helper\n---\nTest helper.")
            # Only the test subprocess gets this synthetic Codex config directory.
            config = temp / "test-codex-config"
            config.mkdir()
            (config / "config.toml").write_text('model = "test-model"\nmodel_reasoning_effort = "low"\n')
            env = {**os.environ, "CODEX_HOME": str(config), "PYTHONDONTWRITEBYTECODE": "1"}
            engine = skill / "scripts/evals.py"
            base = ["--suite", suite_path, "--variants", "no-skill", "original", "--codex", fake]
            self.invoke(engine, "validate", *base, cwd=temp, env=env)
            campaign = project / "runs/pilot"
            self.invoke(engine, "run", *base, "--campaign", campaign, "--cases", "policy-summary",
                        "--repeats", "1", cwd=temp, env=env)
            self.invoke(engine, "compare", campaign, cwd=temp, env=env)
            report = ev.read_json(campaign / "report.json")
            self.assertEqual([r["status"] for r in report["results"]], ["pass", "pass"])
            self.assertEqual(report["incomplete"], [])
            for row in report["results"]:
                trial = campaign / "trials/policy-summary" / row["variant"] / "1"
                self.assertTrue((trial / "artifacts/nested/итог отчёт.md").is_file())
                events = [json.loads(s) for s in (trial / "target/events.jsonl").read_text().splitlines()]
                work = Path(events[0]["thread_id"])
                self.assertFalse(work.exists(), "Temporary workspace was not cleaned")
                catalog = ev.read_json(trial / "catalog.json")
                targets = [e for e in catalog if e["name"] == suite["target_name"]]
                self.assertEqual(len(targets), 0 if row["variant"] == "no-skill" else 1)
            self.assertIn("artifacts/nested/%", (campaign / "REPORT.md").read_text())
            # Completed attempts must be preserved if the command is repeated.
            saved = (campaign / "trials/policy-summary/original/1/result.json").read_bytes()
            self.invoke(engine, "run", *base, "--campaign", campaign, "--cases", "policy-summary",
                        "--repeats", "1", cwd=temp, env=env)
            self.assertEqual(saved, (campaign / "trials/policy-summary/original/1/result.json").read_bytes())
            # Broken judge output must remain visible as needs_review.
            review = project / "runs/judge-error"
            self.invoke(engine, "run", *base, "--campaign", review, "--cases", "policy-summary", "--repeats", "1",
                        cwd=temp, env={**env, "EVAL_TEST_JUDGE_ERROR": "1"})
            self.assertEqual({r["status"] for r in ev.read_json(review / "report.json")["results"]}, {"needs_review"})
            self.invoke(skill / "scripts/calibrate.py", "--help", cwd=temp, env=env)


if __name__ == "__main__":
    unittest.main()
