"""Small models tend to give every fact its own slide or forget the charts. These steps put that right with
the verified facts at hand, without asking the model again."""
import re
from dataclasses import dataclass, field
from typing import Optional

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
MOST = 5                         # facts on one slide that was put together here


@dataclass
class Draft:
    title: str
    kind: str = "bullets"        # bullets | chart | table
    points: list = field(default_factory=list)
    figures: list = field(default_factory=list)
    chart_type: str = ""
    picture: Optional[object] = None

    @property
    def plain(self) -> bool:
        return not self.figures and self.picture is None


def _title(a: Draft, b: Draft) -> str:
    """The report's own heading when all facts come from there, otherwise the title of the slide that takes a
    single fact in, or both titles."""
    heads = {p.heading for p in a.points + b.points}
    big, small = (a, b) if len(a.points) >= len(b.points) else (b, a)
    if a.title == b.title or len(small.points) == 1 < len(big.points):
        return big.title
    if len(heads) == 1 and "" not in heads:
        return heads.pop()
    both = f"{a.title}, {b.title[:1].lower() + b.title[1:] if b.title[1:2].islower() else b.title}"
    return both if len(both) <= 60 else big.title


def _join(drafts, i):
    a, b = drafts[i], drafts[i + 1]
    drafts[i:i + 2] = [Draft(_title(a, b), points=a.points + b.points)]


def merge(drafts: list, target: int) -> list:
    """No slide with a lonely fact when it has a neighbour to go to, and not many more slides than asked for."""
    drafts = list(drafts)

    def best(pairs):
        def cost(i):
            a, b = drafts[i], drafts[i + 1]
            return ({p.heading for p in a.points} != {p.heading for p in b.points}, len(a.points) + len(b.points), i)
        return min(pairs, key=cost, default=None)

    while True:
        fits = [i for i in range(len(drafts) - 1) if drafts[i].plain and drafts[i + 1].plain
                and len(drafts[i].points) + len(drafts[i + 1].points) <= MOST]
        lonely = [i for i in fits if min(len(drafts[i].points), len(drafts[i + 1].points)) == 1 or drafts[i].title == drafts[i + 1].title]
        i = best(lonely) if lonely else best(fits) if len(drafts) > round(1.25 * target) else None
        if i is None:
            return drafts
        _join(drafts, i)


def once(drafts: list) -> None:
    """The same chart on two slides: the later one loses it, and what it says joins the first when there is room."""
    seen = []
    for d in list(drafts):
        if not d.figures:
            continue
        shown = {(f.label.lower(), f.category.lower(), f.value) for f in d.figures}
        home = next((h for h, s in seen if shown <= s), None)
        if home is None:
            seen.append((d, shown))
            continue
        d.kind, d.figures, d.chart_type = "bullets", [], ""
        if len(home.points) + len(d.points) <= 4 or not d.points:
            if len(d.points) > len(home.points) or len(d.points) == len(home.points) and len(d.title) > len(home.title):
                home.title = d.title
            home.points = home.points + d.points
            drafts.remove(d)


def gather(drafts: list) -> None:
    """Slides with nothing but one or two metrics over the same periods become one table. Numbers that a table of the report
    shows on another slide are not repeated."""
    def plain(value):
        return re.sub(r"[^\d.,%-]", "", value)
    cells = {plain(c) for d in drafts for r in getattr(d.picture, "rows", None) or [] for c in r}
    first, seen = None, set()
    for d in list(drafts):
        if d.points or not d.figures or len({f.label for f in d.figures}) > 3 or not all(f.category for f in d.figures):
            continue
        if all(plain(f.value) in cells for f in d.figures):
            drafts.remove(d)
            continue
        kind = {(f.category.lower(), f.unit.lower()) for f in d.figures}
        if first is None:
            first, seen = d, kind
        elif kind == seen and len(first.figures) + len(d.figures) <= 16:
            known = {(f.label.lower(), f.category.lower()) for f in first.figures}
            first.figures, first.kind = [*first.figures, *[f for f in d.figures if (f.label.lower(), f.category.lower()) not in known]], "table"
            drafts.remove(d)


def send_home(drafts: list) -> None:
    """A single fact among facts from another part of the report goes to the slide about its own part."""
    for d in drafts:
        for p in list(d.points):
            others = {q.heading for q in d.points if q is not p}
            if len(d.points) < 4 or len(others) != 1 or p.heading in others or not p.heading:
                continue
            home = max((h for h in drafts if h is not d and len(h.points) < MOST and any(q.heading == p.heading for q in h.points)),
                       key=lambda h: sum(q.heading == p.heading for q in h.points) / len(h.points), default=None)
            if home is not None:
                d.points.remove(p)
                home.points = [*home.points, p]


