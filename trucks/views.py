from django.contrib import messages
from django.db.models import OuterRef, ProtectedError, Subquery
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import CreateView, DetailView, ListView, UpdateView, View

from accounts.permissions import AdminRequiredMixin, CompanyRequiredMixin
from dashboard.analytics import trucks_by_country

from .forms import (
    TruckConsignmentUpdateForm, TruckDocumentForm, TruckForm, TruckLocationUpdateForm, TruckPhotoForm,
)
from transit.models import Transit

from .models import Truck


TRIP_STATUS_LABELS = dict(Transit.Status.choices)


def with_trip_status(trucks):
    """Annotate each truck with `trip_status`: the status of its latest trip,
    as the Transits page shows it (None if it has never run one)."""
    latest_trip = Transit.objects.filter(truck=OuterRef('pk')).order_by('-created_at', '-pk')
    return trucks.annotate(trip_status=Subquery(latest_trip.values('status')[:1]))


def label_trip_status(ctx):
    """Fix the page's trucks as a list and give each its `trip_status_label`."""
    ctx['trucks'] = ctx['object_list'] = list(ctx['trucks'])
    for truck in ctx['trucks']:
        truck.trip_status_label = TRIP_STATUS_LABELS.get(truck.trip_status, '')


def _update_truck_photo(request, truck):
    """Shared by the admin and company Photo cards: upload/replace the photo,
    or remove it when the form posts action=remove. The replaced file is
    deleted from storage so old photos don't pile up."""
    plate = truck.registration_number

    if request.POST.get('action') == 'remove':
        if truck.photo:
            truck.photo.delete(save=True)
            messages.success(request, f"Photo removed from {plate}.")
        return

    if 'photo' not in request.FILES:
        messages.error(request, "Please choose a photo to upload.")
        return

    old_name = truck.photo.name if truck.photo else ''
    form = TruckPhotoForm(request.POST, request.FILES, instance=truck)
    if form.is_valid():
        form.save()
        if old_name and old_name != truck.photo.name:
            truck.photo.storage.delete(old_name)
        messages.success(request, f"Photo saved for {plate}.")
    else:
        errors = form.errors.get('photo') or ["Please choose a JPG or PNG image."]
        messages.error(request, "Could not save the photo: " + " ".join(errors))


# ---------- Admin: track all trucks, view documents (read-only oversight) ----------

def _update_truck_country(request, truck, fallback):
    """Save the Country dropdown from the company Transits page, then go back there."""
    country = request.POST.get('current_country', '')
    if country in Truck.Country.values or country == '':
        truck.current_country = country
        truck.save(update_fields=['current_country'])
        if country:
            messages.success(
                request, f"{truck.registration_number}: country set to {truck.get_current_country_display()}."
            )
        else:
            messages.success(request, f"{truck.registration_number}: country cleared.")
    else:
        messages.error(request, "Please choose Nigeria, Cameroon or Chad.")

    next_url = request.POST.get('next')
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect(fallback)


class AdminTruckPositionView(AdminRequiredMixin, View):
    """Set a truck's position from the Edit window on the admin Transits page.
    Only the position changes; the window saves in the background, so an
    XHR gets JSON back and a plain form post goes back to the page."""

    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk)
        position = request.POST.get('last_known_location', '').strip()
        limit = Truck._meta.get_field('last_known_location').max_length
        background = request.headers.get('x-requested-with') == 'XMLHttpRequest'

        if not position or len(position) > limit:
            if background:
                return JsonResponse({'ok': False}, status=400)
            messages.error(request, "Enter the truck position.")
        else:
            truck.last_known_location = position
            truck.last_location_updated_at = timezone.now()
            truck.save(update_fields=['last_known_location', 'last_location_updated_at'])
            if background:
                return JsonResponse({'ok': True, 'position': position})
            messages.success(request, f"{truck.registration_number}: position set to {position}.")

        next_url = request.POST.get('next')
        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            return redirect(next_url)
        return redirect('transit:admin_list')


class CompanyTruckCountryView(CompanyRequiredMixin, View):
    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk, company=self.get_company())
        return _update_truck_country(request, truck, 'transit:company_list')


class AdminTruckListView(AdminRequiredMixin, ListView):
    """The admin's truck-tracking board across every company."""
    model = Truck
    template_name = 'trucks/admin_truck_list.html'
    context_object_name = 'trucks'
    paginate_by = 25

    # The value for trucks that have never run a trip, in the Status filter.
    NO_TRIP = 'NONE'

    def get_queryset(self):
        # Status is the status of the truck's latest trip, as the Transits
        # page shows it, so an update there shows here straight away.
        qs = with_trip_status(Truck.objects.select_related('company', 'assigned_driver'))
        q = self.request.GET.get('q')
        status = self.request.GET.get('status')
        location = self.request.GET.get('location')
        if q:
            qs = qs.filter(registration_number__icontains=q)
        if status == self.NO_TRIP:
            qs = qs.filter(trip_status__isnull=True)
        elif status:
            qs = qs.filter(trip_status=status)
        if location:
            qs = qs.filter(last_known_location__icontains=location)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['status_choices'] = Transit.Status.choices + [(self.NO_TRIP, 'No trip')]
        label_trip_status(ctx)
        return ctx


class AdminTruckDetailView(AdminRequiredMixin, DetailView):
    model = Truck
    template_name = 'trucks/admin_truck_detail.html'
    context_object_name = 'truck'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['documents'] = self.object.documents.all()
        ctx['transits'] = self.object.transits.all()[:10]
        return ctx


