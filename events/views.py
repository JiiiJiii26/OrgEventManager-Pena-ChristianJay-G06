"""
Views for Events app - Hardened Event Management & RSVP Tracking.
Implements Officer Event CRUD with IDOR protection, atomic transactions,
strict role checks, query optimization, and Member RSVP attendance tracking.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import member_required, officer_required, role_required
from .forms import EventForm, RSVPForm
from .models import Event, RSVP


# ==============================================================================
# Officer CRUD Views
# ==============================================================================

@login_required
@officer_required
def event_create(request):
    """
    Officer view to create a new organization event.
    Automatically assigns created_by to the logged-in officer inside an atomic transaction.
    """
    if request.method == 'POST':
        form = EventForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                event = form.save(commit=False)
                event.created_by = request.user
                event.save()
            messages.success(
                request,
                f'Event "{event.title}" has been successfully published!'
            )
            return redirect('events:officer_event_list')
        messages.error(request, 'Please correct the errors in the event form.')
    else:
        form = EventForm()

    return render(request, 'events/event_form.html', {
        'form': form,
        'page_title': 'Create New Event',
        'is_update': False,
    })


create_event = event_create  # Alias for base.html compatibility


@login_required
@officer_required
def event_update(request, pk):
    """
    Officer view to edit an existing organization event.
    Enforces object-level ownership (IDOR protection) and atomic persistence.
    """
    event = get_object_or_404(Event, pk=pk)

    if event.created_by != request.user and not request.user.is_superuser:
        return HttpResponseForbidden(
            '403 Forbidden: You do not have permission to edit an event created by another officer.'
        )

    if request.method == 'POST':
        form = EventForm(request.POST, instance=event)
        if form.is_valid():
            with transaction.atomic():
                form.save()
            messages.success(
                request,
                f'Event "{event.title}" details have been updated successfully!'
            )
            return redirect('events:officer_event_list')
        messages.error(request, 'Please correct the highlighted errors.')
    else:
        form = EventForm(instance=event)

    return render(request, 'events/event_form.html', {
        'form': form,
        'event': event,
        'page_title': f'Edit Event: {event.title}',
        'is_update': True,
    })


@login_required
@officer_required
def event_delete(request, pk):
    """
    Officer view to confirm and delete an event.
    Enforces object-level ownership (IDOR protection) and atomic cascade deletion.
    """
    event = get_object_or_404(Event, pk=pk)

    if event.created_by != request.user and not request.user.is_superuser:
        return HttpResponseForbidden(
            '403 Forbidden: You do not have permission to delete an event created by another officer.'
        )

    if request.method == 'POST':
        title = event.title
        with transaction.atomic():
            event.delete()
        messages.success(request, f'Event "{title}" has been permanently deleted.')
        return redirect('events:officer_event_list')

    return render(request, 'events/event_confirm_delete.html', {
        'event': event,
        'page_title': f'Confirm Deletion: {event.title}',
    })


@login_required
@officer_required
def officer_event_list(request):
    """
    Officer management table showing events authored by this officer (or all for superuser).
    Uses select_related and prefetch_related to prevent N+1 queries.
    """
    base_qs = Event.objects.select_related('created_by').prefetch_related('rsvps')
    if request.user.is_superuser:
        events = base_qs.order_by('-date_time')
    else:
        events = base_qs.filter(created_by=request.user).order_by('-date_time')

    return render(request, 'events/officer_event_list.html', {
        'events': events,
        'page_title': 'Officer Event Manager',
    })


@login_required
@officer_required
def attendance_tracker(request):
    """
    Officer Attendance Tracker: displays organization events alongside
    confirmed attendee counts and roster inspection links.
    Uses select_related and prefetch_related to prevent N+1 queries.
    """
    base_qs = Event.objects.select_related('created_by').prefetch_related('rsvps')
    if request.user.is_superuser:
        events = base_qs.order_by('-date_time')
    else:
        events = base_qs.filter(created_by=request.user).order_by('-date_time')

    return render(request, 'events/attendance_tracker.html', {
        'events': events,
        'page_title': 'Live Attendance Tracker',
    })


@login_required
@officer_required
def export_reports(request):
    """
    Officer Export Reports stub / placeholder.
    """
    return render(request, 'events/placeholder.html', {
        'feature_title': 'Export Attendance & Event Reports',
        'badge_label': 'Officer Feature',
        'description': 'Automated PDF/CSV attendance rosters and analytical summaries will be exported here.',
        'back_url': 'accounts:officer_dashboard',
    })


# ==============================================================================
# Member & Shared Event Views
# ==============================================================================

@login_required
@member_required
def upcoming_events(request):
    """
    Member View: Read-only directory of all future organization events.
    Uses select_related and prefetch_related to prevent N+1 queries.
    """
    events = (
        Event.objects.filter(date_time__gte=timezone.now())
        .select_related('created_by')
        .prefetch_related('rsvps')
        .order_by('date_time')
    )

    user_rsvps = {
        r.event_id: r.status
        for r in RSVP.objects.filter(user=request.user)
    }

    events_data = [
        {
            'event': ev,
            'user_rsvp_status': user_rsvps.get(ev.id),
        }
        for ev in events
    ]

    return render(request, 'events/event_list.html', {
        'events_data': events_data,
        'page_title': 'Upcoming Organization Events',
    })


@login_required
@role_required(['OFFICER', 'MEMBER'])
def event_detail(request, pk):
    """
    Detailed event view:
    - Shows title, description, venue, scheduled date, capacity, and remaining spots.
    - Members: Interactive RSVP submission/toggle card.
    - Officers/Superusers: Full attendee roster table with member details and timestamps.
    """
    event = get_object_or_404(
        Event.objects.select_related('created_by').prefetch_related('rsvps'),
        pk=pk,
    )
    user_rsvp = event.get_user_rsvp(request.user)
    attendees = event.rsvps.select_related('user').order_by('-timestamp')

    rsvp_form = (
        RSVPForm(instance=user_rsvp)
        if user_rsvp
        else RSVPForm(initial={'status': RSVP.Status.GOING})
    )

    return render(request, 'events/event_detail.html', {
        'event': event,
        'user_rsvp': user_rsvp,
        'attendees': attendees,
        'rsvp_form': rsvp_form,
        'page_title': event.title,
    })


@login_required
@member_required
def rsvp_event(request, pk):
    """
    Handles POST requests from members marking or toggling their RSVP attendance.
    Validates form data, enforces capacity limits inside an atomic transaction,
    and handles IntegrityError gracefully if a duplicate RSVP constraint occurs.
    """
    if request.method != 'POST':
        return redirect('events:event_detail', pk=pk)

    form = RSVPForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Invalid RSVP submission. Please select a valid attendance status.')
        return redirect('events:event_detail', pk=pk)

    status = form.cleaned_data['status']

    try:
        with transaction.atomic():
            # Lock the event row during the capacity check to prevent overbooking races.
            event = get_object_or_404(Event.objects.select_for_update(), pk=pk)
            existing_rsvp = RSVP.objects.filter(event=event, user=request.user).first()

            if (
                status == RSVP.Status.GOING
                and event.is_full
                and (not existing_rsvp or existing_rsvp.status != RSVP.Status.GOING)
            ):
                messages.error(
                    request,
                    f'Sorry, "{event.title}" has reached its maximum attendee capacity of {event.capacity}.'
                )
                return redirect('events:event_detail', pk=pk)

            RSVP.objects.update_or_create(
                event=event,
                user=request.user,
                defaults={'status': status},
            )
    except IntegrityError:
        # Handle concurrent double-submission gracefully under unique_together=('event', 'user').
        existing_rsvp = RSVP.objects.filter(event_id=pk, user=request.user).first()
        if existing_rsvp:
            existing_rsvp.status = status
            existing_rsvp.save(update_fields=['status', 'timestamp'])
        else:
            messages.warning(
                request,
                'Your RSVP could not be processed due to a duplicate submission conflict. Please try again.'
            )
            return redirect('events:event_detail', pk=pk)

    if status == RSVP.Status.GOING:
        messages.success(
            request,
            f'You have successfully RSVPed as "Going" to {event.title}!'
        )
    else:
        messages.info(
            request,
            f'Your RSVP status has been updated to "Not Going" for {event.title}.'
        )

    return redirect('events:event_detail', pk=pk)


@login_required
@member_required
def my_rsvps(request):
    """
    Member View: Lists all events the member has registered attendance for.
    """
    rsvps = (
        RSVP.objects.filter(user=request.user)
        .select_related('event', 'event__created_by')
        .order_by('-timestamp')
    )

    return render(request, 'events/my_rsvps.html', {
        'rsvps': rsvps,
        'page_title': 'My Event RSVPs & Attendance History',
    })
