from unittest import skipUnless

from dcim.models import (
    Cable,
    Device,
    DeviceRole,
    DeviceType,
    FrontPort,
    Interface,
    Manufacturer,
    PortMapping,
    RearPort,
    Site,
)
from django.test import TestCase
from django.urls import reverse
from users.models import User

from . import pon


@skipUnless(pon.available(), 'the installed ictdesign has no site PON (library 0.7)')
class PonTest(TestCase):
    """[OLT pon1] --cord 3 m-- [ODF] ==feeder 500 m== [SP-1 1:32]
    output 1 --drop 120 m-- [ONT-1];  output 2 --distribution 200 m-- [SC-1] --drop 50 m-- [ONT-2].
    """

    @classmethod
    def setUpTestData(cls):
        site = Site.objects.create(name='Campus', slug='campus')
        maker = Manufacturer.objects.create(name='Maker', slug='maker')
        roles = {slug: DeviceRole.objects.create(name=slug.upper(), slug=slug)
                 for slug in ('olt', 'panel', 'splitter', 'splice-closure', 'ont')}

        def device(name, role):
            dt = DeviceType.objects.create(manufacturer=maker, model=f'{name} type',
                                           slug=f'{name.lower()}-type')
            return Device.objects.create(name=name, device_type=dt, role=roles[role], site=site)

        def passes(d, name, positions=1, fronts=1):
            rear = RearPort.objects.create(device=d, name=f'{name} rear', type='lc',
                                           positions=positions)
            out = []
            for k in range(1, fronts + 1):
                front = FrontPort.objects.create(device=d, name=f'{name} {k}', type='lc')
                PortMapping.objects.create(device=d, front_port=front, front_port_position=1,
                                           rear_port=rear, rear_port_position=k)
                out.append(front)
            return rear, out

        def cable(a, b, length_m, label=''):
            return Cable.objects.create(a_terminations=[a], b_terminations=[b], length=length_m,
                                        length_unit='m', label=label, type='smf')

        cls.olt = device('OLT-1', 'olt')
        cls.pon1 = Interface.objects.create(device=cls.olt, name='pon1', type='gpon')
        Interface.objects.create(device=cls.olt, name='pon2', type='gpon')
        odf_rear, (odf_front,) = passes(device('ODF-1', 'panel'), 'P1')
        sp_rear, sp_out = passes(device('SP-1', 'splitter'), 'IN', positions=32, fronts=2)
        sc_rear, (sc_front,) = passes(device('SC-1', 'splice-closure'), 'S1')
        cls.ont1, cls.ont2 = device('ONT-1', 'ont'), device('ONT-2', 'ont')
        ont1_if = Interface.objects.create(device=cls.ont1, name='pon0', type='gpon')
        ont2_if = Interface.objects.create(device=cls.ont2, name='pon0', type='gpon')
        cable(cls.pon1, odf_front, 3, 'J-1')
        cable(odf_rear, sp_rear, 500, 'F-1')
        cable(sp_out[0], ont1_if, 120, 'D-1')
        cable(sp_out[1], sc_rear, 200, 'F-2')
        cls.drop2 = cable(sc_front, ont2_if, 50, 'D-2')

    def test_olt_reads_the_whole_pon(self):
        m = pon.model_for(self.olt)
        self.assertEqual(m.check(), [])
        self.assertEqual([o.name for o in m.pon.olts], ['OLT-1'])
        self.assertEqual(m.pon.olts[0].ports, 2)
        self.assertEqual(m.pon.olts[0].pon_class, 'gpon-b-plus')
        [sp] = m.pon.splitters
        self.assertEqual((sp.feed, sp.cables, sp.split, sp.connectors),
                         ('OLT-1/1', ('J-1', 'F-1'), '1:32', 1))
        self.assertEqual([(o.name, o.feed, o.cables) for o in m.pon.onts],
                         [('ONT-1', 'SP-1/1', ('D-1',)), ('ONT-2', 'SP-1/2', ('F-2', 'D-2'))])
        self.assertEqual(m.ports['OLT-1/1'], self.pon1)
        budgets = m.budgets()
        self.assertEqual({k: round(b.length_m, 1) for k, b in budgets.items()},
                         {'ONT-1': 623.0, 'ONT-2': 753.0})
        self.assertEqual({k: b.problems for k, b in budgets.items()}, {"ONT-1": (), "ONT-2": ()})

    def test_too_little_loss_needs_an_attenuator(self):
        # A 1:8 split over a short run loses less than G-PON class B+'s 13 dB minimum.
        RearPort.objects.filter(device__name='SP-1').update(positions=8)
        b = pon.model_for(self.olt).budgets()['ONT-1']
        self.assertFalse(b.passes)
        self.assertIn('attenuator', ' '.join(b.problems))

    def test_ont_reads_its_own_path(self):
        m = pon.model_for(self.ont2)
        self.assertEqual(m.check(), [])
        self.assertEqual([o.name for o in m.pon.onts], ['ONT-2'])
        self.assertEqual(list(m.budgets()), ['ONT-2'])

    def test_pon_class_custom_field_wins(self):
        Device.objects.filter(pk=self.olt.pk).update(
            custom_field_data={pon.PON_CLASS_FIELD: 'gpon-c-plus'})
        m = pon.model_for(self.olt)
        self.assertEqual(m.pon.olts[0].pon_class, 'gpon-c-plus')

    def test_a_cable_with_no_length_is_a_problem(self):
        Cable.objects.filter(pk=self.drop2.pk).update(length=None)
        m = pon.model_for(self.ont2)
        self.assertEqual([p.kind for p in m.check()], ['length'])
        self.assertEqual(m.budgets(), {})

    def test_an_unfed_ont_is_a_problem(self):
        lone = Device.objects.create(name='ONT-9', device_type=self.ont1.device_type,
                                     role=self.ont1.role, site=self.ont1.site)
        Interface.objects.create(device=lone, name='pon0', type='gpon')
        self.assertEqual([p.kind for p in pon.model_for(lone).check()], ['feed'])

    def test_tabs_draw_the_tree_and_the_ladder(self):
        self.client.force_login(User.objects.create_superuser('admin', 'a@example.com', 'x'))
        page = self.client.get(reverse('dcim:device_ictdesign_pon', kwargs={'pk': self.olt.pk}))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<svg', count=1)
        self.assertContains(page, 'ONT-2')
        page = self.client.get(reverse('dcim:device_ictdesign_pon', kwargs={'pk': self.ont1.pk}),
                               {'direction': 'upstream'})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'upstream')
        self.assertContains(page, '<svg', count=1)
