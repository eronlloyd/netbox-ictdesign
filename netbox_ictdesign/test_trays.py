import json
from unittest import skipUnless

from core.models import ObjectType
from dcim.models import Device, DeviceRole, DeviceType, Location, Manufacturer, Rack, Site
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from users.models import ObjectPermission, User

from . import trays
from .models import CableTray, TrayRecord

LOG = '''date,ticket,action,assembly,route,quantity
2027-02-01,OPS-7,decommission,Cat 6A cord,MDA to B1,18
2027-02-09,OPS-9,remove,Cat 6A cord,MDA to B1,10
'''
WRONG = LOG + '2027-02-09,OPS-9,remove,Cat 6A cord,MDA to Z9,8\n'


def study() -> dict:
    from ictdesign.routing.tray_records import example

    return example().to_dict()


@skipUnless(trays.available(), 'the installed ictdesign has no tray studies (library 0.7)')
class TrayRecordTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.site = Site.objects.create(name='Campus', slug='campus')
        cls.hall = Location.objects.create(name='Hall 1', slug='hall-1', site=cls.site)
        cls.rack = Rack.objects.create(name='MDA', site=cls.site, location=cls.hall)
        kind = DeviceType.objects.create(
            manufacturer=Manufacturer.objects.create(name='Maker', slug='maker'), model='S', slug='s')
        cls.switch = Device.objects.create(
            name='MDA-SW1', device_type=kind, site=cls.site, location=cls.hall, rack=cls.rack,
            role=DeviceRole.objects.create(name='Switch', slug='switch'))
        cls.record = TrayRecord.objects.create(name='Hall 1', location=cls.hall, data=study())
        cls.admin = User.objects.create_superuser(username='boss')

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = self.record.get_absolute_url()

    def test_each_tray_gets_a_record_with_the_library_s_fill(self):
        from ictdesign.routing.tray_records import example, run

        fills = {f.pathway: f for f in run(example()).study.fills()}
        found = {t.name: t for t in self.record.trays.all()}
        self.assertEqual(len(found), 6)
        for name, f in fills.items():
            self.assertEqual(found[name].cables, f.cables)
            self.assertAlmostEqual(float(found[name].fill_pct), f.fill_pct, delta=0.051)
            self.assertEqual(found[name].status, f.status)
        self.assertEqual(found['MDA feed'].status, 'over')
        self.assertEqual(found['East avenue'].cables, 0)

    def test_a_change_keeps_a_tray_and_its_notes(self):
        data = study()
        spare = {**data['trays'][-1], 'name': 'Spare', 'points_mm': [[9500, 11500], [13000, 11500]]}
        self.record.data = {**data, 'trays': [*data['trays'], spare]}
        self.record.save()
        self.assertTrue(self.record.trays.filter(name='Spare').exists())
        row_b = self.record.trays.get(name='Row B')
        row_b.comments = 'Lid is stuck at B3.'
        row_b.save()
        self.record.data = trays.apply_tickets(data, LOG).data
        self.record.save()
        again = self.record.trays.get(name='Row B')
        self.assertEqual((again.pk, again.comments), (row_b.pk, 'Lid is stuck at B3.'))
        self.assertEqual(again.cables, 246)
        self.assertFalse(self.record.trays.filter(name='Spare').exists())
        self.assertEqual(str(self.record.as_of), '2027-02-09')

    def test_a_broken_study_is_refused(self):
        data = study()
        data['cables'][0]['assembly'] = 'No such cord'
        for wrong in (data, {'name': 'x'}, [], 'text'):
            with self.assertRaises(ValidationError):
                TrayRecord(name='Broken', data=wrong).full_clean()

    def test_a_tray_s_page_says_what_is_in_it(self):
        html = self.client.get(self.record.trays.get(name='MDA feed').get_absolute_url())
        self.assertContains(html, 'Over the limit')
        self.assertContains(html, 'MPO-12 cord')
        self.assertContains(html, self.rack.get_absolute_url())
        self.assertContains(html, self.switch.get_absolute_url())
        self.assertContains(html, '<svg', 2)
        self.assertNotContains(html, '/delete/')
        empty = self.client.get(self.record.trays.get(name='East avenue').get_absolute_url())
        self.assertContains(empty, 'No cables.')

    def test_the_pages_open(self):
        self.assertContains(self.client.get(self.url), 'the limit is 16.1%')
        for name in ('trayrecord_list', 'cabletray_list', 'trayrecord_add'):
            page = self.client.get(reverse(f'plugins:netbox_ictdesign:{name}'))
            self.assertEqual(page.status_code, 200, name)
        over = self.client.get(reverse('plugins:netbox_ictdesign:cabletray_list') + '?status=over')
        self.assertContains(over, 'MDA feed')
        self.assertNotContains(over, 'East avenue')
        saved = self.client.get(f'{self.url}file/')
        self.assertEqual(json.loads(saved.content), self.record.data)
        for page in ('edit', 'delete', 'changelog', 'tickets'):
            self.assertEqual(self.client.get(f'{self.url}{page}/').status_code, 200, page)

    def test_a_study_is_uploaded(self):
        url = reverse('plugins:netbox_ictdesign:trayrecord_add')
        file = SimpleUploadedFile('hall.json', json.dumps(study()).encode())
        self.client.post(url, {'name': 'Hall 2', 'file': file})
        self.assertEqual(TrayRecord.objects.get(name='Hall 2').trays.count(), 6)
        page = self.client.post(url, {'name': 'Hall 3',
                                      'file': SimpleUploadedFile('x.json', b'hello')})
        self.assertContains(page, 'not JSON')
        self.assertContains(self.client.post(url, {'name': 'Hall 3'}), 'Choose a tray study file')

    def test_tickets_are_shown_then_applied(self):
        url = f'{self.url}tickets/'
        page = self.client.post(url, {
            'file': SimpleUploadedFile('log.csv', LOG.encode()), 'check': '1'})
        self.assertContains(page, 'OPS-7: decommission 18 x Cat 6A cord, MDA to B1')
        self.assertContains(page, 'Apply 2 rows')
        self.assertContains(page, '2027-02-09,OPS-9')  # the log stays in the form
        self.assertEqual(self.record.trays.get(name='Row B').cables, 256)
        self.assertRedirects(self.client.post(url, {'log': LOG, 'apply': '1'}), self.url)
        row_b = self.record.trays.get(name='Row B')
        self.assertEqual(row_b.cables, 246)
        self.assertContains(self.client.get(row_b.get_absolute_url()), 'Pull out')
        self.assertContains(self.client.get(f'{self.url}changelog/'), 'Updated')

    def test_a_refused_row_stops_the_log_until_it_is_left_out(self):
        url = f'{self.url}tickets/'
        page = self.client.post(url, {'log': WRONG, 'apply': '1'})
        self.assertContains(page, 'no route MDA to Z9')
        self.assertIsNone(TrayRecord.objects.get(pk=self.record.pk).as_of)
        self.client.post(url, {'log': WRONG, 'apply': '1', 'leave_out': 'on'})
        self.assertIsNotNone(TrayRecord.objects.get(pk=self.record.pk).as_of)
        self.assertContains(self.client.post(url, {'log': 'a,b\n1,2\n'}), 'alert-danger')

    def test_the_api_applies_tickets(self):
        url = reverse('plugins-api:netbox_ictdesign-api:trayrecord-tickets', args=[self.record.pk])

        def post(**data):
            return self.client.post(url, data, content_type='application/json')

        dry = post(log=LOG, dry_run=True)
        self.assertEqual((dry.status_code, dry.json()['saved']), (200, False))
        refused = post(log=WRONG)
        self.assertEqual((refused.status_code, len(refused.json()['refused'])), (409, 1))
        self.assertEqual(post(log='nonsense').status_code, 400)
        done = post(log=LOG).json()
        self.assertEqual((done['saved'], done['as_of']), (True, '2027-02-09'))
        self.assertEqual(post(log=LOG).json()['skipped'], 2)
        listed = self.client.get(reverse('plugins-api:netbox_ictdesign-api:cabletray-list'))
        self.assertEqual(listed.json()['count'], 6)

    def test_who_may_only_look_can_t_apply_tickets(self):
        user = User.objects.create_user(username='visitor')
        may = ObjectPermission.objects.create(name='look', actions=['view', 'add'])
        may.object_types.set([ObjectType.objects.get_for_model(m) for m in (TrayRecord, CableTray)])
        may.users.add(user)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.post(f'{self.url}tickets/', {'log': LOG, 'apply': '1'}
                                          ).status_code, 404)
        api = reverse('plugins-api:netbox_ictdesign-api:trayrecord-tickets', args=[self.record.pk])
        self.assertEqual(self.client.post(api, {'log': LOG}, content_type='application/json'
                                          ).status_code, 403)
        self.assertIsNone(TrayRecord.objects.get(pk=self.record.pk).as_of)