class AdminTruckPhotoView(AdminRequiredMixin, View):
    """Attach, replace or remove a truck's photo from its admin profile."""

    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk)
        _update_truck_photo(request, truck)
        return redirect('trucks:admin_detail', pk=truck.pk)


class AdminTruckBulkDeleteView(AdminRequiredMixin, View):
    """Delete multiple trucks, across any company, in one request. Trucks
    that are referenced by a transit (Transit.truck is on_delete=PROTECT)
    can't be removed, so those are skipped and reported back instead of
    failing the whole batch."""

    def post(self, request):
        ids = request.POST.getlist('truck_ids')
        trucks = Truck.objects.filter(pk__in=ids)

        deleted = 0
        blocked = []
        for truck in trucks:
            try:
                truck.delete()
                deleted += 1
            except ProtectedError:
                blocked.append(truck.registration_number)

        if deleted:
            messages.success(request, f"Deleted {deleted} truck(s).")
        if blocked:
            messages.warning(
                request,
                "Could not delete " + ", ".join(blocked) +
                " — they have transit records linked to them."
            )
        if not deleted and not blocked:
            messages.warning(request, "No trucks were selected for deletion.")
        return redirect('trucks:admin_list')


# ---------- Company: manage their own trucks & transit-readiness ----------

class CompanyTruckListView(CompanyRequiredMixin, ListView):
    model = Truck
    template_name = 'trucks/company_truck_list.html'
    context_object_name = 'trucks'
    paginate_by = 20

    def get_queryset(self):
        # Status shows the latest trip's status, as on the Transits page.
        qs = with_trip_status(
            Truck.objects.filter(company=self.get_company()).select_related('assigned_driver')
        )
        location = self.request.GET.get('location')
        if location:
            qs = qs.filter(last_known_location__icontains=location)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['location_update_form'] = TruckLocationUpdateForm()
        # The whole fleet by country; the location filter only narrows the table.
        ctx.update(trucks_by_country(Truck.objects.filter(company=self.get_company())))
        label_trip_status(ctx)
        return ctx


class CompanyTruckCreateView(CompanyRequiredMixin, CreateView):
    model = Truck
    form_class = TruckForm
    template_name = 'trucks/company_truck_form.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['company'] = self.get_company()
        return kwargs

    def form_valid(self, form):
        truck = form.save(commit=False)
        truck.company = self.get_company()
        truck.save()
        messages.success(self.request, f"Truck '{truck.registration_number}' added to your fleet.")
        return redirect('trucks:company_detail', pk=truck.pk)



class CompanyTruckDetailView(CompanyRequiredMixin, DetailView):
    model = Truck
    template_name = 'trucks/company_truck_detail.html'
    context_object_name = 'truck'

    def get_queryset(self):
        return Truck.objects.filter(company=self.get_company())

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['documents'] = self.object.documents.all()
        ctx['document_form'] = TruckDocumentForm()
        ctx['location_form'] = TruckLocationUpdateForm(instance=self.object)
        ctx['consignment_form'] = TruckConsignmentUpdateForm(instance=self.object)
        ctx['transits'] = self.object.transits.all()[:10]
        return ctx


class CompanyTruckUpdateView(CompanyRequiredMixin, UpdateView):
    model = Truck
    form_class = TruckForm
    template_name = 'trucks/company_truck_form.html'

    def get_queryset(self):
        return Truck.objects.filter(company=self.get_company())

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['company'] = self.get_company()
        return kwargs

    def get_success_url(self):
        messages.success(self.request, "Truck details updated.")
        return reverse_lazy('trucks:company_detail', kwargs={'pk': self.object.pk})


class CompanyTruckPhotoView(CompanyRequiredMixin, View):
    """Attach, replace or remove the photo of one of the company's own trucks."""

    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk, company=self.get_company())
        _update_truck_photo(request, truck)
        return redirect('trucks:company_detail', pk=truck.pk)


class CompanyTruckDocumentUploadView(CompanyRequiredMixin, View):
    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk, company=self.get_company())
        form = TruckDocumentForm(request.POST, request.FILES)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.truck = truck
            doc.uploaded_by = request.user
            doc.save()
            messages.success(request, "Document uploaded.")
        else:
            messages.error(request, "Could not upload document. Please check the form.")
        return redirect('trucks:company_detail', pk=truck.pk)


class CompanyTruckLocationUpdateView(CompanyRequiredMixin, View):
    """Manual 'where is this truck now' update. Kept separate from the GPS
    fields so a future GPS integration can write to the same Truck record
    without conflicting with manual entries."""

    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk, company=self.get_company())
        form = TruckLocationUpdateForm(request.POST, instance=truck)
        if form.is_valid():
            truck = form.save(commit=False)
            truck.last_location_updated_at = timezone.now()
            truck.save()
            messages.success(request, "Truck location & status updated.")
        else:
            messages.error(request, "Could not update location.")
        return redirect('trucks:company_detail', pk=truck.pk)


class CompanyTruckConsignmentUpdateView(CompanyRequiredMixin, View):
    """Quick update for the current load's waybill/LTI number, origin,
    destination and commodities — these change with every trip."""

    def post(self, request, pk):
        truck = get_object_or_404(Truck, pk=pk, company=self.get_company())
        form = TruckConsignmentUpdateForm(request.POST, instance=truck)
        if form.is_valid():
            form.save()
            messages.success(request, "Current load details updated.")
        else:
            messages.error(request, "Could not update load details.")
        return redirect('trucks:company_detail', pk=truck.pk)