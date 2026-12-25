# NetBox ICT Design

NetBox ICT Design (`netbox-ictdesign`) is a [NetBox](https://github.com/netbox-community/netbox) plugin for
ICT design, built on [ictdesign](https://github.com/eronlloyd/ictdesign). It has two halves:

- **Facilities** models the architectural, structural, MEP (mechanical, electrical, and plumbing) and security
  facilities that make up the gray space of a data center and support the ITE (IT equipment) in the white space,
  following the [ANSI/TIA-942 Telecommunications Infrastructure Standard for Data Centers](https://tiaonline.org/products-and-services/tia942certification/ansi-tia-942-standard/)
  and [ANSI/BICSI 002 Data Center Design and Implementation Best Practices](https://www.bicsi.org/standards/available-standards-store/single-purchase/ansi-bicsi-002-the-standard-for-data-center-design),
  with their availability classes. It builds on NetBox's own power and cooling models.
- **Optical** designs and verifies optical links: loss and power budgets, transceiver fit and acceptance
  tests. It replaces [netbox-optical](https://github.com/eronlloyd/netbox-optical) and is on its way.

## Installation

The plugin needs NetBox 4.7 or later on Python 3.14 (see [COMPATIBILITY.md](COMPATIBILITY.md)). Install it
into NetBox's virtual environment, which also installs ictdesign from PyPI. Until the plugin is on PyPI,
install it from GitHub:

```sh
source /opt/netbox/venv/bin/activate
pip install git+https://github.com/eronlloyd/netbox-ictdesign
```

Then enable it in `configuration.py` and apply its migrations:

```python
PLUGINS = ["netbox_ictdesign"]
PLUGINS_CONFIG = {
    "netbox_ictdesign": {
        "facilities": True,  # False hides the facilities menus and panels
        "optical": True,
    },
}
```

```sh
cd /opt/netbox/netbox
python manage.py migrate netbox_ictdesign
```

Quantities are entered in the unit of your choice (square feet or square meters, feet or meters, psf or kPa)
and also stored in metric, the units ictdesign works in.

## Testing

The plugin's tests run inside NetBox. With the plugin installed in a NetBox development
environment:

```sh
cd /opt/netbox/netbox
python manage.py test netbox_ictdesign
```

CI does the same in a throwaway NetBox in Docker, against the releases in
[COMPATIBILITY.md](COMPATIBILITY.md): see [.github/workflows/netbox.yml](.github/workflows/netbox.yml).
