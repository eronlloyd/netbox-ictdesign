"""Design checks on data NetBox already holds, run with ictdesign.

Each check reads NetBox objects, shapes them into the library's types and returns the library's
``Problem``s, so a finding here reads the same as one from a script or an agent. Nothing is
written to NetBox.

- ``check_rack``: space, weight, power and airflow (``ictdesign.spaces.racks.check``), plus the
  rack's heat against its cooling.
- ``check_power_feed``: the draw downstream of a power feed against what the feed can supply.
"""

from dataclasses import dataclass
from decimal import Decimal

from ictdesign.problems import Problem
from ictdesign.spaces import racks as lib

__all__ = ['FeedCheck', 'RackCheck', 'check_power_feed', 'check_rack', 'library_rack']

# NetBox's vertical wall mounts hold equipment the same way as their horizontal forms.
_FORM_FACTORS = {'wall-frame-vertical': 'wall-frame', 'wall-cabinet-vertical': 'wall-cabinet'}
_KG = {'kg': 1.0, 'g': 0.001, 'lb': 0.45359237, 'oz': 0.028349523125}
_MM = {'mm': 1.0, 'in': 25.4}

# Where the rules behind the plugin's own comparisons come from.
SOURCE_FEED = 'NetBox power feed: available power = voltage x amperage x max utilization (x 1.732 for three-phase)'
SOURCE_COOLING = 'Electrical power drawn in a rack leaves it as heat (1 W of draw = 1 W of heat)'


def _kg(weight, unit) -> float | None:
    return None if weight is None else float(weight) * _KG.get(unit or 'kg', 1.0)


def _num(value) -> float | None:
    return None if value is None else float(value)


def _draw(device) -> tuple[float | None, float | None]:
    """A device's own allocated and maximum draw in watts: the sum over its power ports that
    give one. Downstream outlets are not counted, so a PDU's load isn't counted twice."""
    allocated = maximum = None
    for port in device.powerports.all():
        if port.allocated_draw is not None:
            allocated = (allocated or 0) + port.allocated_draw
        if port.maximum_draw is not None:
            maximum = (maximum or 0) + port.maximum_draw
    return _num(allocated), _num(maximum)


def library_rack(rack) -> lib.Rack:
    """A NetBox rack as an ``ictdesign.spaces.racks.Rack``: its rails, rating and devices, with
    the power budget of its primary feeds (redundant feeds back them up, so they add nothing)."""
    unit_mm = _MM.get(rack.outer_unit or 'mm', 1.0)
    rack_type = lib.RackType(
        model=str(rack.rack_type or rack.name),
        u_height=rack.u_height,
        form_factor=_FORM_FACTORS.get(rack.form_factor, rack.form_factor or '4-post-cabinet'),
        width=int(rack.width or 19),
        starting_unit=rack.starting_unit,
        desc_units=rack.desc_units,
        mounting_depth_mm=None if rack.mounting_depth is None else rack.mounting_depth * unit_mm,
        max_weight_kg=_kg(rack.max_weight, rack.weight_unit),
    )
    devices = []
    for device in rack.devices.select_related('device_type').prefetch_related('powerports'):
        dt = device.device_type
        allocated, maximum = _draw(device)
        devices.append(lib.Device(
            lib.DeviceType(
                model=dt.model,
                u_height=float(dt.u_height),
                is_full_depth=dt.is_full_depth,
                airflow=device.airflow or dt.airflow or None,
                weight_kg=_kg(dt.weight, dt.weight_unit),
                allocated_draw=allocated,
                maximum_draw=maximum,
                exclude_from_utilization=dt.exclude_from_utilization,
            ),
            None if device.position is None else float(device.position),
            face=device.face or 'front',
            name=device.name or '',
        ))
    feeds = [f for f in rack.powerfeeds.all() if f.status == 'active' and f.type == 'primary']
    budget = float(sum(f.available_power for f in feeds)) if feeds else None
    return lib.Rack(rack_type, devices, name=rack.name, power_budget_w=budget)


@dataclass(frozen=True)
class RackCheck:
    """What ``check_rack`` found: the library's report, the rack's heat and cooling, and every
    problem, the cooling one included."""

    report: lib.RackReport
    heat_w: float
    cooling_w: float | None
    problems: tuple[Problem, ...]

    @property
    def power_pct(self) -> float | None:
        budget = self.report.power_budget_w
        return 100 * self.report.allocated_w / budget if budget else None

    @property
    def cooling_pct(self) -> float | None:
        return 100 * self.heat_w / self.cooling_w if self.cooling_w else None


def _cooling_w(rack) -> float | None:
    """The cooling a rack can count on, in watts: the lower of its rated capacity and what its
    active cooling feeds deliver, or whichever of the two NetBox holds."""
    limits = []
    if rack.cooling_capacity is not None:
        limits.append(rack.cooling_capacity)
    feeds = [f.cooling_capacity for f in rack.cooling_feeds.all()
             if f.status == 'active' and f.cooling_capacity is not None]
    if feeds:
        limits.append(sum(feeds, Decimal(0)))
    return float(min(limits)) * 1000 if limits else None


def check_rack(rack) -> RackCheck:
    """Space, weight, power, airflow and cooling of a NetBox rack."""
    report = lib.check(library_rack(rack))
    heat_w = report.allocated_w
    cooling_w = _cooling_w(rack)
    problems = list(report.problems)
    if cooling_w is not None and heat_w > cooling_w:
        problems.append(Problem(
            'cooling',
            f'{rack.name}: devices give off {heat_w / 1000:.1f} kW, over the {cooling_w / 1000:.1f} kW '
            'of cooling the rack and its cooling feeds provide.',
            (rack.name,),
            source=SOURCE_COOLING,
        ))
    return RackCheck(report, heat_w, cooling_w, tuple(problems))


@dataclass(frozen=True)
class FeedCheck:
    """What ``check_power_feed`` found: the allocated draw downstream of the feed, in watts,
    against the feed's available power, and any problem."""

    allocated_w: float | None
    available_w: float
    problems: tuple[Problem, ...]

    @property
    def load_pct(self) -> float | None:
        if self.allocated_w is None or not self.available_w:
            return None
        return 100 * self.allocated_w / self.available_w


def check_power_feed(feed) -> FeedCheck:
    """The draw on a NetBox power feed against what it can supply. The draw is NetBox's own
    sum over the power port the feed connects to and everything downstream of it."""
    port = next((p for p in feed.link_peers if p._meta.model_name == 'powerport'), None)
    allocated = None if port is None else float(port.get_power_draw()['allocated'])
    available = float(feed.available_power)
    problems = []
    if allocated is not None and allocated > available:
        problems.append(Problem(
            'feed',
            f'{feed.name}: {allocated / 1000:.1f} kW allocated downstream, over the '
            f'{available / 1000:.1f} kW the feed can supply at {feed.max_utilization}% utilization.',
            (feed.name,),
            source=SOURCE_FEED,
        ))
    return FeedCheck(allocated, available, tuple(problems))
