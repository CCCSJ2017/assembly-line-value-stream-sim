# Assembly Line Balance, Capacity, and Task-Level Flow Simulation

This repository is a reproducible industrial-engineering portfolio project for a self-built actuator assembly scenario. It combines precedence-constrained line balancing, a task-level discrete-event simulator, finite-buffer blocking, capacity analysis, paired stochastic replications, bootstrap confidence intervals, an illustrative labor-cost calculation, and a public SALBP benchmark adapter.

The scenario remains synthetic. The project demonstrates a method and an analysis workflow. It does not represent a measured factory improvement.

> **v2.0.0 update:** adds standard-time measurement, ECRS action table, layout/material-flow analysis, Kanban and SMED calculations, and 30-replication robustness runs. See [`V2_UPGRADE.md`](V2_UPGRADE.md) for commands, outputs, metric caveats, and interview-ready summary.

> **v2.1.0 update:** closes the IE improvement loop by feeding ECRS time-saving assumptions back into simulation, adding standard-work load, layout coordinate and time-study import tables, and CI quick validation. See [`V2_1_UPGRADE.md`](V2_1_UPGRADE.md).

> **v2.2.0 update:** adds validated time-study imports, coordinate-based material flow, conservative/base/aggressive ECRS sensitivity, paired bootstrap output, Docker support and v2.2 CI smoke runs. See [`V2_2_UPGRADE.md`](V2_2_UPGRADE.md).

## What the project answers

- What is the customer takt time?
- Which tasks are classified as customer-value work and which are support work?
- Where is the current-state bottleneck?
- What is the work-content lower bound on station count?
- How does a precedence-safe RPW rebalance perform?
- How does a one-station robustness alternative change demand attainment?
- What happens to lead time, WIP, waiting, blocking, throughput, utilization, and first-pass yield?
- What fraction of the demand is completed inside the output window?
- Which conclusions are structural and which depend on scenario assumptions?

## Project structure

    assembly_line_value_stream_sim/
    ├── README.md
    ├── requirements.txt
    ├── pyproject.toml
    ├── run_project.py
    ├── src/assembly_line_sim/
    │   ├── __init__.py
    │   ├── balance.py
    │   ├── data.py
    │   ├── economics.py
    │   ├── report.py
    │   ├── simulation.py
    │   └── vsm.py
    ├── tests/test_project.py
    └── outputs/

Running the project regenerates the complete outputs directory.

## Reproducible run

    cd assembly_line_value_stream_sim
    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python run_project.py --config scenario_config.example.json --replications 30 --buffer-capacity 2 --warmup-shifts 1
    python -m pytest -q tests

On Windows PowerShell:

    py -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python run_project.py --seed 2026 --replications 30 --buffer-capacity 2 --warmup-shifts 1
    python -m pytest -q tests
    python run_public_benchmark.py

The output metadata records package versions, model parameters, the warm-up period, the analysis-window definition, and the confidence-interval method.
For a pinned Python 3.12 environment, use requirements.lock.

Scenario assumptions can be changed through scenario_config.example.json. The command line also exposes process variability and rework probability so sensitivity runs do not require source edits.

## Scenario

- Two deterministic actuator variants with 20 shared precedence-constrained tasks
- Demand of 48 units in a 450-minute day shift
- Takt time of 9.375 minutes per unit
- Nominal standard work of 30.1 minutes per unit and 31.0 minutes in the worst-case variant
- A synthetic six-station baseline with one station above takt
- A four-station RPW layout that reaches the work-content lower bound
- A five-station robustness layout generated from the same valid task sequence
- Value-added and support classifications stored in the task master

The worst-case station-count lower bound is ceil(31.0 / 9.375) = 4. Reaching four stations proves the minimum station count under the stated variant times and takt. It does not prove that the four-station layout is robust under variability.

## Line balancing

The allocator uses ranked positional weights with each downstream task counted once, even when the precedence graph has merged paths. It uses worst-case variant times for the cycle-time constraint and assigns precedence-feasible tasks under the takt-time limit.

The local search preserves executable order inside every station. The project then applies an exact dynamic program to partition the resulting global task sequence into a requested number of contiguous stations. The dynamic program minimizes squared station slack subject to the cycle-time constraint. It is exact for the supplied sequence and is reported as a sequence-partition benchmark, not as a global optimization proof.

