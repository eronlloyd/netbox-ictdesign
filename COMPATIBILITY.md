# Compatibility Matrix

| Release | Minimum NetBox Version | Maximum NetBox Version | Python | Tested with |
|---------|------------------------|------------------------|--------|-------------|
| 0.2.0   | 4.7.0                  | 4.7.x                  | 3.12+  | 4.7.7       |
| 0.1.0   | 4.7.0                  | 4.7.x                  | 3.12+  | 4.7.7       |

0.1.0 was named netbox-facilities. 0.2.0 renames it netbox-ictdesign (module
`netbox_ictdesign`) and starts its migrations over, so 0.1.0 data does not carry over.

The [NetBox integration workflow](.github/workflows/netbox.yml) runs the plugin's tests in a
throwaway NetBox for the pinned release above and for the latest `netboxcommunity/netbox`
image, nightly and on every pull request. It installs
[ictdesign](https://github.com/eronlloyd/ictdesign) with the plugin and loads one
of its GPU cluster builds (ictdesign 0.6.1 or later) through the REST API with the plugin loaded.
