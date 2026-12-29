# Changelog

## 0.5.0

- Added ten public Scholl/Otto SALBP instances and a benchmark runner.
- Added task-time calibration from observed cycle-time CSV exports.
- Unified the work-content lower-bound calculation with the worst-case balancing model.

# Changelog

## 0.3.0

- Added a deterministic Standard and Export product mix with worst-case variant-time balancing.
- Added a one-shift warm-up and explicit input and output analysis windows.
- Separated lead-time cohort metrics from output-window throughput metrics.
- Added demand service level, shortfall, demand attainment probability, output-window first-pass yield, waiting time, blocking time, and queue maxima.
- Made zero process variability deterministic.
- Validated precedence inside the simulation entry point.
- Added an exact dynamic program for contiguous partitions of a valid task sequence.
- Added a five-station robustness layout to compare capacity margin with the four-station lower-bound layout.
- Added percentile-bootstrap confidence intervals for per-layout metrics and paired differences.
- Added illustrative labor economics and a data dictionary.
- Added a raw-RPW versus partition benchmark.
- Added deterministic, warm-up, robustness, and output-artifact tests.


## 0.4.0

- Added JSON scenario configuration and explicit validation for scenario assumptions.
- Exposed process variability and rework probability as run parameters.
- Added an evidence-boundary audit document.
