"""PON designs read from NetBox, checked and drawn with ictdesign (feature 15a, phase 1).

NetBox holds a PON's plant; this module reads it into the library's site model
(``ictdesign.network.pon.osp``) so its budgets, checks and drawings run on it. Nothing is
written to NetBox.

- An **OLT** is a device with role ``olt``; its PON ports are its interfaces of a PON type
  (``gpon``, ``xgs-pon`` and so on), numbered 1, 2 ... in NetBox's order. Its optical path loss
  class is the ``pon_class`` custom field on the device or its device type, or else the
  default for its first port's type (``DEFAULT_CLASSES``).
- A **splitter** is a device with role ``splitter``: one rear port, its input, whose positions
  give the split, and a front port for each output, mapped to a rear port position. (The
  plugin's own fiber plant models, feature 11a, will take its place.)
- An **ONT** is a device with role ``ont`` and a PON interface.

Each splitter and ONT is traced upstream, cable by cable, to the OLT port or splitter output that
feeds it: through patch panels (a front port to its rear port, and back) and splice closures
(devices with role ``splice-closure`` or ``closure``). Each cable is measured by its NetBox
length. Each device is a place of the site, so each cable runs between the two devices it joins.

The losses are approximate: the library counts a splice at each end of a run and at each place
it changes cable, so a run patched through a panel counts a splice there as well as the panel's
connector. Fiber strands and splice records (feature 11a) will make them exact.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ictdesign.problems import Problem

from .copper import _length_m

__all__ = [
    'CLOSURE_ROLES',
    'DEFAULT_CLASSES',
    'OLT_ROLE',
    'ONT_ROLE',
    'PON_CLASS_FIELD',
    'PON_TYPES',
    'SPLITTER_ROLE',
    'Model',
    'available',
    'model_for',
    'pon_interfaces',
    'role_of',
]

OLT_ROLE, SPLITTER_ROLE, ONT_ROLE = 'olt', 'splitter', 'ont'
CLOSURE_ROLES = ('splice-closure', 'closure')
PON_CLASS_FIELD = 'pon_class'  # a custom field on the device or its device type
PON_TYPES = ('bpon', 'epon', '10g-epon', 'gpon', 'xg-pon', 'xgs-pon', 'ng-pon2', '25g-pon',
             '50g-pon')
# The class assumed for an OLT port of each NetBox type when no pon_class is recorded.
DEFAULT_CLASSES = {'gpon': 'gpon-b-plus', 'xgs-pon': 'xgs-pon-n1'}
CABLE_TYPE = 'loose-tube-144'  # the library cable type each NetBox cable is drawn as
SOURCE = 'NetBox cable trace, OLT port to ONT (approximate splices; ictdesign network.pon.osp)'
MAX_HOPS = 64


def available() -> bool:
    """Whether the installed ictdesign has the site PON and its drawings (library 0.7)."""
    try:
        from ictdesign.cabling.osp import Placement
        from ictdesign.network.pon import osp_views  # noqa: F401 (only checks it imports)
    except ImportError:
        return False
    return hasattr(Placement, 'from_length')


def role_of(device) -> str:
    """A device's role slug, or ``''``."""
    role = getattr(device, 'role', None)
    return getattr(role, 'slug', '') or ''


def pon_interfaces(device) -> list:
    """A device's PON interfaces, in NetBox's order."""
    return list(device.interfaces.filter(type__in=PON_TYPES))


def _place(device) -> str:
    return device.name or str(device)


def _cable_name(cable) -> str:
    return cable.label or f'Cable {cable.pk}'


def _pon_class(olt, ports) -> str | None:
    for obj in (olt, olt.device_type):
        value = (getattr(obj, 'custom_field_data', None) or {}).get(PON_CLASS_FIELD)
        if value:
            return str(value)
    return DEFAULT_CLASSES.get(ports[0].type) if ports else None


@dataclass
class _Walk:
    """A run traced upstream from a splitter's input or an ONT's port: its cables from the
    feed down, the feed (``kind`` ``olt`` or ``splitter``, its device and port number), and the
    patch panel connections passed."""

    cables: list
    kind: str
    device: object
    port: int
    connectors: int


class _Unfed(Exception):
    pass


def _mapping(**match):
    from dcim.models import PortMapping

    return PortMapping.objects.filter(**match).select_related('front_port', 'rear_port').first()


