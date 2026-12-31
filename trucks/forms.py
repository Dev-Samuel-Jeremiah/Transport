from django import forms

from .models import Truck, TruckDocument


class TruckForm(forms.ModelForm):
    class Meta:
        model = Truck
        fields = [
            'registration_number', 'photo', 'make', 'model', 'year',
            'capacity_tons', 'status', 'assigned_driver', 'gps_device_id',
            'waybill_number', 'lti_number', 'origin', 'destination', 'commodities',
        ]

    def __init__(self, *args, company=None, **kwargs):
        super().__init__(*args, **kwargs)
        if company is not None:
            self.fields['assigned_driver'].queryset = company.drivers.all()
        self.fields['gps_device_id'].help_text = (
            "Optional. Fill this in once a GPS tracking device is installed on the truck."
        )
        self.fields['photo'].help_text = "Optional. JPG or PNG works best."


class TruckPhotoForm(forms.ModelForm):
    """Attach or replace just the truck's photo (from the Photo card)."""

    MAX_MB = 8  # the live server's upload limit sits just above 9 MB

    class Meta:
        model = Truck
        fields = ['photo']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['photo'].required = True
        self.fields['photo'].widget.attrs['accept'] = 'image/*'

    def clean_photo(self):
        photo = self.cleaned_data.get('photo')
        if photo and getattr(photo, 'size', 0) > self.MAX_MB * 1024 * 1024:
            raise forms.ValidationError(f"The photo is too large. Please use an image under {self.MAX_MB} MB.")
        return photo


class TruckConsignmentUpdateForm(forms.ModelForm):
    """Quick update for the load currently on the truck — these change with
    every trip, so they're editable separately from the truck's core details."""

    class Meta:
        model = Truck
        fields = ['waybill_number', 'lti_number', 'origin', 'destination', 'commodities']


class TruckDocumentForm(forms.ModelForm):
    class Meta:
        model = TruckDocument
        fields = ['doc_type', 'title', 'file', 'issue_date', 'expiry_date']
        widgets = {
            'issue_date': forms.DateInput(attrs={'type': 'date'}),
            'expiry_date': forms.DateInput(attrs={'type': 'date'}),
        }


class TruckLocationUpdateForm(forms.ModelForm):
    """Quick manual location/status update. When a GPS feed is later wired up,
    latitude/longitude/gps_last_ping_at can be populated by that integration
    instead of this form."""

    class Meta:
        model = Truck
        fields = ['status', 'last_known_location']
        widgets = {
            'last_known_location': forms.TextInput(attrs={
                'placeholder': "e.g. 'Lagos-Ibadan Expressway, KM 25'"
            }),
        }

    def clean_last_known_location(self):
        # The position ends with the truck's country, e.g. "(Nigeria)".
        position = self.instance.tag_position(self.cleaned_data.get('last_known_location'))
        limit = Truck._meta.get_field('last_known_location').max_length
        if len(position) > limit:
            raise forms.ValidationError(f"Keep the position under {limit} characters.")
        return position
