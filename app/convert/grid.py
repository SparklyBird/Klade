"""One set of columns for all tables of a sheet. In a document every table has columns of its own, a sheet has only one set. The table
with the most columns sets them, the others take the nearest ones: their names reach over several, their numbers take one each. So
all tables are as wide as the text, and the years stand below each other."""
from dataclasses import dataclass

LOOSE = 8                       # characters a column of words may begin elsewhere than in the document
SPLIT = 200                     # how bad it is when a number reaches over two columns
MOST = 18                       # columns
LEAST = 3.0                     # characters


@dataclass
class Want:
    """What one table needs. shares: of the width, as in the document. least: characters for each column."""
    shares: list
    least: list
    number: list                # which columns hold numbers


def _edges(want: Want, wide: float) -> list:
    """Where its columns would begin and end if it had the sheet for itself."""
    widths = [s / (sum(want.shares) or 1) * wide for s in want.shares]
    short = sum(max(0, n - w) for w, n in zip(widths, want.least))
    spare = [max(0, w - n) for w, n in zip(widths, want.least)]
    if short and sum(spare):
        part = min(1, short / sum(spare))
        widths = [max(n, w - s * part) for w, n, s in zip(widths, want.least, spare)]
    out = [0.0]
    for w in widths:
        out.append(out[-1] + w)
    return [x * wide / (out[-1] or 1) for x in out]


def _snap(want: Want, own: list, grid: list) -> tuple:
    """(cost, places in the grid where its columns begin, and the end)"""
    k, n = len(want.shares), len(grid) - 1
    if k > n:
        return float("inf"), []
    best = {0: (0.0, [0])}
    for j in range(1, k + 1):
        new = {}
        for at in range(j, n - (k - j) + 1) if j < k else (n,):
            off = abs(own[j] - grid[at])
            for before, (cost, path) in best.items():
                if before >= at:
                    continue
                room = grid[at] - grid[before]
                now = cost + off + 4 * max(0, want.least[j - 1] - room) + (SPLIT * (at - before - 1) if want.number[j - 1] else 0)
                if at not in new or now < new[at][0]:
                    new[at] = now, [*path, at]
        best = new
    return best.get(n, (float("inf"), []))


def lay(wants: list, wide: float) -> tuple:
    """(widths of the columns of the sheet, for each table the places where its columns begin, and the end)"""
    if not wants:
        return [], []
    wide = max(wide, *(sum(w.least) for w in wants))
    order = sorted(range(len(wants)), key=lambda i: (-len(wants[i].shares), -sum(wants[i].number)))
    owns = [_edges(w, wide) for w in wants]
    grid, taken = owns[order[0]][:], []                         # taken: (begin, end) of a column with numbers, which must not be cut
    for i in order:
        want, own = wants[i], owns[i]
        while True:
            _, path = _snap(want, own, grid)
            far = [(abs(own[j] - grid[path[j]]) if path else float("inf"), own[j]) for j in range(1, len(own) - 1)]
            free = [(d, x) for d, x in far if len(grid) <= MOST and all(abs(x - g) >= LEAST for g in grid) and not any(a < x < b for a, b in taken)]
            worst = max(free, default=(0, 0))
            if worst[0] <= LOOSE or (path and any(want.number)):
                break
            grid = sorted([*grid, worst[1]])
        if path:
            taken += [(grid[a], grid[b]) for a, b, number in zip(path, path[1:], want.number) if number and b - a == 1]
    places = []
    for want, own in zip(wants, owns):
        _, path = _snap(want, own, grid)
        while not path:                                         # more columns than places: cut the widest one
            k = max(range(len(grid) - 1), key=lambda k: grid[k + 1] - grid[k])
            grid.insert(k + 1, (grid[k] + grid[k + 1]) / 2)
            places = [[p + (p > k) for p in done] for done in places]
            _, path = _snap(want, own, grid)
        places.append(path)
    widths = [b - a for a, b in zip(grid, grid[1:])]
    for want, path in zip(wants, places):                       # every number has its room
        for a, b, n in zip(path, path[1:], want.least):
            if sum(widths[a:b]) < n:
                widths[b - 1] += n - sum(widths[a:b])
    for c in sorted(range(len(widths)), key=lambda c: -widths[c]):         # what that took comes back from columns that have some left
        over = sum(widths) - wide
        if over <= 0:
            break
        spare = min((sum(widths[a:b]) - n for want, path in zip(wants, places) for a, b, n in zip(path, path[1:], want.least) if a <= c < b), default=0)
        widths[c] -= max(0, min(over, spare, widths[c] - LEAST))
    return widths, places
