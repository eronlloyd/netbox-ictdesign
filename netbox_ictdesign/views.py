import json

from core.models import Job
from dcim.models import Device, Rack
from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.safestring import mark_safe
from django.views import View
from netbox.object_actions import BulkExport, EditObject
from netbox.views import generic
from utilities.views import ConditionalLoginRequiredMixin
from utilities.views import ViewTab, register_model_view

from . import filtersets, forms, models, tables, trays

# 1. The Detail View (Looking at a single Location Profile)
@register_model_view(models.LocationProfile)
class LocationProfileView(generic.ObjectView):
    queryset = models.LocationProfile.objects.all()

# 2. The Create/Edit View (The form page)
@register_model_view(models.LocationProfile, 'add', detail=False)
@register_model_view(models.LocationProfile, 'edit')
class LocationProfileEditView(generic.ObjectEditView):
    queryset = models.LocationProfile.objects.all()
    form = forms.LocationProfileForm

# 3. The Delete View (The confirmation page)
@register_model_view(models.LocationProfile, 'delete')
class LocationProfileDeleteView(generic.ObjectDeleteView):
    queryset = models.LocationProfile.objects.all()

# The List View (Looking at all Location Profiles)
@register_model_view(models.LocationProfile, 'list', path='', detail=False)
class LocationProfileListView(generic.ObjectListView):
    queryset = models.LocationProfile.objects.all()
    table = tables.LocationProfileTable

# # --- Site Risk Profile Views ---
# class SiteRiskProfileListView(generic.ObjectListView):
#     queryset = models.SiteRiskProfile.objects.all()
#     table = tables.SiteRiskProfileTable # We will build this table next!

# class SiteRiskProfileView(generic.ObjectView):
#     queryset = models.SiteRiskProfile.objects.all()

# class SiteRiskProfileEditView(generic.ObjectEditView):
#     queryset = models.SiteRiskProfile.objects.all()
#     form = forms.SiteRiskProfileForm

# class SiteRiskProfileDeleteView(generic.ObjectDeleteView):
#     queryset = models.SiteRiskProfile.objects.all()

# # --- Site Profile Views ---
# class SiteProfileListView(generic.ObjectListView):
#     queryset = models.SiteProfile.objects.all()
#     table = tables.SiteProfileTable # We will build this table next!

# class SiteProfileView(generic.ObjectView):
#     queryset = models.SiteProfile.objects.all()

# class SiteProfileEditView(generic.ObjectEditView):
#     queryset = models.SiteProfile.objects.all()
#     form = forms.SiteProfileForm

# class SiteProfileDeleteView(generic.ObjectDeleteView):
#     queryset = models.SiteProfile.objects.all()

# --- Design health -----------------------------------------------------------------------------


class HealthReportView(ConditionalLoginRequiredMixin, View):
    """The latest design health report, and a button that runs it now."""

    def get(self, request):
        from .jobs import NAME

        jobs = Job.objects.filter(name=NAME).order_by('-created')
        latest = jobs.filter(status='completed').first()
        return render(request, 'netbox_ictdesign/health.html', {
            'job': latest,
            'pending': jobs.filter(status__in=('pending', 'scheduled', 'running')).filter(
                interval__isnull=True).first(),
            'report': (latest.data or {}) if latest else {},
        })

    def post(self, request):
        from .jobs import DesignHealthReport

        if not request.user.has_perm('core.add_job'):
            messages.error(request, 'You need permission to add jobs to run the health report.')
        else:
            DesignHealthReport.enqueue(user=request.user)
            messages.success(request, 'The design health report is queued; reload in a moment.')
        return redirect('plugins:netbox_ictdesign:health')


# --- PON views (feature 15a) -------------------------------------------------------------------


def _pon_tab_visible(device) -> bool:
    from netbox.plugins.utils import get_plugin_config

    from . import pon

    return (bool(get_plugin_config('netbox_ictdesign', 'optical'))
            and pon.role_of(device) in (pon.OLT_ROLE, pon.ONT_ROLE) and pon.available())


def _svg(drawing) -> str:
    from django.utils.safestring import mark_safe
    from ictdesign.draw.svg import to_svg

    # The library escapes every text it draws, device names included.
    return mark_safe(to_svg(drawing))


