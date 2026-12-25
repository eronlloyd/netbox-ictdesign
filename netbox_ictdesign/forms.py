from netbox.forms import NetBoxModelForm
from .models import LocationProfile, SiteRiskProfile, SiteProfile

class LocationProfileForm(NetBoxModelForm):
    class Meta:
        model = LocationProfile
        fields = (
            'location',
            'profile_type',
            'area', 'area_unit',
            'ceiling_height', 'ceiling_height_unit',
            'floor_load', 'floor_load_unit',
            'tags',
        )

class SiteRiskProfileForm(NetBoxModelForm):
    class Meta:
        model = SiteRiskProfile
        fields = (
            'name', 'description', 'seismic_zone',
            'is_100_year_floodplain', 'flight_path_proximity',
            'rail_proximity', 'tags',
        )

class SiteProfileForm(NetBoxModelForm):
    class Meta:
        model = SiteProfile
        fields = (
            'site', 'risk_profile',
            'total_building_area', 'total_building_area_unit',
            'spatial_data', 'tags',
        )
