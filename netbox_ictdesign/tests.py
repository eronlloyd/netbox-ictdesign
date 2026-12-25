from django.test import TestCase
from .models import OperationalRequirementProfile

class OperationalRequirementProfileTest(TestCase):
    
    def test_standalone_creation(self):
        """Ensure the profile can be created without any sites attached."""
        profile = OperationalRequirementProfile.objects.create(
            name="Orphaned Template Profile",
            hours_per_week=40,
            weeks_per_year=50
        )
        # Verify it saved successfully and sites are empty
        self.assertEqual(profile.sites.count(), 0)
        self.assertEqual(profile.name, "Orphaned Template Profile")

    def test_catastrophic_level_4(self):
        """Test a 24/7/365 highly critical facility. Should yield Class 4."""
        profile = OperationalRequirementProfile(
            name="Core Banking DC",
            hours_per_week=168,
            weeks_per_year=52.14,
            extra_downtime_hours=0,
            max_annual_downtime='tier5', # Less than 5 mins
            impact_level='Catastrophic'
        )
        profile.calculate_metrics()
        
        self.assertEqual(profile.operational_level, 4)
        self.assertEqual(profile.availability_rank, 4)
        self.assertEqual(profile.availability_class, 4)

    def test_isolated_level_0(self):
        """Test a standard 40-hour work week office with high downtime tolerance."""
        profile = OperationalRequirementProfile(
            name="Branch Office",
            hours_per_week=40,
            weeks_per_year=50, # Lots of available maintenance window!
            max_annual_downtime='tier1', # > 5000 mins
            impact_level='Isolated'
        )
        profile.calculate_metrics()
        
        self.assertEqual(profile.operational_level, 0)
        self.assertEqual(profile.availability_rank, 0)
        self.assertEqual(profile.availability_class, 0)

    def test_partial_completion(self):
        """Ensure math safely pauses if a user hasn't selected an impact level yet."""
        profile = OperationalRequirementProfile(
            name="Incomplete Draft",
            hours_per_week=168,
            weeks_per_year=52.14,
            max_annual_downtime='tier3',
            impact_level='' # Left blank intentionally!
        )
        profile.calculate_metrics()
        
        # Operational Level and Rank should calculate, but final class should remain None
        self.assertEqual(profile.operational_level, 4)
        self.assertEqual(profile.availability_rank, 3) 
        self.assertIsNone(profile.availability_class)

from django.test import Client
from django.urls import reverse

from dcim.models import Location, Site
from users.models import User

from .models import LocationProfile, SiteProfile


class PluginViewsTest(TestCase):
    """The plugin's pages, and NetBox's own pages with the plugin loaded, render."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser(username='facilities-test', password='x')
        cls.site = Site.objects.create(name='Site 1', slug='site-1')
        cls.location = Location.objects.create(site=cls.site, name='Hall 1', slug='hall-1')
        cls.bare = Location.objects.create(site=cls.site, name='Hall 2', slug='hall-2')
        cls.profile = LocationProfile.objects.create(
            location=cls.location, profile_type='room', area=1200, area_unit='sqft',
        )

    def setUp(self):
        self.client = Client()
        self.client.force_login(self.user)

    def get(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response

    def test_netbox_pages(self):
        for url in ('/', reverse('dcim:site_list'), self.site.get_absolute_url()):
            self.get(url)

    def test_location_panel(self):
        self.assertContains(self.get(self.location.get_absolute_url()), 'Architectural Profile')
        self.assertContains(self.get(self.bare.get_absolute_url()), 'Create Profile')

    def test_panel_only_on_locations(self):
        self.assertNotContains(self.get(self.site.get_absolute_url()), 'Architectural Profile')

    def test_location_profile_views(self):
        name = 'plugins:netbox_ictdesign:locationprofile'
        self.assertContains(self.get(reverse(f'{name}_list')), 'Hall 1')
        self.assertContains(self.get(self.profile.get_absolute_url()), 'Structural Profile')
        self.get(reverse(f'{name}_add'))
        self.get(reverse(f'{name}_edit', kwargs={'pk': self.profile.pk}))
        self.get(reverse(f'{name}_delete', kwargs={'pk': self.profile.pk}))

    def test_add_location_profile(self):
        response = self.client.post(reverse('plugins:netbox_ictdesign:locationprofile_add'), {
            'location': self.bare.pk, 'profile_type': 'cac', 'area': '40', 'area_unit': 'sqm',
            'ceiling_height_unit': 'm', 'floor_load_unit': 'kpa',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.bare.profile.profile_type, 'cac')


class IctDesignToolsTest(TestCase):
    """A layout from ictdesign, loaded as NetBox locations with location profiles, in the
    NetBox process the plugin runs in."""

    def test_layout_to_location_profiles(self):
        from ictdesign.spaces.floor import Floor, Layout, Space, rect
        from ictdesign.spaces.netbox import to_netbox
        from ictdesign.units import M_PER_FT, m_to_ft

        floor = Floor('Data hall 1', rect(0, 0, 30000, 20000))
        mda = Space('mda', 'MDA', rect(0, 0, 6000, 5000), ceiling_mm=3600)
        layout = Layout(floor, spaces=[mda])
        site = Site.objects.create(name='DC 1', slug='dc-1')
        data = to_netbox(layout, site.slug)

        made = {}
        for row in data['locations']:
            made[row['slug']] = Location.objects.create(
                site=site, name=row['name'], slug=row['slug'], parent=made.get(row.get('parent')),
                description=row['description'],
            )
        room = made['data-hall-1-mda']
        LocationProfile.objects.create(
            location=room, profile_type='room',
            area=round(mda.area_m2 / M_PER_FT**2, 2), area_unit='sqft',
            ceiling_height=round(m_to_ft(mda.ceiling_mm / 1000), 2), ceiling_height_unit='ft',
        )

        room.refresh_from_db()
        self.assertEqual(room.parent, made['data-hall-1'])
        self.assertEqual(float(room.profile.area), 322.92)  # 30 m², entered in square feet
        self.assertAlmostEqual(float(room.profile.area_m2), mda.area_m2, places=2)
        self.assertAlmostEqual(float(room.profile.ceiling_height_mm), mda.ceiling_mm, delta=1)


class LocationProfileUnitsTest(TestCase):
    """Each quantity is kept in metric, whatever unit it was entered in."""

    def test_metric_base(self):
        site = Site.objects.create(name='Units', slug='units')
        loc = Location.objects.create(site=site, name='Room', slug='room')
        p = LocationProfile.objects.create(
            location=loc, area=100, area_unit='sqft', ceiling_height=10, ceiling_height_unit='ft',
            floor_load=150, floor_load_unit='psf',
        )
        self.assertAlmostEqual(float(p.area_m2), 9.2903, places=3)
        self.assertAlmostEqual(float(p.ceiling_height_mm), 3048, places=1)
        self.assertAlmostEqual(float(p.floor_load_kn_m2), 7.18, places=2)  # 150 psf

    def test_empty(self):
        site = Site.objects.create(name='Empty', slug='empty')
        loc = Location.objects.create(site=site, name='Room', slug='room')
        p = LocationProfile.objects.create(location=loc)
        self.assertIsNone(p.area_m2)
        self.assertIsNone(p.floor_load_kn_m2)


class SiteProfileTest(TestCase):
    def test_area_in_square_meters(self):
        site = Site.objects.create(name='Campus', slug='campus')
        p = SiteProfile.objects.create(site=site, total_building_area=1000,
                                       total_building_area_unit='sqft')
        self.assertAlmostEqual(float(p._total_building_area_sqm), 92.903, places=2)
