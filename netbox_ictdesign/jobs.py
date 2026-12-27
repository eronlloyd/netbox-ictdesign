"""The design health report: every check in ``checks`` over a whole NetBox, as a job.

It runs once a day when the ``health_report`` setting is on (the default), and on demand from
the Design health page. Its findings are kept in the job's data, so nothing in NetBox changes.
"""

from dcim.models import PowerFeed, Rack
from ictdesign.problems import as_dict
from netbox.jobs import JobRunner, system_job
from netbox.plugins.utils import get_plugin_config

from .checks import check_power_feed, check_rack

__all__ = ['DesignHealthReport', 'NAME']

NAME = 'ICT Design health report'
DAILY_MINUTES = 24 * 60


def _rows(obj, problems) -> list[dict]:
    label = f'{obj._meta.verbose_name} {obj}'
    return [{'object': label, 'url': obj.get_absolute_url(), **as_dict(p)} for p in problems]


class DesignHealthReport(JobRunner):
    """Checks every rack and power feed, and keeps what it finds in ``job.data``."""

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
        rows.sort(key=lambda r: (r['severity'] != 'error', r['object'], r['kind']))
        errors = sum(r['severity'] == 'error' for r in rows)
        self.job.data = {
            'checked': {'racks': racks.count(), 'power_feeds': feeds.count()},
            'errors': errors,
            'warnings': len(rows) - errors,
            'problems': rows,
        }
        self.logger.info(f'Checked {racks.count()} racks and {feeds.count()} power feeds: '
                         f'{errors} errors, {len(rows) - errors} warnings.')


if get_plugin_config('netbox_ictdesign', 'facilities') and get_plugin_config(
        'netbox_ictdesign', 'health_report'):
    system_job(interval=DAILY_MINUTES)(DesignHealthReport)
