"""The assignment: reference items matched one to one with traced items (research R6).

Given a table of costs, a row for each reference item and a column for each traced item in
its file's order, with None for a pair that may not match, `assign` finds the pairing with
the most matches and, among those, the least total cost. This module knows nothing of
portals or light sources.

The cost of a pair is compared as (distance, the traced item's position in its file), and
a pair that may not match, or an item left alone, as one match fewer, which outweighs any
distance. So a total cost is three numbers compared in order: matches missing, distance,
positions. The Hungarian method needs only to add, subtract and compare costs, and works
on such triples as on plain numbers. Any tie left is settled by its fixed order of work,
which depends only on the table.
"""

import math
from collections.abc import Sequence

type _Cost = tuple[float, float, float]
"""Matches missing, distance, traced position: compared in this order."""

_ZERO: _Cost = (0.0, 0.0, 0.0)
_UNMATCHED: _Cost = (1.0, 0.0, 0.0)
_NEVER: _Cost = (math.inf, 0.0, 0.0)


def _add(a: _Cost, b: _Cost) -> _Cost:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: _Cost, b: _Cost) -> _Cost:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def share(matched: int, total: int) -> float | None:
    """`matched` of `total`; None, which is not a number, when there are none at all."""
    return matched / total if total > 0 else None


def assign(costs: Sequence[Sequence[float | None]]) -> list[tuple[int, int]]:
    """The matched pairs (row, column), in the order of the rows."""
    rows = len(costs)
    columns = len(costs[0]) if rows else 0
    # A square table: the rows or columns added, and the pairs that may not match, cost a
    # match each.
    n = max(rows, columns)
    table: list[list[_Cost]] = [[_UNMATCHED] * n for _ in range(n)]
    for i, row in enumerate(costs):
        for j, cost in enumerate(row):
            if cost is not None:
                table[i][j] = (0.0, cost, float(j))

    # The Hungarian method with potentials, rows added one at a time; index 0 is a
    # sentinel. `row_of[j]` is the row matched to column j.
    u, v = [_ZERO] * (n + 1), [_ZERO] * (n + 1)
    row_of, way = [0] * (n + 1), [0] * (n + 1)
    for i in range(1, n + 1):
        row_of[0] = i
        j0 = 0
        least = [_NEVER] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = row_of[j0], _NEVER, 0
            for j in range(1, n + 1):
                if used[j]:
                    continue
                reduced = _sub(_sub(table[i0 - 1][j - 1], u[i0]), v[j])
                if reduced < least[j]:
                    least[j], way[j] = reduced, j0
                if least[j] < delta:
                    delta, j1 = least[j], j
            for j in range(n + 1):
                if used[j]:
                    u[row_of[j]] = _add(u[row_of[j]], delta)
                    v[j] = _sub(v[j], delta)
                else:
                    least[j] = _sub(least[j], delta)
            j0 = j1
            if row_of[j0] == 0:
                break
        while j0 != 0:
            j1 = way[j0]
            row_of[j0] = row_of[j1]
            j0 = j1

    pairs = [
        (row_of[j] - 1, j - 1)
        for j in range(1, columns + 1)
        if row_of[j] <= rows and costs[row_of[j] - 1][j - 1] is not None
    ]
    return sorted(pairs)
