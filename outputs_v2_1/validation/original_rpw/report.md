# Assembly Line Flow, Balance, Capacity, and Simulation Report

Scenario: **Mixed-model actuator assembly line**  
Product: **Actuator**  
Demand: **48 units/Day shift**  
Available time: **450 min/shift**  
Takt time: **9.375 min/unit**  

## Executive summary

The self-built mixed-model line has 20 precedence-constrained tasks, 30.1 minutes of nominal work per unit, and 31.0 minutes of worst-case work per unit. The RPW layout uses 4 stations and the robustness layout uses 5 stations. The analysis uses a 1-shift warm-up and 30 paired replications.

The RPW layout completes **48.00** of 48 target units within the analysis shift. Its demand service level is **100.0%**. The robust layout completes **48.00** units with a demand service level of **100.0%**.

## Baseline, RPW, and robustness comparison

| KPI | Baseline | RPW improved | Robust extra station |
|---|---:|---:|---:|
| Stations | 6 | 4 | 5 |
| Max station load | 11.33 min | 8.55 min | 7.00 min |
| Balance efficiency | 55.1% | 82.7% | 66.1% |
| Average WIP in analysis window | 14.08 | 3.26 | 3.25 |
| Average lead time for analysis cohort | 155.74 min | 30.60 min | 30.49 min |
| Completed within shift | 40.63 | 48.00 | 48.00 |
| Demand service level | 84.7% | 100.0% | 100.0% |
| Probability of meeting demand | 0.0% | 100.0% | 100.0% |
| Average wait time | 125.28 min | 0.12 min | 0.00 min |
| Value-added flow efficiency | 15.7% | 80.1% | 80.4% |
| First-pass yield | 92.6% | 91.7% | 92.8% |

The RPW change from the baseline reports average lead time 80.4% lower and WIP 76.8% lower.

## Capacity interpretation

The worst-case work-content lower bound is **4 stations**. The RPW layout reaches this count and the stochastic simulation completes **48.00/48** units within the analysis shift. The extra-station layout is included to show the trade-off between labor capacity and demand attainment.

## Flow interpretation

Nominal standard processing time is **30.1 min/unit** and worst-case processing time is **31.0 min/unit**. Worst-case value-added work accounts for **24.5 min/unit**, while support work accounts for **6.5 min/unit**.

The value-added flow efficiency uses value-added standard work divided by the average lead time of the analysis cohort. Total-processing flow efficiency is reported separately in the CSV outputs.

## Simulation assumptions

- One operator works at each station.
- The simulation warms up for 1 shift before collecting primary metrics.
- Jobs are released at the customer takt interval.
- Each task receives a log-normal service-time draw around its standard time.
- A task may be reworked at most once. Rework consumes another task service time.
- Inter-station buffers hold at most 2 jobs. A completed job blocks its station until the downstream buffer has room.
- Primary lead-time and processing-time metrics use the input analysis cohort. Throughput and service level use all jobs completed inside the analysis output window after warm-up.
- The scenario is synthetic. All results are simulation outputs and should be labeled as such in a resume.

## Illustrative economic assumptions

- Operator cost is USD 35.00/hour.
- The example uses 250 shifts per year.
- These values are placeholders for demonstrating the calculation and are not factory financial results.

## Validation

Baseline precedence validation: ['Station 2 exceeds cycle time by 1.955 min']  
RPW validation: none  
Robust layout validation: none

## Generated files

- task_master.csv contains task times, precedence, value-added classification, and task families.
- variant_mix.csv contains the synthetic product-mix assumptions.
- station_assignments_baseline.csv, station_assignments_improved.csv, and station_assignments_robust.csv contain executable station sequences.
- metrics_comparison.csv contains the baseline, RPW, and robust layout KPI table.
- replication_summary.csv contains per-layout means and percentile-bootstrap confidence intervals.
- paired_replication_summary.csv contains paired percentile-bootstrap confidence intervals for layout deltas.
- sensitivity_analysis.csv contains demand sensitivity and service level.
- economic_comparison.csv contains illustrative labor exposure by layout.
- optimization_benchmark.csv compares the raw RPW sequence with the contiguous-partition dynamic program.
- figures/station_loads.png compares all three layouts with takt time.
- figures/value_stream_map.png shows all three line flows.
- figures/kpi_comparison.png compares flow and capacity KPIs.
- figures/task_times.png shows standard task time by operation.
- figures/capacity_sensitivity.png shows station count and service level as demand changes.
