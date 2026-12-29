from __future__ import annotations

import heapq
import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .balance import Station, validate_precedence
from .data import Scenario


@dataclass
class Job:
    job_id: int
    release_time: float
    variant_id: str
    start_time: float | None = None
    finish_time: float | None = None
    rework_count: int = 0
    station_entries: list[tuple[int, float, float]] = field(default_factory=list)
    reworked_task_ids: set[str] = field(default_factory=set)
    rework_attempts_by_task: dict[str, int] = field(default_factory=dict)
    current_task_index: int = 0
    station_start_time: float | None = None
    processing_time_min: float = 0.0


@dataclass
class SimulationResult:
    layout_name: str
    jobs: list[Job]
    analysis_job_ids: tuple[int, ...]
    analysis_start_min: float
    analysis_end_min: float
    station_busy_time: dict[int, float]
    station_busy_time_by_window: dict[int, float]
    station_blocked_time: dict[int, float]
    station_blocked_time_by_window: dict[int, float]
    station_queue_max: dict[int, int]
    horizon_min: float
    wip_area: float
    wip_area_by_window: float
    event_count: int
    rework_events: int
    buffer_capacity: int | None
    warmup_shifts: int

    @property
    def completed_jobs(self) -> list[Job]:
        return [job for job in self.jobs if job.finish_time is not None]

    @property
    def analysis_jobs(self) -> list[Job]:
        return [self.jobs[job_id - 1] for job_id in self.analysis_job_ids]

    @property
    def analysis_completed_jobs(self) -> list[Job]:
        return [job for job in self.analysis_jobs if job.finish_time is not None]


def _service_time(
    base_time: float,
    rng: np.random.Generator,
    variability: float,
) -> float:
    if variability == 0:
        return base_time
    sigma = variability
    mu = -0.5 * sigma * sigma
    return base_time * float(rng.lognormal(mean=mu, sigma=sigma))


