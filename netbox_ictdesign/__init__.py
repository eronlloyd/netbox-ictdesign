from netbox.plugins import PluginConfig


class ICTDesignConfig(PluginConfig):
    name = 'netbox_ictdesign'
    verbose_name = 'ICT Design'
    description = (
        'ICT design in NetBox, built on ictdesign: BICSI 002 facilities and '
        'CONA/CONE optical design'
    )
    version = '0.2.0'
    base_url = 'ictdesign'
    author = 'Telecom Craft'
    min_version = '4.7.0'

    # Each half can be switched off; its tables still exist, but its menus and panels are hidden.
    default_settings = {
        'facilities': True,
        'optical': True,
        # Run the design health report once a day (facilities half).
        'health_report': True,
    }

    def ready(self):
        super().ready()
        from . import jobs  # noqa: F401 (registers the daily health report)


config = ICTDesignConfig
