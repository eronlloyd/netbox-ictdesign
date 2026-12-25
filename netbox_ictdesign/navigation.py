from netbox.plugins import PluginMenu, PluginMenuButton, PluginMenuItem
from netbox.plugins.utils import get_plugin_config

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

groups = []
if get_plugin_config('netbox_ictdesign', 'facilities'):
    groups.append(('Facilities', (location_profile_item,)))

menu = PluginMenu(label='ICT Design', groups=tuple(groups), icon_class='mdi mdi-domain') if groups else None
