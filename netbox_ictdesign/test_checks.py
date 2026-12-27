import uuid

from core.models import Job
from dcim.models import (
    Cable, CoolingFeed, CoolingSource, Device, DeviceRole, DeviceType, Manufacturer, PowerFeed,
    PowerPanel, PowerPort, Rack, Site,
)
from django.test import TestCase
from django.urls import reverse
from users.models import User

from .checks import check_power_feed, check_rack, library_rack
from .jobs import NAME, DesignHealthReport


class ChecksTest(TestCase):
    """A 42U rack with two 2U servers drawing 3 kW each, 5 kW of cooling and one primary 208 V
    30 A feed at 80% (4,992 VA), backed by a redundant feed."""

    @classmethod
    def setUpTestData(cls):
        site = Site.objects.create(name='Site 1', slug='site-1')
        cls.rack = Rack.objects.create(
            site=site, name='R01', u_height=42, max_weight=1000, weight_unit='kg',
            cooling_capacity=5,
        )
        maker = Manufacturer.objects.create(name='Maker', slug='maker')
        server = DeviceType.objects.create(manufacturer=maker, model='Server', slug='server',
                                           u_height=2, weight=30, weight_unit='kg')
        role = DeviceRole.objects.create(name='Server', slug='server')
        cls.ports = []
        for i, position in enumerate((10, 12), 1):
            device = Device.objects.create(name=f'srv{i}', device_type=server, role=role,
                                           site=site, rack=cls.rack, position=position,
                                           face='front')
            cls.ports.append(PowerPort.objects.create(device=device, name='PSU1',
                                                      allocated_draw=3000, maximum_draw=3500))
        panel = PowerPanel.objects.create(site=site, name='PP1')
        cls.feed = PowerFeed.objects.create(power_panel=panel, rack=cls.rack, name='A', voltage=208,
                                            amperage=30, max_utilization=80, type='primary')
        PowerFeed.objects.create(power_panel=panel, rack=cls.rack, name='B', voltage=208,
                                 amperage=30, max_utilization=80, type='redundant')
        Cable(a_terminations=[cls.ports[0]], b_terminations=[cls.feed]).save()

    def test_library_rack(self):
        rack = library_rack(self.rack)
        self.assertEqual([d.label for d in rack.devices], ['srv1', 'srv2'])
        self.assertEqual(rack.rack_type.max_weight_kg, 1000)
        # Only the primary feed counts: the redundant one backs it up.
        self.assertEqual(rack.power_budget_w, 4992)

    def test_rack(self):
        check = check_rack(self.rack)
        self.assertEqual(check.report.u_used, 4)
        self.assertEqual(check.report.allocated_w, 6000)
        self.assertEqual(check.report.weight_kg, 60)
        self.assertEqual({p.kind for p in check.problems}, {'power', 'cooling'})
        self.assertAlmostEqual(check.cooling_pct, 120)

    def test_cooling_feeds_limit_the_rack(self):
        source = CoolingSource.objects.create(site=self.rack.site, name='CRAH-1')
        CoolingFeed.objects.create(cooling_source=source, rack=self.rack, name='CF-1',
                                   cooling_capacity=8)
        self.assertEqual(check_rack(self.rack).cooling_w, 5000)  # the rack's own rating is lower
        self.rack.cooling_capacity = None
        self.rack.save()
        check = check_rack(self.rack)
        self.assertEqual(check.cooling_w, 8000)
        self.assertNotIn('cooling', {p.kind for p in check.problems})

    def test_power_feed(self):
        self.feed.refresh_from_db()
        check = check_power_feed(self.feed)
        self.assertEqual((check.allocated_w, check.available_w), (3000, 4992))
        self.assertEqual(check.problems, ())
        PowerPort.objects.filter(pk=self.ports[0].pk).update(allocated_draw=5200)
        [problem] = check_power_feed(PowerFeed.objects.get(pk=self.feed.pk)).problems
        self.assertEqual(problem.kind, 'feed')

    def test_unconnected_feed(self):
        feed = PowerFeed.objects.get(name='B')
        self.assertIsNone(check_power_feed(feed).allocated_w)

    def test_health_report(self):
        job = Job.objects.create(name=NAME, job_id=uuid.uuid4())
        DesignHealthReport(job).run()
        data = job.data
        self.assertEqual((data['checked']['racks'], data['checked']['power_feeds']), (1, 2))
        self.assertEqual(data['errors'], 2)
        self.assertEqual({p['kind'] for p in data['problems']}, {'power', 'cooling'})
        self.assertEqual(data['problems'][0]['url'], self.rack.get_absolute_url())


class PanelsTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(username='admin', password='admin')
        self.client.force_login(self.user)
        site = Site.objects.create(name='Site 2', slug='site-2')
        self.rack = Rack.objects.create(site=site, name='R02', u_height=42)
        panel = PowerPanel.objects.create(site=site, name='PP2')
        self.feed = PowerFeed.objects.create(power_panel=panel, rack=self.rack, name='A')

    def test_rack_page(self):
        response = self.client.get(self.rack.get_absolute_url())
        self.assertContains(response, 'Design check')
        self.assertContains(response, 'No problems found.')

    def test_power_feed_page(self):
        response = self.client.get(self.feed.get_absolute_url())
        self.assertContains(response, 'Not connected to a power port')

    def test_health_page(self):
        response = self.client.get(reverse('plugins:netbox_ictdesign:health'))
        self.assertContains(response, "The report hasn't run yet.")
