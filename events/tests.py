"""
Comprehensive automated unit & integration tests for the Events app.
Covers Officer Event CRUD, form/model validation, authentication & RBAC,
object-level IDOR protection, RSVP capacity & duplicate submission handling,
cascade deletion integrity, and custom error handlers.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Event, RSVP

User = get_user_model()


class EventCRUDTests(TestCase):
    """Tests Officer Event CRUD, validation rules, and access control."""

    def setUp(self):
        self.client = Client()
        self.officer_a = User.objects.create_user(
            username='officer_a',
            email='officer_a@university.edu',
            password='Password123!',
            role=User.UserRole.OFFICER,
            full_name='Officer Alpha',
        )
        self.officer_b = User.objects.create_user(
            username='officer_b',
            email='officer_b@university.edu',
            password='Password123!',
            role=User.UserRole.OFFICER,
            full_name='Officer Beta',
        )
        self.member = User.objects.create_user(
            username='member_tester',
            email='member_tester@university.edu',
            password='Password123!',
            role=User.UserRole.MEMBER,
            full_name='Member Tester',
        )

    def test_valid_input_officer_creates_event_successfully(self):
        """1. Valid Input: Officer creates an event successfully."""
        self.client.login(username='officer_a', password='Password123!')
        future_date = timezone.now() + timedelta(days=7)
        response = self.client.post(
            reverse('events:create_event'),
            {
                'title': 'General Orientation 2026',
                'description': 'Welcome assembly for all organization members.',
                'date_time': future_date.strftime('%Y-%m-%dT%H:%M'),
                'venue': 'Main Auditorium',
                'capacity': 100,
            },
            follow=True,
        )
        self.assertRedirects(response, reverse('events:officer_event_list'))
        created = Event.objects.filter(title='General Orientation 2026').first()
        self.assertIsNotNone(created)
        self.assertEqual(created.created_by, self.officer_a)
        self.assertEqual(created.capacity, 100)

    def test_invalid_input_past_date_rejected(self):
        """2. Invalid Input: Officer tries to create an event with a past date."""
        self.client.login(username='officer_a', password='Password123!')
        past_date = timezone.now() - timedelta(days=2)
        response = self.client.post(
            reverse('events:create_event'),
            {
                'title': 'Past Gathering',
                'description': 'Should fail server-side date validation.',
                'date_time': past_date.strftime('%Y-%m-%dT%H:%M'),
                'venue': 'Old Room',
                'capacity': 50,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'],
            'date_time',
            'Event date and time cannot be scheduled in the past.',
        )
        self.assertFalse(Event.objects.filter(title='Past Gathering').exists())

    def test_invalid_input_zero_capacity_rejected(self):
        """Invalid Input: Officer tries to create an event with capacity <= 0."""
        self.client.login(username='officer_a', password='Password123!')
        future_date = timezone.now() + timedelta(days=5)
        response = self.client.post(
            reverse('events:create_event'),
            {
                'title': 'Zero Capacity Event',
                'description': 'Invalid capacity test.',
                'date_time': future_date.strftime('%Y-%m-%dT%H:%M'),
                'venue': 'Room 101',
                'capacity': 0,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context['form'],
            'capacity',
            'Event capacity must be greater than zero.',
        )
        self.assertFalse(Event.objects.filter(title='Zero Capacity Event').exists())

    def test_login_required_anonymous_redirected_from_event_create(self):
        """4. Login Required: Anonymous user accessing /events/create/ redirects to login."""
        create_url = reverse('events:create_event')
        response = self.client.get(create_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse('accounts:login'), response.url)

    def test_role_block_member_denied_from_event_create(self):
        """5. Role Block: Member tries to access /events/create/ and is blocked."""
        self.client.login(username='member_tester', password='Password123!')
        response = self.client.get(reverse('events:create_event'), follow=True)
        self.assertRedirects(response, reverse('accounts:member_dashboard'))
        self.assertContains(response, 'Access denied')

        post_response = self.client.post(
            reverse('events:create_event'),
            {
                'title': 'Unauthorized Event',
                'description': 'Member should not create events.',
                'date_time': (timezone.now() + timedelta(days=3)).strftime('%Y-%m-%dT%H:%M'),
                'venue': 'Room 100',
                'capacity': 20,
            },
            follow=True,
        )
        self.assertRedirects(post_response, reverse('accounts:member_dashboard'))
        self.assertFalse(Event.objects.filter(title='Unauthorized Event').exists())

    def test_idor_officer_a_cannot_edit_or_delete_officer_b_event(self):
        """6. IDOR (Object-Level): Officer A cannot edit or delete Officer B's event."""
        officer_b_event = Event.objects.create(
            title='Officer B Private Summit',
            description='Owned exclusively by Officer B.',
            date_time=timezone.now() + timedelta(days=4),
            venue='Board Room',
            capacity=25,
            created_by=self.officer_b,
        )

        self.client.login(username='officer_a', password='Password123!')

        # Attempt GET & POST on event_update
        get_edit = self.client.get(reverse('events:event_update', args=[officer_b_event.pk]))
        self.assertEqual(get_edit.status_code, 403)

        post_edit = self.client.post(
            reverse('events:event_update', args=[officer_b_event.pk]),
            {
                'title': 'Hijacked Title',
                'description': 'Should not be saved.',
                'date_time': (timezone.now() + timedelta(days=6)).strftime('%Y-%m-%dT%H:%M'),
                'venue': 'Hacked Hall',
                'capacity': 99,
            },
        )
        self.assertEqual(post_edit.status_code, 403)
        officer_b_event.refresh_from_db()
        self.assertEqual(officer_b_event.title, 'Officer B Private Summit')

        # Attempt GET & POST on event_delete
        get_delete = self.client.get(reverse('events:event_delete', args=[officer_b_event.pk]))
        self.assertEqual(get_delete.status_code, 403)

        post_delete = self.client.post(reverse('events:event_delete', args=[officer_b_event.pk]))
        self.assertEqual(post_delete.status_code, 403)
        self.assertTrue(Event.objects.filter(pk=officer_b_event.pk).exists())

    def test_officer_can_update_own_event(self):
        """Owner Officer can successfully update their own event."""
        event = Event.objects.create(
            title='Old Title',
            venue='Room 101',
            capacity=30,
            date_time=timezone.now() + timedelta(days=3),
            created_by=self.officer_a,
        )
        self.client.login(username='officer_a', password='Password123!')
        new_date = timezone.now() + timedelta(days=5)
        response = self.client.post(
            reverse('events:event_update', args=[event.pk]),
            {
                'title': 'Updated Title',
                'description': 'Updated description.',
                'date_time': new_date.strftime('%Y-%m-%dT%H:%M'),
                'venue': 'Room 202',
                'capacity': 45,
            },
            follow=True,
        )
        self.assertRedirects(response, reverse('events:officer_event_list'))
        event.refresh_from_db()
        self.assertEqual(event.title, 'Updated Title')
        self.assertEqual(event.venue, 'Room 202')
        self.assertEqual(event.capacity, 45)

    def test_officer_can_delete_own_event(self):
        """Owner Officer can delete their own event."""
        event = Event.objects.create(
            title='To Be Deleted',
            venue='Room 999',
            capacity=10,
            date_time=timezone.now() + timedelta(days=1),
            created_by=self.officer_a,
        )
        self.client.login(username='officer_a', password='Password123!')
        response = self.client.post(reverse('events:event_delete', args=[event.pk]), follow=True)
        self.assertRedirects(response, reverse('events:officer_event_list'))
        self.assertFalse(Event.objects.filter(pk=event.pk).exists())