def simulate_line(
    scenario: Scenario,
    stations: list[Station],
    layout_name: str,
    seed: int,
    process_variability: float = 0.08,
    rework_probability: float = 0.004,
    buffer_capacity: int | None = 2,
    max_rework_attempts: int = 1,
    warmup_shifts: int = 0,
) -> SimulationResult:
    """Run a task-level continuous-time discrete-event line simulation.

    The simulation releases one demand cohort during the analysis shift. An
    optional warm-up cohort is released before it, allowing the line to reach a
    more realistic queue state before primary metrics are collected. The
    analysis cohort is always exactly scenario.demand_per_shift jobs.
    """

    if process_variability < 0:
        raise ValueError("process_variability must be non-negative")
    if not 0 <= rework_probability <= 1:
        raise ValueError("rework_probability must be between 0 and 1")
    if max_rework_attempts < 0:
        raise ValueError("max_rework_attempts must be non-negative")
    if buffer_capacity is not None and buffer_capacity < 1:
        raise ValueError("buffer_capacity must be at least 1 or None")
    if warmup_shifts < 0:
        raise ValueError("warmup_shifts must be non-negative")

    precedence_messages = validate_precedence(scenario, stations)
    if precedence_messages:
        raise ValueError(f"Invalid station precedence: {precedence_messages}")

    rng = np.random.default_rng(seed)
    task_map = scenario.task_map
    station_queues = [deque() for _ in stations]
    station_busy = [False for _ in stations]
    blocked_jobs: list[int | None] = [None for _ in stations]
    block_start_times: list[float | None] = [None for _ in stations]
    station_queue_max = {station.station_id: 0 for station in stations}
    station_busy_time = {station.station_id: 0.0 for station in stations}
    station_busy_time_by_window = {station.station_id: 0.0 for station in stations}
    station_blocked_time = {station.station_id: 0.0 for station in stations}
    station_blocked_time_by_window = {
        station.station_id: 0.0 for station in stations
    }

    jobs_per_shift = scenario.demand_per_shift
    total_jobs = (warmup_shifts + 1) * jobs_per_shift
    analysis_start = warmup_shifts * scenario.available_time_min
    analysis_end = analysis_start + scenario.available_time_min
    analysis_first_job = warmup_shifts * jobs_per_shift + 1
    analysis_last_job = analysis_first_job + jobs_per_shift
    analysis_job_ids = tuple(range(analysis_first_job, analysis_last_job))
    jobs = [
        Job(
            job_id=i + 1,
            release_time=i * scenario.takt_time_min,
            variant_id=scenario.variant_for_job(i).variant_id,
        )
        for i in range(total_jobs)
    ]

    events: list[tuple[float, int, str, int, int, int]] = []
    sequence = 0
    for job in jobs:
        heapq.heappush(
            events,
            (job.release_time, sequence, "release", 0, job.job_id, -1),
        )
        sequence += 1

    wip = 0
    last_time = 0.0
    wip_area = 0.0
    wip_area_by_window = 0.0
    event_count = 0
    rework_events = 0

    def advance_time(now: float) -> None:
        nonlocal last_time, wip_area, wip_area_by_window
        delta = max(0.0, now - last_time)
        wip_area += wip * delta
        clipped_start = max(last_time, analysis_start)
        clipped_end = min(now, analysis_end)
        if clipped_end > clipped_start:
            wip_area_by_window += wip * (clipped_end - clipped_start)
        last_time = now

    def update_queue_max(station_index: int) -> None:
        station_id = stations[station_index].station_id
        station_queue_max[station_id] = max(
            station_queue_max[station_id],
            len(station_queues[station_index]),
        )

    def add_window_time(
        total: dict[int, float],
        station_id: int,
        start: float,
        finish: float,
    ) -> None:
        clipped_start = max(start, analysis_start)
        clipped_finish = min(finish, analysis_end)
        if clipped_finish > clipped_start:
            total[station_id] += clipped_finish - clipped_start

    def schedule_task(station_index: int, now: float, job: Job) -> None:
        nonlocal sequence
        station = stations[station_index]
        task_id = station.task_ids[job.current_task_index]
        service = _service_time(
            scenario.task_time_min(task_id, job.variant_id),
            rng,
            process_variability,
        )
        finish = now + service
        station_id = station.station_id
        job.processing_time_min += service
        station_busy_time[station_id] += service
        add_window_time(station_busy_time_by_window, station_id, now, finish)
        heapq.heappush(
            events,
            (
                finish,
                sequence,
                "task_finish",
                station_index,
                job.job_id,
                job.current_task_index,
            ),
        )
        sequence += 1

    def record_blocking(station_index: int, now: float) -> None:
        start = block_start_times[station_index]
        if start is None:
            return
        station_id = stations[station_index].station_id
        duration = max(0.0, now - start)
        station_blocked_time[station_id] += duration
        add_window_time(
            station_blocked_time_by_window,
            station_id,
            start,
            now,
        )
        block_start_times[station_index] = None

    def transfer_blocked_job(upstream_index: int, now: float) -> None:
        if blocked_jobs[upstream_index] is None:
            return
        next_index = upstream_index + 1
        if (
            buffer_capacity is not None
            and len(station_queues[next_index]) >= buffer_capacity
        ):
            return

        record_blocking(upstream_index, now)
        job_id = blocked_jobs[upstream_index]
        blocked_jobs[upstream_index] = None
        station_busy[upstream_index] = False
        job = jobs[job_id - 1]
        station_entries_start = job.station_start_time
        if station_entries_start is not None:
            job.station_entries.append(
                (stations[upstream_index].station_id, station_entries_start, now)
            )
        job.current_task_index = 0
        station_queues[next_index].append(job_id)
        update_queue_max(next_index)
        schedule_start(next_index, now)
        schedule_start(upstream_index, now)
        if upstream_index > 0:
            transfer_blocked_job(upstream_index - 1, now)

    def complete_station(station_index: int, now: float, job: Job) -> None:
        nonlocal wip
        next_index = station_index + 1
        if next_index >= len(stations):
            station_busy[station_index] = False
            job.finish_time = now
            wip -= 1
            station_entries_start = job.station_start_time
            if station_entries_start is not None:
                job.station_entries.append(
                    (stations[station_index].station_id, station_entries_start, now)
                )
            schedule_start(station_index, now)
            if station_index > 0:
                transfer_blocked_job(station_index - 1, now)
            return

        if (
            buffer_capacity is not None
            and len(station_queues[next_index]) >= buffer_capacity
        ):
            blocked_jobs[station_index] = job.job_id
            block_start_times[station_index] = now
            return

        station_busy[station_index] = False
        station_entries_start = job.station_start_time
        if station_entries_start is not None:
            job.station_entries.append(
                (stations[station_index].station_id, station_entries_start, now)
            )
        job.current_task_index = 0
        station_queues[next_index].append(job.job_id)
        update_queue_max(next_index)
        schedule_start(next_index, now)
        schedule_start(station_index, now)
        if station_index > 0:
            transfer_blocked_job(station_index - 1, now)

    def schedule_start(station_index: int, now: float) -> None:
        if station_busy[station_index] or blocked_jobs[station_index] is not None:
            return
        if not station_queues[station_index]:
            return
        job_id = station_queues[station_index].popleft()
        job = jobs[job_id - 1]
        station_busy[station_index] = True
        job.station_start_time = now
        if job.start_time is None:
            job.start_time = now
        schedule_task(station_index, now, job)
        if station_index > 0:
            transfer_blocked_job(station_index - 1, now)

    while events:
        now, _, event_type, station_index, job_id, task_index = heapq.heappop(events)
        advance_time(now)
        event_count += 1
        job = jobs[job_id - 1]

        if event_type == "release":
            station_queues[0].append(job_id)
            wip += 1
            update_queue_max(0)
            schedule_start(0, now)
            continue

        station = stations[station_index]
        task_id = station.task_ids[task_index]
        if task_index != job.current_task_index:
            raise RuntimeError("Task event is out of order for the job")

        attempts = job.rework_attempts_by_task.get(task_id, 0)
        if attempts < max_rework_attempts and rng.random() < rework_probability:
            job.reworked_task_ids.add(task_id)
            job.rework_attempts_by_task[task_id] = attempts + 1
            job.rework_count += 1
            rework_events += 1
            schedule_task(station_index, now, job)
            continue

        if task_index + 1 < len(station.task_ids):
            job.current_task_index += 1
            schedule_task(station_index, now, job)
            continue

        complete_station(station_index, now, job)

    horizon = max(last_time, analysis_end)
    if any(blocked_jobs):
        raise RuntimeError("Simulation ended with a blocked station and no pending event")

    return SimulationResult(
        layout_name=layout_name,
        jobs=jobs,
        analysis_job_ids=analysis_job_ids,
        analysis_start_min=analysis_start,
        analysis_end_min=analysis_end,
        station_busy_time=station_busy_time,
        station_busy_time_by_window=station_busy_time_by_window,
        station_blocked_time=station_blocked_time,
        station_blocked_time_by_window=station_blocked_time_by_window,
        station_queue_max=station_queue_max,
        horizon_min=horizon,
        wip_area=wip_area,
        wip_area_by_window=wip_area_by_window,
        event_count=event_count,
        rework_events=rework_events,
        buffer_capacity=buffer_capacity,
        warmup_shifts=warmup_shifts,
    )


