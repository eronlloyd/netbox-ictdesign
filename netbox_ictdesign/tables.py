import django_tables2 as tables
from netbox.tables import NetBoxTable, columns
from .models import CableTray, LocationProfile, TrayRecord

class LocationProfileTable(NetBoxTable):
    # Make the Location name a clickable link
    location = tables.Column(
        linkify=True
    )
    
    class Meta(NetBoxTable.Meta):
        model = LocationProfile
        # The fields available to be shown in the table
        fields = (
            'pk', 'id', 'location', 'profile_type',
            'area', 'area_unit', 'ceiling_height', 'ceiling_height_unit',
            'floor_load', 'floor_load_unit', 'actions',
        )
        # The columns that show up by default when a user first loads the page
        default_columns = (
            'location', 'profile_type', 'area', 'area_unit', 'floor_load', 'floor_load_unit'
        )

# class SiteRiskProfileTable(NetBoxTable):
#     name = tables.Column(linkify=True)

#     class Meta(NetBoxTable.Meta):
#         model = SiteRiskProfile
#         fields = (
#             'pk', 'id', 'name', 'seismic_zone', 
#             'is_100_year_floodplain', 'flight_path_proximity', 
#             'rail_proximity', 'actions',
#         )
#         default_columns = ('name', 'seismic_zone', 'is_100_year_floodplain')

# class SiteProfileTable(NetBoxTable):
#     site = tables.Column(linkify=True)
#     risk_profile = tables.Column(linkify=True)

#     class Meta(NetBoxTable.Meta):
#         model = SiteProfile
#         fields = (
#             'pk', 'id', 'site', 'risk_profile', 
#             'total_building_area', 'total_building_area_unit', 'actions',
#         )
#         default_columns = ('site', 'risk_profile', 'total_building_area', 'total_building_area_unit')


class TrayRecordTable(NetBoxTable):
    name = tables.Column(linkify=True)
    location = tables.Column(linkify=True)
    tray_count = tables.Column(verbose_name='Trays')
    over_count = tables.Column(verbose_name='Over the limit')
    tags = columns.TagColumn(url_name='plugins:netbox_ictdesign:trayrecord_list')

    class Meta(NetBoxTable.Meta):
        model = TrayRecord
        fields = ('pk', 'id', 'name', 'location', 'description', 'as_of', 'tray_count',
                  'over_count', 'tags', 'actions')
        default_columns = ('name', 'location', 'tray_count', 'over_count', 'as_of')


class CableTrayTable(NetBoxTable):
    name = tables.Column(linkify=True)
    record = tables.Column(linkify=True)
    status = columns.ChoiceFieldColumn()
    actions = columns.ActionsColumn(actions=('edit', 'changelog'))
    tags = columns.TagColumn(url_name='plugins:netbox_ictdesign:cabletray_list')

    class Meta(NetBoxTable.Meta):
        model = CableTray
        fields = ('pk', 'id', 'name', 'record', 'width_mm', 'depth_mm', 'elevation_mm', 'cables',
                  'fill_pct', 'limit_pct', 'status', 'tags', 'actions')
        default_columns = ('name', 'record', 'width_mm', 'depth_mm', 'cables', 'fill_pct',
                           'limit_pct', 'status')