@register_model_view(Device, 'ictdesign_pon', path='pon')
class DevicePonView(generic.ObjectView):
    """An OLT's PON tree on each lit port, or an ONT's loss ladder, with the budgets and the
    findings, read from NetBox (``pon.model_for``)."""

    queryset = Device.objects.all()
    template_name = 'netbox_ictdesign/device_pon.html'
    tab = ViewTab(label='PON', visible=_pon_tab_visible, weight=2100)

    def get_extra_context(self, request, instance):
        from ictdesign.network.pon.osp_views import loss_ladder, pon_tree

        from . import pon

        m = pon.model_for(instance)
        problems = m.check()
        budgets = m.budgets() if m.pon is not None else {}
        context = {'problems': problems, 'is_olt': pon.role_of(instance) == pon.OLT_ROLE,
                   'drawings': [], 'rows': [], 'direction': 'downstream'}
        if not budgets:
            return context
        for name, b in budgets.items():
            context['rows'].append({
                'ont': m.devices.get(name), 'name': name, 'length_m': b.length_m,
                'down_db': b.downstream.max_loss_db, 'up_db': b.upstream.max_loss_db,
                'margin_db': b.downstream.sensitivity_margin_db, 'passes': b.passes,
            })
        if context['is_olt']:
            for port in sorted({o.feed for o in m.pon.onts} | {s.feed for s in m.pon.splitters}):
                if port in m.ports:
                    context['drawings'].append(
                        (m.ports[port], _svg(pon_tree(m.site, m.pon, port=port, budgets=budgets))))
        else:
            direction = request.GET.get('direction', 'downstream')
            if direction not in ('downstream', 'upstream'):
                direction = 'downstream'
            context['direction'] = direction
            name = next(iter(budgets))
            context['drawings'].append(
                (None, _svg(loss_ladder(m.site, m.pon, name, direction=direction))))
        return context


# --- Cable trays (ictdesign.routing) ------------------------------------------------------------

DRAWN_FOR_S = 24 * 60 * 60  # a drawing is kept until its record changes, a day at most


def _drawn(record, what: str, draw) -> dict:
    """What ``draw`` makes of a record's trays, kept in NetBox's cache until the record changes."""
    key = f'netbox_ictdesign:trays:{record.pk}:{record.last_updated.isoformat()}:{what}'
    found = cache.get(key)
    if found is None:
        found = draw(trays.standing(record.data))
        cache.set(key, found, DRAWN_FOR_S)
    return found


def _ends(record, names) -> dict:
    """NetBox's devices and racks with these names in the record's location or below it, by name."""
    if record.location is None:
        return {}
    places = record.location.get_descendants(include_self=True)
    return {x.name: x for model in (Device, Rack)
            for x in model.objects.filter(location__in=places, name__in=names)}


@register_model_view(models.TrayRecord)
class TrayRecordView(generic.ObjectView):
    """A hall's trays as they stand: the plan, each tray's fill and what is wrong."""

    queryset = models.TrayRecord.objects.all()

    def get_extra_context(self, request, instance):
        found = _drawn(instance, 'hall', lambda s: {
            'plan': trays.hall_plan(s), 'problems': s.problems, 'notes': s.notes,
        })
        rows = instance.trays.restrict(request.user, 'view')
        return {
            'plan': mark_safe(found['plan']),  # the library escapes every text it draws
            'problems': found['problems'], 'notes': found['notes'], 'trays': rows,
        }


@register_model_view(models.TrayRecord, 'list', path='', detail=False)
class TrayRecordListView(generic.ObjectListView):
    queryset = models.TrayRecord.objects.annotate(
        tray_count=Count('trays'), over_count=Count('trays', filter=Q(trays__status='over')))
    table = tables.TrayRecordTable
    filterset = filtersets.TrayRecordFilterSet


@register_model_view(models.TrayRecord, 'add', detail=False)
@register_model_view(models.TrayRecord, 'edit')
class TrayRecordEditView(generic.ObjectEditView):
    queryset = models.TrayRecord.objects.all()
    form = forms.TrayRecordForm


@register_model_view(models.TrayRecord, 'delete')
class TrayRecordDeleteView(generic.ObjectDeleteView):
    queryset = models.TrayRecord.objects.all()