class RSVPAttendanceAndIntegrityTests(TestCase):
    """Tests RSVP flows, capacity blocking, double submission, cascade delete, and error pages."""

    def setUp(self):
        self.client = Client()
        self.officer = User.objects.create_user(
            username='event_officer',
            email='officer@university.edu',
            password='Password123!',
            role=User.UserRole.OFFICER,
            full_name='Lead Officer',
        )
        self.member1 = User.objects.create_user(
            username='member_one',
            email='member1@university.edu',
            password='Password123!',
            role=User.UserRole.MEMBER,
            full_name='Member One',
        )
        self.member2 = User.objects.create_user(
            username='member_two',
            email='member2@university.edu',
            password='Password123!',
            role=User.UserRole.MEMBER,
            full_name='Member Two',
        )
        self.event = Event.objects.create(
            title='Coding Hackathon 2026',
            description='24-hour collaborative sprint.',
            date_time=timezone.now() + timedelta(days=10),
            venue='Innovation Hub',
            capacity=2,
            created_by=self.officer,
        )

    def test_invalid_input_member_blocked_from_full_event_rsvp(self):
        """3. Invalid Input: Member tries to RSVP to a full event (capacity block)."""
        RSVP.objects.create(event=self.event, user=self.member1, status=RSVP.Status.GOING)
        extra_member = User.objects.create_user(
            username='extra_user',
            email='extra@university.edu',
            password='Password123!',
            role=User.UserRole.MEMBER,
        )
        RSVP.objects.create(event=self.event, user=extra_member, status=RSVP.Status.GOING)
        self.assertTrue(self.event.is_full)

        self.client.login(username='member_two', password='Password123!')
        response = self.client.post(
            reverse('events:rsvp_event', args=[self.event.pk]),
            {'status': RSVP.Status.GOING},
            follow=True,
        )
        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(response, 'has reached its maximum attendee capacity')
        self.assertFalse(RSVP.objects.filter(event=self.event, user=self.member2).exists())

    def test_double_submission_creates_only_single_rsvp_record(self):
        """7. Double Submission: Member submits RSVP twice; only 1 record exists."""
        self.client.login(username='member_one', password='Password123!')
        rsvp_url = reverse('events:rsvp_event', args=[self.event.pk])

        # First POST
        res1 = self.client.post(rsvp_url, {'status': RSVP.Status.GOING}, follow=True)
        self.assertRedirects(res1, reverse('events:event_detail', args=[self.event.pk]))

        # Second POST (duplicate GOING submission)
        res2 = self.client.post(rsvp_url, {'status': RSVP.Status.GOING}, follow=True)
        self.assertRedirects(res2, reverse('events:event_detail', args=[self.event.pk]))

        count = RSVP.objects.filter(event=self.event, user=self.member1).count()
        self.assertEqual(count, 1)

        # Verify database-level unique_together constraint prevents duplicate inserts directly
        with self.assertRaises(IntegrityError):
            RSVP.objects.create(event=self.event, user=self.member1, status=RSVP.Status.GOING)

    def test_data_integrity_deleting_event_cascades_to_rsvps(self):
        """8. Data Integrity: Deleting an Event also deletes all associated RSVPs (CASCADE)."""
        RSVP.objects.create(event=self.event, user=self.member1, status=RSVP.Status.GOING)
        RSVP.objects.create(event=self.event, user=self.member2, status=RSVP.Status.NOT_GOING)
        self.assertEqual(RSVP.objects.filter(event=self.event).count(), 2)

        self.client.login(username='event_officer', password='Password123!')
        response = self.client.post(
            reverse('events:event_delete', args=[self.event.pk]),
            follow=True,
        )
        self.assertRedirects(response, reverse('events:officer_event_list'))
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())
        self.assertEqual(RSVP.objects.filter(event_id=self.event.pk).count(), 0)

    def test_member_can_toggle_rsvp_to_not_going(self):
        """Member can update an existing RSVP from GOING to NOT_GOING."""
        RSVP.objects.create(event=self.event, user=self.member1, status=RSVP.Status.GOING)
        self.client.login(username='member_one', password='Password123!')
        response = self.client.post(
            reverse('events:rsvp_event', args=[self.event.pk]),
            {'status': RSVP.Status.NOT_GOING},
            follow=True,
        )
        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        rsvp = RSVP.objects.get(event=self.event, user=self.member1)
        self.assertEqual(rsvp.status, RSVP.Status.NOT_GOING)
        self.assertEqual(self.event.confirmed_count, 0)

    def test_officer_sees_attendee_roster_in_event_detail(self):
        """Officer viewing event detail can see the Attendee Roster table."""
        RSVP.objects.create(event=self.event, user=self.member1, status=RSVP.Status.GOING)
        self.client.login(username='event_officer', password='Password123!')
        response = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Attendee Roster &amp; Attendance Tracking')
        self.assertContains(response, 'Member One')
        self.assertContains(response, 'member1@university.edu')

    @override_settings(DEBUG=False)
    def test_custom_404_page_rendered(self):
        """Custom 404 page renders cleanly when DEBUG=False."""
        response = self.client.get('/this-route-does-not-exist-404/')
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, '404.html')
        self.assertContains(response, 'Page Not Found', status_code=404)

    def test_role_block_officer_cannot_submit_member_rsvp(self):
        """Role Block: Officer cannot submit RSVP via member-only rsvp_event view."""
        self.client.login(username='event_officer', password='Password123!')
        response = self.client.post(
            reverse('events:rsvp_event', args=[self.event.pk]),
            {'status': RSVP.Status.GOING},
            follow=True,
        )
        self.assertRedirects(response, reverse('accounts:officer_dashboard'))
        self.assertContains(response, 'Access denied')
        self.assertFalse(RSVP.objects.filter(event=self.event, user=self.officer).exists())

    def test_custom_500_view_renders_cleanly(self):
        """Custom 500 handler returns HTTP 500 with Server Error template."""
        from django.test import RequestFactory
        from orgevent.views import custom_500

        request = RequestFactory().get('/trigger-500/')
        response = custom_500(request)
        self.assertEqual(response.status_code, 500)
        self.assertIn(b'Server Error', response.content)