def _numbers(text) -> set:
    return set(_NUMBER.findall(text))


def attach(drafts: list, listed: list, figures: list, kind: str, chart_type: str) -> bool:
    """A chart about facts that already have a slide goes onto that slide. A second look at numbers that are all
    written there is dropped. False when it deserves its own slide."""
    home = max((d for d in drafts if d.points), key=lambda d: sum(p in d.points for p in listed), default=None)
    if home is None or not any(p in home.points for p in listed):
        return False
    said = _numbers(" ".join(p.text for p in home.points))
    if not home.plain and len(figures) < 3:
        return True                                     # two bars are not worth a slide when the facts have a picture already
    if home.plain and len(home.points) <= 4 and (kind == "chart" and len(figures) <= 12 or len(figures) <= 6 and not {v for f in figures for v in _numbers(f.value)} <= said):
        home.kind, home.figures, home.chart_type = kind, figures, chart_type
        return True
    return all(_numbers(f.value) <= said for f in figures)


def _place(p) -> int:
    return int(p.id[1:])


def add_leftovers(drafts: list, points: list, target: int, everything: bool = True) -> None:
    """Facts the plan forgot go to a slide about the same part of the report, or to a new one in the right place.
    Unless everything has to be shown, a single forgotten fact gets no slide of its own."""
    used, new = {p.id for d in drafts for p in d.points}, []
    for p in points:
        if p.id in used:
            continue
        home = next((d for d in drafts if d.plain and len(d.points) < 4 and p.heading in {q.heading for q in d.points}), None)
        mates = [q for q in home.points if q.heading == p.heading] if home else []
        if home and home not in new and len(mates) == 1 < len(home.points) - 1 and len(drafts) < target:
            home.points.remove(mates[0])                # it was a stranger there, and now it has company
            home = None
        else:
            mates = []
        if home is None:
            home = Draft(p.heading or p.topic, points=mates)
            first = min(map(_place, [p, *mates]))
            drafts.insert(next((i for i, d in enumerate(drafts) if d.points and _place(d.points[0]) > first), len(drafts)), home)
            new.append(home)
        home.points = sorted([*home.points, p], key=_place) if home in new or len(home.points) < 2 else [*home.points, p]
    if not everything:
        drafts[:] = [d for d in drafts if d not in new or len(d.points) > 1]


def find_series(figures: list, number) -> list:
    """Figures that belong in one chart: one metric over several periods or groups, or the parts named in one
    sentence. Longest first."""
    groups = {}
    for f in figures:
        if number(f.value) is not None:
            if f.category:
                groups.setdefault((f.label.lower(), f.unit.lower()), []).append(f)
            else:
                groups.setdefault((" ".join(f.quote.lower().split()), f.unit.lower(), "parts"), []).append(f)
    out = []
    for key, figs in groups.items():
        names = [(f.label if key[-1] == "parts" else f.category).lower() for f in figs]
        if len(figs) >= 2 and len(set(names)) == len(names) and (figs[0].unit or key[-1] != "parts"):
            out.append(figs)
    return sorted(out, key=lambda g: -len(g))


def add_charts(drafts: list, figures: list, number) -> None:
    """A plan without any chart gets the ones its figures allow, next to the facts that name the same numbers."""
    if any(d.figures for d in drafts):
        return
    room = max(1, round(len(drafts) / 3))
    for figs in find_series(figures, number):
        if not room:
            return
        values = {v for f in figs for v in _numbers(f.value)}

        def named(p):
            return bool(values & _numbers(p.text))

        i = max((i for i, d in enumerate(drafts) if d.plain), key=lambda i: sum(map(named, drafts[i].points)), default=None)
        if i is None or not any(map(named, drafts[i].points)):
            continue
        d = drafts[i]
        own = [p for p in d.points if named(p)][:3]
        rest = [p for p in d.points if p not in own]
        if len(d.points) <= 3:
            d.kind, d.figures = "chart", figs
        elif len(rest) == 1:                            # rather all of them beside the chart than one left behind
            d.kind, d.figures = "chart", figs
        else:
            d.points = rest
            drafts.insert(i, Draft(figs[0].label if figs[0].category else own[0].topic or d.title, "chart", own, figs))
        room -= 1
