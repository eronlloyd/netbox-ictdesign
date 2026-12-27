from core.models import Job
from django.contrib import messages
from django.shortcuts import redirect, render
from django.views import View
from netbox.views import generic
from utilities.views import ConditionalLoginRequiredMixin
from utilities.views import register_model_view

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
