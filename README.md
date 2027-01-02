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

The plugin needs NetBox 4.7 or later on Python 3.12 or later (see [COMPATIBILITY.md](COMPATIBILITY.md)). Install it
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
        "health_report": True,  # False stops the daily design health report
    },
}
```

```sh
cd /opt/netbox/netbox
python manage.py migrate netbox_ictdesign
```

Quantities are entered in the unit of your choice (square feet or square meters, feet or meters, psf or kPa)
and also stored in metric, the units ictdesign works in.

## Design checks

The facilities half checks what NetBox already holds, with no data entry:

- **Racks**: space, overlaps, weight against the rack's rating, power and airflow, checked by
  `ictdesign.spaces.racks`. The power budget is the available power of the rack's active
  primary feeds; redundant feeds back them up and add nothing. The rack's heat (its allocated
  draw) is checked against the lower of its cooling capacity and its active cooling feeds.
- **Power feeds**: the allocated draw downstream of a feed, as NetBox sums it, against the
  feed's available power.

- **Copper channels**: every complete cable path between two interfaces over Category 5e, 6
  or 6A cable, checked against its category's channel limits by
  `ictdesign.copper.transmission`: length, horizontal cable and cords, connections, insertion
  loss, delay and skew. A cable between two rear ports is horizontal cable; any other cable is
  a cord, taken as 24 AWG. Each front port in the path is one mated connection. The weakest
  cable sets the category.
- **PoE**: each PoE port (`poe_mode` PSE) against the powered device at the other end of its
  channel, over that channel's length, by `ictdesign.power.poe`. The device's class is the
  highest its NetBox PoE type allows. Give the switch, or its device type, a decimal custom
  field `poe_budget_w` to check the total against the switch's budget.

Each rack and power feed page shows a *Design check* panel, each twisted-pair cable a
*Channel check* and each PoE switch a *PoE check*. **ICT Design > Design health**
lists every problem in the latest report, which runs once a day and on demand with *Run now*
(this needs permission to add jobs). The report is kept in its job's data, so it changes
nothing in NetBox.

## PON trees and loss ladders

The optical half reads a PON from NetBox and draws it with `ictdesign.network.pon.osp_views`
(needs ictdesign 0.7). Record the plant with these device roles:

- **`olt`**: its interfaces of a PON type (`gpon`, `xgs-pon` and so on) are its PON ports. Give
  it, or its device type, a text custom field `pon_class` with the optical path loss class
  (such as `xgs-pon-n2`); without one, a `gpon` port is taken as `gpon-b-plus` and an
  `xgs-pon` port as `xgs-pon-n1`.
- **`splitter`**: one rear port, its input, with a position per output, and a front port for
  each output mapped to its position.
- **`ont`**: one PON interface.

Each splitter and ONT is traced upstream through patch panels and splice closures (role
`splice-closure` or `closure`) to the OLT port or splitter output that feeds it, and each cable
needs a length. An OLT's *PON* tab draws the tree of each lit port with every ONT's budget and
margin; an ONT's *PON* tab draws its loss ladder, downstream or upstream. Both list what the
check finds, such as a path that loses too little and needs an attenuator. The losses are
approximate until the plugin records fiber strands and splices: a splice is counted at each end
of a run and wherever it changes cable, so a run patched through a panel counts a splice there
as well as the panel's connector.

## Cable trays

**ICT Design > Tray Records** keeps the cable trays of a hall as they stand (needs ictdesign 0.7).
Add a record from a tray study file, the JSON that `ictutils tray-study` reads, and NetBox makes a
**Cable Tray** for each tray in it. A tray's page is for the technician at the ladder: its state, its
fill against the limit, its cross-section where it is fullest, where its cables go, and every cable
with both ends, linked to the devices and racks of those names in the record's location. Notes and
tags on a tray stay when the study changes.

Keep a record current from your ticketing system. Its *Closed tickets* tab takes a CSV export, shows
what each row does, and applies it when you say so. A row that names no known cable or route is
refused with the reason, never guessed, and stops the log until you leave it out. An unplugged cable
fills the tray until a `remove` ticket says it was pulled out. The record's change log in NetBox keeps
each version. A script can do the same:

```sh
jq -n --rawfile log tickets.csv '{log: $log, dry_run: true}' |
  curl -X POST -H "Authorization: Token $TOKEN" -H "Content-Type: application/json" --data @- \
    "$NETBOX_URL/api/plugins/ictdesign/tray-records/1/tickets/"
```

Leave out `dry_run` to save. The answer lists the rows `done` and `refused`; with any refused it is a
409 and nothing is saved, unless `leave_out` is true.

## Testing

The plugin's tests run inside NetBox. With the plugin installed in a NetBox development
environment:

```sh
cd /opt/netbox/netbox
python manage.py test netbox_ictdesign
```

CI does the same in a throwaway NetBox in Docker, against the releases in
[COMPATIBILITY.md](COMPATIBILITY.md): see [.github/workflows/netbox.yml](.github/workflows/netbox.yml).
