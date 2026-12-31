from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.utils import timezone
from django.views.generic import TemplateView

from accounts.permissions import AdminRequiredMixin, CompanyRequiredMixin
from companies.models import Company
from drivers.models import Driver
from trucks.models import Truck
from trucks.trip_status import label_trip_status, with_trip_status
from transit.models import Transit, TrackingUpdate
from transit.services import backfill_transit_weights
from transit.sync import sync_trips
from waybills.models import Waybill
from waybills.trip_status import attach_trip_status

from .analytics import PERIOD_CHOICES, build_analytics, dispatch_split, tonnage_by_transporter, trucks_by_country


def _percent(part, whole):
    """Whole-number percentage, 0 when there is nothing to divide by."""
    return round(part * 100 / whole) if whole else 0


@login_required
def redirect_by_role(request):
    if request.user.is_admin_role:
        if request.user.password_is_temporary:
            return redirect('accounts:admin_profile')
        return redirect('dashboard:admin_home')
    if request.user.is_driver_role:
        return redirect('drivers:profile')
    if request.user.company_id and request.user.password_is_temporary:
        return redirect('companies:profile')
    return redirect('dashboard:company_home')


class AdminHomeView(AdminRequiredMixin, TemplateView):
    template_name = 'dashboard/admin_home.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Every truck has a trip (In Transit by default) before anything is counted.
        sync_trips(self.request.user)

        active_transits = Transit.objects.filter(status=Transit.Status.IN_TRANSIT)
        tonnage_rows, tonnage_total, tonnage_waybills = tonnage_by_transporter()

        # Fleet on trip: trucks on a trip as a share of the whole fleet.
        # Delivery rate: of the trips dispatched (delivered + still on the
        # road), the share delivered, so the two cards read against the same
        # trucks (18 on trip + 1 delivered -> 95% and 5%) and the rate can
        # never pass 100% as deliveries pile up.
        truck_count = Truck.objects.count()
        # A truck is on trip when its latest trip is In Transit, as Truck
        # Tracking shows it, so these figures match the list they link to.
        trucks_on_trip = (
            with_trip_status(Truck.objects.all()).filter(trip_status=Transit.Status.IN_TRANSIT).count()
        )
        delivered_count = Transit.objects.filter(status=Transit.Status.DELIVERED).count()

        # Trucks by the country set on the company Transits page.
        ctx.update(trucks_by_country(Truck.objects.all()))

        ctx.update({
            'company_count': Company.objects.count(),
            'driver_count': Driver.objects.count(),
            'truck_count': truck_count,
            'waybill_count': Waybill.objects.count(),
            'delivered_count': delivered_count,
            'trucks_on_trip': trucks_on_trip,
            'trip_rate': _percent(trucks_on_trip, truck_count),
            'delivery_rate': _percent(delivered_count, delivered_count + trucks_on_trip),
            'active_transit_count': active_transits.count(),
            'active_transits': active_transits.select_related('company', 'truck', 'driver')[:8],
            'recent_tracking': TrackingUpdate.objects.select_related('transit', 'transit__truck')[:8],
            'recent_waybills': attach_trip_status(
                Waybill.objects.select_related('lti', 'lti__company', 'truck', 'driver')[:8]
            ),
            'tonnage_rows': tonnage_rows,
            'tonnage_total': tonnage_total,
            'tonnage_waybills': tonnage_waybills,
            'dispatch_slices': dispatch_split(trucks_on_trip, delivered_count),
            'dispatch_total': trucks_on_trip + delivered_count,
        })
        return ctx


class CompanyHomeView(CompanyRequiredMixin, TemplateView):
    template_name = 'dashboard/company_home.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        company = self.get_company()
        # Every truck has a trip (In Transit by default) before anything is counted.
        sync_trips(self.request.user, company)

        # This company's trucks by the country set on its Transits page.
        ctx.update(trucks_by_country(company.trucks.all()))

        ctx.update({
            'company': company,
            'driver_count': company.drivers.count(),
            'truck_count': company.trucks.count(),
            'waybill_count': Waybill.objects.filter(lti__company=company).count(),
            'active_transits': company.transits.filter(status=Transit.Status.IN_TRANSIT).select_related(
                'truck', 'driver'
            ),
            'active_transit_count': company.transits.filter(status=Transit.Status.IN_TRANSIT).count(),
            'trucks_on_trip': company.trucks.filter(status=Truck.Status.ON_TRIP).count(),
            'pending_transits': company.transits.filter(status=Transit.Status.PENDING).count(),
            # All-time completed deliveries — this is what the Delivered
            # stat card links through to on the Delivered Deliveries page.
            'delivered_count': company.transits.filter(
                status=Transit.Status.DELIVERED,
            ).count(),
            'delivered_this_month': company.transits.filter(
                status=Transit.Status.DELIVERED,
                actual_arrival__year=timezone.localdate().year,
                actual_arrival__month=timezone.localdate().month,
            ).count(),
            'recent_transits': company.transits.select_related('truck', 'driver')[:8],
            # Each truck's latest trip status, as on the Transits page.
            'trucks': label_trip_status(
                with_trip_status(company.trucks.select_related('assigned_driver'))[:8]
            ),
            'recent_waybills': attach_trip_status(
                Waybill.objects.filter(lti__company=company).select_related('lti', 'truck', 'driver')[:8]
            ),
        })
        return ctx


class AdminAnalyticsView(AdminRequiredMixin, TemplateView):
    """Platform-wide analysis. Admin only — the whole point of the page is
    the cross-company view, so it is never exposed to a company account."""

    template_name = 'dashboard/admin_analytics.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)

        # Tonnage drives most of this page, so make sure it is resolved from
        # the waybills before anything is summed.
        backfill_transit_weights(Transit.objects.all())

        company = None
        company_id = self.request.GET.get('company')
        if company_id:
            company = Company.objects.filter(pk=company_id).first()

        period = self.request.GET.get('period') or 'all'
        if period not in dict(PERIOD_CHOICES):
            period = 'all'

        ctx.update(build_analytics(company=company, period=period))
        ctx['companies'] = Company.objects.order_by('name')
        ctx['period_choices'] = PERIOD_CHOICES
        return ctx
