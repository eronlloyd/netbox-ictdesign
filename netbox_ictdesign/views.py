from core.models import Job
from dcim.models import Device
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views import View
from netbox.views import generic
from utilities.views import ConditionalLoginRequiredMixin
from utilities.views import ViewTab, register_model_view

from . import forms, models, tables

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
