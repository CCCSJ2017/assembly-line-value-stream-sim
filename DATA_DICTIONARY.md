# Data Dictionary

## Task master

| Field | Meaning |
|---|---|
| task_id | Stable task identifier |
| task_name | Human-readable operation |
| time_min | Standard task time in minutes per unit |
| predecessors | Comma-separated predecessor task IDs |
| value_added | Scenario classification for customer-value work |
| family | Operation family |

## Product variants

| Field | Meaning |
|---|---|
| variant_id | Stable product-variant identifier |
| name | Variant name |
| share | Deterministic mix share |
| time_multiplier | Variant multiplier applied to task standard times |

## Layout assignments

| Field | Meaning |
|---|---|
| station_id | Sequential station number |
| station_sequence | Executable task order within the station |
| task_id | Assigned task |
| task_time_min | Standard task time |
| station_load_min | Total standard work at the station |
| cycle_time_min | Takt-time limit |
| station_slack_min | Cycle time minus station load |

## Primary simulation metrics

| Field | Meaning |
|---|---|
| demand_service_level | Capped share of target demand completed in the output window |
| demand_shortfall | Target demand minus output-window completions |
| demand_met | Indicator for meeting full target demand |
| average_lead_time_min | Mean lead time for the input analysis cohort |
| average_lead_time_by_shift_min | Mean lead time for jobs completed in the output window |
| average_wip | WIP average over the output window |
| average_wait_time_min | Lead time minus actual task processing time for the input cohort |
| total_blocked_time_min | Aggregate station blocking time inside the output window |
| first_pass_yield | Share of input-cohort jobs with no rework |
| first_pass_yield_by_shift | Share of output-window jobs with no rework |
| value_added_flow_efficiency | Value-added standard work divided by input-cohort lead time |

The default analysis uses one warm-up shift and one output shift. Throughput is measured from all jobs completing in the output window. Lead time is measured from the jobs released during the analysis input window.

