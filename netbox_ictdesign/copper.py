"""Copper checks on NetBox cable traces, run with ictdesign.

- ``check_channel``: a twisted-pair channel, from interface to interface through its patch
  panels, against its category's channel limits (``ictdesign.copper.transmission``).
- ``check_poe``: a switch's PoE ports, each over its own channel, and their total against the
  switch's PoE budget where one is recorded (``ictdesign.power.poe``).

A channel is a complete NetBox cable path between two interfaces. A cable between two rear
ports is horizontal cable; any other cable is a cord, taken as 24 AWG. Each front port the path
passes through is one mated connection.
"""

from dataclasses import dataclass

from ictdesign.copper import transmission
from ictdesign.copper.poe import PoEError, Port, Switch
from ictdesign.power import poe as poe_calc
from ictdesign.problems import Problem

__all__ = [
    'Channel', 'PoECheck', 'POE_BUDGET_FIELD', 'channel', 'channels_through', 'check_poe',
]

_M = {'m': 1.0, 'cm': 0.01, 'km': 1000.0, 'ft': 0.3048, 'in': 0.0254, 'mi': 1609.344}
CORD_AWG = 24
POE_BUDGET_FIELD = 'poe_budget_w'  # a custom field on the device or its device type
SOURCE_PATH = 'NetBox cable path, interface to interface'
SOURCE_POE = 'IEEE 802.3bt PoE classes and PSE types (ictdesign data/poe.toml)'
# The highest class a powered device of each NetBox PoE type can be, and the PSE type to check.
_PD_CLASS = {
    'type1-ieee802.3af': 3, 'type2-ieee802.3at': 4, 'type3-ieee802.3bt': 6,
    'type4-ieee802.3bt': 8,
}
_PSE = {
    'type1-ieee802.3af': 'Type 1', 'type2-ieee802.3at': 'Type 2', 'type3-ieee802.3bt': 'Type 3',
    'type4-ieee802.3bt': 'Type 4',
}


def _length_m(cable) -> float | None:
    if cable.length is None:
        return None
    return float(cable.length) * _M.get(cable.length_unit or 'm', 1.0)


def _horizontal(cable) -> bool:
    ends = list(cable.a_terminations) + list(cable.b_terminations)
    return bool(ends) and all(t._meta.model_name == 'rearport' for t in ends)


def _supported(cable_type: str) -> bool:
    try:
        transmission.limits(cable_type)
    except transmission.TransmissionError:
        return False
    return True


@dataclass(frozen=True)
class Channel:
    """A twisted-pair channel found in NetBox: its two interfaces, its cables in order, its
    mated connections, and the library's check, or why it couldn't be checked."""

    ends: tuple
    cables: tuple
    connections: int
    check: transmission.Check | None
    unchecked: str = ''

    @property
    def label(self) -> str:
        return ' to '.join(f'{i.device} {i}' for i in self.ends)

    @property
    def horizontal_m(self) -> float:
        return sum(s.length_m for s in self.check.spans if not s.is_cord) if self.check else 0.0

    @property
    def cord_m(self) -> float:
        return sum(s.length_m for s in self.check.spans if s.is_cord) if self.check else 0.0

    @property
    def problems(self) -> tuple[Problem, ...]:
        if self.check is None:
            return ()
        source = self.check.limits.source
        return tuple(Problem('channel', f'{self.label}: {f}', tuple(c.pk for c in self.cables),
                             source=source) for f in self.check.failures)  # fmt: skip