def _lead_time_metrics(jobs: list[Job]) -> tuple[float, float, float, float]:
    if not jobs:
        return math.nan, math.nan, math.nan, math.nan
    lead_times = np.array(
        [job.finish_time - job.release_time for job in jobs if job.finish_time is not None],
        dtype=float,
    )
    processing_times = np.array(
        [job.processing_time_min for job in jobs if job.finish_time is not None],
        dtype=float,
    )
    if len(lead_times) == 0:
        return math.nan, math.nan, math.nan, math.nan
    wait_times = np.maximum(0.0, lead_times - processing_times)
    return (
        float(lead_times.mean()),
        float(np.percentile(lead_times, 95)),
        float(processing_times.mean()),
        float(wait_times.mean()),
    )


def simulation_metrics(
    scenario: Scenario,
    stations: list[Station],
    result: SimulationResult,
) -> dict[str, Any]:
    analysis_jobs = result.analysis_jobs
    completed_analysis = result.analysis_completed_jobs
    completed_by_window = [
        job
        for job in result.jobs
        if job.finish_time is not None
        and result.analysis_start_min <= job.finish_time <= result.analysis_end_min
    ]
    (
        average_lead_time,
        p95_lead_time,
        average_processing_time,
        average_wait_time,
    ) = _lead_time_metrics(completed_analysis)
    (
        average_lead_time_by_window,
        p95_lead_time_by_window,
        average_processing_time_by_window,
        average_wait_time_by_window,
    ) = _lead_time_metrics(completed_by_window)
    reworked_jobs = sum(job.rework_count > 0 for job in completed_analysis)
    reworked_jobs_by_window = sum(job.rework_count > 0 for job in completed_by_window)
    demand = len(analysis_jobs)
    completed_count = len(completed_analysis)
    completed_by_window_count = len(completed_by_window)
    utilization = {
        f"station_{station.station_id}_utilization": result.station_busy_time_by_window[
            station.station_id
        ]
        / scenario.available_time_min
        for station in stations
    }
    utilization_over_horizon = {
        f"station_{station.station_id}_utilization_over_horizon": result.station_busy_time[
            station.station_id
        ]
        / result.horizon_min
        for station in stations
    }
    blocked_time = {
        f"station_{station.station_id}_blocked_time_min": result.station_blocked_time_by_window[
            station.station_id
        ]
        for station in stations
    }
    queue_max = {
        f"station_{station.station_id}_queue_max": result.station_queue_max[
            station.station_id
        ]
        for station in stations
    }
    total_blocked_time = sum(result.station_blocked_time_by_window.values())
    observed_flow_efficiency = (
        min(1.0, average_processing_time / average_lead_time)
        if average_lead_time and average_lead_time > 0
        else math.nan
    )
    observed_flow_efficiency_by_window = (
        min(1.0, average_processing_time_by_window / average_lead_time_by_window)
        if average_lead_time_by_window and average_lead_time_by_window > 0
        else math.nan
    )
    return {
        "layout": result.layout_name,
        "released_jobs": len(result.jobs),
        "analysis_job_count": demand,
        "completed_jobs": len(result.completed_jobs),
        "analysis_completed_jobs": completed_count,
        "completed_by_shift": completed_by_window_count,
        "throughput_per_shift": completed_by_window_count,
        "demand_service_level": min(1.0, completed_by_window_count / demand)
        if demand
        else math.nan,
        "demand_shortfall": demand - completed_by_window_count,
        "overproduction": max(0, completed_by_window_count - demand),
        "demand_met": float(completed_by_window_count >= demand),
        "warmup_shifts": result.warmup_shifts,
        "analysis_start_min": result.analysis_start_min,
        "analysis_end_min": result.analysis_end_min,
        "horizon_min": result.horizon_min,
        "effective_throughput_per_shift": (
            completed_by_window_count
            / (result.analysis_end_min - result.analysis_start_min)
            * scenario.available_time_min
            if demand
            else math.nan
        ),
        "average_lead_time_min": average_lead_time,
        "p95_lead_time_min": p95_lead_time,
        "average_processing_time_min": average_processing_time,
        "average_wait_time_min": average_wait_time,
        "average_lead_time_by_shift_min": average_lead_time_by_window,
        "p95_lead_time_by_shift_min": p95_lead_time_by_window,
        "average_processing_time_by_shift_min": average_processing_time_by_window,
        "average_wait_time_by_shift_min": average_wait_time_by_window,
        "average_wip": result.wip_area_by_window / scenario.available_time_min,
        "average_wip_over_horizon": result.wip_area / result.horizon_min,
        "rework_events": result.rework_events,
        "first_pass_yield": 1.0 - reworked_jobs / completed_count if completed_count else math.nan,
        "first_pass_yield_by_shift": (
            1.0 - reworked_jobs_by_window / completed_by_window_count
            if completed_by_window_count
            else math.nan
        ),
        "observed_flow_efficiency": observed_flow_efficiency,
        "observed_flow_efficiency_by_shift": observed_flow_efficiency_by_window,
        "total_blocked_time_min": total_blocked_time,
        "event_count": result.event_count,
        **utilization,
        **utilization_over_horizon,
        **blocked_time,
        **queue_max,
    }

