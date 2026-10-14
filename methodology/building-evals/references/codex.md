# Local execution through Codex

Requires Python 3.11+ on macOS/Linux and an authenticated Codex CLI with `exec --json`,
`--output-schema`, and `debug prompt-input`. Uses existing CLI authentication.
No extra model service or Python dependency is required. Check the local CLI flags;
desktop-specific tools may not exist in the CLI.

Official references: [non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode),
[skill evals](https://developers.openai.com/blog/eval-skills).

## Interface

In an installed skill, run `python3 <skill-directory>/scripts/evals.py --help`.
In the kit source repository, use `python3 engine/codex.py --help`.
The supported commands are:

```
validate --suite <suite.json> --variants no-skill original
run --suite <suite.json> --campaign <directory> --variants no-skill original --split dev --repeats 3
compare <campaign-directory>
```

`validate --offline` checks suite inputs and selected skill snapshots without Codex.
Regular `validate` additionally inspects the CLI and effective skill catalog; it
does not call the model and therefore cannot confirm model service availability.
Both validation and execution accept `--bindings <bindings.local.json>`.

Keep machine-specific installed copies/aliases out of the shared suite:

```json
{
  "disable_skills": [
    "~/.agents/skills/my-skill/SKILL.md",
    "~/.codex/plugins/cache/my-plugin/skills/my-alias/SKILL.md"
  ]
}
```

These are example paths: inspect the actual installation before using them. Paths
in bindings expand `~`; relative paths resolve against the bindings file. They
are merged with `suite.disable_skills` and frozen in the campaign inputs.
The skill name and namespaced aliases are checked automatically; aliases with a
different name must be identified and listed explicitly. Isolation is not complete
if equivalent instructions remain available under an unknown alias.

Semantic grader calibration: `python3 engine/calibrate.py --suite <suite.json>
--output <new-directory>`, or `scripts/calibrate.py` in the installed skill.
It reads `calibration.json` beside the suite: a list of objects with `id`, `case`
(development case ID), `answer`, and `expected` (check ID to verdict).
Use `--samples` for a subset, `--bindings` for local paths, and `--codex` for an
explicit CLI binary. This makes actual model requests. Inspect the returned
evidence and confirm labels before accepting a new grader or a new suite.

`run --cases <id> --repeats 1` selects a pilot. Reusing a campaign skips completed
trial identities; it does not overwrite attempts or silently retry them. A partially
written attempt requires inspection. A changed runner, grader, scenario, model or
common configuration requires a new campaign. A new immutable variant can be added
to an existing campaign. `compare` refuses incompatible campaigns and duplicate trials.
`Ctrl+C` requests a graceful stop after the current attempt, including its judgment;
remaining planned attempts stay visibly incomplete and can be resumed later.

## Suite format (schema_version: 1)

Required top-level fields:

- `id`, `target_name`: stable lowercase identifiers / declared skill name.
- `disable_skills`: optional absolute SKILL.md paths of installed target copies and aliases.
  Prefer an empty list in a shared suite and a local bindings file on each machine.
  These are disabled only for the subprocess; existing user configuration is preserved.
- `variants`: mapping of IDs to `{ "skill": null }` for the baseline or a relative
  path to a snapshot directory containing SKILL.md and any required resources.
- `cases`: scenario objects described below.
- Optional `target_timeout_s` (600), `judge_timeout_s` (180).

Each case contains `id`, `split` (`dev` or `holdout`), a natural-language `prompt`,
`reference`, `source_material`, and `checks`. A check has an `id`, `criterion`,
`critical`, and optional `quote_required` (true). The initial implementation treats
all listed requirements as acceptance requirements; mark uncertainty instead of
creating a misleading numeric average.

Optional case fields:

- `files`: relative input paths mapped to text contents.
- `output`: expected output path, default `result.md`.
- `routes`: local HTTP routes mapped to `status`, `content_type`, and `body`.
  JSON objects are serialized automatically. `{{BASE_URL}}` is substituted in the
  request and response bodies. Only that case's routes are served.
- `required_reads`: routes that must have returned HTTP 200 during execution.
- `required_status`: route-to-status mapping for expected failures such as a 404.
- `no_http`: true for tasks that must not fetch the fixture server.
- `should_trigger`: false flags an observed successful read of the target skill
  as an unnecessary activation. Missing read evidence is reported as not observed,
  not as proof of internal behavior.

The bundled adapter currently targets text/Markdown artifact tasks with optional
local HTTP fixtures. A database agent, GUI workflow, binary artifact or arbitrary
tool needs additional setup and state checks; do not claim it is already covered.
The `checks` list is a model rubric, not a code-plugin interface. Deterministic
checks are implemented in the runner; task-specific state/schema checks require
code changes and known good/bad fixtures. Case input files are read-only by
acceptance criteria: use a separate `output` path for edits. The only allowed new
persistent file is that output; this adapter does not model arbitrary project changes.

## Execution and interpretation

The runner snapshots only SKILL.md and standard resource directories, excluding
prior evals, output folders and caches. It creates fresh temporary workspaces,
injects the selected snapshot as a project skill, verifies the effective skill
catalog, and launches Codex with the selected model and reasoning setting.
Temporary-project trust is passed as a process-local inline TOML table; it is not
persisted to the user's configuration. The common configuration is checked before
and after every trial. A change stops the batch for inspection.
The available common skill catalog and its SKILL.md hashes are frozen per campaign;
installing, removing or editing an unrelated skill requires a new campaign as well.
This does not freeze remote tool services or every resource referenced by other skills.
Workspaces are newly created outside the source project. Project AGENTS files,
dependencies and source trees are not automatically imported. Supply the necessary
input files in the suite or implement a project-aware adapter for that requirement.

Task commands can reach the local HTTP fixture server. The task prompt limits the
experiment to that server and local files. This is a controlled functional test,
not an adversarial network-isolation proof. Global user instructions and unrelated
skills remain part of the recorded common environment.

Task outputs, traces and HTTP logs are retained. A separate read-only Codex process
judges anonymized output against the rubric. Positive semantic judgments without
verbatim supporting excerpts become uncertain where a quote is required.

`REPORT.md` and `report.json` include all attempts, errors, disputes, operational
metrics and two samples for human review. No API price is inferred. An execution
or timeout error stops the batch for inspection; a genuine target-quality failure
does not. Do not claim complete coverage when planned attempts are missing.
