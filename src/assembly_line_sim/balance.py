from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass

from .data import Scenario


@dataclass(frozen=True)
class Station:
    """A line station with tasks stored in executable order."""

    station_id: int
    task_ids: tuple[str, ...]
    load_min: float

    @property
    def task_count(self) -> int:
        return len(self.task_ids)


def _successors(scenario: Scenario) -> dict[str, list[str]]:
    result: dict[str, list[str]] = defaultdict(list)
    for task in scenario.tasks:
        for predecessor in task.predecessors:
            result[predecessor].append(task.task_id)
    return result


def _topological_order(scenario: Scenario) -> list[str]:
    """Return a deterministic topological order or raise for a cycle."""

    task_map = scenario.task_map
    indegree = {task.task_id: len(task.predecessors) for task in scenario.tasks}
    children = _successors(scenario)
    queue = deque(task.task_id for task in scenario.tasks if indegree[task.task_id] == 0)
    order: list[str] = []
    while queue:
        current = queue.popleft()
        order.append(current)
        for child in children[current]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    if len(order) != len(task_map):
        raise ValueError("Task precedence graph contains a cycle")
    return order


def _topological_station_order(
    scenario: Scenario,
    task_ids: list[str] | tuple[str, ...],
) -> tuple[str, ...]:
    """Sort one station's tasks while preserving the supplied stable order.

    Precedence edges that cross stations are already handled by station order.
    Edges whose two endpoints share a station must also be executable in the
    order represented by a Station.task_ids tuple.
    """

    task_map = scenario.task_map
    selected = set(task_ids)
    if len(selected) != len(task_ids):
        raise ValueError("A station cannot contain duplicate tasks")
    if any(task_id not in task_map for task_id in task_ids):
        raise KeyError("Station contains an unknown task")

    original_index = {task_id: index for index, task_id in enumerate(task_ids)}
    indegree = {task_id: 0 for task_id in task_ids}
    children: dict[str, list[str]] = defaultdict(list)
    for task_id in task_ids:
        for predecessor in task_map[task_id].predecessors:
            if predecessor in selected:
                indegree[task_id] += 1
                children[predecessor].append(task_id)

    available = [task_id for task_id in task_ids if indegree[task_id] == 0]
    available.sort(key=original_index.__getitem__)
    result: list[str] = []
    while available:
        current = available.pop(0)
        result.append(current)
        newly_available: list[str] = []
        for child in children[current]:
            indegree[child] -= 1
            if indegree[child] == 0:
                newly_available.append(child)
        available.extend(newly_available)
        available.sort(key=original_index.__getitem__)

    if len(result) != len(task_ids):
        raise ValueError("Tasks assigned to one station contain a precedence cycle")
    return tuple(result)


def _normalize_station_order(scenario: Scenario, stations: list[Station]) -> list[Station]:
    normalized: list[Station] = []
    for station in stations:
        task_ids = _topological_station_order(scenario, station.task_ids)
        normalized.append(Station(station.station_id, task_ids, station.load_min))
    return normalized


def positional_weights(scenario: Scenario) -> dict[str, float]:
    """Calculate standard ranked positional weights.

    A merged successor is counted once. The earlier implementation recursively
    summed each path and therefore counted shared descendants multiple times.
    """

    _topological_order(scenario)
    successors = _successors(scenario)
    task_map = scenario.task_map
    memo: dict[str, set[str]] = {}

    def descendants(task_id: str) -> set[str]:
        if task_id in memo:
            return memo[task_id]
        result: set[str] = set()
        for child in successors[task_id]:
            result.add(child)
            result.update(descendants(child))
        memo[task_id] = result
        return result

    return {
        task.task_id: scenario.max_task_time_min(task.task_id)
        + sum(scenario.max_task_time_min(child) for child in descendants(task.task_id))
        for task in scenario.tasks
    }


