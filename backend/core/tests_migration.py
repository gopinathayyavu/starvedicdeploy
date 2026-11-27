from django.test import TestCase
from django.urls import reverse
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from core.models import EmailVerification
from django.utils import timezone
from datetime import timedelta

User = get_user_model()

class EmailVerificationWorkflowTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_registration_creates_inactive_student_and_verification(self):
        # Email backend is configured by the test environment; registration must not
        # activate a student before the verification link is consumed.
        response = self.client.post('/api/auth/register/', {
            'name': 'Test Student', 'email': 'student@example.test',
            'password': 'StrongPassword123!', 'role': 'STUDENT'
        }, format='json')
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(email='student@example.test')
        self.assertFalse(user.is_active)
        self.assertTrue(EmailVerification.objects.filter(user=user).exists())

    def test_verify_email_activates_student(self):
        user = User.objects.create_user(username='student@example.test', email='student@example.test', password='StrongPassword123!', is_active=False, role='STUDENT')
        verification = EmailVerification.objects.create(user=user, expires_at=timezone.now()+timedelta(hours=24))
        response = self.client.post('/api/auth/verify-email/', {'token': str(verification.token)}, format='json')
        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        verification.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(verification.verified_at)