def _walk(start) -> _Walk:
    """Trace upstream from ``start`` (an interface, or a splitter's rear port) to its feed."""
    cables, connectors, here, position = [], 0, start, 1
    for _ in range(MAX_HOPS):
        cable = here.cable
        if cable is None:
            raise _Unfed(f'{here.device} {here} has no cable.')
        cables.append(cable)
        peers = [p for p in here.link_peers if p is not None]
        if not peers:
            raise _Unfed(f'Cable {_cable_name(cable)} has no far end.')
        far = peers[0]
        model, role = far._meta.model_name, role_of(far.device)
        if model == 'interface':
            if role != OLT_ROLE:
                raise _Unfed(f'The run ends at {far.device} {far}, which is not an OLT.')
            ports = pon_interfaces(far.device)
            if far not in ports:
                raise _Unfed(f'The run ends at {far.device} {far}, which is not a PON port.')
            return _Walk(cables[::-1], 'olt', far.device, ports.index(far) + 1, connectors)
        if model == 'frontport':
            m = _mapping(front_port=far)
            if m is None:
                raise _Unfed(f'Front port {far.device} {far} maps to no rear port.')
            if role == SPLITTER_ROLE:
                return _Walk(cables[::-1], 'splitter', far.device, m.rear_port_position, connectors)
            if role not in CLOSURE_ROLES:
                connectors += 1
            here, position = m.rear_port, m.rear_port_position
            continue
        if model == 'rearport':
            m = _mapping(rear_port=far, rear_port_position=position)
            if m is None and far.positions == 1:
                m = _mapping(rear_port=far)
            if m is None:
                raise _Unfed(f'Rear port {far.device} {far} has no front port at position '
                             f'{position}.')
            if role not in CLOSURE_ROLES:
                connectors += 1
            here, position = m.front_port, 1
            continue
        raise _Unfed(f'The run reaches {far.device} {far}, which a PON run cannot pass.')
    raise _Unfed(f'The run from {start.device} {start} is longer than {MAX_HOPS} cables.')


@dataclass
class Model:
    """A PON read from NetBox: the library's ``site`` and ``pon`` (``None`` when nothing could
    be built), the NetBox ``devices`` and OLT ``ports`` (``"OLT-1/3"`` to its interface) behind
    the library's names, and the ``problems`` found while reading it."""

    site: object = None
    pon: object = None
    devices: dict = field(default_factory=dict)
    ports: dict = field(default_factory=dict)
    problems: list = field(default_factory=list)

    def check(self) -> list[Problem]:
        """What the library finds wrong with the PON, after the reading problems."""
        if self.pon is None:
            return list(self.problems)
        from ictdesign.network.pon.osp import check

        return list(self.problems) + [
            Problem(p.kind, p.message, p.refs, source=SOURCE) for p in check(self.site, self.pon)
        ]

    def budgets(self) -> dict:
        """Every lit ONT's power budget, by ONT name; empty while ``check`` finds problems."""
        from ictdesign.network.pon.osp import budgets, check

        if self.pon is None or check(self.site, self.pon):
            return {}
        return budgets(self.site, self.pon)


def _starts(olt=None, ont=None) -> list:
    """The ONTs to read: the one given, or every ONT in NetBox."""
    from dcim.models import Device

    if ont is not None:
        return [ont]
    return list(Device.objects.filter(role__slug=ONT_ROLE).select_related('role', 'device_type'))