def balance_by_rpw(scenario: Scenario, cycle_time_min: float | None = None) -> list[Station]:
    """Balance tasks with RPW and a precedence-safe local search."""

    cycle_time = scenario.takt_time_min if cycle_time_min is None else cycle_time_min
    task_map = scenario.task_map
    weights = positional_weights(scenario)
    topological_index = {
        task_id: i for i, task_id in enumerate(_topological_order(scenario))
    }
    remaining = set(task_map)
    assigned: set[str] = set()
    stations: list[Station] = []

    while remaining:
        station_tasks: list[str] = []
        load = 0.0
        while True:
            candidates = [
                task_id
                for task_id in remaining
                if set(task_map[task_id].predecessors).issubset(assigned)
                and load + scenario.max_task_time_min(task_id) <= cycle_time + 1e-9
            ]
            if not candidates:
                break
            candidates.sort(
                key=lambda task_id: (-weights[task_id], topological_index[task_id])
            )
            chosen = candidates[0]
            station_tasks.append(chosen)
            load += scenario.max_task_time_min(chosen)
            remaining.remove(chosen)
            assigned.add(chosen)

        if not station_tasks:
            available = [
                task_id
                for task_id in remaining
                if set(task_map[task_id].predecessors).issubset(assigned)
            ]
            if not available:
                raise ValueError("No precedence-feasible task can be assigned")
            smallest = min(available, key=lambda task_id: scenario.max_task_time_min(task_id))
            raise ValueError(
                f"Task {smallest} exceeds cycle time {cycle_time:.3f} minutes"
            )
        stations.append(Station(len(stations) + 1, tuple(station_tasks), load))

    return improve_adjacent_balance(scenario, stations, cycle_time)


def improve_adjacent_balance(
    scenario: Scenario,
    stations: list[Station],
    cycle_time_min: float,
) -> list[Station]:
    """Move tasks between adjacent stations while preserving task order.

    Every candidate is topologically ordered inside each station before it is
    evaluated. This prevents a forward move from appending a predecessor after
    its successor, which was the main correctness defect in the original code.
    """

    current = _normalize_station_order(scenario, list(stations))

    def objective(candidate: list[Station]) -> float:
        loads = [station.load_min for station in candidate]
        average = sum(loads) / len(loads)
        return sum((load - average) ** 2 for load in loads)

    while True:
        best_candidate: list[Station] | None = None
        best_objective = objective(current)
        for index in range(len(current) - 1):
            left = current[index]
            right = current[index + 1]
            for task_id in left.task_ids:
                if len(left.task_ids) == 1:
                    continue
                task_time = scenario.max_task_time_min(task_id)
                if right.load_min + task_time > cycle_time_min + 1e-9:
                    continue
                left_tasks = [value for value in left.task_ids if value != task_id]
                right_tasks = list(right.task_ids) + [task_id]
                candidate = current.copy()
                candidate[index] = Station(
                    left.station_id,
                    tuple(left_tasks),
                    left.load_min - task_time,
                )
                candidate[index + 1] = Station(
                    right.station_id,
                    tuple(right_tasks),
                    right.load_min + task_time,
                )
                try:
                    candidate = _normalize_station_order(scenario, candidate)
                except ValueError:
                    continue
                if validate_assignment(scenario, candidate, cycle_time_min):
                    continue
                candidate_objective = objective(candidate)
                if candidate_objective + 1e-9 < best_objective:
                    best_candidate = candidate
                    best_objective = candidate_objective
        if best_candidate is None:
            return current
        current = best_candidate


def stations_from_assignment(
    scenario: Scenario,
    assignment: list[list[str]],
) -> list[Station]:
    task_map = scenario.task_map
    seen: set[str] = set()
    stations: list[Station] = []
    for station_id, task_ids in enumerate(assignment, start=1):
        if not task_ids:
            raise ValueError("Stations cannot be empty")
        if any(task_id not in task_map for task_id in task_ids):
            raise KeyError("Assignment contains an unknown task")
        if seen.intersection(task_ids):
            raise ValueError("A task appears in more than one station")
        seen.update(task_ids)
        task_sequence = tuple(task_ids)
        load = sum(scenario.max_task_time_min(task_id) for task_id in task_sequence)
        stations.append(Station(station_id, task_sequence, load))
    if seen != set(task_map):
        missing = sorted(set(task_map) - seen)
        raise ValueError(f"Assignment is missing tasks: {missing}")
    return stations


def validate_assignment(
    scenario: Scenario,
    stations: list[Station],
    cycle_time_min: float,
) -> list[str]:
    """Return cycle-time and station-order validation messages."""

    messages = validate_precedence(scenario, stations)
    for station in stations:
        if station.load_min > cycle_time_min + 1e-9:
            messages.append(
                f"Station {station.station_id} exceeds cycle time by "
                f"{station.load_min - cycle_time_min:.3f} min"
            )
    return messages


