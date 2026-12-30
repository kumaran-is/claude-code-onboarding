# Trace replay, golden data and TinyML

## Trace replay

Record the input to the pipeline, not only its output: raw value or count, unit, `uptime_ms`, `boot_id`,
state, calibration and configuration versions. Replay through the production code with an injected clock.

- A golden case is input, configuration and expected states and events, reviewed by a person.
- Label each case synthetic or captured. Synthetic data never stands as evidence of field behavior.
- Strip identifiers and personal data from captured traces before committing them.
- Compare floats with a stated tolerance per quantity; compare states and events exactly.
- Do not regenerate expected output to make a failure pass. A change needs a reason in review.
- Run the same cases in every language or runtime that implements the rules.

Minimum cases: nominal, true zero, disconnected, stale, uncalibrated, out of range, noise spike, slow drift,
threshold chatter, gap inside a persistence window, restart, clock step, duplicate and reordered input,
recovery.

A golden vector for the statistics, to check an implementation:

| Input | Result |
|---|---|
| Welford over `2,4,4,4,5,5,7,9` | mean 5, `m2` 32, sample variance 32/7, population variance 4 |
| EWMA, `a = 0.5`, seeded with the first sample | `2, 3, 3.5, 3.75, 4.375, 4.6875, 5.84375, 7.421875` |
| `x = 9`, mean 5, sigma 0, floor 0.5 | z = 8, no division by zero |

## TinyML (optional)

Start only when all of these hold:

1. The deterministic rule exists, is measured, and has a named shortfall.
2. There is representative labelled data, split so that one unit or one event never spans training and test.
3. The target has measured room for the model: flash, working memory, latency and energy.

Then:

- Compare on the same traces and report missed detections, false alarms, latency, memory and energy next to
  the baseline. No clear gain means no model.
- Test the quantized model on the target runtime. A desktop result is not a device result.
- Version model, preprocessing and labels together; tie them to the build digest.
- Run in shadow first. Missing, low-confidence or out-of-distribution input gives "can't tell".
- The model adds evidence. It does not clear a fault, mark a device healthy or command an output.

Check the chosen inference runtime's current official documentation for supported operators and targets.
