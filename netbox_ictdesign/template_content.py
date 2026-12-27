from django.core.exceptions import ObjectDoesNotExist
from netbox.plugins import PluginTemplateExtension
from netbox.plugins.utils import get_plugin_config

from .checks import check_power_feed, check_rack


class LocationProfilePanel(PluginTemplateExtension):
    models = ['dcim.location']

    def right_page(self):
        location = self.context.get('object')
        try:
            profile = location.profile
        except ObjectDoesNotExist:
            profile = None
        return self.render('netbox_ictdesign/location_profile_panel.html', extra_context={
            'profile': profile,
        })


class RackCheckPanel(PluginTemplateExtension):
    """Space, weight, power, heat and their problems, on a rack's page."""

    models = ['dcim.rack']

    def right_page(self):
        return self.render('netbox_ictdesign/inc/rack_check.html', extra_context={
            'check': check_rack(self.context['object']),
        })


class PowerFeedCheckPanel(PluginTemplateExtension):
    """The load on a power feed against what it can supply, on the feed's page."""

    models = ['dcim.powerfeed']

    def right_page(self):
        return self.render('netbox_ictdesign/inc/powerfeed_check.html', extra_context={
            'check': check_power_feed(self.context['object']),
        })


# Register the extensions with NetBox; each half's only when it is switched on
template_extensions = []
if get_plugin_config('netbox_ictdesign', 'facilities'):
    template_extensions += [LocationProfilePanel, RackCheckPanel, PowerFeedCheckPanel]
