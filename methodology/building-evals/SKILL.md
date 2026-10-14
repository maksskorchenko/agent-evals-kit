---
name: building-evals
description: Design evaluations for agents, skills, tools, workflows, plugins, and harnesses; run supported skill evaluations through Codex CLI. Use for eval methodology, test suites, measurable quality criteria, regressions, or comparisons of versions and performance with and without a resource. Other execution environments require their own adapter.
---

# Building evaluations

Turn a product question into explicit evidence: tasks, observable outcomes, checks,
and a repeatable comparison. Distinguish designing an evaluation from implementing
and running it. A written test plan is not an executed evaluation.

## Determine the question and environment

Read the provided materials, target instructions/code, existing tests and real
failures first. Ask only for information that cannot be established from them.
Identify which question the user needs answered:

- Does this version meet its requirements?
- Does the skill improve performance compared with the same agent without it?
- Does a proposed version improve upon the previous version?

Specify the target, relevant users, representative inputs, desired final state,
forbidden side effects, and what evidence can actually be observed. A skill is
evaluated as part of its host/model/tool configuration, not as text in isolation.

Inspect the available execution environment. If the organization has not chosen a
runner or has unknown access constraints, prepare an engine-independent evaluation
design and explicitly list missing integration requirements. Do not require a new
platform, an API key, or a particular model solely to produce that design.

## Design the smallest useful evaluation

Use [the methodology](references/methodology.md) for grading, datasets and comparisons.
Choose realistic cases and acceptance criteria before changing the target. Separate
objective checks from semantic judgment, and keep operational metrics separate from
quality. Exact output wording and a particular tool order are not normally success
criteria. When a required step matters, justify it with an observable requirement.

For stateful targets, define setup/reset and the evidence needed to inspect final
state. Distinguish a successful clarification/refusal from an execution failure.
Keep a development subset and an untouched final-check subset when improving a
target. Freeze the candidate before inspecting final-check outcomes.

The user owns success criteria and meaningful tradeoffs. Resolve missing criteria,
material cost/access constraints, and scope changes with the user. Existing explicit
authorization remains valid; do not request approval after every document or routine
step. Do not silently broaden permissions, use live production data or publish results.

## Produce the appropriate deliverable

For design-only work, record the objective, cases, references/rubrics, acceptance
criteria, execution assumptions and missing integrations. Use the user's document
structure or [the evaluation template](references/evaluation-template.md); avoid
generating multiple documents that repeat the same content.

For executable work, produce a self-contained evaluation package with scenarios,
initial conditions, references, graders, an execution adapter, and a run command.
For local Codex tasks, read [the Codex implementation guide](references/codex.md).
The installed skill includes `scripts/evals.py`, `scripts/calibrate.py`, and a
starter suite in `assets/example-suite/`. When reading the source repository,
use `../../engine/codex.py` and `../../suites/example/` relative to this skill.
Keep new suites and results in the user's project, outside the installed skill.
Copy the example only as a format reference, then replace its cases and criteria
with the actual target's requirements before evaluating that target.

The supplied executor supports Codex skill variants producing text files, with
optional local HTTP fixtures. Do not represent a workflow or plugin as a skill
and claim its real integrations were exercised. For an unsupported target, deliver
the design and [adapter requirements](references/adapter-contract.md), explicitly
mark execution as pending, and implement an adapter only within the agreed scope.
The methodology remains usable without Codex.

## Validate, run, and explain

Validate grader behavior with deliberately good and bad outputs before trusting it.
Verify skill/config isolation before claiming an A/B comparison. Start with one
scenario, inspect its artifacts and grading evidence, and then run the authorized
batch. Record every attempt, including timeouts, technical failures and uncertain
judgments. Do not relabel failures or discard unsuccessful attempts to improve a score.

Use repeated trials to expose variability. Compare only runs with compatible inputs,
environment and graders. Judge semantic results in a separate context, blinded to the
variant name, and show a human representative outputs and disputed verdicts. A second
run of the same model is not an independent human ground truth.

Report achieved outcomes, concrete failures, timing/token usage, variability and
coverage limits. Never equate infrastructure passing its tests with the evaluated
skill being good. When improvements are requested, make a bounded change justified
by development cases, preserve the original, and respect the user's installation policy.
