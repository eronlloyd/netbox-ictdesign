from django.core.exceptions import ObjectDoesNotExist
from netbox.plugins import PluginTemplateExtension
from netbox.plugins.utils import get_plugin_config

from .checks import check_power_feed, check_rack
from .copper import channels_through, check_poe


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


class CableCheckPanel(PluginTemplateExtension):
    """The twisted-pair channels a cable is part of, against their category's limits."""

    models = ['dcim.cable']

    def right_page(self):
        cable = self.context['object']
        if not (cable.type or '').startswith('cat'):
            return ''
        return self.render('netbox_ictdesign/inc/cable_check.html', extra_context={
            'channels': channels_through(cable),
        })


class PoECheckPanel(PluginTemplateExtension):
    """A switch's PoE ports against its PSE type and budget, on the device's page."""

    models = ['dcim.device']

    def right_page(self):
        check = check_poe(self.context['object'])
        if check is None:
            return ''
        return self.render('netbox_ictdesign/inc/poe_check.html', extra_context={'check': check})


# Register the extensions with NetBox; each half's only when it is switched on
template_extensions = []
if get_plugin_config('netbox_ictdesign', 'facilities'):
    template_extensions += [LocationProfilePanel, RackCheckPanel, PowerFeedCheckPanel, CableCheckPanel,
                            PoECheckPanel]