def validate_precedence(
    scenario: Scenario,
    stations: list[Station],
) -> list[str]:
    """Validate task completeness and cross-station and within-station order."""

    all_task_ids = [
        task_id for station in stations for task_id in station.task_ids
    ]
    task_station = {
        task_id: station.station_id
        for station in stations
        for task_id in station.task_ids
    }
    task_position = {
        task_id: position
        for station in stations
        for position, task_id in enumerate(station.task_ids)
    }
    messages: list[str] = []
    task_ids = all_task_ids
    if len(task_ids) != len(set(task_ids)):
        messages.append("A task appears in more than one station")
    missing = sorted(set(scenario.task_map) - set(task_ids))
    if missing:
        messages.append(f"Assignment is missing tasks: {missing}")
    for task in scenario.tasks:
        for predecessor in task.predecessors:
            if predecessor not in task_station or task.task_id not in task_station:
                continue
            predecessor_station = task_station[predecessor]
            task_station_id = task_station[task.task_id]
            if predecessor_station > task_station_id:
                messages.append(f"Precedence violation {predecessor} -> {task.task_id}")
            elif (
                predecessor_station == task_station_id
                and task_position[predecessor] > task_position[task.task_id]
            ):
                messages.append(
                    f"Intra-station precedence violation {predecessor} -> {task.task_id} "
                    f"in station {task_station_id}"
                )
    return messages


def optimize_station_partition(
    scenario: Scenario,
    source_stations: list[Station],
    station_count: int,
    cycle_time_min: float | None = None,
) -> list[Station]:
    """Find the best contiguous partition of a valid task sequence.

    This dynamic program is exact for the supplied global task sequence. It
    minimizes squared station slack while enforcing the cycle-time limit. It
    provides a transparent benchmark for the RPW and local-search layout
    without claiming to solve every possible precedence ordering.
    """

    if station_count < 1:
        raise ValueError("station_count must be positive")
    cycle_time = scenario.takt_time_min if cycle_time_min is None else cycle_time_min
    if validate_precedence(scenario, source_stations):
        raise ValueError("source_stations must have valid precedence order")

    task_ids = tuple(task_id for station in source_stations for task_id in station.task_ids)
    task_map = scenario.task_map
    n = len(task_ids)
    if station_count > n:
        raise ValueError("station_count cannot exceed task count")
    prefix = [0.0]
    for task_id in task_ids:
        prefix.append(prefix[-1] + scenario.max_task_time_min(task_id))

    infinity = float("inf")
    cost = [[infinity] * (n + 1) for _ in range(station_count + 1)]
    previous: list[list[int | None]] = [
        [None] * (n + 1) for _ in range(station_count + 1)
    ]
    cost[0][0] = 0.0
    for groups in range(1, station_count + 1):
        for end in range(groups, n + 1):
            for start in range(groups - 1, end):
                load = prefix[end] - prefix[start]
                if load > cycle_time + 1e-9 or cost[groups - 1][start] == infinity:
                    continue
                candidate = cost[groups - 1][start] + (cycle_time - load) ** 2
                if candidate < cost[groups][end]:
                    cost[groups][end] = candidate
                    previous[groups][end] = start

    if cost[station_count][n] == infinity:
        raise ValueError(
            f"No contiguous {station_count}-station partition satisfies cycle time"
        )

    segments: list[tuple[int, int]] = []
    end = n
    for groups in range(station_count, 0, -1):
        start = previous[groups][end]
        if start is None:
            raise RuntimeError("Partition reconstruction failed")
        segments.append((start, end))
        end = start
    segments.reverse()

    stations = [
        Station(
            station_id=index + 1,
            task_ids=task_ids[start:end],
            load_min=prefix[end] - prefix[start],
        )
        for index, (start, end) in enumerate(segments)
    ]
    validation = validate_assignment(scenario, stations, cycle_time)
    if validation:
        raise RuntimeError(f"Partition produced an invalid layout: {validation}")
    return stations


def assignment_records(
    scenario: Scenario,
    stations: list[Station],
    cycle_time_min: float,
) -> list[dict[str, object]]:
    task_map = scenario.task_map
    return [
        {
            "station_id": station.station_id,
            "station_sequence": position + 1,
            "task_id": task_id,
            "task_name": task_map[task_id].name,
            "task_time_min": task_map[task_id].time_min,
            "worst_case_task_time_min": scenario.max_task_time_min(task_id),
            "station_load_min": station.load_min,
            "cycle_time_min": cycle_time_min,
            "station_slack_min": cycle_time_min - station.load_min,
        }
        for station in stations
        for position, task_id in enumerate(station.task_ids)
    ]

