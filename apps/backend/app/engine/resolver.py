"""
DAG Resolver — topological sort, cycle detection, and cascade invalidation.

Uses Kahn's algorithm for topological sorting.
"""

from collections import defaultdict, deque
from typing import Dict, List, Set, Tuple
from uuid import UUID


class CycleError(Exception):
    """Raised when the DAG contains a cycle."""
    pass


def build_adjacency(
    steps: List[dict],
    edges: List[dict],
) -> Tuple[Dict[UUID, List[UUID]], Dict[UUID, List[UUID]]]:
    """Build adjacency lists from steps and edges.

    Returns (successors, predecessors) where:
    - successors[step_id] = list of step_ids that depend on this step
    - predecessors[step_id] = list of step_ids this step depends on
    """
    successors: Dict[UUID, List[UUID]] = defaultdict(list)
    predecessors: Dict[UUID, List[UUID]] = defaultdict(list)

    for edge in edges:
        src = UUID(str(edge["source_step_id"]))
        tgt = UUID(str(edge["target_step_id"]))
        successors[src].append(tgt)
        predecessors[tgt].append(src)

    return dict(successors), dict(predecessors)


def topological_sort(
    steps: List[dict],
    edges: List[dict],
) -> List[UUID]:
    """Topologically sort steps using Kahn's algorithm.

    Raises CycleError if the graph contains a cycle.
    """
    step_ids = [UUID(str(s["id"])) for s in steps]
    step_set = set(step_ids)

    successors, predecessors = build_adjacency(steps, edges)

    # Compute in-degree for each step
    in_degree: Dict[UUID, int] = {sid: 0 for sid in step_ids}
    for sid in step_ids:
        in_degree[sid] = len([p for p in predecessors.get(sid, []) if p in step_set])

    # Start with steps that have no predecessors
    queue: deque[UUID] = deque([sid for sid in step_ids if in_degree[sid] == 0])
    result: List[UUID] = []

    while queue:
        current = queue.popleft()
        result.append(current)

        for succ in successors.get(current, []):
            if succ not in step_set:
                continue
            in_degree[succ] -= 1
            if in_degree[succ] == 0:
                queue.append(succ)

    if len(result) != len(step_ids):
        # Find the cycle nodes
        cycle_nodes = [sid for sid in step_ids if in_degree[sid] > 0]
        raise CycleError(f"Cycle detected involving steps: {cycle_nodes}")

    return result


def get_downstream_steps(
    step_id: UUID,
    steps: List[dict],
    edges: List[dict],
) -> List[UUID]:
    """Get all downstream (transitively dependent) step IDs."""
    successors, _ = build_adjacency(steps, edges)

    visited: Set[UUID] = set()
    queue: deque[UUID] = deque(successors.get(step_id, []))

    while queue:
        current = queue.popleft()
        if current in visited:
            continue
        visited.add(current)
        queue.extend(successors.get(current, []))

    return list(visited)


def get_execution_order(
    changed_step_id: UUID,
    steps: List[dict],
    edges: List[dict],
) -> List[UUID]:
    """Return the changed step + all downstream dependents in topological order."""
    downstream = get_downstream_steps(changed_step_id, steps, edges)
    affected = {changed_step_id} | set(downstream)

    # Filter steps to only affected ones
    affected_steps = [s for s in steps if UUID(str(s["id"])) in affected]
    affected_edges = [
        e for e in edges
        if UUID(str(e["source_step_id"])) in affected and UUID(str(e["target_step_id"])) in affected
    ]

    return topological_sort(affected_steps, affected_edges)


def get_upstream_step_ids(
    step_id: UUID,
    edges: List[dict],
) -> List[Tuple[UUID, str, str]]:
    """Get direct upstream step IDs with their output_key/input_key.

    Returns list of (source_step_id, output_key, input_key) tuples.
    """
    result: List[Tuple[UUID, str, str]] = []
    for edge in edges:
        if UUID(str(edge["target_step_id"])) == step_id:
            result.append((
                UUID(str(edge["source_step_id"])),
                edge.get("output_key", "default"),
                edge.get("input_key", "default"),
            ))
    return result
