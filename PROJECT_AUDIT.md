# Project audit and evidence boundary

## What this project demonstrates

This repository is an engineering prototype for mixed-model assembly-line analysis. It demonstrates precedence-safe line balancing, a task-level discrete-event simulation, finite-buffer blocking, bounded rework, demand-service analysis, paired replications, bootstrap intervals, and evaluation on public SALBP instances.

## Evidence classification

| Result | Classification | How to describe it |
| --- | --- | --- |
| Takt time, task precedence, station assignments | Structural result | Derived from the scenario configuration |
| WIP, lead time, throughput and service level | Simulation result | Reported only for the self-built scenario |
| Labor-cost table | Illustrative calculation | Replace assumptions with site payroll data before using it operationally |
| Value-added classification | Scenario assumption | Confirm with process owners in a real study |
| Public SALBP station counts | Public benchmark result | The reported gap is to the work-content lower bound, not a global optimum proof |

The repository does not contain measured factory data. The default task times, product mix, demand, variability, rework rate and buffer capacity are explicit assumptions.

## Reproducible workflow

    python -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python run_project.py --config scenario_config.example.json
    python -m pytest -q tests
    python run_public_benchmark.py

The generated outputs/run_metadata.json records the seed, scenario parameters, stochastic assumptions, analysis window, confidence-interval method and package versions.

## Before using plant data

Replace the scenario assumptions with measured standard times, precedence, demand, product mix, buffer limits, downtime, quality records and rework rules. Validate the model against an observed production window before using it for staffing, capacity or investment decisions.
