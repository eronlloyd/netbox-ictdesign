"""Cable trays as they stand, read from a tray study file with ``ictdesign.routing`` (library 0.7).

A ``models.TrayRecord`` keeps the file; everything here works on its plain data and changes nothing
in NetBox. The library places the cables, measures the fill and applies closed tickets.
"""

from collections import Counter
from dataclasses import dataclass


def available() -> bool:
    """Whether the installed ictdesign has tray studies and their change log (library 0.7)."""
    try:
        from ictdesign.routing import branch_views, tray_changes, tray_records  # noqa: F401
    except ImportError:
        return False
    return True


def read(data: dict):
    """The study in a record's data. Raises ValueError with what is wrong."""
    from ictdesign.errors import ICTDesignError
    from ictdesign.routing.tray_records import TrayRecords
    from ictdesign.serialize import from_dict

    try:
        return from_dict(data, TrayRecords)
    except (ICTDesignError, ValueError, KeyError, TypeError) as e:
        raise ValueError(f'This is not a tray study file: {e}') from e


@dataclass(frozen=True)
class Standing:
    """The trays of a study as they stand: the ``records`` with only the cables that are in the
    trays, their floor ``layout``, and the library's ``case`` (None when no cable is in yet)."""

    records: object
    layout: object
    case: object

    @property
    def problems(self) -> tuple[str, ...]:
        return self.case.problems if self.case else ()

    @property
    def notes(self) -> tuple[str, ...]:
        return self.case.notes if self.case else tuple(self.records.notes)


def standing(data: dict) -> Standing:
    """The trays with the active cables and those unplugged but not pulled out. Raises ValueError
    when the study doesn't hold together."""
    from ictdesign.errors import ICTDesignError
    from ictdesign.routing import tray_changes, tray_records

    records = read(data)
    try:
        now = tray_changes.standing(records)
        layout = tray_records.layout_of(now)
        return Standing(now, layout, tray_records.run(now) if now.cables else None)
    except ICTDesignError as e:
        raise ValueError(str(e)) from e


def tray_rows(s: Standing) -> list[dict]:
    """A row for each overhead or underfloor cable tray: its size, and the cables and fill of its
    worst tray tier."""
    from ictdesign.routing.branches import STATUSES

    worst = {}
    for f in s.case.study.fills() if s.case else ():
        old = worst.get(f.pathway)
        rank = (STATUSES.index(f.status), f.fill_pct)
        if old is None or rank > old[0]:
            worst[f.pathway] = (rank, f)
    rows = []
    for w in s.layout.pathways:
        if w.service == 'power':
            continue
        f = worst[w.name][1] if w.name in worst else None
        rows.append({
            'name': w.name, 'width_mm': round(w.width_mm), 'depth_mm': round(w.depth_mm or 0),
            'elevation_mm': round(w.elevation_mm),
            'cables': f.cables if f else 0, 'fill_pct': round(f.fill_pct, 1) if f else 0.0,
            'limit_pct': round(f.limit_pct, 1) if f and f.limit_pct else None,
            'status': f.status if f else 'ok',
        })
    return rows



def worst_stretch(s: Standing, tray: str):
    """The fullest stretch of a tray, or None when no cable runs in it."""
    from ictdesign.routing.branches import STATUSES

    found = [x for x in s.case.study.stretches() if x.fill.pathway == tray] if s.case else []
    return max(found, key=lambda x: (STATUSES.index(x.fill.status), x.fill.fill_pct,
                                     x.edge.length_mm), default=None)


def tray_cables(s: Standing, tray: str) -> list[dict]:
    """A row for each row of cables in a tray: what it is, its two racks, and how it stands."""
    if s.case is None:
        return []
    rows = {c.id or f'cables[{i}]': c for i, c in enumerate(s.records.cables)}
    out = []
    for r in s.case.reaches:
        if not any(e.pathway == tray for e in s.case.study.routes[r.route].edges):
            continue
        c = rows[r.cable]
        out.append({
            'cable': c.id, 'assembly': r.assembly, 'quantity': r.quantity, 'status': r.status,
            'tray_tier': c.tray_tier, 'a': _end(c.a), 'b': _end(c.b), 'route': r.route,
        })
    return sorted(out, key=lambda x: (x['tray_tier'], x['assembly'], x['route'], x['cable']))


def _end(end) -> str:
    """The rack or device at one end of a cable."""
    return end.rack or end.device


def drawings(s: Standing, tray: str) -> dict[str, str]:
    """A tray's cross-section at its fullest place (``section``), and the floor plan with the cables
    that pass there (``plan``), as SVG. Empty when no cable runs in it."""
    from ictdesign.draw.svg import to_svg
    from ictdesign.routing.branch_views import branch_plan, branch_section
    from ictdesign.routing.branches import TrayPoint

    worst = worst_stretch(s, tray)
    if worst is None:
        return {}
    (ax, ay, *_), (bx, by, *_) = worst.edge.points[0], worst.edge.points[-1]
    tree = s.case.study.branches(TrayPoint(tray, (ax + bx) / 2, (ay + by) / 2))
    first = next(b.number for b in tree.branches if b.pathway == tray)
    return {
        'section': to_svg(branch_section(tree, first)),
        'plan': to_svg(branch_plan(s.layout, tree, sections=False, title=f'Cables through {tray}')),
    }


def hall_plan(s: Standing) -> str:
    """The floor plan with every tray's fill and the cables of the busiest rack, as SVG."""
    from ictdesign.draw.svg import to_svg
    from ictdesign.routing.branch_views import branch_plan

    if s.case is None:
        return ''
    tree = s.case.study.branches(s.case.starts[0])
    return to_svg(branch_plan(s.layout, tree, sections=False, densities=True))


@dataclass(frozen=True)
class Tickets:
    """What a log of closed tickets does to a record: the ``data`` after it, its last day
    (``as_of``), the tickets ``done`` in words, the rows ``refused`` with the reason, and how many
    were ``skipped`` because the record already shows their day."""

    data: dict
    as_of: str
    done: list[str]
    refused: list[str]
    skipped: int


def apply_tickets(data: dict, log: str, through: str = '') -> Tickets:
    """Carry a CSV export of closed tickets into a record's data. Nothing is guessed: a row that
    names no known cable or route comes back in ``refused``. Raises ValueError when the log or the
    record can't be read."""
    from ictdesign.errors import ICTDesignError
    from ictdesign.routing.tray_changes import apply, read_changes

    records = read(data)
    try:
        applied = apply(records, read_changes(log), through=through)
    except ICTDesignError as e:
        raise ValueError(str(e)) from e
    return Tickets(applied.records.to_dict(), applied.records.as_of,
                   [_said(x) for x in applied.done], [str(r) for r in applied.refused],
                   applied.skipped)


def _said(x) -> str:
    """A ticket in words: "2027-02-01, OPS-7: decommission 18 x Cat 6A cord, MDA to B1"."""
    what = x.cable or f'{x.quantity or 1} x {x.assembly}'
    way = f', {x.route}' if x.route else ''
    to = f' to {x.to_route or "tray tier " + str(x.to_tray_tier)}' if x.action == 'move' else ''
    return f'{x.date}{f", {x.ticket}" if x.ticket else ""}: {x.action} {what}{way}{to}'


def by_assembly(rows: list[dict]) -> list[tuple[str, int, int]]:
    """Each assembly in a tray, with its active cables and those to pull out."""
    active, out = Counter(), Counter()
    for r in rows:
        (out if r['status'] == 'decommissioning' else active)[r['assembly']] += r['quantity']
    return [(name, active[name], out[name]) for name in sorted({*active, *out})]
