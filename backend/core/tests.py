from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
User=get_user_model()
class RegistrationWorkflowTests(TestCase):
    def test_student_can_register(self):
        r=self.client.post("/api/auth/register/",{"name":"Student Test","email":"student@example.test","password":"StrongPass123!","role":"STUDENT"},content_type="application/json")
        self.assertEqual(r.status_code,201)
        self.assertEqual(r.json()["role"],"STUDENT")
    def test_teacher_registration_waits_for_approval(self):
        r=self.client.post("/api/auth/register/",{"name":"Teacher Test","email":"teacher@example.test","password":"StrongPass123!","role":"TEACHER"},content_type="application/json")
        self.assertEqual(r.status_code,201)
        self.assertEqual(r.json()["teacherStatus"],"PENDING")
    def test_admin_role_is_derived_from_superuser(self):
        u=User.objects.create_superuser(username="root",email="root@example.test",password="StrongPass123!")
        self.assertEqual(u.role,"ADMIN")
        response=self.client.post("/api/token/", {"email":u.email,"password":"StrongPass123!"}, content_type="application/json")
        self.assertEqual(response.status_code,200)

    def test_teacher_registration_does_not_require_email_verification(self):
        from .models import EmailVerification
        response = self.client.post("/api/auth/register/", {
            "name": "Teacher Applicant", "email": "applicant@example.test",
            "password": "StrongPass123!", "role": "TEACHER",
        }, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["emailVerificationRequired"])
        self.assertEqual(response.json()["teacherStatus"], "PENDING")
        teacher = User.objects.get(email="applicant@example.test")
        self.assertFalse(teacher.is_active)
        self.assertFalse(EmailVerification.objects.filter(user=teacher).exists())

    def test_pending_teacher_login_returns_admin_approval_message(self):
        teacher = User.objects.create_user(username="pending@example.test", email="pending@example.test", password="StrongPass123!", role="TEACHER", teacher_status="PENDING", is_active=False)
        response = self.client.post("/api/token/", {"email": teacher.email, "password": "StrongPass123!"}, content_type="application/json")
        self.assertEqual(response.status_code, 401)
        self.assertIn("administrator approval", response.json()["detail"].lower())

    def test_admin_approval_activates_teacher_without_email_verification(self):
        from .models import EmailVerification
        admin = User.objects.create_superuser(username="approver", email="approver@example.test", password="StrongPass123!")
        teacher = User.objects.create_user(username="applicant2@example.test", email="applicant2@example.test", password="StrongPass123!", role="TEACHER", teacher_status="PENDING", is_active=False)
        self.assertFalse(EmailVerification.objects.filter(user=teacher).exists())
        api = APIClient(); api.force_authenticate(user=admin)
        response = api.post(f"/api/users/{teacher.pk}/approve/")
        self.assertEqual(response.status_code, 200)
        teacher.refresh_from_db()
        self.assertTrue(teacher.is_active)
        self.assertEqual(teacher.teacher_status, "APPROVED")
        login_response = self.client.post("/api/token/", {"email": teacher.email, "password": "StrongPass123!"}, content_type="application/json")
        self.assertEqual(login_response.status_code, 200)

    def test_teacher_profile_fields_are_saved_and_returned_by_user_api(self):
        admin = User.objects.create_superuser(username="profile-admin", email="profile-admin@example.test", password="StrongPass123!")
        response = self.client.post("/api/auth/register/", {
            "name": "Qualified Teacher", "email": "qualified@example.test",
            "password": "StrongPass123!", "role": "TEACHER",
            "qualification": "M.Sc Mathematics", "specialization": "Vedic Maths",
        }, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        teacher = User.objects.get(email="qualified@example.test")
        self.assertEqual(teacher.profile.get("qualification"), "M.Sc Mathematics")
        self.assertEqual(teacher.profile.get("specialization"), "Vedic Maths")
        api = APIClient()
        api.force_authenticate(user=admin)
        listed = api.get("/api/users/?role=TEACHER")
        self.assertEqual(listed.status_code, 200)
        rows = listed.json().get("results", listed.json())
        record = next(row for row in rows if row["id"] == teacher.pk)
        self.assertEqual(record["profile"]["qualification"], "M.Sc Mathematics")
        self.assertEqual(record["profile"]["specialization"], "Vedic Maths")

    def test_rejected_teacher_cannot_login(self):
        teacher = User.objects.create_user(
            username="rejected@example.test", email="rejected@example.test",
            password="StrongPass123!", role="TEACHER", teacher_status="REJECTED", is_active=False,
        )
        response = self.client.post("/api/token/", {
            "email": teacher.email, "password": "StrongPass123!"
        }, content_type="application/json")
        self.assertEqual(response.status_code, 401)
        self.assertIn("not approved", response.json()["detail"].lower())

    def test_admin_role_without_superuser_flag_cannot_login(self):
        ordinary_admin = User.objects.create_user(username="not-root", email="not-root@example.test", password="StrongPass123!", role="ADMIN", is_active=True)
        response = self.client.post("/api/token/", {"email": ordinary_admin.email, "password": "StrongPass123!"}, content_type="application/json")
        self.assertEqual(response.status_code, 401)


class SiteSettingsAndBatchLeaveTests(TestCase):
    def setUp(self):
        from .models import Course, Batch
        self.admin = User.objects.create_superuser(username="admin", email="admin@example.test", password="StrongPass123!")
        self.student = User.objects.create_user(username="learner", email="learner@example.test", password="StrongPass123!", role="STUDENT")
        self.course = Course.objects.create(title="Test Course", slug="test-course", published=True, created_by=self.admin)
        self.batch = Batch.objects.create(course=self.course, name="Test Batch", start_date="2026-12-01")
        self.batch.students.add(self.student)
        self.api = APIClient()

    def test_homepage_video_settings_are_publicly_readable(self):
        response = self.api.get("/api/site-settings/homepage-video/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"videos": []})

    def test_only_admin_can_update_homepage_video_settings(self):
        self.api.force_authenticate(user=self.student)
        denied = self.api.put(
            "/api/site-settings/homepage-video/",
            {"videos": [{"id": "hero", "title": "Hero", "url": "https://example.test/hero.mp4", "visible": True}]},
            content_type="application/json",
        )
        self.assertEqual(denied.status_code, 403)
        self.api.force_authenticate(user=self.admin)
        allowed = self.api.put(
            "/api/site-settings/homepage-video/",
            {"videos": [{"id": "hero", "title": "Hero", "url": "https://example.test/hero.mp4", "visible": True}]},
            content_type="application/json",
        )
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()["videos"][0]["id"], "hero")

    def test_admin_can_create_batch_leave_and_student_can_read(self):
        self.api.force_authenticate(user=self.admin)
        created = self.api.post(
            "/api/batch-leaves/",
            {"batch": self.batch.pk, "leave_date": "2026-12-10", "reason": "Holiday"},
            content_type="application/json",
        )
        self.assertEqual(created.status_code, 201)
        self.api.force_authenticate(user=self.student)
        visible = self.api.get(f"/api/batch-leaves/?batch={self.batch.pk}")
        self.assertEqual(visible.status_code, 200)


class ClassScheduleAndAttendanceTests(TestCase):
    def setUp(self):
        from .models import Course, Batch
        self.admin = User.objects.create_superuser(username="schedule-admin", email="schedule-admin@example.test", password="StrongPass123!")
        self.teacher = User.objects.create_user(
            username="approved-teacher", email="approved-teacher@example.test",
            password="StrongPass123!", role="TEACHER", teacher_status="APPROVED", is_active=True,
        )
        self.student = User.objects.create_user(username="class-student", email="class-student@example.test", password="StrongPass123!", role="STUDENT")
        self.course = Course.objects.create(title="Schedule Course", slug="schedule-course", published=True, created_by=self.admin)
        self.batch_one = Batch.objects.create(course=self.course, name="Batch One", start_date="2026-12-01")
        self.batch_two = Batch.objects.create(course=self.course, name="Batch Two", start_date="2026-12-01")
        for batch in (self.batch_one, self.batch_two):
            batch.teachers.add(self.teacher)
        self.batch_one.students.add(self.student)
        self.api = APIClient()

    def test_teacher_conflict_with_five_minute_buffer_is_rejected(self):
        from .models import BatchSession
        BatchSession.objects.create(
            batch=self.batch_one, teacher=self.teacher, session_date="2026-12-10",
            start_time="10:00", end_time="11:00", topic="First class",
        )
        self.api.force_authenticate(user=self.admin)
        response = self.api.post(
            "/api/sessions/",
            {"batch": self.batch_two.pk, "teacher": self.teacher.pk, "session_date": "2026-12-10", "start_time": "11:03", "end_time": "12:00", "topic": "Second class"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_attendance_upsert_does_not_create_duplicate_records(self):
        from .models import BatchSession, Attendance
        session = BatchSession.objects.create(
            batch=self.batch_one, teacher=self.teacher, session_date="2026-12-11",
            start_time="10:00", end_time="11:00", topic="Attendance class",
        )
        self.api.force_authenticate(user=self.teacher)
        first = self.api.post(
            "/api/attendance/",
            {"session": session.pk, "student": self.student.pk, "status": "PRESENT"},
            format="json",
        )
        second = self.api.post(
            "/api/attendance/",
            {"session": session.pk, "student": self.student.pk, "status": "LATE"},
            format="json",
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(Attendance.objects.filter(session=session, student=self.student).count(), 1)


class EnrollmentAndCheckoutGuardTests(TestCase):
    def setUp(self):
        from .models import Course, Batch
        self.admin = User.objects.create_superuser(username="checkout-admin", email="checkout-admin@example.test", password="StrongPass123!")
        self.student = User.objects.create_user(username="checkout-student", email="checkout-student@example.test", password="StrongPass123!", role="STUDENT")
        self.course = Course.objects.create(title="Paid Course", slug="paid-course", published=True, price="1200.00", created_by=self.admin)
        self.batch = Batch.objects.create(course=self.course, name="Paid Batch", start_date="2026-12-01")
        self.api = APIClient()
        self.api.force_authenticate(user=self.student)

    def test_generic_enrollment_post_cannot_bypass_checkout(self):
        response = self.api.post(
            "/api/enrollments/",
            {"course": self.course.pk, "batch": self.batch.pk, "status": "ACTIVE"},
            format="json",
        )
        self.assertEqual(response.status_code, 405)

    @override_settings(RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
    def test_paid_checkout_requires_server_credentials(self):
        response = self.api.post(
            "/api/payments/create-order/",
            {"courseIds": [self.course.pk], "batchIds": {str(self.course.pk): self.batch.pk}, "termsAccepted": True},
            format="json",
        )
        self.assertEqual(response.status_code, 503)


class AvailableBatchDiscoveryTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Course, Batch
        self.admin = User.objects.create_superuser(
            username="available-admin", email="available-admin@example.test", password="StrongPass123!"
        )
        self.student = User.objects.create_user(
            username="available-student", email="available-student@example.test",
            password="StrongPass123!", role="STUDENT"
        )
        self.course = Course.objects.create(
            title="Open Course", slug="open-course", published=True, created_by=self.admin
        )
        self.batch = Batch.objects.create(
            course=self.course, name="Open Evening Batch",
            start_date=timezone.localdate() + timedelta(days=7), capacity=3, status="UPCOMING"
        )
        self.api = APIClient()

    def test_student_can_discover_unassigned_open_course_batch(self):
        self.api.force_authenticate(user=self.student)
        response = self.api.get(f"/api/batches/available/?course={self.course.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["id"], self.batch.pk)
        self.assertEqual(response.json()[0]["seats_remaining"], 3)

    def test_full_batch_is_not_offered(self):
        from django.contrib.auth import get_user_model
        UserModel = get_user_model()
        for index in range(3):
            learner = UserModel.objects.create_user(
                username=f"full-learner-{index}", email=f"full-{index}@example.test",
                password="StrongPass123!", role="STUDENT"
            )
            self.batch.students.add(learner)
        self.api.force_authenticate(user=self.student)
        response = self.api.get(f"/api/batches/available/?course={self.course.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_non_student_cannot_use_student_batch_discovery(self):
        self.api.force_authenticate(user=self.admin)
        response = self.api.get(f"/api/batches/available/?course={self.course.pk}")
        self.assertEqual(response.status_code, 403)

class StudentMyCoursesBatchIntegrationTests(TestCase):
    def setUp(self):
        from .models import Course, Batch, Enrollment
        self.admin = User.objects.create_superuser(username="mycourses-admin", email="mycourses-admin@example.test", password="StrongPass123!")
        self.student = User.objects.create_user(username="mycourses-student", email="mycourses-student@example.test", password="StrongPass123!", role="STUDENT", is_active=True)
        self.course = Course.objects.create(title="My Courses Batch Test", slug="my-courses-batch-test", published=True, created_by=self.admin)
        self.batch = Batch.objects.create(
            course=self.course, name="Evening Batch", start_date="2026-12-01",
            start_time="19:00", duration_minutes=60, capacity=20, status="UPCOMING",
        )
        self.enrollment = Enrollment.objects.create(student=self.student, course=self.course, batch=self.batch, status="ACTIVE")
        # Enrollment.batch is the authoritative purchased-batch relationship;
        # this test intentionally does not populate the legacy students M2M.
        self.api = APIClient()
        self.api.force_authenticate(user=self.student)

    def test_my_courses_includes_the_batch_selected_at_checkout(self):
        response = self.api.get("/api/enrollments/my-courses/")
        self.assertEqual(response.status_code, 200)
        course = next(item for item in response.json() if item["id"] == self.course.pk)
        self.assertEqual(course["batchId"], self.batch.pk)
        self.assertEqual(course["batch"]["id"], self.batch.pk)
        self.assertEqual(course["batch"]["name"], "Evening Batch")

    def test_student_can_list_their_own_batch_room(self):
        from .models import MeetingRoom
        MeetingRoom.objects.create(batch=self.batch, title="Evening Batch Live Classroom", host=self.admin)
        response = self.api.get(f"/api/meetings/?batch={self.batch.pk}")
        self.assertEqual(response.status_code, 200)
        rooms = response.json().get("results", response.json())
        self.assertEqual(len(rooms), 1)

    def test_student_can_access_batch_and_room_from_active_enrollment(self):
        from .models import MeetingRoom
        room = MeetingRoom.objects.create(batch=self.batch, title="Enrollment-linked Room", host=self.admin)
        batch_response = self.api.get(f"/api/batches/{self.batch.pk}/")
        self.assertEqual(batch_response.status_code, 200)
        room_response = self.api.get(f"/api/meetings/?batch={self.batch.pk}")
        self.assertEqual(room_response.status_code, 200)
        rooms = room_response.json().get("results", room_response.json())
        self.assertTrue(any(item["id"] == room.pk for item in rooms))
        joined = self.api.post(f"/api/meetings/{room.pk}/join/")
        self.assertEqual(joined.status_code, 200)


@override_settings(
    LIVEKIT_URL="ws://127.0.0.1:7880",
    LIVEKIT_API_KEY="test-livekit-key",
    LIVEKIT_API_SECRET="test-livekit-secret-with-enough-entropy",
    LIVEKIT_TOKEN_TTL_SECONDS=3600,
)
class SelfHostedLiveKitWorkflowTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Course, Batch, Enrollment
        self.admin = User.objects.create_superuser(
            username="live-admin", email="live-admin@example.test", password="StrongPass123!"
        )
        self.teacher = User.objects.create_user(
            username="live-teacher", email="live-teacher@example.test", password="StrongPass123!",
            role="TEACHER", teacher_status="APPROVED", is_active=True,
        )
        self.student = User.objects.create_user(
            username="live-student", email="live-student@example.test", password="StrongPass123!",
            role="STUDENT", is_active=True,
        )
        self.course = Course.objects.create(
            title="Live Classroom Course", slug="live-classroom-course", published=True, created_by=self.admin
        )
        now = timezone.localtime()
        start = now - timedelta(minutes=1)
        self.batch = Batch.objects.create(
            course=self.course, name="Live Test Batch", start_date=timezone.localdate(),
            start_time=start.time().replace(second=0, microsecond=0), duration_minutes=60,
            capacity=50, status="ACTIVE",
        )
        self.batch.teachers.add(self.teacher)
        Enrollment.objects.create(student=self.student, course=self.course, batch=self.batch, status="ACTIVE")
        self.api = APIClient()

    def test_enrolled_student_can_resolve_batch_room(self):
        self.api.force_authenticate(user=self.student)
        response = self.api.get(f"/api/meetings/for-batch/?batch={self.batch.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["batch"], self.batch.pk)

    def test_teacher_can_start_and_receive_livekit_token_then_student_can_join(self):
        from .models import MeetingRoom, BatchSession, Attendance
        self.api.force_authenticate(user=self.teacher)
        room_data = self.api.get(f"/api/meetings/for-batch/?batch={self.batch.pk}")
        self.assertEqual(room_data.status_code, 200)
        room_id = room_data.json()["id"]
        started = self.api.post(f"/api/meetings/{room_id}/start/")
        self.assertEqual(started.status_code, 200)
        self.assertTrue(BatchSession.objects.filter(batch=self.batch, status="LIVE").exists())
        teacher_token = self.api.post(f"/api/meetings/{room_id}/token/")
        self.assertEqual(
    teacher_token.status_code,
    200,
    f"Teacher token failed: status={teacher_token.status_code}, response={teacher_token.data}"
)
        self.assertTrue(teacher_token.json()["token"])
        self.api.force_authenticate(user=self.student)
        student_token = self.api.post(f"/api/meetings/{room_id}/token/")
        self.assertEqual(student_token.status_code, 200)
        joined = self.api.post(f"/api/meetings/{room_id}/join/")
        self.assertEqual(joined.status_code, 200)
        session = BatchSession.objects.get(batch=self.batch, session_date=__import__("django.utils.timezone", fromlist=["localdate"]).localdate())
        self.assertTrue(Attendance.objects.filter(session=session, student=self.student, status="PRESENT").exists())
        self.assertEqual(MeetingRoom.objects.get(pk=room_id).status, "LIVE")

    def test_unenrolled_student_cannot_get_media_token(self):
        from .models import MeetingRoom
        room = MeetingRoom.objects.create(batch=self.batch, title="Live Room", host=self.teacher)
        outsider = User.objects.create_user(username="live-outsider", email="live-outsider@example.test", password="StrongPass123!", role="STUDENT", is_active=True)
        self.api.force_authenticate(user=outsider)
        response = self.api.post(f"/api/meetings/{room.pk}/token/")
        self.assertEqual(response.status_code, 403)

class PastScheduleValidationTests(TestCase):
    def setUp(self):
        from .models import Course
        self.admin = User.objects.create_superuser(username="date-admin", email="date-admin@example.test", password="StrongPass123!")
        self.course = Course.objects.create(title="Date Test Course", slug="date-test-course", published=True, created_by=self.admin)

    def test_batch_serializer_rejects_past_start_date(self):
        from datetime import timedelta
        from django.utils import timezone
        from .serializers import BatchSerializer
        past = (timezone.localdate() - timedelta(days=1)).isoformat()
        serializer = BatchSerializer(data={"course": self.course.pk, "name": "Past batch", "start_date": past, "capacity": 20, "duration_minutes": 60})
        self.assertFalse(serializer.is_valid())
        self.assertIn("start_date", serializer.errors)

    def test_batch_session_serializer_rejects_past_date(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Batch
        from .serializers import BatchSessionSerializer
        batch = Batch.objects.create(course=self.course, name="Date batch", start_date=timezone.localdate())
        past = (timezone.localdate() - timedelta(days=1)).isoformat()
        serializer = BatchSessionSerializer(data={"batch": batch.pk, "session_date": past, "start_time": "10:00"})
        self.assertFalse(serializer.is_valid())
        self.assertIn("session_date", serializer.errors)



class CourseTeacherAssignmentAPITests(TestCase):
    def setUp(self):
        from .models import Course
        self.admin = User.objects.create_superuser(username="course-admin", email="course-admin@example.test", password="StrongPass123!")
        self.teacher = User.objects.create_user(
            username="approved-teacher", email="approved-teacher@example.test", password="StrongPass123!",
            first_name="Gopinath", role="TEACHER", teacher_status="APPROVED", is_active=True,
        )
        self.pending_teacher = User.objects.create_user(
            username="pending-teacher", email="pending-teacher@example.test", password="StrongPass123!",
            role="TEACHER", teacher_status="PENDING", is_active=False,
        )
        self.student = User.objects.create_user(
            username="assignment-student", email="assignment-student@example.test",
            password="StrongPass123!", role="STUDENT",
        )
        self.course = Course.objects.create(title="Assignment Test", slug="assignment-test", created_by=self.admin)
        self.api = APIClient()
        self.api.force_authenticate(user=self.admin)

    def test_course_create_persists_teacher_assignment(self):
        response = self.api.post("/api/courses/", {
            "title": "New Course", "description": "Test", "price": "100.00",
            "teachers": [self.teacher.pk],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        created_id = response.json()["id"]
        self.assertEqual(list(self.course.__class__.objects.get(pk=created_id).teachers.values_list("id", flat=True)), [self.teacher.pk])

    def test_course_update_assignments_persist_and_return_on_reload(self):
        response = self.api.patch(f"/api/courses/{self.course.pk}/", {"teachers": [self.teacher.pk]}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        self.course.refresh_from_db()
        self.assertEqual(list(self.course.teachers.values_list("id", flat=True)), [self.teacher.pk])
        reloaded = self.api.get(f"/api/courses/{self.course.pk}/")
        self.assertEqual(reloaded.status_code, 200)
        self.assertEqual(reloaded.json()["teachers"], [self.teacher.pk])

    def test_course_update_can_remove_all_teachers(self):
        self.course.teachers.add(self.teacher)
        response = self.api.patch(f"/api/courses/{self.course.pk}/", {"teachers": []}, format="json")
        self.assertEqual(response.status_code, 200, response.json())
        self.assertFalse(self.course.teachers.exists())

    def test_pending_teacher_assignment_is_rejected(self):
        response = self.api.patch(f"/api/courses/{self.course.pk}/", {"teachers": [self.pending_teacher.pk]}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("teachers", response.json())
        self.assertFalse(self.course.teachers.exists())

    def test_batch_creation_assigns_only_course_teacher_and_teacher_can_see_batch(self):
        from .models import Batch
        from django.utils import timezone
        from datetime import timedelta
        self.course.teachers.add(self.teacher)
        response = self.api.post("/api/batches/", {
            "course": self.course.pk,
            "name": "Gopinath Batch",
            "start_date": (timezone.localdate() + timedelta(days=2)).isoformat(),
            "start_time": "19:00",
            "duration_minutes": 60,
            "capacity": 30,
            "teachers": [self.teacher.pk],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        batch = Batch.objects.get(pk=response.json()["id"])
        self.assertEqual(list(batch.teachers.values_list("id", flat=True)), [self.teacher.pk])
        self.api.force_authenticate(user=self.teacher)
        visible = self.api.get("/api/batches/")
        self.assertEqual(visible.status_code, 200)
        rows = visible.json().get("results", visible.json())
        self.assertIn(batch.pk, [row["id"] for row in rows])

    def test_batch_cannot_assign_teacher_not_assigned_to_course(self):
        from django.utils import timezone
        from datetime import timedelta
        response = self.api.post("/api/batches/", {
            "course": self.course.pk,
            "name": "Invalid Assignment",
            "start_date": (timezone.localdate() + timedelta(days=2)).isoformat(),
            "start_time": "19:00",
            "duration_minutes": 60,
            "capacity": 30,
            "teachers": [self.teacher.pk],
        }, format="json")
        self.assertEqual(response.status_code, 400, response.json())
        self.assertIn("teachers", response.json())

    def test_teacher_batch_list_includes_course_title_for_teacher_portal(self):
        from .models import Batch
        from django.utils import timezone
        from datetime import timedelta
        self.course.teachers.add(self.teacher)
        batch = Batch.objects.create(
            course=self.course,
            name="Teacher Portal Batch",
            start_date=timezone.localdate() + timedelta(days=2),
            start_time="16:04",
            duration_minutes=60,
            status="ACTIVE",
        )
        batch.teachers.add(self.teacher)
        self.api.force_authenticate(user=self.teacher)
        response = self.api.get("/api/batches/")
        self.assertEqual(response.status_code, 200)
        rows = response.json().get("results", response.json())
        record = next(row for row in rows if row["id"] == batch.pk)
        self.assertEqual(record["course_title"], self.course.title)
        self.assertEqual(record["start_time"], "16:04:00")

    def test_teacher_can_create_daily_attendance_session_using_batch_and_date(self):
        from .models import Batch, BatchSession, Attendance
        from datetime import timedelta
        from django.utils import timezone
        self.course.teachers.add(self.teacher)
        self.batch = Batch.objects.create(
            course=self.course,
            name="Attendance Batch",
            start_date=timezone.localdate() + timedelta(days=1),
            start_time="16:04",
            duration_minutes=60,
            status="ACTIVE",
        )
        self.batch.teachers.add(self.teacher)
        self.batch.students.add(self.student)
        class_date = (timezone.localdate() + timedelta(days=1)).isoformat()
        self.api.force_authenticate(user=self.teacher)
        response = self.api.post("/api/attendance/", {
            "batch": self.batch.pk,
            "date": class_date,
            "student": self.student.pk,
            "status": "PRESENT",
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        session = BatchSession.objects.get(batch=self.batch, session_date=class_date)
        self.assertEqual(session.teacher_id, self.teacher.pk)
        self.assertTrue(Attendance.objects.filter(session=session, student=self.student, status="PRESENT").exists())
    def test_teacher_can_issue_certificate_only_for_student_in_assigned_batch(self):
        from .models import Batch, Enrollment, Certificate
        from django.utils import timezone
        from datetime import timedelta
        self.course.teachers.add(self.teacher)
        batch = Batch.objects.create(
            course=self.course, name="Certificate Batch",
            start_date=timezone.localdate() + timedelta(days=1),
            start_time="16:00", status="ACTIVE",
        )
        batch.teachers.add(self.teacher)
        batch.students.add(self.student)
        Enrollment.objects.create(student=self.student, course=self.course, batch=batch, status="ACTIVE")
        self.api.force_authenticate(user=self.teacher)
        response = self.api.post("/api/certificates/", {
            "student": self.student.pk, "course": self.course.pk, "batch": batch.pk,
        }, format="json")
        self.assertEqual(response.status_code, 201, response.json())
        self.assertTrue(Certificate.objects.filter(student=self.student, course=self.course).exists())

    def test_teacher_cannot_issue_certificate_for_student_outside_selected_batch(self):
        from .models import Batch, Enrollment
        from django.utils import timezone
        from datetime import timedelta
        self.course.teachers.add(self.teacher)
        batch = Batch.objects.create(
            course=self.course, name="Certificate Batch",
            start_date=timezone.localdate() + timedelta(days=1),
            start_time="16:00", status="ACTIVE",
        )
        batch.teachers.add(self.teacher)
        other_student = User.objects.create_user(
            username="other-cert-student", email="other-cert-student@example.test",
            password="StrongPass123!", role="STUDENT",
        )
        Enrollment.objects.create(student=other_student, course=self.course, batch=None, status="ACTIVE")
        self.api.force_authenticate(user=self.teacher)
        response = self.api.post("/api/certificates/", {
            "student": other_student.pk, "course": self.course.pk, "batch": batch.pk,
        }, format="json")
        self.assertEqual(response.status_code, 400, response.json())

    def test_teacher_course_list_contains_only_assigned_courses_including_unpublished(self):
        from .models import Course
        self.course.published = False
        self.course.save(update_fields=["published"])
        self.course.teachers.add(self.teacher)
        self.api.force_authenticate(user=self.teacher)
        response = self.api.get("/api/courses/")
        self.assertEqual(response.status_code, 200)
        rows = response.json().get("results", response.json())
        self.assertIn(self.course.pk, [row["id"] for row in rows])


class GalleryWorkflowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="gallery-admin", email="gallery-admin@example.test", password="StrongPass123!")
        self.student = User.objects.create_user(username="gallery-student", email="gallery-student@example.test", password="StrongPass123!", role="STUDENT")
        self.admin_api = APIClient(); self.admin_api.force_authenticate(user=self.admin)
        self.public_api = APIClient()
        import tempfile, shutil
        self.media_root = tempfile.mkdtemp(prefix="starvedic-gallery-tests-")
        override = override_settings(MEDIA_ROOT=self.media_root)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)

    def test_admin_can_upload_gallery_image_and_public_can_view_it(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import GalleryItem
        upload = SimpleUploadedFile("academy.jpg", b"fake-jpeg-content", content_type="image/jpeg")
        response = self.admin_api.post("/api/gallery/", {"title": "Academy day", "caption": "Students", "media_type": "IMAGE", "file": upload, "published": "true"}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(GalleryItem.objects.count(), 1)
        public_response = self.public_api.get("/api/gallery/")
        self.assertEqual(public_response.status_code, 200)
        rows = public_response.data.get("results", public_response.data) if isinstance(public_response.data, dict) else public_response.data
        self.assertEqual(len(rows), 1)

    def test_admin_can_delete_gallery_item_and_student_cannot(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import GalleryItem
        item = GalleryItem.objects.create(title="Remove me", media_type="IMAGE", file=SimpleUploadedFile("remove.jpg", b"image", content_type="image/jpeg"), uploaded_by=self.admin)
        student_api = APIClient(); student_api.force_authenticate(user=self.student)
        denied = student_api.delete(f"/api/gallery/{item.pk}/")
        self.assertEqual(denied.status_code, 403)
        deleted = self.admin_api.delete(f"/api/gallery/{item.pk}/")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(GalleryItem.objects.filter(pk=item.pk).exists())


class CoursePublicCatalogAndArchiveTests(TestCase):
    def setUp(self):
        from decimal import Decimal
        from .models import Course, Batch, Enrollment, Payment
        self.admin = User.objects.create_superuser(
            username="catalog-admin", email="catalog-admin@example.test",
            password="StrongPass123!",
        )
        self.student = User.objects.create_user(
            username="catalog-student", email="catalog-student@example.test",
            password="StrongPass123!", role="STUDENT", is_active=True,
        )
        self.course = Course.objects.create(
            title="Published Vedic Course", slug="published-vedic-course",
            published=True, created_by=self.admin,
        )
        self.draft = Course.objects.create(
            title="Draft Vedic Course", slug="draft-vedic-course",
            published=False, created_by=self.admin,
        )
        self.batch = Batch.objects.create(
            course=self.course, name="December Batch", start_date="2026-12-01",
        )
        self.enrollment = Enrollment.objects.create(
            student=self.student, course=self.course, batch=self.batch, status="ACTIVE",
        )
        self.payment = Payment.objects.create(
            student=self.student, course=self.course, enrollment=self.enrollment,
            amount=Decimal("1200.00"), currency="INR", status="PAID",
        )
        self.api = APIClient()

    def test_anonymous_visitors_can_see_published_courses_only(self):
        response = self.api.get("/api/courses/?published=true")
        self.assertEqual(response.status_code, 200)
        rows = response.json().get("results", response.json())
        ids = [row["id"] for row in rows]
        self.assertIn(self.course.pk, ids)
        self.assertNotIn(self.draft.pk, ids)

    def test_deleting_course_archives_it_and_preserves_business_history(self):
        from .models import Batch, Enrollment, Payment
        self.api.force_authenticate(user=self.admin)
        response = self.api.delete(f"/api/courses/{self.course.pk}/")
        self.assertEqual(response.status_code, 204)
        self.course.refresh_from_db()
        self.assertTrue(self.course.archived)
        self.assertFalse(self.course.published)
        self.assertTrue(Batch.objects.filter(pk=self.batch.pk, course=self.course).exists())
        self.assertTrue(Enrollment.objects.filter(pk=self.enrollment.pk, course=self.course).exists())
        self.assertTrue(Payment.objects.filter(pk=self.payment.pk, course=self.course).exists())

        public_response = self.api.get("/api/courses/?published=true")
        self.assertEqual(public_response.status_code, 200)
        public_rows = public_response.json().get("results", public_response.json())
        self.assertNotIn(self.course.pk, [row["id"] for row in public_rows])

        admin_response = self.api.get("/api/courses/")
        self.assertEqual(admin_response.status_code, 200)
        admin_rows = admin_response.json().get("results", admin_response.json())
        self.assertNotIn(self.course.pk, [row["id"] for row in admin_rows])

        archived_response = self.api.get("/api/courses/?archived=true")
        self.assertEqual(archived_response.status_code, 200)
        archived_rows = archived_response.json().get("results", archived_response.json())
        self.assertIn(self.course.pk, [row["id"] for row in archived_rows])

        restored = self.api.post(f"/api/courses/{self.course.pk}/restore/")
        self.assertEqual(restored.status_code, 200)
        self.course.refresh_from_db()
        self.assertFalse(self.course.archived)
        self.assertFalse(self.course.published)


class WishlistAndNotificationIsolationTests(TestCase):
    def setUp(self):
        from .models import Course
        self.admin = User.objects.create_superuser(
            username="wishlist-admin", email="wishlist-admin@example.test", password="StrongPass123!"
        )
        self.student = User.objects.create_user(
            username="wishlist-student", email="wishlist-student@example.test", password="StrongPass123!", role="STUDENT"
        )
        self.other_student = User.objects.create_user(
            username="wishlist-other", email="wishlist-other@example.test", password="StrongPass123!", role="STUDENT"
        )
        self.course = Course.objects.create(
            title="Wishlist Course", slug="wishlist-course", published=True, created_by=self.admin
        )
        self.api = APIClient()

    def test_wishlist_is_private_and_duplicate_add_is_idempotent(self):
        from .models import WishlistItem
        self.api.force_authenticate(user=self.student)
        first = self.api.post("/api/wishlist/", {"course": self.course.pk}, format="json")
        second = self.api.post("/api/wishlist/", {"course": self.course.pk}, format="json")
        self.assertIn(first.status_code, (200, 201))
        self.assertEqual(second.status_code, 200)
        self.assertEqual(WishlistItem.objects.filter(student=self.student, course=self.course).count(), 1)
        self.api.force_authenticate(user=self.other_student)
        other_list = self.api.get("/api/wishlist/").data
        other_rows = other_list.get("results", other_list) if isinstance(other_list, dict) else other_list
        self.assertEqual(other_rows, [])

    def test_wishlist_delete_only_affects_the_authenticated_students_item(self):
        from .models import WishlistItem
        item = WishlistItem.objects.create(student=self.student, course=self.course)
        self.api.force_authenticate(user=self.other_student)
        denied = self.api.delete(f"/api/wishlist/{item.pk}/")
        self.assertEqual(denied.status_code, 404)
        self.assertTrue(WishlistItem.objects.filter(pk=item.pk).exists())
        self.api.force_authenticate(user=self.student)
        removed = self.api.delete(f"/api/wishlist/{item.pk}/")
        self.assertEqual(removed.status_code, 204)
        self.assertFalse(WishlistItem.objects.filter(pk=item.pk).exists())

    def test_student_cannot_send_notifications_to_other_users(self):
        self.api.force_authenticate(user=self.student)
        response = self.api.post(
            "/api/notifications/create-for-user/",
            {"recipient": self.other_student.pk, "title": "Hello", "message": "Test"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_notification_mark_read_and_mark_all_are_scoped_to_recipient(self):
        from .models import Notification
        own = Notification.objects.create(recipient=self.student, title="Own", message="Own message")
        other = Notification.objects.create(recipient=self.other_student, title="Other", message="Other message")
        self.api.force_authenticate(user=self.student)
        read_response = self.api.post(f"/api/notifications/{own.pk}/mark-read/")
        self.assertEqual(read_response.status_code, 200)
        own.refresh_from_db()
        self.assertIsNotNone(own.read_at)
        hidden = self.api.post(f"/api/notifications/{other.pk}/mark-read/")
        self.assertEqual(hidden.status_code, 404)
        self.api.post("/api/notifications/mark-all-read/")
        other.refresh_from_db()
        self.assertIsNone(other.read_at)


class SecureCourseUploadTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="upload-admin", email="upload-admin@example.test", password="StrongPass123!"
        )
        self.api = APIClient()
        self.api.force_authenticate(user=self.admin)

    def test_upload_rejects_image_extension_with_non_image_content(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        fake_image = SimpleUploadedFile("not-really-an-image.jpg", b"this is not an image", content_type="image/jpeg")
        response = self.api.post("/api/uploads/", {"file": fake_image}, format="multipart")
        self.assertEqual(response.status_code, 415)


class CourseCataloguePayloadTests(TestCase):
    def test_public_course_catalogue_includes_teacher_summaries(self):
        from .models import Course
        admin = User.objects.create_superuser(
            username="catalog-admin", email="catalog-admin@example.test", password="StrongPass123!"
        )
        teacher = User.objects.create_user(
            username="catalog-teacher", email="catalog-teacher@example.test",
            password="StrongPass123!", role="TEACHER", teacher_status="APPROVED", is_active=True,
            first_name="Vedic", last_name="Teacher",
        )
        course = Course.objects.create(
            title="Catalogue Course", slug="catalogue-course", published=True, created_by=admin
        )
        course.teachers.add(teacher)
        response = self.client.get("/api/courses/?published=true")
        self.assertEqual(response.status_code, 200)
        rows = response.json().get("results", response.json())
        item = next(row for row in rows if row["id"] == course.pk)
        self.assertEqual(item["teacher_details"][0]["name"], "Vedic Teacher")