Validation checks:

- Station load does not exceed cycle time
- Every predecessor is in the same or an earlier station
- Tasks sharing a station appear in executable precedence order
- Every task appears exactly once

## Discrete-event simulation

The simulator uses a priority queue and does not require SimPy.

- Each task receives a positive log-normal service-time draw using the job's variant time.
- A zero variability parameter produces deterministic service time.
- Each station has one operator.
- Inter-station buffers hold two jobs by default.
- A completed job blocks its station while the downstream buffer is full.
- Each task may be reworked at most once by default.
- WIP and station utilization are integrated over the analysis output window.
- One warm-up shift is simulated before primary metrics are collected.
- Lead-time and processing-time metrics use the input cohort released during the analysis shift.
- Throughput and demand service level use all jobs completed during the output window.
- Demand attainment probability is the share of replications that meet the full demand.
- Replication and paired-delta intervals use percentile bootstrap confidence intervals.

## Capacity and robustness interpretation

The four-station layout is the labor-efficient RPW option. The five-station layout provides a robustness comparison. The report shows:

- Nominal station loads
- Demand service level
- Probability of meeting demand
- Average WIP
- Average wait time
- First-pass yield
- Illustrative operator labor exposure

A design that reaches the work-content lower bound can still have little capacity margin. The output service-level metrics should be read together with station utilization and demand shortfall.

## Illustrative economics

The project includes an illustrative labor-cost calculation using a configurable operator cost and number of shifts per year. These are placeholders for showing the calculation structure. They are not factory financial results.

## Product mix and interpretation rules

The default scenario has a deterministic 70% Standard actuator and 30% Export actuator mix. Both variants share the same routing and use a 1.03 time multiplier for the Export variant. Replace these synthetic variant parameters with observed product-specific times before using the model for a plant decision.

All values in outputs/report.md are simulation results from the self-built scenario, not measured factory performance.

The baseline is intentionally imbalanced to make the method comparison visible. The robustness layout is a capacity sensitivity scenario. A real study would replace the assumptions with observed standard times, demand, availability, precedence, buffer sizes, downtime, quality records, and timestamped production data.

## Observation calibration

`run_calibration.py` accepts a CSV with `task_id`, `observed_time_min` and an optional `variant_id`. It reports empirical mean, median, percentile and log-normal sigma parameters so the simulator can be calibrated from a production export instead of relying on the default scenario variability.

## Public benchmark

The `data/public/salbp/` directory contains ten small Scholl/Otto simple assembly-line balancing instances. `run_public_benchmark.py` reports RPW station count, the work-content lower bound, cycle-time feasibility, and the gap to that lower bound. The lower bound is not a proof of global optimality. The source, license and selected files are recorded in `PUBLIC_DATA_SOURCES.md`.

The value-added flag is an explicit scenario classification. A factory study should define the classification with the customer and process owners.

PROJECT_AUDIT.md records the evidence boundary, reproducibility steps and the data that must be replaced before a plant decision.

## Output files

- task_master.csv contains task times, precedence, value-added classification, and task families.
- variant_mix.csv contains the Standard and Export variant shares and time multipliers.
- station_assignments_baseline.csv contains the synthetic current-state station sequence.
- station_assignments_improved.csv contains the sequence-partitioned RPW layout.
- station_assignments_robust.csv contains the one-extra-station robustness layout.
- metrics_comparison.csv contains the baseline, RPW, and robust KPI table.
- replication_summary.csv contains per-layout means, standard deviations, and bootstrap confidence intervals.
- paired_replication_summary.csv contains paired bootstrap confidence intervals for layout deltas.
- sensitivity_analysis.csv contains demand sensitivity and demand service level.
- economic_comparison.csv contains illustrative labor exposure by layout.
- optimization_benchmark.csv compares the raw RPW sequence with the dynamic-program partition.
- figures/station_loads.png compares all layouts with takt time.
- figures/value_stream_map.png shows all line flows.
- figures/kpi_comparison.png compares flow and capacity KPIs.
- figures/task_times.png shows standard task time by operation.
- figures/capacity_sensitivity.png shows station count and demand service level.
- public_salbp_benchmark.csv reports the public SALBP benchmark results.

