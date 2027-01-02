import json

from dcim.models import Location
from django import forms
from netbox.forms import NetBoxModelFilterSetForm, NetBoxModelForm
from utilities.forms.fields import CommentField, DynamicModelChoiceField
from utilities.forms.widgets import DatePicker

from .models import (
    CableTray,
    LocationProfile,
    SiteProfile,
    SiteRiskProfile,
    TrayRecord,
    TrayStatusChoices,
)

class LocationProfileForm(NetBoxModelForm):
    class Meta:
        model = LocationProfile
        fields = (
            'location',
            'profile_type',
            'area', 'area_unit',
            'ceiling_height', 'ceiling_height_unit',
            'floor_load', 'floor_load_unit',
            'tags',
        )

class SiteRiskProfileForm(NetBoxModelForm):
    class Meta:
        model = SiteRiskProfile
        fields = (
            'name', 'description', 'seismic_zone',
            'is_100_year_floodplain', 'flight_path_proximity',
            'rail_proximity', 'tags',
        )

class SiteProfileForm(NetBoxModelForm):
    class Meta:
        model = SiteProfile
        fields = (
            'site', 'risk_profile',
            'total_building_area', 'total_building_area_unit',
            'spatial_data', 'tags',
        )


def read_text(upload, what: str) -> str:
    """An uploaded text file's words. Raises ValidationError when it isn't UTF-8."""
    try:
        return upload.read().decode('utf-8-sig')
    except UnicodeDecodeError as e:
        raise forms.ValidationError(f'The {what} is not a text file in UTF-8.') from e


class TrayRecordForm(NetBoxModelForm):
    location = DynamicModelChoiceField(queryset=Location.objects.all(), required=False)
    file = forms.FileField(
        required=False, label='Tray study file',
        help_text='A JSON file, as ictutils tray-study reads. It replaces the study below.'
    )
    data = forms.JSONField(required=False, label='Tray study',
                           widget=forms.Textarea(attrs={'class': 'font-monospace', 'rows': 12}))

    class Meta:
        model = TrayRecord
        fields = ('name', 'location', 'description', 'file', 'data', 'tags')

    def clean(self):
        super().clean()
        if upload := self.cleaned_data.get('file'):
            try:
                self.cleaned_data['data'] = json.loads(read_text(upload, 'study'))
            except json.JSONDecodeError as e:
                self.add_error('file', f'That file is not JSON: {e}')
        elif not self.cleaned_data.get('data') and 'data' not in self.errors:
            self.add_error('file', 'Choose a tray study file.')
        return self.cleaned_data


class CableTrayForm(NetBoxModelForm):
    """A tray's own notes and tags; its size and fill come from its record."""

    comments = CommentField(label='Notes')

    class Meta:
        model = CableTray
        fields = ('tags', 'comments')


class CableTrayFilterForm(NetBoxModelFilterSetForm):
    model = CableTray
    record_id = forms.ModelMultipleChoiceField(queryset=TrayRecord.objects.all(), required=False,
                                               label='Tray record')
    status = forms.MultipleChoiceField(choices=TrayStatusChoices, required=False, label='State')


class TicketsForm(forms.Form):
    """A log of closed tickets for a tray record."""

    file = forms.FileField(required=False, label='Closed tickets (CSV)')
    log = forms.CharField(
        required=False, label='Or paste them',
        widget=forms.Textarea(attrs={'class': 'font-monospace', 'rows': 8})
    )
    through = forms.DateField(required=False, label='Up to and including', widget=DatePicker(),
                              help_text='The last day of the log when left out.')
    leave_out = forms.BooleanField(
        required=False, label='Leave out the rows that were refused',
        help_text='A day that has been applied is not read again, so correct its rows first '
                  'if you can.'
    )

    def clean(self):
        super().clean()
        if upload := self.cleaned_data.get('file'):
            self.cleaned_data['log'] = read_text(upload, 'log')
        if not self.cleaned_data.get('log', '').strip():
            self.add_error('file', 'Choose a log, or paste one.')
        return self.cleaned_data
