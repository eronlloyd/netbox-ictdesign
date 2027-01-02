from netbox.plugins import PluginMenu, PluginMenuButton, PluginMenuItem
from netbox.plugins.utils import get_plugin_config

from . import trays

location_profile_item = PluginMenuItem(
    link='plugins:netbox_ictdesign:locationprofile_list',
    link_text='Location Profiles',
    buttons=[
        PluginMenuButton(
            link='plugins:netbox_ictdesign:locationprofile_add',
            title='Add',
            icon_class='mdi mdi-plus-thick',
        ),
    ],
)

health_item = PluginMenuItem(
    link='plugins:netbox_ictdesign:health',
    link_text='Design health',
)

tray_record_item = PluginMenuItem(
    link='plugins:netbox_ictdesign:trayrecord_list',
    link_text='Tray Records',
    permissions=['netbox_ictdesign.view_trayrecord'],
    buttons=[
        PluginMenuButton(
            link='plugins:netbox_ictdesign:trayrecord_add',
            title='Add',
            icon_class='mdi mdi-plus-thick',
            permissions=['netbox_ictdesign.add_trayrecord'],
        ),
    ],
)

cable_tray_item = PluginMenuItem(
    link='plugins:netbox_ictdesign:cabletray_list',
    link_text='Cable Trays',
    permissions=['netbox_ictdesign.view_cabletray'],
)

groups = []
if get_plugin_config('netbox_ictdesign', 'facilities'):
    groups.append(('Facilities', (health_item, location_profile_item)))
    if trays.available():
        groups.append(('Pathways', (tray_record_item, cable_tray_item)))

menu = PluginMenu(label='ICT Design', groups=tuple(groups), icon_class='mdi mdi-domain') if groups else None
