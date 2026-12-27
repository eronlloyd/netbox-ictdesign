"""The design health report: every check in ``checks`` over a whole NetBox, as a job.

It runs once a day when the ``health_report`` setting is on (the default), and on demand from
the Design health page. Its findings are kept in the job's data, so nothing in NetBox changes.
"""

from dcim.models import CablePath, Device, Interface, PowerFeed, Rack
from django.contrib.contenttypes.models import ContentType
from ictdesign.problems import as_dict
from netbox.jobs import JobRunner, system_job
from netbox.plugins.utils import get_plugin_config

from .checks import check_power_feed, check_rack
from .copper import channel, check_poe

__all__ = ['DesignHealthReport', 'NAME']

NAME = 'ICT Design health report'
DAILY_MINUTES = 24 * 60


def _rows(obj, problems) -> list[dict]:
    label = f'{obj._meta.verbose_name} {obj}'
    return [{'object': label, 'url': obj.get_absolute_url(), **as_dict(p)} for p in problems]


class DesignHealthReport(JobRunner):
    """Checks every rack, power feed, copper channel and PoE switch, and keeps what it finds in ``job.data``."""

    class Meta:
        name = NAME

    def run(self, *args, **kwargs):
        rows = []
        racks = Rack.objects.prefetch_related('powerfeeds', 'cooling_feeds')
        for rack in racks:
            rows += _rows(rack, check_rack(rack).problems)
        feeds = PowerFeed.objects.all()
        for feed in feeds:
            rows += _rows(feed, check_power_feed(feed).problems)
        n_channels, seen = 0, set()
        interface = ContentType.objects.get_for_model(Interface)
        for path in CablePath.objects.filter(is_complete=True, _nodes__0__startswith=f'{interface.pk}:'):
            ch = channel(path)
            if ch is None:
                continue
            key = frozenset(c.pk for c in ch.cables)
            if key in seen:
                continue
            seen.add(key)
            n_channels += 1
            cable = ch.cables[0]
            rows += [{'object': f'channel {ch.label}', 'url': cable.get_absolute_url(), **as_dict(p)}
                     for p in ch.problems]
        n_switches = 0
        for device in Device.objects.filter(interfaces__poe_mode='pse').distinct():
            check = check_poe(device)
            if check is not None:
                n_switches += 1
                rows += _rows(device, check.problems)
        rows.sort(key=lambda r: (r['severity'] != 'error', r['object'], r['kind']))
        errors = sum(r['severity'] == 'error' for r in rows)
        self.job.data = {
            'checked': {'racks': racks.count(), 'power_feeds': feeds.count(),
                        'channels': n_channels, 'poe_switches': n_switches},
            'errors': errors,
            'warnings': len(rows) - errors,
            'problems': rows,
        }
        self.logger.info(f'Checked {racks.count()} racks, {feeds.count()} power feeds, '
                         f'{n_channels} channels and {n_switches} PoE switches: '
                         f'{errors} errors, {len(rows) - errors} warnings.')


if get_plugin_config('netbox_ictdesign', 'facilities') and get_plugin_config(
        'netbox_ictdesign', 'health_report'):
    system_job(interval=DAILY_MINUTES)(DesignHealthReport)