def channel(path) -> Channel | None:
    """The twisted-pair channel a complete NetBox cable path makes, or None when the path
    isn't one (it doesn't run interface to interface, or a cable in it isn't twisted pair)."""
    from dcim.models import Cable, FrontPort, Interface

    if not path.is_complete:
        return None
    steps = path.path_objects
    flat = [obj for step in steps for obj in step]
    cables = [obj for obj in flat if isinstance(obj, Cable)]
    origins, ends = steps[0], steps[-1]
    if not cables or len(origins) != 1 or len(ends) != 1:
        return None
    if not (isinstance(origins[0], Interface) and isinstance(ends[0], Interface)):
        return None
    types = {c.type for c in cables}
    if not types or not all((t or '').startswith('cat') for t in types):
        return None
    connections = sum(isinstance(obj, FrontPort) for obj in flat)
    pair = (origins[0], ends[0])
    missing = [c for c in cables if _length_m(c) is None]
    if missing:
        return Channel(pair, tuple(cables), connections, None,
                       f'no length on cable {", ".join(str(c) for c in missing)}')
    unknown = sorted(t for t in types if not _supported(t))
    if unknown:
        return Channel(pair, tuple(cables), connections, None,
                       f'no channel limits for {", ".join(unknown)}')
    spans = [transmission.Span(c.type, _length_m(c), cord_awg=None if _horizontal(c) else CORD_AWG)
             for c in cables]
    target = min(types, key=lambda t: ['cat5e', 'cat6', 'cat6a'].index(t))
    check = transmission.check(spans, 'channel', connections=connections, target=target)
    return Channel(pair, tuple(cables), connections, check)


def channels_through(cable) -> list[Channel]:
    """The channels a cable is part of, each once."""
    from dcim.models import CablePath

    found, seen = [], set()
    for path in CablePath.objects.filter(_nodes__contains=cable, is_complete=True):
        ch = channel(path)
        if ch is None:
            continue
        key = frozenset(c.pk for c in ch.cables) | frozenset(('e', i.pk) for i in ch.ends)
        if key not in seen:
            seen.add(key)
            found.append(ch)
    return found


@dataclass(frozen=True)
class PoECheck:
    """A switch's PoE ports: each port's channel, the library's budget result, the budget it
    was checked against (None when the switch records none) and every problem."""

    ports: tuple
    result: poe_calc.BudgetResult | None
    budget_w: float | None
    problems: tuple[Problem, ...]

    @property
    def demand_w(self) -> float:
        return self.result.demand_w if self.result else 0.0


def _budget_w(device) -> float | None:
    for data in (device.custom_field_data, device.device_type.custom_field_data):
        value = (data or {}).get(POE_BUDGET_FIELD)
        if value not in (None, ''):
            return float(value)
    return None


def check_poe(device) -> PoECheck | None:
    """The PoE ports of a switch, each over its own channel to the powered device, against
    the PSE type and, where the device or its type records ``poe_budget_w``, the budget. None
    when the device has no PoE ports that reach a powered device."""
    ports, rows, pse_types = [], [], set()
    for iface in device.interfaces.filter(poe_mode='pse'):
        path = iface.path
        ch = channel(path) if path else None
        if ch is None or ch.check is None:
            continue
        far = ch.ends[1] if ch.ends[0].pk == iface.pk else ch.ends[0]
        pd_class = _PD_CLASS.get(far.poe_type or '')
        pse = _PSE.get(iface.poe_type or '')
        if far.poe_mode != 'pd' or pd_class is None or pse is None:
            continue
        pse_types.add(pse)
        ports.append((iface, far, ch))
        rows.append(Port(f'{iface}', pd_class=pd_class, length_m=ch.horizontal_m,
                         cord_m=ch.cord_m, cord_awg=CORD_AWG))
    if not ports:
        return None
    budget = _budget_w(device)
    pse = max(pse_types, key=lambda t: int(t[-1]))  # the switch's ports share its PSE type
    try:
        result = poe_calc.budget(Switch(str(device), budget_w=budget or 0.0, pse=pse), rows)
    except PoEError as e:
        return PoECheck(tuple(ports), None, budget, (Problem('poe', f'{device}: {e}', (device.pk,),
                                                             source=SOURCE_POE),))  # fmt: skip
    failures = [f for r in result.ports for f in (f'{r.port.name}: {x}' for x in r.failures)]
    if budget is not None and result.headroom_w < 0:
        failures.append(f'PoE demand is {result.demand_w:g} W by class against a {budget:g} W '
                        f'budget; the switch would deny {", ".join(result.denied)}.')
    problems = tuple(Problem('poe', f'{device}: {f}', (device.pk,), source=SOURCE_POE)
                     for f in failures)  # fmt: skip
    return PoECheck(tuple(ports), result, budget, problems)