def model_for(device) -> Model:
    """The PON that ``device`` (an OLT or an ONT) is part of: for an OLT every ONT that traces
    back to it, for an ONT its own path from its OLT port.

    Parameters
    ----------
    device
        A NetBox ``dcim.Device`` with role ``olt`` or ``ont``.

    Returns
    -------
    Model
        The PON, its problems, and the NetBox objects behind it.
    """
    from ictdesign.cabling.osp import Placement
    from ictdesign.network.pon.osp import Olt, Ont, SitePon, Splitter
    from ictdesign.spaces.floor import Floor, Layout, Space, rect
    from ictdesign.spaces.site import Site, SiteBuilding

    out = Model()
    role = role_of(device)
    if role not in (OLT_ROLE, ONT_ROLE):
        out.problems.append(Problem('role', f'{device} is no OLT or ONT.', (str(device),)))
        return out
    walks: dict[int, _Walk] = {}  # by the pk of the device a walk leads to
    chains: list[tuple] = []  # (ONT, its walk, the splitters above it)

    def chain(ont):
        ports = pon_interfaces(ont)
        if not ports:
            raise _Unfed(f'ONT {ont} has no PON interface.')
        walk = _walk(ports[0])
        above, w = [], walk
        while w.kind == 'splitter':
            sp = w.device
            if sp.pk not in walks:
                rear = list(sp.rearports.all())
                if len(rear) != 1:
                    raise _Unfed(f'Splitter {sp} has {len(rear)} rear ports; give it one, its input.')
                walks[sp.pk] = _walk(rear[0])
            above.append(sp)
            w = walks[sp.pk]
            if len(above) > MAX_HOPS:
                raise _Unfed(f'The splitters above ONT {ont} run in a loop.')
        return walk, above, w.device

    for ont in _starts(ont=device if role == ONT_ROLE else None):
        try:
            walk, above, olt = chain(ont)
        except _Unfed as e:
            if role == ONT_ROLE:
                out.problems.append(Problem('feed', str(e), (str(ont),), source=SOURCE))
            continue
        if role == OLT_ROLE and olt.pk != device.pk:
            continue
        chains.append((ont, walk, above, olt))
    if not chains:
        if role == OLT_ROLE:
            out.problems.append(Problem('feed', f'No ONT traces back to {device}.', (str(device),),
                                        source=SOURCE))  # fmt: skip
        return out

    olt = chains[0][3]
    ports = pon_interfaces(olt)
    cls = _pon_class(olt, ports)
    if cls is None:
        out.problems.append(Problem('class', f'{olt} has no {PON_CLASS_FIELD} and its ports\' type '
                                    'has no default class; record one.', (str(olt),),
                                    source=SOURCE))  # fmt: skip
        return out

    names: dict[int, str] = {}
    devices: dict[str, object] = {}

    def place(d) -> str:
        if d.pk not in names:
            name = _place(d)
            if name in devices:
                name = f'{name} ({d.pk})'
            names[d.pk], devices[name] = name, d
        return names[d.pk]

    cables: dict[int, str] = {}
    placements = []
    spaces = []

    def run(w: _Walk) -> tuple[str, ...]:
        out_names = []
        for c in w.cables:
            if c.pk not in cables:
                length = _length_m(c)
                ends = [t.device for t in list(c.a_terminations) + list(c.b_terminations)]
                a, b = place(ends[0]), place(ends[-1])
                if not length or length <= 0:
                    raise _Unfed(f'Cable {_cable_name(c)} has no length.')
                name = _cable_name(c)
                if name in cables.values():
                    name = f'{name} ({c.pk})'
                cables[c.pk] = name
                placements.append(Placement.from_length(name, CABLE_TYPE, a, b, length))
            out_names.append(cables[c.pk])
        return tuple(out_names)

    def feed(w: _Walk) -> str:
        return f'{place(w.device)}/{w.port}'

    pon = SitePon()
    pon.olts = [Olt(place(olt), place(olt), ports=max(len(ports), 1), pon_class=cls, connectors=0)]
    out.ports = {f'{place(olt)}/{k + 1}': p for k, p in enumerate(ports)}
    done: set[int] = set()
    for ont, walk, above, _olt in chains:
        try:
            for sp in reversed(above):
                if sp.pk in done:
                    continue
                w = walks[sp.pk]
                rear = sp.rearports.first()
                pon.splitters.append(Splitter(place(sp), place(sp), feed(w), run(w),
                                              split=f'1:{rear.positions}',
                                              connectors=w.connectors))  # fmt: skip
                done.add(sp.pk)
            pon.onts.append(Ont(place(ont), place(ont), feed(walk), run(walk),
                                connectors=walk.connectors))  # fmt: skip
        except _Unfed as e:
            out.problems.append(Problem('length', str(e), (str(ont),), source=SOURCE))
    for name, d in devices.items():
        kind = 'work-area' if role_of(d) == ONT_ROLE else 'telecommunications-room'
        k = len(spaces)
        spaces.append(Space(kind, name, rect(k * 2000.0, 0.0, 1000.0, 1000.0)))
    floor = rect(-1000.0, -1000.0, 2000.0 * len(spaces) + 2000.0, 3000.0)
    layout = Layout(Floor('NetBox', floor), spaces=spaces)
    site_name = getattr(getattr(olt, 'site', None), 'name', '') or 'NetBox'
    site = Site(site_name, buildings=[SiteBuilding(site_name, floor, layouts=[layout])])
    site.cables = placements
    out.site, out.pon, out.devices = site, pon, devices
    return out
