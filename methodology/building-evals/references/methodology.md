# Evaluation methodology

## Evidence and graders

- Check numbers, schemas, file content, tool outcomes and environment state with code
  when correctness can be established reliably. A successful tool invocation is not
  proof that the intended state change happened.
- Use a rubric for open-ended output. Each criterion needs an operational definition,
  an explicit pass/fail/uncertain decision and supporting evidence. Require quotes
  that actually occur in the evaluated artifact where positive claims need support.
- Treat judgment/extraction performed by an LLM as model-based, even if code later
  aggregates the result. Validate it using human-reviewed examples and known errors.
- Observe trajectories to locate mistakes, unauthorized changes and wasted actions.
  Do not prescribe one exact trajectory where several routes are valid.

## Datasets

Prefer real requests and past failures. Synthetic cases can close coverage gaps;
keep their provenance and review their references. Do not discard difficult cases
merely because models disagree: send ambiguous labels for human review.

Include ordinary tasks, boundaries, failure recovery and adjacent requests that
should not trigger the skill. For comparisons with/without a skill, use the same
natural request; explicitly naming an unavailable skill in the baseline changes
the task. Test explicit invocation separately if needed.

Freeze sources or fixtures for comparable tests. Live integration tests answer a
different question and should be identified as such. Keep expected answers outside
the target's input. Preserve immutable scenario and skill snapshots with hashes.

## Metrics and decisions

Report success by scenario and critical failures separately. A high average does
not compensate for violating a must-pass constraint. Record technical failures and
uncertain evaluations instead of treating them as successes or silently dropping them.
Show the denominator and completed/planned attempts. Small suites give diagnostic
evidence; they do not establish production reliability or statistical significance.

For A/B tests, fix model, reasoning setting, tools, common instructions, initial state,
dataset and graders. Repeat and interleave variants. Keep input, cached-input and
output tokens distinguishable; measure elapsed time; do not infer money from tokens
without the relevant tariff and billing model.

Retain development and final-check subsets. Do not tune the target after seeing
final-check failures and still describe that subset as untouched. Any later tuning
requires a new final-check set or an explicit change in the claim.