@register_model_view(models.TrayRecord, 'file', path='file')
class TrayRecordFileView(generic.ObjectView):
    """The record's tray study, to open with ictutils or another tool."""

    queryset = models.TrayRecord.objects.all()

    def get(self, request, **kwargs):
        record = self.get_object(**kwargs)
        response = HttpResponse(json.dumps(record.data, indent=2), content_type='application/json')
        response['Content-Disposition'] = f'attachment; filename="tray-study-{record.pk}.json"'
        return response


@register_model_view(models.TrayRecord, 'tickets', path='tickets')
class TrayRecordTicketsView(generic.ObjectView):
    """Closed tickets from an export of the ticketing system: what they would do, then done."""

    queryset = models.TrayRecord.objects.all()
    template_name = 'netbox_ictdesign/trayrecord_tickets.html'
    tab = ViewTab(label='Closed tickets', permission='netbox_ictdesign.change_trayrecord',
                  weight=2000)

    def get_extra_context(self, request, instance):
        return {'form': forms.TicketsForm()}

    def post(self, request, **kwargs):
        allowed = models.TrayRecord.objects.restrict(request.user, 'change')
        form = forms.TicketsForm(request.POST, request.FILES)
        # Locked, so that two people can't each apply a log to the same copy.
        with transaction.atomic():
            record = get_object_or_404(allowed.select_for_update(of=('self',)), pk=kwargs['pk'])
            found = self._apply(request, record, form) if form.is_valid() else None
        if found is True:
            return redirect(record.get_absolute_url())
        if found:  # the log goes back into the form as text: a file can't be
            form = forms.TicketsForm(initial={k: form.cleaned_data[k] for k in ('log', 'through')})
        return render(request, self.template_name, {
            'object': record, 'tab': self.tab, 'form': form, 'found': found,
        })

    def _apply(self, request, record, form):
        """What the log does; True once it is saved."""
        through = form.cleaned_data['through']
        try:
            found = trays.apply_tickets(record.data, form.cleaned_data['log'],
                                        through.isoformat() if through else '')
            saves = 'apply' in request.POST and found.done
            if not saves or (found.refused and not form.cleaned_data['leave_out']):
                return found
            record.snapshot()
            record.data = found.data
            record.full_clean()
            record.save()
        except (ValueError, ValidationError) as e:
            form.add_error(None, e if isinstance(e, ValidationError) else str(e))
            return None
        messages.success(request, f'Applied {len(found.done)} ticket rows, up to {found.as_of}.')
        if found.refused:
            messages.warning(request, f'Left out {len(found.refused)} rows: '
                                      + ' '.join(found.refused[:5]))
        return True


@register_model_view(models.CableTray)
class CableTrayView(generic.ObjectView):
    """A tray's page: what is in it, where it goes, its cross-section and the cables' way."""

    queryset = models.CableTray.objects.select_related('record__location')
    actions = (EditObject,)  # a tray comes and goes with its record

    def get_extra_context(self, request, instance):
        found = _drawn(instance.record, f'tray:{instance.name}', lambda s: {
            **trays.drawings(s, instance.name), 'cables': trays.tray_cables(s, instance.name),
        })
        rows = found['cables']
        ends = _ends(instance.record, {r[end] for r in rows for end in ('a', 'b')})
        return {
            'section': mark_safe(found.get('section', '')),  # escaped by the library
            'plan': mark_safe(found.get('plan', '')),
            'cables': [{**r, 'a_object': ends.get(r['a']), 'b_object': ends.get(r['b'])}
                       for r in rows],
            'assemblies': trays.by_assembly(rows),
        }


@register_model_view(models.CableTray, 'list', path='', detail=False)
class CableTrayListView(generic.ObjectListView):
    queryset = models.CableTray.objects.select_related('record')
    table = tables.CableTrayTable
    filterset = filtersets.CableTrayFilterSet
    filterset_form = forms.CableTrayFilterForm
    actions = (BulkExport,)


@register_model_view(models.CableTray, 'edit')
class CableTrayEditView(generic.ObjectEditView):
    queryset = models.CableTray.objects.all()
    form = forms.CableTrayForm
