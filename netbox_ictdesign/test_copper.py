import uuid

from core.models import Job
from dcim.models import (
    Cable, CablePath, Device, DeviceRole, DeviceType, FrontPort, Interface, Manufacturer,
    PortMapping, RearPort, Site,
)
from django.test import TestCase
from users.models import User

from .copper import channel, channels_through, check_poe
from .jobs import NAME, DesignHealthReport


def _panel(device, name):
    front = FrontPort.objects.create(device=device, name=f'{name} front', type='8p8c')
    rear = RearPort.objects.create(device=device, name=f'{name} rear', type='8p8c')
    PortMapping.objects.create(device=device, front_port=front, front_port_position=1,
                               rear_port=rear, rear_port_position=1)
    return front, rear


class CopperTest(TestCase):
    """[switch Gi1] --cord 3 m-- [panel] ==horizontal== [outlet] --cord 3 m-- [AP eth0]:
    a Category 6A channel with two connections, Type 4 PoE at the switch and a Type 3 AP."""

    @classmethod
    def setUpTestData(cls):
        site = Site.objects.create(name='Site 1', slug='site-1')
        maker = Manufacturer.objects.create(name='Maker', slug='maker')
        role = DeviceRole.objects.create(name='Role', slug='role')

        def device(name):
            dt = DeviceType.objects.create(manufacturer=maker, model=name, slug=name)
            return Device.objects.create(name=name, device_type=dt, role=role, site=site)

        cls.switch = device('switch')
        cls.gi1 = Interface.objects.create(device=cls.switch, name='Gi1', type='1000base-t',
                                           poe_mode='pse', poe_type='type4-ieee802.3bt')
        panel_front, panel_rear = _panel(device('panel'), 'P1')
        outlet_front, outlet_rear = _panel(device('outlet'), 'TO1')
        cls.ap = device('ap')
        cls.eth0 = Interface.objects.create(device=cls.ap, name='eth0', type='2.5gbase-t',
                                            poe_mode='pd', poe_type='type3-ieee802.3bt')
        cord = {'type': 'cat6a', 'length': 3, 'length_unit': 'm'}
        Cable(a_terminations=[cls.gi1], b_terminations=[panel_front], **cord).save()
        cls.horizontal = Cable(a_terminations=[panel_rear], b_terminations=[outlet_rear],
                               type='cat6a', length=85, length_unit='m')
        cls.horizontal.save()
        Cable(a_terminations=[outlet_front], b_terminations=[cls.eth0], **cord).save()

    def _channel(self):
        return channel(CablePath.objects.get(pk=Interface.objects.get(pk=self.gi1.pk)._path_id))

    def test_channel(self):
        ch = self._channel()
        self.assertEqual(ch.connections, 2)
        self.assertEqual((ch.horizontal_m, ch.cord_m), (85, 6))
        self.assertEqual(ch.check.category.slug, 'cat6a')
        self.assertTrue(ch.check.passes, ch.check.failures)
        self.assertEqual(ch.problems, ())

    def test_too_long(self):
        Cable.objects.filter(pk=self.horizontal.pk).update(length=95)
        ch = self._channel()
        messages = [p.message for p in ch.problems]
        self.assertIn('switch Gi1 to ap eth0: Horizontal cable is 95 m; at most 90 m.', messages)
        self.assertTrue(all(p.kind == 'channel' and p.source for p in ch.problems))

    def test_weaker_cable(self):
        Cable.objects.filter(pk=self.horizontal.pk).update(type='cat6')
        ch = self._channel()
        self.assertEqual(ch.check.category.slug, 'cat6')  # the weakest part sets the channel

    def test_missing_length(self):
        Cable.objects.filter(pk=self.horizontal.pk).update(length=None)
        ch = self._channel()
        self.assertIsNone(ch.check)
        self.assertIn('no length', ch.unchecked)

    def test_channels_through(self):
        [ch] = channels_through(self.horizontal)
        self.assertEqual({i.pk for i in ch.ends}, {self.gi1.pk, self.eth0.pk})

    def test_poe(self):
        check = check_poe(self.switch)
        self.assertEqual(len(check.ports), 1)
        self.assertEqual(check.demand_w, 60)  # Class 6 at a Type 4 PSE
        self.assertIsNone(check.budget_w)
        self.assertEqual(check.problems, ())
        self.assertIsNone(check_poe(self.ap))

    def test_poe_budget(self):
        self.switch.custom_field_data = {'poe_budget_w': 30}
        check = check_poe(self.switch)
        [problem] = check.problems
        self.assertIn('against a 30 W budget', problem.message)

    def test_poe_class_too_high(self):
        Interface.objects.filter(pk=self.gi1.pk).update(poe_type='type2-ieee802.3at')
        messages = [p.message for p in check_poe(Device.objects.get(pk=self.switch.pk)).problems]
        self.assertIn('switch: Gi1: A Type 2 PSE assigns classes up to 4, not 6.', messages)

    def test_health_report(self):
        Cable.objects.filter(pk=self.horizontal.pk).update(length=95)
        job = Job.objects.create(name=NAME, job_id=uuid.uuid4())
        DesignHealthReport(job).run()
        self.assertEqual(job.data['checked']['channels'], 1)
        self.assertEqual(job.data['checked']['poe_switches'], 1)
        self.assertIn('channel', {p['kind'] for p in job.data['problems']})

    def test_pages(self):
        self.client.force_login(User.objects.create_superuser(username='admin', password='x'))
        self.assertContains(self.client.get(self.horizontal.get_absolute_url()), 'Channel check')
        self.assertContains(self.client.get(self.switch.get_absolute_url()), 'PoE check')
        self.assertNotContains(self.client.get(self.ap.get_absolute_url()), 'PoE check')
