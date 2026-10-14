import importlib.util
import json
import pathlib
import tempfile
import unittest
import urllib.request
from unittest import mock

MODULE = pathlib.Path(__file__).resolve().parents[1] / "engine/codex.py"
spec = importlib.util.spec_from_file_location("evals", MODULE)
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


class EvalsTests(unittest.TestCase):
    def example_suite(self):
        return {"schema_version": 1, "id": "sample", "target_name": "sample",
                "disable_skills": [], "variants": {"no-skill": {"skill": None}},
                "cases": [{"id": "case", "split": "dev", "prompt": "Create a document",
                           "reference": "A complete document", "checks": [
                               {"id": "complete", "criterion": "Document is complete", "critical": True}]}]}

    def test_validate_rejects_missing_reference_and_inconsistent_fixtures(self):
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "suite.json"
            suite = self.example_suite()
            ev.dump(path, suite)
            ev.load_suite(path)
            suite["cases"][0].pop("reference")
            ev.dump(path, suite)
            with self.assertRaisesRegex(ev.EvalError, "reference"):
                ev.load_suite(path)
            suite = self.example_suite()
            suite["cases"][0]["required_reads"] = ["/absent"]
            ev.dump(path, suite)
            with self.assertRaisesRegex(ev.EvalError, "routes"):
                ev.load_suite(path)
            suite["cases"][0]["routes"] = {"/absent": {"status": 404}}
            ev.dump(path, suite)
            with self.assertRaisesRegex(ev.EvalError, "returns an error"):
                ev.load_suite(path)

    def test_common_skill_mutation_invalidates_comparison(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            common = root / "common.md"
            common.write_text("Stable instructions")
            catalog = [{"name": "common", "path": str(common)}]
            ev.dump(root / "campaign.json", {})
            expected = ev.check_common_catalog(root, catalog, "sample")
            # The tested variant itself may differ and is excluded from common context.
            with_target = catalog + [{"name": "sample", "path": str(root / "variant.md")}]
            self.assertEqual(expected, ev.check_common_catalog(root, with_target, "sample"))
            common.write_text("Changed instructions")
            with self.assertRaisesRegex(ev.EvalError, "Common skill"):
                ev.check_common_catalog(root, catalog, "sample")

    def test_interrupt_finishes_current_trial_and_stops_next(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            suite_path = root / "suite.json"
            ev.dump(suite_path, self.example_suite())
            prior_handler = ev.signal.getsignal(ev.signal.SIGINT)

            def finish_current(*args):
                ev.signal.raise_signal(ev.signal.SIGINT)
                return {"status": "pass"}

            with mock.patch.object(ev, "effective_settings", return_value={"model": "test", "reasoning_effort": "low"}), \
                 mock.patch.object(ev, "checked_command", return_value="codex test"), \
                 mock.patch.object(ev, "run_trial", side_effect=finish_current) as run, \
                 mock.patch("builtins.print"):
                code = ev.main(["run", "--suite", str(suite_path), "--campaign", str(root / "run"),
                                "--variants", "no-skill", "--repeats", "3"])
            self.assertEqual(code, 130)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(ev.signal.getsignal(ev.signal.SIGINT), prior_handler)

    def test_catalog_resolves_aliases_and_namespaces(self):
        raw = [{"content": "- `r0` = `/tmp/personal`\n### Available skills\n- example-policy-brief: Extract features (file: r0/kb/SKILL.md)\n- sol-ai:example-policy-brief: Alias (file: /tmp/plugin/SKILL.md)"}]
        self.assertEqual(ev.catalog_from_prompt(raw), [
            {"name": "example-policy-brief", "path": str(pathlib.Path("/tmp/personal/kb/SKILL.md").resolve())},
            {"name": "sol-ai:example-policy-brief", "path": str(pathlib.Path("/tmp/plugin/SKILL.md").resolve())}])

    def test_case_server_isolated_and_records_non_200(self):
        with ev.FixtureServer({"/missing": {"status": 404, "body": "Missing"},
                               "/api": {"body": {"next": "{{BASE_URL}}/next"}}}) as server:
            data = json.load(urllib.request.urlopen(server.base_url + "/api"))
            self.assertEqual(data["next"], server.base_url + "/next")
            with self.assertRaises(urllib.error.HTTPError) as failure:
                urllib.request.urlopen(server.base_url + "/missing")
            failure.exception.close()
            self.assertEqual([(r["path"], r["status"]) for r in server.requests], [("/api", 200), ("/missing", 404)])
        with ev.FixtureServer({}) as fresh:
            self.assertEqual(fresh.requests, [])
            with self.assertRaises(urllib.error.HTTPError) as failure:
                urllib.request.urlopen(fresh.base_url + "/api")
            failure.exception.close()

    def test_snapshot_excludes_prior_evaluation_answers(self):
        with tempfile.TemporaryDirectory() as temp:
            base = pathlib.Path(temp)
            source = base / "source"
            source.mkdir()
            (source / "SKILL.md").write_text("---\nname: sample\n---")
            for directory in ("evals", "outputs", "scripts", "scripts/__pycache__"):
                (source / directory).mkdir(parents=True, exist_ok=True)
            (source / "evals/answers.json").write_text("secret expected answer")
            (source / "scripts/tool.py").write_text("print('ok')")
            (source / "scripts/__pycache__/tool.pyc").write_bytes(b"cache")
            hashes = ev.snapshot_skill(source, base / "snapshot")
            self.assertEqual(set(hashes), {"SKILL.md", "scripts/tool.py"})

    def test_bad_event_stream_is_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            p = pathlib.Path(temp) / "events.jsonl"
            p.write_text('{"type":"turn.completed","usage":{"input_tokens":3}}\nnot-json\n')
            events, errors = ev.parse_events(p)
            self.assertEqual(len(events), 1)
            self.assertEqual(len(errors), 1)

    def test_cached_tokens_not_double_counted(self):
        result = ev.event_summary([{"type": "turn.completed", "usage": {
            "input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 10}}])
        self.assertEqual(result["usage"]["input_tokens"], 100)
        self.assertEqual(result["usage"]["cached_input_tokens"], 80)

    def test_missing_usage_is_unknown(self):
        self.assertIsNone(ev.event_summary([])["usage"])

    def test_positive_judge_evidence_must_be_real(self):
        checks = [{"id": "fact", "critical": True}]
        judged = {"checks": [{"id": "fact", "verdict": "pass", "evidence": "invented quote", "reason": "OK"}]}
        result = ev.normalize_judgment(judged, checks, "actual answer")
        self.assertEqual(result[0]["verdict"], "uncertain")

    def test_missing_or_duplicate_judge_checks_rejected(self):
        checks = [{"id": "fact", "critical": True}]
        with self.assertRaises(ev.EvalError):
            ev.normalize_judgment({"checks": []}, checks, "answer")
        row = {"id": "fact", "verdict": "pass", "evidence": "answer", "reason": "OK"}
        with self.assertRaises(ev.EvalError):
            ev.normalize_judgment({"checks": [row, row]}, checks, "answer")

    def test_judge_failure_never_passes(self):
        self.assertEqual(ev.aggregate_status([], {"checks": [], "error": "timeout"}), "needs_review")

    def test_known_missing_source_and_input_mutation_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            work = pathlib.Path(temp)
            (work / "source.md").write_text("original")
            before = ev.file_hashes(work)
            (work / "source.md").write_text("changed")
            (work / "result.md").write_text("output")
            case = {"required_reads": ["/article"]}
            execution = {"ok": True, "exit_code": 0, "timed_out": False, "parse_errors": []}
            checks, _ = ev.deterministic_checks(case, work, before, [], execution)
            results = {c["id"]: c["verdict"] for c in checks}
            self.assertEqual(results["inputs-unchanged"], "fail")
            self.assertEqual(results["required-sources-read"], "fail")

    def test_errors_stay_in_denominator(self):
        rows = [{"variant": "v", "case_id": "a", "status": "pass"},
                {"variant": "v", "case_id": "a", "status": "error"},
                {"variant": "v", "case_id": "a", "status": "needs_review"}]
        stats = ev.summarize(rows)["v"]
        self.assertEqual(stats["attempts"], 3)
        self.assertAlmostEqual(stats["pass_rate"], 1 / 3)

    def test_paths_cannot_escape_workspace(self):
        for p in ("../answer", "/absolute/answer", "a/../../answer"):
            with self.assertRaises(ev.EvalError):
                ev.relative_path(p)

    def test_timeout_and_malformed_output_are_execution_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            fake = root / "fakecodex"
            fake.write_text("#!/usr/bin/env python3\nimport time\ntime.sleep(10)\n")
            fake.chmod(0o755)
            settings = {"model": "test", "reasoning_effort": "low"}
            result = ev.execute(str(fake), settings, [], root, "test", root / "out", 0.2)
            self.assertTrue(result["timed_out"])
            self.assertFalse(result["ok"])
            fake.write_text("#!/usr/bin/env python3\nprint('not JSON')\n")
            result = ev.execute(str(fake), settings, [], root, "test", root / "out2", 5)
            self.assertTrue(result["parse_errors"])
            self.assertFalse(result["ok"])

    def test_campaign_rejects_changed_model_and_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            skill = root / "original"
            skill.mkdir()
            (skill / "SKILL.md").write_text("---\nname: sample\n---\nOriginal")
            suite = {"id": "sample", "cases": [], "variants": {"original": {"skill": "original"}}}
            settings = {"model": "fixed", "reasoning_effort": "high"}
            with mock.patch.object(ev, "checked_command", return_value="codex test"):
                campaign, _ = ev.campaign_setup(root / "run", root / "suite.json", suite, settings, "codex", ["original"])
                with self.assertRaises(ev.EvalError):
                    ev.campaign_setup(campaign, root / "suite.json", suite, {**settings, "model": "other"}, "codex", ["original"])
                (campaign / "snapshots/original/SKILL.md").write_text("tampered")
                with self.assertRaises(ev.EvalError):
                    ev.campaign_setup(campaign, root / "suite.json", suite, settings, "codex", ["original"])

    def test_project_trust_override_uses_inline_table(self):
        with tempfile.TemporaryDirectory(prefix="eval.with.dot-") as temp:
            root = pathlib.Path(temp)
            fake = root / "fakecodex"
            fake.write_text("#!/usr/bin/env python3\nimport sys,json\nfrom pathlib import Path\nPath('argv.json').write_text(json.dumps(sys.argv))\nprint(json.dumps({'type':'turn.completed','usage':{}}))\n")
            fake.chmod(0o755)
            ev.execute(str(fake), {"model": "test", "reasoning_effort": "low"}, [],
                       root, "test", root / "out", 5)
            args = json.loads((root / "argv.json").read_text())
            override = next(a for a in args if a.startswith("projects="))
            table = ev.tomllib.loads(override)["projects"]
            self.assertEqual(table, {str(root.resolve()): {"trust_level": "trusted"}})

    def test_isolation_rejects_alias_leak(self):
        raw = [{"content": "### Available skills\n- other: harmless (file: /tmp/other/SKILL.md)\n- sol-ai:example-policy-brief: alias (file: /tmp/alias/SKILL.md)"}]
        with mock.patch.object(ev, "checked_command", return_value=json.dumps(raw)):
            with self.assertRaises(ev.EvalError):
                ev.preflight("codex", {"reasoning_effort": "high"}, [], pathlib.Path("/tmp"), None, "example-policy-brief")

    def test_completed_attempt_is_not_rerun(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            saved = root / "trials/case/original/1/result.json"
            ev.dump(saved, {"status": "fail", "evidence": "preserve this failure"})
            with mock.patch.object(ev, "execute", side_effect=AssertionError("must not execute")):
                result = ev.run_trial("codex", {}, root / "suite.json", {}, root,
                                      {"id": "case"}, "original", 1)
            self.assertEqual(result["status"], "fail")

    def test_transient_context_not_inherited(self):
        with mock.patch.dict(ev.os.environ, {"CODEX_THREAD_ID": "parent-thread", "CODEX_SESSION_ID": "parent-session", "PATH": "/bin"}):
            env = ev.clean_env()
            self.assertNotIn("CODEX_THREAD_ID", env)
            self.assertNotIn("CODEX_SESSION_ID", env)
            self.assertEqual(env["PATH"], "/bin")


if __name__ == "__main__":
    unittest.main()
