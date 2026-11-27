import uuid
from django.contrib.auth import get_user_model
from django.db.models import Q, Count, F
from django.utils import timezone
from django.conf import settings
from django.core.mail import send_mail
from django.core.files.storage import default_storage
from django.http import HttpResponse
from django.utils.text import slugify
from io import BytesIO
from pathlib import Path as FilePath
from uuid import uuid4
from datetime import timedelta, time, datetime
from decimal import Decimal
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.urls import reverse
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Q
import jwt
import json
from urllib.request import Request as URLRequest, urlopen
from urllib.error import URLError, HTTPError
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.exceptions import AuthenticationFailed
from django.contrib.auth import authenticate
from .models import *
from .serializers import *
from .permissions import IsAdmin, IsAdminOrReadOnly, IsTeacherOrAdmin
User=get_user_model()

def _notify_user(recipient, title, message):
    """Create an in-app notification without coupling the workflow to email."""
    if recipient is not None:
        Notification.objects.create(recipient=recipient, title=str(title)[:180], message=str(message))


class EmailTokenObtainPairView(TokenObtainPairView):
    """Issue JWTs using the user's email address, even when their username differs."""
    def post(self, request, *args, **kwargs):
        email = str(request.data.get("email") or request.data.get("username") or "").strip()
        password = request.data.get("password") or ""
        if not email or not password:
            raise AuthenticationFailed("Email and password are required.")
        matches = User.objects.filter(email__iexact=email)
        if matches.count() != 1:
            raise AuthenticationFailed("Invalid email or password, or your email has not been verified.")
        candidate = matches.first()
        # Check the password before activation/approval checks. Django's default
        # authenticate() rejects inactive accounts, which would hide the more
        # useful teacher-pending approval message.
        if not candidate.check_password(password):
            raise AuthenticationFailed("Invalid email or password.")
        user = candidate
        if user.role == "TEACHER" and user.teacher_status == "PENDING":
            raise AuthenticationFailed("Your teacher application is waiting for administrator approval. Email verification is not required.")
        if user.role == "TEACHER" and user.teacher_status == "REJECTED":
            raise AuthenticationFailed("Your teacher application was not approved. Please contact the academy.")
        if not user.is_active:
            if user.role == "STUDENT":
                raise AuthenticationFailed("Please verify your email before signing in.")
            raise AuthenticationFailed("This account is inactive. Please contact the academy administrator.")
        if user.role == "ADMIN" and not user.is_superuser:
            raise AuthenticationFailed("Administrator access is restricted to superuser accounts.")
        refresh = RefreshToken.for_user(user)
        return Response({"refresh": str(refresh), "access": str(refresh.access_token)})

class RegisterView(generics.GenericAPIView):
    serializer_class=RegisterSerializer
    permission_classes=[AllowAny]
    def post(self,request):
        s=self.get_serializer(data=request.data); s.is_valid(raise_exception=True); u=s.save()
        if u.role == "STUDENT":
            verification=EmailVerification.objects.create(user=u,expires_at=timezone.now()+timedelta(hours=24))
            verify_url=f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={verification.token}"
            send_mail(
                subject="Verify your Star Vedic Academy email",
                message=f"Hello {u.first_name},\n\nVerify your email by opening this link: {verify_url}\nThis link expires in 24 hours.",
                from_email=settings.DEFAULT_FROM_EMAIL, recipient_list=[u.email], fail_silently=False,
            )
            message = "Student registration successful. Please verify your email before signing in."
            verification_required = True
        else:
            message = "Teacher application submitted successfully. Email verification is not required. Your account will be available after administrator approval."
            verification_required = False
        return Response({"id":u.id,"username":u.username,"email":u.email,"role":u.role,
            "teacherStatus":u.teacher_status,"emailVerificationRequired":verification_required,
            "message":message},status=201)


class VerifyEmailView(generics.GenericAPIView):
    permission_classes=[AllowAny]
    def post(self,request):
        token=request.data.get("token")
        try: verification=EmailVerification.objects.select_related("user").get(token=token)
        except (EmailVerification.DoesNotExist,ValueError,TypeError): return Response({"detail":"Invalid verification link."},status=400)
        if verification.user.role != "STUDENT": return Response({"detail":"Only student accounts use email verification."},status=400)
        if verification.verified_at: return Response({"detail":"Email is already verified."})
        if verification.expires_at <= timezone.now(): return Response({"detail":"Verification link expired. Please request a new one."},status=400)
        verification.verified_at=timezone.now(); verification.save(update_fields=["verified_at"])
        user=verification.user
        if user.role=="STUDENT": user.is_active=True
        user.save(update_fields=["is_active"])
        return Response({"detail":"Email verified successfully. You can now log in."})

class ResendVerificationView(generics.GenericAPIView):
    permission_classes=[AllowAny]
    def post(self,request):
        email=str(request.data.get("email","")).strip().lower()
        user=User.objects.filter(email__iexact=email).first()
        if not user or user.role != "STUDENT": return Response({"detail":"If an eligible student account exists, a verification email has been sent."})
        if user.is_active: return Response({"detail":"Account is already active."})
        verification,created=EmailVerification.objects.get_or_create(user=user,defaults={"expires_at":timezone.now()+timedelta(hours=24)})
        verification.token=uuid4(); verification.created_at=timezone.now(); verification.expires_at=timezone.now()+timedelta(hours=24); verification.verified_at=None; verification.save()
        verify_url=f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={verification.token}"
        send_mail("Verify your Star Vedic Academy email",f"Verify your email: {verify_url}",settings.DEFAULT_FROM_EMAIL,[user.email],fail_silently=False)
        return Response({"detail":"Verification email sent."})

class PasswordResetRequestView(generics.GenericAPIView):
    permission_classes = [AllowAny]

    def post(self, request):
        email = str(request.data.get("email") or "").strip().lower()
        user = User.objects.filter(email__iexact=email, is_active=True, role="STUDENT").first()
        # Always return the same message to avoid disclosing registered email addresses.
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = PasswordResetTokenGenerator().make_token(user)
            reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password-confirm?uid={uid}&token={token}"
            send_mail(
                "Reset your Star Vedic Academy password",
                f"Use this link to reset your password: {reset_url}\nIf you did not request this, ignore this email.",
                settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False,
            )
        return Response({"detail": "If an active account exists for this email, a password reset link has been sent."})


class PasswordResetConfirmView(generics.GenericAPIView):
    permission_classes = [AllowAny]

    def post(self, request):
        uid = request.data.get("uid")
        token = request.data.get("token")
        password = request.data.get("new_password")
        if not uid or not token or not password:
            return Response({"detail": "uid, token and new_password are required."}, status=400)
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id, is_active=True, role="STUDENT")
        except Exception:
            return Response({"detail": "This password reset link is invalid or expired."}, status=400)
        if not PasswordResetTokenGenerator().check_token(user, token):
            return Response({"detail": "This password reset link is invalid or expired."}, status=400)
        try:
            validate_password(password, user=user)
        except Exception as exc:
            return Response({"detail": list(getattr(exc, "messages", [str(exc)]))}, status=400)
        user.set_password(password)
        user.save(update_fields=["password"])
        return Response({"detail": "Your password has been reset. You can now sign in."})


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class=UserSerializer
    permission_classes=[IsAuthenticated]
    def get_object(self): return self.request.user
    def update(self,request,*args,**kwargs):
        allowed={"first_name","last_name","phone","avatar","profile"}
        for k,v in request.data.items():
            if k in allowed: setattr(request.user,k,v)
        request.user.save()
        return Response(self.get_serializer(request.user).data)

class RoleScopedViewSet(viewsets.ModelViewSet):
    def admin_or_readonly(self):
        return [IsAdminOrReadOnly()]
    def perform_create(self,serializer):
        if hasattr(serializer.Meta.model,"created_by"): serializer.save(created_by=self.request.user)
        else: serializer.save()

class CategoryViewSet(RoleScopedViewSet):
    queryset=Category.objects.all().order_by("name"); serializer_class=CategorySerializer
    filterset_fields=["active"]
    search_fields=["name","description"]
    permission_classes=[IsAuthenticated]
    def get_permissions(self): return self.admin_or_readonly()
class CourseViewSet(RoleScopedViewSet):
    # Archived courses are retained for historical relationships but are not
    # exposed in active admin, teacher, student or public catalogues.
    queryset = Course.objects.all().prefetch_related("teachers").order_by("-created_at")
    serializer_class = CourseSerializer
    filterset_fields = ["published", "featured", "category"]
    search_fields = ["title", "description", "short_description"]
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        # Course reads are intentionally public: the marketing homepage and
        # course catalogue must work before a visitor signs in. Anonymous users
        # can see published courses only; writes remain admin-only below.
        if not user.is_authenticated:
            return qs.filter(published=True)
        if getattr(user, "role", None) == "ADMIN":
            # Archived records are hidden from the normal course manager but
            # remain retrievable by admins with ?archived=true for recovery.
            if self.request.query_params.get("archived", "").lower() == "true":
                return qs.filter(archived=True)
            return qs.filter(archived=False)
        if getattr(user, "role", None) == "TEACHER":
            # Teachers can view only courses explicitly assigned to them, including
            # unpublished courses that are already being taught in assigned batches.
            return qs.filter(archived=False).filter(Q(teachers=user) | Q(batches__teachers=user)).distinct()
        return qs.filter(archived=False, published=True)

    @action(detail=True, methods=["post"], permission_classes=[IsAdmin])
    def restore(self, request, pk=None):
        """Restore an archived course as an unpublished draft."""
        course = get_object_or_404(Course, pk=pk, archived=True)
        course.archived = False
        course.published = False
        course.save(update_fields=["archived", "published", "updated_at"])
        return Response(self.get_serializer(course).data)

    def get_permissions(self):
        if getattr(self, "action", None) == "export_students":
            return [IsAdmin()]
        return self.admin_or_readonly()

    @staticmethod
    def _validate_course_teachers(teachers):
        invalid = [teacher.pk for teacher in teachers if
                   teacher.role != "TEACHER" or teacher.teacher_status != "APPROVED" or not teacher.is_active]
        if invalid:
            raise ValidationError({"teachers": "Only active, approved teacher accounts can be assigned."})

    def perform_create(self, serializer):
        teachers = list(serializer.validated_data.get("teachers", []))
        self._validate_course_teachers(teachers)
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        if "teachers" in serializer.validated_data:
            self._validate_course_teachers(list(serializer.validated_data["teachers"]))
        serializer.save()

    def perform_destroy(self, instance):
        """Archive instead of physically deleting a course with business history."""
        instance.archived = True
        instance.published = False
        instance.save(update_fields=["archived", "published", "updated_at"])

    @action(detail=True, methods=["get"], permission_classes=[IsAdmin])
    def export_students(self, request, pk=None):
        """Download a real .xlsx workbook of course purchases/enrolments and batch teachers."""
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
        course = self.get_object()
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Course Students"
        headers = ["Course", "Student", "Email", "Phone", "Student ID", "Enrollment Status", "Enrollment Date", "Batch", "Batch Start", "Batch Status", "Teachers"]
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="123D2D")
            cell.alignment = Alignment(vertical="center")
        enrollments = Enrollment.objects.filter(course=course).select_related("student", "batch").prefetch_related("batch__teachers")
        for enrollment in enrollments.iterator():
            student = enrollment.student
            batch = enrollment.batch
            teachers = ", ".join(
                (teacher.get_full_name().strip() or teacher.username)
                for teacher in (batch.teachers.all() if batch else course.teachers.all())
            )
            sheet.append([
                course.title, student.get_full_name().strip() or student.username, student.email,
                student.phone, student.pk, enrollment.status, enrollment.enrolled_at.strftime("%d/%m/%Y %I:%M %p"),
                batch.name if batch else "", batch.start_date.strftime("%d/%m/%Y") if batch and batch.start_date else "",
                batch.status if batch else "", teachers,
            ])
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            width = min(max(max(len(str(cell.value or "")) for cell in column) + 2, 12), 42)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = width
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        filename = f"{slugify(course.title) or 'course'}-students-{timezone.localdate().isoformat()}.xlsx"
        response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response
def ensure_batch_meeting_room(batch, actor=None):
    """Ensure a reusable application room exists for this batch; LiveKit creates a daily media room."""
    teacher = batch.teachers.filter(is_active=True, teacher_status="APPROVED").order_by("id").first()
    host = teacher or actor
    if host is None or getattr(host, "role", None) not in ("ADMIN", "TEACHER"):
        host = User.objects.filter(role="ADMIN", is_active=True).order_by("id").first()
    if host is None:
        return None
    room = MeetingRoom.objects.filter(batch=batch).order_by("-created_at").first()
    if room:
        changed = []
        if teacher and room.host_id != teacher.pk:
            room.host = teacher
            changed.append("host")
        if changed:
            room.save(update_fields=changed)
        return room
    return MeetingRoom.objects.create(batch=batch, title=f"{batch.name} Live Classroom", host=host)


class BatchViewSet(RoleScopedViewSet):
    queryset = Batch.objects.select_related("course").prefetch_related("teachers", "students").order_by("start_date", "start_time", "id")
    serializer_class = BatchSerializer
    permission_classes = [IsAuthenticated]
    filterset_fields = ["course", "status"]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN": qs = self.queryset
        elif user.role == "TEACHER": qs = self.queryset.filter(teachers=user)
        else: qs = self.queryset.filter(
            Q(students=user) | Q(enrollments__student=user, enrollments__status__in=["ACTIVE", "COMPLETED"])
        ).distinct()
        course_id = self.request.query_params.get("course")
        status_value = self.request.query_params.get("status")
        if course_id: qs = qs.filter(course_id=course_id)
        if status_value: qs = qs.filter(status=status_value.upper())
        return qs

    @action(detail=False, methods=["get"], url_path="available", permission_classes=[IsAuthenticated])
    def available(self, request):
        """Return purchasable batches for a published course to authenticated students."""
        if getattr(request.user, "role", None) != "STUDENT":
            raise PermissionDenied("Only student accounts can view batches available for enrollment.")
        course_id = request.query_params.get("course")
        if not course_id or not str(course_id).isdigit():
            raise ValidationError({"course": "A valid course ID is required."})
        course = get_object_or_404(Course, pk=course_id, published=True)
        today = timezone.localdate()
        batches = (
            Batch.objects.filter(course=course, status__in=["UPCOMING", "ACTIVE"])
            .filter(Q(end_date__isnull=True) | Q(end_date__gte=today))
            .filter(Q(start_date__gte=today) | Q(status="ACTIVE"))
            .annotate(
                member_count=Count("students", distinct=True),
                active_enrollment_count=Count(
                    "enrollments",
                    filter=Q(enrollments__status="ACTIVE"),
                    distinct=True,
                ),
            )
            .order_by("start_date", "start_time", "id")
        )
        serialized = BatchSerializer(batches, many=True).data
        available = []
        for item, batch in zip(serialized, batches):
            # Membership and enrollment records are both maintained by admin
            # assignment/payment flows. max() avoids double-counting the same
            # students while tolerating older records that only have one link.
            enrolled_count = max(batch.member_count, batch.active_enrollment_count)
            seats_remaining = max(0, batch.capacity - enrolled_count)
            if seats_remaining <= 0:
                continue
            item["enrolled_count"] = enrolled_count
            item["seats_remaining"] = seats_remaining
            available.append(item)
        return Response(available)

    def get_permissions(self):
        if getattr(self, "action", None) == "available":
            return [IsAuthenticated()]
        return self.admin_or_readonly()

    def _validate_teachers(self, teachers, course):
        invalid = [teacher.pk for teacher in teachers if
            teacher.role != "TEACHER" or teacher.teacher_status != "APPROVED" or not teacher.is_active]
        if invalid:
            raise ValidationError({"teachers": "Only active, approved teacher accounts can be assigned."})
        not_on_course = [teacher.pk for teacher in teachers if not course.teachers.filter(pk=teacher.pk).exists()]
        if not_on_course:
            raise ValidationError({"teachers": "Only teachers assigned to the selected course can be assigned to its batches. Assign the teacher to the course first."})

    def _sync_enrollments(self, batch, students):
        selected_ids = {student.pk for student in students}
        for student in students:
            enrollment, created = Enrollment.objects.get_or_create(
                student=student, course=batch.course,
                defaults={"batch": batch, "status": "ACTIVE", "metadata": {"grant_type": "admin_batch_assignment"}},
            )
            changed_batch = enrollment.batch_id != batch.pk
            reactivated = enrollment.status in ("CANCELLED", "REFUNDED", "PENDING")
            if enrollment.batch_id and changed_batch:
                old_batch = Batch.objects.filter(pk=enrollment.batch_id).first()
                if old_batch:
                    old_batch.students.remove(student)
            if changed_batch or reactivated:
                enrollment.batch = batch
                enrollment.status = "ACTIVE"
                enrollment.save(update_fields=["batch", "status"])
            if created or changed_batch or reactivated:
                _notify_user(student, "Batch assigned", f"You have been enrolled in {batch.course.title}, batch {batch.name}. Open My Courses to see your class schedule.")
        Enrollment.objects.filter(batch=batch).exclude(student_id__in=selected_ids).update(batch=None)

    def perform_create(self, serializer):
        students = list(serializer.validated_data.get("students", []))
        capacity = serializer.validated_data.get("capacity", 30)
        if len(students) > capacity or any(student.role != "STUDENT" or not student.is_active for student in students):
            raise ValidationError({"students": "The selected students exceed capacity or include an inactive/non-student account."})
        course = serializer.validated_data.get("course")
        self._validate_teachers(list(serializer.validated_data.get("teachers", [])), course)
        batch = serializer.save()
        self._sync_enrollments(batch, students)
        ensure_batch_meeting_room(batch, self.request.user)

    def perform_update(self, serializer):
        current = serializer.instance
        students = list(serializer.validated_data.get("students", current.students.all()))
        capacity = serializer.validated_data.get("capacity", current.capacity)
        if len(students) > capacity or any(student.role != "STUDENT" or not student.is_active for student in students):
            raise ValidationError({"students": "The selected students exceed capacity or include an inactive/non-student account."})
        course = serializer.validated_data.get("course", current.course)
        teachers = list(serializer.validated_data.get("teachers", current.teachers.all()))
        if "teachers" in serializer.validated_data or course.pk != current.course_id:
            self._validate_teachers(teachers, course)
        batch = serializer.save()
        if "students" in serializer.validated_data or "capacity" in serializer.validated_data:
            self._sync_enrollments(batch, students)
        ensure_batch_meeting_room(batch, self.request.user)


class EnrollmentViewSet(viewsets.ModelViewSet):
    queryset=Enrollment.objects.select_related("student","course","batch")
    serializer_class=EnrollmentSerializer
    permission_classes=[IsAuthenticated]

    def get_queryset(self):
        u=self.request.user
        qs = self.queryset if u.role == "ADMIN" else self.queryset.filter(student=u)
        course_id = self.request.query_params.get("course")
        if course_id:
            qs = qs.filter(course_id=course_id)
        student_id = self.request.query_params.get("student")
        if student_id and u.role == "ADMIN":
            qs = qs.filter(student_id=student_id)
        batch_id = self.request.query_params.get("batch")
        if batch_id:
            qs = qs.filter(batch_id=batch_id)
        enrollment_status = self.request.query_params.get("status")
        if enrollment_status:
            qs = qs.filter(status=enrollment_status.upper())
        return qs

    def create(self, request, *args, **kwargs):
        return Response(
            {"detail": "Use enroll-free, verified Razorpay checkout, or admin-grant to create course access."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT", "DELETE"):
            return [IsAdmin()]
        return [IsAuthenticated()]

    @action(detail=False, methods=["post"], url_path="admin-grant", permission_classes=[IsAdmin])
    def admin_grant(self, request):
        student_id = request.data.get("student")
        course_id = request.data.get("course")
        batch_id = request.data.get("batch")
        student = get_object_or_404(User, pk=student_id, role="STUDENT", is_active=True)
        course = get_object_or_404(Course, pk=course_id)
        batch = get_object_or_404(Batch, pk=batch_id, course=course) if batch_id else None
        if batch and batch.students.count() >= batch.capacity and not batch.students.filter(pk=student.pk).exists():
            return Response({"detail": "This batch is full."}, status=400)
        enrollment, created = Enrollment.objects.get_or_create(
            student=student, course=course,
            defaults={"batch": batch, "status": "ACTIVE", "metadata": {"granted_by": request.user.pk, "grant_type": "admin"}},
        )
        if not created:
            previous_batch_id = enrollment.batch_id
            if batch and previous_batch_id and previous_batch_id != batch.pk:
                previous_batch = Batch.objects.filter(pk=previous_batch_id).first()
                if previous_batch:
                    previous_batch.students.remove(student)
            enrollment.status = "ACTIVE"
            if batch:
                enrollment.batch = batch
            enrollment.save(update_fields=["status", "batch"])
        if batch:
            batch.students.add(student)
        if created:
            batch_label = f" Batch: {batch.name}." if batch else ""
            _notify_user(student, "Course access granted", f"You have been enrolled in {course.title}.{batch_label} Open My Courses to view your learning schedule.")
        return Response(self.get_serializer(enrollment).data, status=201 if created else 200)

    @action(detail=False, methods=["get"], url_path="my-courses")
    def my_courses(self, request):
        if request.user.role != "STUDENT":
            raise PermissionDenied("Only students can view their enrolled courses.")
        qs = self.get_queryset().filter(status__in=["ACTIVE", "COMPLETED"])
        result = []
        for enrollment in qs:
            item = CourseSerializer(enrollment.course, context=self.get_serializer_context()).data
            item.update({
                "accessType": "paid" if enrollment.metadata.get("payment_id") else "enrollment",
                "accessStatus": enrollment.status.lower(),
                "enrollmentId": enrollment.id,
                "studentCourseId": None,
                "batchId": enrollment.batch_id,
                "batch": BatchSerializer(enrollment.batch).data if enrollment.batch_id else None,
                "enrolledAt": enrollment.enrolled_at,
            })
            result.append(item)
        return Response(result)

    @action(detail=False, methods=["post"], url_path="enroll-free")
    def enroll_free(self, request):
        if request.user.role != "STUDENT":
            raise PermissionDenied("Only students can enroll.")
        course_id = request.data.get("course_id")
        batch_id = request.data.get("batch_id")
        course = get_object_or_404(Course, pk=course_id, published=True)
        effective_price = course.discount_price if course.discount_price is not None else course.price
        if effective_price and effective_price > 0:
            return Response({"detail": "This course requires payment."}, status=400)
        with transaction.atomic():
            batch = None
            if batch_id:
                batch = get_object_or_404(Batch.objects.select_for_update(), pk=batch_id, course=course)
                if batch.status not in ["UPCOMING", "ACTIVE"]:
                    return Response({"detail": "This batch is not accepting enrollments."}, status=400)
                if batch.students.count() >= batch.capacity and not batch.students.filter(pk=request.user.pk).exists():
                    return Response({"detail": "This batch is full."}, status=400)
            enrollment, created = Enrollment.objects.get_or_create(
                student=request.user, course=course,
                defaults={"batch": batch, "status": "ACTIVE", "metadata": {"grant_type": "free"}},
            )
            newly_activated = created or enrollment.status in ["CANCELLED", "REFUNDED", "PENDING"]
            if not created and (enrollment.status in ["CANCELLED", "REFUNDED"] or (batch and enrollment.batch_id != batch.pk)):
                previous_batch_id = enrollment.batch_id
                if batch and previous_batch_id and previous_batch_id != batch.pk:
                    previous_batch = Batch.objects.filter(pk=previous_batch_id).first()
                    if previous_batch:
                        previous_batch.students.remove(request.user)
                enrollment.status = "ACTIVE"
                enrollment.batch = batch
                enrollment.metadata = {**(enrollment.metadata or {}), "grant_type": "free"}
                enrollment.save(update_fields=["status", "batch", "metadata"])
            if batch:
                batch.students.add(request.user)
            if newly_activated:
                batch_label = f" Batch: {batch.name}." if batch else ""
                _notify_user(request.user, "Enrollment successful", f"You are enrolled in {course.title}.{batch_label} Your course is now available in My Courses.")
        return Response(EnrollmentSerializer(enrollment).data, status=201 if created else 200)
class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """Payment records are read-only to clients; checkout state is server-authoritative."""
    queryset = Payment.objects.select_related("student", "course", "enrollment").all().order_by("-created_at")
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return self.queryset if self.request.user.role == "ADMIN" else self.queryset.filter(student=self.request.user)

    @action(detail=False, methods=["post"], url_path="create-order")
    def create_order(self, request):
        if request.user.role != "STUDENT":
            raise PermissionDenied("Only student accounts can purchase courses.")
        if not request.data.get("termsAccepted"):
            return Response({"detail": "Please accept the terms before payment."}, status=400)
        raw_ids = request.data.get("courseIds") or [request.data.get("courseId")]
        if not isinstance(raw_ids, list):
            return Response({"detail": "courseIds must be a list."}, status=400)
        course_ids = list(dict.fromkeys([str(value) for value in raw_ids if value]))
        if not course_ids:
            return Response({"detail": "Select at least one course."}, status=400)
        if any(not value.isdigit() for value in course_ids):
            return Response({"detail": "One or more course identifiers are invalid."}, status=400)
        courses = list(Course.objects.filter(pk__in=course_ids, published=True))
        if len(courses) != len(course_ids):
            return Response({"detail": "One or more selected courses are unavailable."}, status=400)
        batch_ids = request.data.get("batchIds") or {}
        if not isinstance(batch_ids, dict):
            batch_ids = {course_ids[0]: request.data.get("batchId")}
        amount = 0
        selected = {}
        for course in courses:
            existing = Enrollment.objects.filter(student=request.user, course=course, status__in=["ACTIVE", "COMPLETED"]).exists()
            if existing:
                return Response({"detail": f"You already have access to {course.title}."}, status=400)
            batch_id = batch_ids.get(str(course.pk)) or batch_ids.get(course.pk)
            if not batch_id:
                return Response({"detail": f"Choose a batch for {course.title}."}, status=400)
            if not str(batch_id).isdigit():
                return Response({"detail": f"The selected batch for {course.title} is invalid."}, status=400)
            batch = Batch.objects.filter(pk=batch_id, course=course, status__in=["UPCOMING", "ACTIVE"]).first()
            if not batch:
                return Response({"detail": f"The selected batch for {course.title} is unavailable."}, status=400)
            if batch.students.count() >= batch.capacity and not batch.students.filter(pk=request.user.pk).exists():
                return Response({"detail": f"The selected batch for {course.title} is full."}, status=400)
            selected[str(course.pk)] = batch.pk
            price = course.discount_price if course.discount_price is not None else course.price
            amount += int((price * 100).quantize(Decimal("1")))
        if amount <= 0:
            return Response({"detail": "Use free enrollment for zero-priced courses."}, status=400)
        key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        if not key_id or not key_secret:
            return Response({"detail": "Online payments are not configured. Please contact the academy."}, status=503)
        try:
            import razorpay
            client = razorpay.Client(auth=(key_id, key_secret))
            order = client.order.create({
                "amount": amount,
                "currency": "INR",
                "receipt": f"sv-{request.user.pk}-{uuid.uuid4().hex[:18]}",
                "notes": {"student_id": str(request.user.pk), "course_ids": ",".join(course_ids)},
            })
        except Exception:
            return Response({"detail": "The payment provider could not create an order. Please retry."}, status=502)
        payment = Payment.objects.create(
            student=request.user, course=courses[0], amount=Decimal(amount) / Decimal("100"),
            currency="INR", status="CREATED", provider_order_id=order["id"],
            metadata={"course_ids": course_ids, "batch_ids": selected, "razorpay_order": order},
        )
        return Response({
            "id": order["id"], "order_id": order["id"], "orderId": order["id"], "amount": amount, "currency": "INR",
            "key": key_id, "payment_record_id": payment.pk,
            "name": "Star Vedic Academy", "description": "Course enrollment",
        }, status=201)

    @action(detail=False, methods=["post"], url_path="verify")
    def verify(self, request):
        if request.user.role != "STUDENT":
            raise PermissionDenied("Only student accounts can verify course payments.")
        order_id = str(request.data.get("razorpay_order_id") or "")
        payment_id = str(request.data.get("razorpay_payment_id") or "")
        signature = str(request.data.get("razorpay_signature") or "")
        if not all([order_id, payment_id, signature]):
            return Response({"detail": "Payment order, payment ID and signature are required."}, status=400)
        record = Payment.objects.filter(provider_order_id=order_id, student=request.user).first()
        if not record:
            return Response({"detail": "Payment order not found."}, status=404)
        if record.status == "PAID":
            return Response({"success": True, "detail": "Payment was already verified."})
        key_id = getattr(settings, "RAZORPAY_KEY_ID", "")
        key_secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
        if not key_id or not key_secret:
            return Response({"detail": "Online payments are not configured."}, status=503)
        try:
            import razorpay
            client = razorpay.Client(auth=(key_id, key_secret))
            client.utility.verify_payment_signature({
                "razorpay_order_id": order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            })
            provider_payment = client.payment.fetch(payment_id)
            expected_amount = int((record.amount * Decimal("100")).quantize(Decimal("1")))
            if (
                str(provider_payment.get("order_id")) != order_id
                or provider_payment.get("status") != "captured"
                or int(provider_payment.get("amount") or 0) != expected_amount
                or str(provider_payment.get("currency") or "").upper() != record.currency
            ):
                return Response({"detail": "The provider has not confirmed a captured payment for the expected amount and currency."}, status=400)
        except Exception:
            return Response({"detail": "Payment signature verification failed."}, status=400)
        with transaction.atomic():
            record = Payment.objects.select_for_update().get(pk=record.pk)
            if record.status == "PAID":
                return Response({"success": True, "detail": "Payment was already verified."})
            metadata = record.metadata or {}
            course_ids = metadata.get("course_ids") or [record.course_id]
            batch_ids = metadata.get("batch_ids") or {}
            checkout_items = []
            # Lock and validate every selected batch before granting any course access.
            for course_id in course_ids:
                course = get_object_or_404(Course, pk=course_id, published=True)
                batch_id = batch_ids.get(str(course_id))
                batch = None
                if batch_id:
                    batch = get_object_or_404(Batch.objects.select_for_update(), pk=batch_id, course=course)
                    if batch.status not in ("UPCOMING", "ACTIVE"):
                        raise ValidationError({"batch": f"The selected batch for {course.title} is no longer accepting enrollments."})
                    if batch.students.count() >= batch.capacity and not batch.students.filter(pk=request.user.pk).exists():
                        raise ValidationError({"batch": f"The selected batch for {course.title} is now full. Contact the academy."})
                checkout_items.append((course, batch))
            enrollments = []
            for course, batch in checkout_items:
                enrollment, _ = Enrollment.objects.get_or_create(
                    student=request.user, course=course,
                    defaults={"batch": batch, "status": "ACTIVE", "metadata": {"payment_order_id": order_id}},
                )
                if enrollment.status in ("CANCELLED", "REFUNDED", "PENDING"):
                    enrollment.status = "ACTIVE"
                    enrollment.batch = batch
                    enrollment.metadata = {**(enrollment.metadata or {}), "payment_order_id": order_id}
                    enrollment.save(update_fields=["status", "batch", "metadata"])
                if batch:
                    batch.students.add(request.user)
                _notify_user(request.user, "Payment successful — course enrolled", f"Your payment is confirmed and {course.title} is now available in My Courses." + (f" Batch: {batch.name}." if batch else ""))
                enrollments.append(enrollment.pk)
            record.status = "PAID"
            record.provider_payment_id = payment_id
            record.metadata = {**metadata, "verified_enrollment_ids": enrollments}
            record.save(update_fields=["status", "provider_payment_id", "metadata"])
        return Response({"success": True, "detail": "Payment verified and course access granted.", "enrollment_ids": enrollments})

class BatchSessionViewSet(viewsets.ModelViewSet):
    queryset = BatchSession.objects.select_related("batch", "teacher")
    serializer_class = BatchSessionSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.request.method in ("POST", "PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]
    @staticmethod
    def _minutes(value):
        return value.hour * 60 + value.minute

    def _validate_schedule(self, batch, session_date, start_time, end_time, teacher=None, exclude_id=None):
        start = self._minutes(start_time)
        end = self._minutes(end_time) if end_time else start + batch.duration_minutes
        if end <= start:
            raise ValidationError({"end_time": "Session end time must be after its start time."})
        conflicts = BatchSession.objects.filter(session_date=session_date).exclude(pk=exclude_id)
        if conflicts.filter(batch=batch).exists():
            raise ValidationError({"session_date": "This batch already has a session on the selected date."})
        assigned_teachers = [teacher] if teacher else list(batch.teachers.all())
        if assigned_teachers:
            conflicts = conflicts.filter(
                Q(teacher__in=assigned_teachers)
                | Q(teacher__isnull=True, batch__teachers__in=assigned_teachers)
            ).distinct()
            for existing in conflicts.select_related("batch"):
                existing_start = self._minutes(existing.start_time)
                existing_end = self._minutes(existing.end_time) if existing.end_time else existing_start + existing.batch.duration_minutes
                if start < existing_end + 5 and existing_start < end + 5:
                    raise ValidationError({"start_time": "An assigned teacher must have at least a five-minute gap between classes."})

    def perform_create(self, serializer):
        batch = serializer.validated_data["batch"]
        teacher = serializer.validated_data.get("teacher")
        if self.request.user.role == "TEACHER":
            if not batch.teachers.filter(pk=self.request.user.pk).exists():
                raise PermissionDenied("You are not assigned to this batch.")
            if teacher and teacher.pk != self.request.user.pk:
                raise PermissionDenied("Teachers can schedule only their own classes.")
            teacher = teacher or self.request.user
        if teacher and (teacher.role != "TEACHER" or teacher.teacher_status != "APPROVED" or not batch.teachers.filter(pk=teacher.pk).exists()):
            raise ValidationError({"teacher": "Select an approved teacher assigned to this batch."})
        self._validate_schedule(batch, serializer.validated_data["session_date"], serializer.validated_data["start_time"], serializer.validated_data.get("end_time"), teacher=teacher)
        session = serializer.save(teacher=teacher)
        recipients = User.objects.filter(
            Q(enrollments__batch=batch, enrollments__status__in=["ACTIVE", "COMPLETED"]) | Q(student_batches=batch),
            role="STUDENT", is_active=True,
        ).distinct()
        for student in recipients:
            _notify_user(student, "New class scheduled", f"A class for {batch.name} is scheduled on {session.session_date.strftime('%d/%m/%Y')} at {session.start_time.strftime('%I:%M %p')}.")

    def perform_update(self, serializer):
        batch = serializer.validated_data.get("batch", serializer.instance.batch)
        teacher = serializer.validated_data.get("teacher", serializer.instance.teacher)
        if self.request.user.role == "TEACHER":
            if not batch.teachers.filter(pk=self.request.user.pk).exists():
                raise PermissionDenied("You are not assigned to this batch.")
            if teacher and teacher.pk != self.request.user.pk:
                raise PermissionDenied("Teachers can schedule only their own classes.")
            teacher = teacher or self.request.user
        if teacher and (teacher.role != "TEACHER" or teacher.teacher_status != "APPROVED" or not batch.teachers.filter(pk=teacher.pk).exists()):
            raise ValidationError({"teacher": "Select an approved teacher assigned to this batch."})
        self._validate_schedule(
            batch,
            serializer.validated_data.get("session_date", serializer.instance.session_date),
            serializer.validated_data.get("start_time", serializer.instance.start_time),
            serializer.validated_data.get("end_time", serializer.instance.end_time),
            teacher=teacher,
            exclude_id=serializer.instance.pk,
        )
        serializer.save(teacher=teacher)

    def get_queryset(self):
        u=self.request.user
        qs = self.queryset if u.role=="ADMIN" else (
            self.queryset.filter(Q(teacher=u) | Q(teacher__isnull=True, batch__teachers=u)).distinct()
            if u.role=="TEACHER" else self.queryset.filter(
                Q(batch__students=u) | Q(batch__enrollments__student=u, batch__enrollments__status__in=["ACTIVE", "COMPLETED"])
            ).distinct()
        )
        batch_id = self.request.query_params.get("batch")
        session_date = self.request.query_params.get("session_date") or self.request.query_params.get("date")
        teacher_id = self.request.query_params.get("teacher")
        if batch_id: qs = qs.filter(batch_id=batch_id)
        if session_date: qs = qs.filter(session_date=session_date)
        if teacher_id and u.role == "ADMIN":
            qs = qs.filter(Q(teacher_id=teacher_id) | Q(teacher__isnull=True, batch__teachers__id=teacher_id)).distinct()
        return qs
class AttendanceViewSet(viewsets.ModelViewSet):
    queryset=Attendance.objects.select_related("session","student"); serializer_class=AttendanceSerializer; permission_classes=[IsAuthenticated]
    def get_permissions(self):
        if self.request.method in ("POST", "PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]
    def get_queryset(self):
        u=self.request.user
        qs = self.queryset if u.role=="ADMIN" else (
            self.queryset.filter(Q(session__teacher=u) | Q(session__teacher__isnull=True, session__batch__teachers=u)).distinct()
            if u.role=="TEACHER" else self.queryset.filter(student=u)
        )
        batch_id = self.request.query_params.get("batch")
        session_date = self.request.query_params.get("date")
        if batch_id: qs = qs.filter(session__batch_id=batch_id)
        if session_date: qs = qs.filter(session__session_date=session_date)
        return qs.order_by("-session__session_date", "-id")

    def create(self, request, *args, **kwargs):
        payload = request.data.copy()
        batch_id = payload.pop("batch", None)
        session_date = payload.pop("date", None)
        if request.user.role == "STUDENT":
            raise PermissionDenied("Students cannot mark attendance.")
        if batch_id and session_date and not payload.get("session"):
            batch = get_object_or_404(Batch, pk=batch_id)
            if request.user.role == "TEACHER" and not batch.teachers.filter(pk=request.user.pk).exists():
                raise PermissionDenied("You are not assigned to this batch.")
            start_time = batch.start_time or time(9, 0)
            start_minutes = start_time.hour * 60 + start_time.minute
            end_minutes = start_minutes + batch.duration_minutes
            end_time = time((end_minutes // 60) % 24, end_minutes % 60)
            session_teacher = request.user if request.user.role == "TEACHER" else None
            session, _ = BatchSession.objects.get_or_create(
                batch=batch,
                session_date=session_date,
                defaults={"start_time": start_time, "end_time": end_time, "teacher": session_teacher},
            )
            if session_teacher and session.teacher_id is None:
                session.teacher = session_teacher
                session.save(update_fields=["teacher"])
            payload["session"] = session.pk
        payload.pop("marked_by", None)
        # Reuse an existing row as the serializer instance so DRF's generated
        # uniqueness validator does not reject an intentional attendance upsert.
        existing_attendance = None
        if payload.get("session") and payload.get("student"):
            existing_attendance = Attendance.objects.filter(
                session_id=payload.get("session"),
                student_id=payload.get("student"),
            ).first()
        serializer = self.get_serializer(instance=existing_attendance, data=payload)
        serializer.is_valid(raise_exception=True)
        session = serializer.validated_data["session"]
        student = serializer.validated_data["student"]
        if request.user.role == "TEACHER" and (
            not session.batch.teachers.filter(pk=request.user.pk).exists()
            or (session.teacher_id and session.teacher_id != request.user.pk)
        ):
            raise PermissionDenied("You are not assigned to this class.")
        if not session.batch.students.filter(pk=student.pk).exists() and not Enrollment.objects.filter(
            student=student, batch=session.batch, status__in=["ACTIVE", "COMPLETED"]
        ).exists():
            raise ValidationError({"student": "This student is not enrolled in the selected batch."})
        requested_status = serializer.validated_data.get("status", "PRESENT")
        previous_status = existing_attendance.status if existing_attendance else None
        attendance, created = Attendance.objects.update_or_create(
            session=session, student=student,
            defaults={
                "status": requested_status,
                "notes": serializer.validated_data.get("notes", ""),
                "marked_by": request.user,
            },
        )
        if created or previous_status != requested_status:
            label = dict(Attendance.STATUS).get(requested_status, requested_status.title())
            _notify_user(student, "Attendance updated", f"Your attendance for {session.batch.name} on {session.session_date.strftime('%d/%m/%Y')} was marked {label}.")
        return Response(self.get_serializer(attendance).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    def perform_update(self, serializer):
        session = serializer.validated_data.get("session", serializer.instance.session)
        student = serializer.validated_data.get("student", serializer.instance.student)
        if self.request.user.role == "TEACHER" and (
            not session.batch.teachers.filter(pk=self.request.user.pk).exists()
            or (session.teacher_id and session.teacher_id != self.request.user.pk)
        ):
            raise PermissionDenied("You are not assigned to this class.")
        if not session.batch.students.filter(pk=student.pk).exists() and not Enrollment.objects.filter(
            student=student, batch=session.batch, status__in=["ACTIVE", "COMPLETED"]
        ).exists():
            raise ValidationError({"student": "This student is not enrolled in the selected batch."})
        serializer.save(marked_by=self.request.user)


class MaterialViewSet(viewsets.ModelViewSet):
    queryset = Material.objects.select_related("batch", "uploaded_by").all()
    serializer_class = MaterialSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN": return self.queryset
        if user.role == "TEACHER": return self.queryset.filter(batch__teachers=user)
        return self.queryset.filter(
            Q(batch__students=user) | Q(batch__enrollments__student=user, batch__enrollments__status__in=["ACTIVE", "COMPLETED"])
        ).distinct()

    def get_permissions(self):
        if self.request.method in ("POST", "PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]

    def perform_create(self, serializer):
        batch = serializer.validated_data["batch"]
        if self.request.user.role == "TEACHER" and not batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save(uploaded_by=self.request.user)

    def perform_update(self, serializer):
        batch = serializer.validated_data.get("batch", serializer.instance.batch)
        if self.request.user.role == "TEACHER" and not batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save()


class AssignmentViewSet(viewsets.ModelViewSet):
    queryset = Assignment.objects.select_related("batch", "created_by").all()
    serializer_class = AssignmentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN": return self.queryset
        if user.role == "TEACHER": return self.queryset.filter(batch__teachers=user)
        return self.queryset.filter(
            Q(batch__students=user) | Q(batch__enrollments__student=user, batch__enrollments__status__in=["ACTIVE", "COMPLETED"])
        ).distinct()

    def get_permissions(self):
        if self.request.method in ("POST", "PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]

    def perform_create(self, serializer):
        batch = serializer.validated_data["batch"]
        if self.request.user.role == "TEACHER" and not batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        batch = serializer.validated_data.get("batch", serializer.instance.batch)
        if self.request.user.role == "TEACHER" and not batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save()


class SubmissionViewSet(viewsets.ModelViewSet):
    queryset = Submission.objects.select_related("assignment", "student").all()
    serializer_class = SubmissionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN": return self.queryset
        if user.role == "TEACHER": return self.queryset.filter(assignment__batch__teachers=user)
        return self.queryset.filter(student=user)

    def get_permissions(self):
        if self.request.method in ("PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]

    def perform_create(self, serializer):
        if self.request.user.role != "STUDENT":
            raise PermissionDenied("Only students can submit assignment work.")
        assignment = serializer.validated_data["assignment"]
        if not assignment.batch.students.filter(pk=self.request.user.pk).exists() and not Enrollment.objects.filter(
            student=self.request.user, batch=assignment.batch, status__in=["ACTIVE", "COMPLETED"]
        ).exists():
            raise PermissionDenied("You are not enrolled in this assignment's batch.")
        serializer.save(student=self.request.user)

    def perform_update(self, serializer):
        if self.request.user.role == "TEACHER" and not serializer.instance.assignment.batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save()
class CertificateViewSet(viewsets.ModelViewSet):
    queryset=Certificate.objects.select_related("student", "course").all(); serializer_class=CertificateSerializer; permission_classes=[IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]
    def get_queryset(self):
        u=self.request.user
        if u.role=="ADMIN": return self.queryset
        if u.role=="TEACHER": return self.queryset.filter(course__batches__teachers=u).distinct()
        return self.queryset.filter(student=u)
    def create(self, request, *args, **kwargs):
        if request.user.role not in ("ADMIN", "TEACHER"):
            raise PermissionDenied("Only admins or assigned teachers can issue certificates.")
        student = get_object_or_404(User, pk=request.data.get("student"), role="STUDENT", is_active=True)
        course = get_object_or_404(Course, pk=request.data.get("course"))
        batch_id = request.data.get("batch")
        batch = get_object_or_404(Batch, pk=batch_id) if batch_id else None
        if batch and batch.course_id != course.pk:
            raise ValidationError({"batch": "The selected batch does not belong to this course."})
        if request.user.role == "TEACHER":
            if batch is None:
                raise ValidationError({"batch": "Select the batch before issuing a certificate."})
            if not batch.teachers.filter(pk=request.user.pk).exists():
                raise PermissionDenied("You are not assigned to teach this batch.")
            if not course.teachers.filter(pk=request.user.pk).exists():
                raise PermissionDenied("You are not assigned to teach this course.")
            is_batch_student = batch.students.filter(pk=student.pk).exists() or Enrollment.objects.filter(
                student=student, course=course, batch=batch, status__in=["ACTIVE", "COMPLETED"]
            ).exists()
            if not is_batch_student:
                raise ValidationError({"student": "This student is not assigned to the selected batch."})
        enrollment_query = Enrollment.objects.filter(student=student, course=course, status__in=["ACTIVE", "COMPLETED"])
        if batch:
            enrollment_query = enrollment_query.filter(Q(batch=batch) | Q(batch__isnull=True, student__in=batch.students.all()))
        if not enrollment_query.exists() and not (batch and batch.students.filter(pk=student.pk).exists()):
            raise ValidationError({"student": "The student must be enrolled in this course before a certificate can be issued."})
        cert, created = Certificate.objects.get_or_create(student=student, course=course, defaults={"issued_by": request.user})
        return Response(self.get_serializer(cert).data, status=201 if created else 200)
    @action(detail=True, methods=["get"], url_path="download")
    def download(self, request, pk=None):
        from django.http import FileResponse, HttpResponse
        cert = self.get_object()
        if cert.file:
            return FileResponse(cert.file.open("rb"), as_attachment=True, filename=f"certificate-{cert.certificate_number}.pdf")
        # A PDF file is generated on demand; the certificate record remains the source of truth.
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            from io import BytesIO
            buffer = BytesIO(); pdf = canvas.Canvas(buffer, pagesize=A4)
            width, height = A4
            pdf.setTitle("Star Vedic Academy Certificate")
            pdf.setFont("Helvetica-Bold", 24); pdf.drawCentredString(width/2, height-170, "Certificate of Completion")
            pdf.setFont("Helvetica", 14); pdf.drawCentredString(width/2, height-230, "This is to certify that")
            pdf.setFont("Helvetica-Bold", 20); pdf.drawCentredString(width/2, height-275, cert.student.get_full_name() or cert.student.email)
            pdf.setFont("Helvetica", 14); pdf.drawCentredString(width/2, height-320, f"has completed {cert.course.title}")
            pdf.setFont("Helvetica", 10); pdf.drawCentredString(width/2, 90, f"Certificate No: {cert.certificate_number}")
            pdf.save(); buffer.seek(0)
            return FileResponse(buffer, as_attachment=True, filename=f"certificate-{cert.certificate_number}.pdf", content_type="application/pdf")
        except ImportError:
            return Response({"detail": "PDF generation dependency is not installed."}, status=501)
class ReviewViewSet(viewsets.ModelViewSet):
    queryset = Review.objects.select_related("student", "course").all().order_by("-created_at")
    serializer_class = ReviewSerializer

    def get_permissions(self):
        if self.request.method in ("GET", "HEAD", "OPTIONS"):
            return [AllowAny()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        if getattr(user, "is_authenticated", False) and user.role == "ADMIN":
            qs = self.queryset
        elif getattr(user, "is_authenticated", False):
            qs = self.queryset.filter(Q(status="APPROVED") | Q(student=user))
        else:
            qs = self.queryset.filter(status="APPROVED")
        review_type = self.request.query_params.get("review_type")
        if review_type in ("course", "academy"):
            qs = qs.filter(review_type=review_type)
        return qs

    def _check_owner_or_admin(self, review):
        if self.request.user.role != "ADMIN" and review.student_id != self.request.user.id:
            raise PermissionDenied("You can only change your own review.")

    def update(self, request, *args, **kwargs):
        self._check_owner_or_admin(self.get_object())
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        self._check_owner_or_admin(self.get_object())
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        self._check_owner_or_admin(self.get_object())
        return super().destroy(request, *args, **kwargs)

    def perform_update(self, serializer):
        if self.request.user.role != "ADMIN" and "status" in self.request.data:
            raise PermissionDenied("Only administrators can moderate review status.")
        serializer.save()

    def perform_create(self, serializer):
        if self.request.user.role != "STUDENT":
            raise PermissionDenied("Only students can submit reviews.")
        review_type = serializer.validated_data.get("review_type", "course")
        course = serializer.validated_data.get("course")
        if review_type == "academy" and Review.objects.filter(student=self.request.user, review_type="academy").exists():
            raise ValidationError({"review_type": "You have already submitted an academy review."})
        if review_type == "course":
            if not course:
                raise ValidationError({"course": "A course is required for a course review."})
            if not Enrollment.objects.filter(student=self.request.user, course=course, status__in=["ACTIVE", "COMPLETED"]).exists():
                raise PermissionDenied("Enroll in the course before reviewing it.")
        serializer.save(student=self.request.user, status="PENDING")
class WishlistViewSet(viewsets.ModelViewSet):
    queryset = WishlistItem.objects.select_related("course").all()
    serializer_class = WishlistSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return self.queryset.filter(student=self.request.user).order_by("-created_at")

    def create(self, request, *args, **kwargs):
        if request.user.role != "STUDENT":
            raise PermissionDenied("Only students can save courses to a wishlist.")
        course_id = request.data.get("course")
        course = get_object_or_404(Course, pk=course_id, published=True)
        item, created = WishlistItem.objects.get_or_create(student=request.user, course=course)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset=Notification.objects.all()
    serializer_class=NotificationSerializer
    permission_classes=[IsAuthenticated]

    def get_queryset(self):
        return self.queryset.filter(recipient=self.request.user).order_by("-created_at")

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at"])
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=["post"], url_path="mark-all-read")
    def mark_all_read(self, request):
        self.get_queryset().filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"updated": True})

    @action(detail=False, methods=["post"], url_path="create-for-user")
    def create_for_user(self, request):
        if request.user.role not in ("ADMIN", "TEACHER"):
            raise PermissionDenied("You are not allowed to send notifications.")
        recipient_id = request.data.get("recipient")
        title = str(request.data.get("title") or "").strip()
        message = str(request.data.get("message") or "").strip()
        if not recipient_id or not title or not message:
            return Response({"detail": "recipient, title and message are required."}, status=400)
        recipient = User.objects.filter(pk=recipient_id, is_active=True).first()
        if not recipient:
            return Response({"detail": "Recipient not found."}, status=404)
        if request.user.role == "TEACHER" and not Batch.objects.filter(teachers=request.user, students=recipient).exists():
            raise PermissionDenied("Teachers can notify only students in their assigned batches.")
        item = Notification.objects.create(recipient=recipient, title=title[:180], message=message)
        return Response(self.get_serializer(item).data, status=201)

class UserViewSet(viewsets.ModelViewSet):
    queryset=User.objects.all().order_by("-date_joined"); serializer_class=UserSerializer; permission_classes=[IsAuthenticated]
    def get_queryset(self):
        user = self.request.user
        if user.role == "ADMIN":
            qs = self.queryset
        elif user.role == "TEACHER":
            assigned_students = User.objects.filter(student_batches__teachers=user).values("pk")
            assigned_teachers = User.objects.filter(teaching_batches__teachers=user).values("pk")
            qs = self.queryset.filter(Q(pk=user.pk) | Q(pk__in=assigned_students) | Q(pk__in=assigned_teachers)).distinct()
        else:
            qs = self.queryset.filter(pk=user.pk)
        ids = self.request.query_params.get("ids")
        if ids:
            parsed = [value.strip() for value in ids.split(",") if value.strip().isdigit()]
            qs = qs.filter(pk__in=parsed)
        role = self.request.query_params.get("role")
        if role:
            qs = qs.filter(role=role.upper())
        teacher_status = self.request.query_params.get("teacher_status")
        if teacher_status and user.role == "ADMIN":
            qs = qs.filter(teacher_status=teacher_status.upper())
        return qs
    def get_permissions(self):
        if self.request.method in ("PATCH", "PUT", "DELETE"):
            return [IsAdmin()]
        return [IsAuthenticated()]

    def create(self, request, *args, **kwargs):
        return Response({"detail": "Use the registration endpoint to create an account."}, status=405)

    def partial_update(self, request, *args, **kwargs):
        user = self.get_object()
        allowed = {"is_active", "phone", "avatar", "profile", "first_name", "last_name"}
        if set(request.data.keys()) - allowed:
            return Response({"detail": "One or more fields cannot be updated."}, status=400)
        if "is_active" in request.data:
            user.is_active = bool(request.data.get("is_active"))
        serializer = self.get_serializer(user, data={k:v for k,v in request.data.items() if k != "is_active"}, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self.get_serializer(user).data)
    @action(detail=True,methods=["post"],permission_classes=[IsAdmin])
    def approve(self,request,pk=None):
        u=self.get_object()
        if u.role!="TEACHER": return Response({"detail":"Only teachers can be approved."},status=400)
        u.teacher_status="APPROVED"; u.is_active=True; u.save(update_fields=["teacher_status", "is_active"])
        return Response({"teacherStatus":u.teacher_status})
    @action(detail=True,methods=["post"],permission_classes=[IsAdmin])
    def reject(self,request,pk=None):
        u=self.get_object()
        if u.role!="TEACHER": return Response({"detail":"Only teachers can be rejected."},status=400)
        u.teacher_status="REJECTED"; u.is_active=False; u.save()
        return Response({"teacherStatus":u.teacher_status})

class MeetingRoomViewSet(viewsets.ModelViewSet):
    queryset = MeetingRoom.objects.select_related("batch", "host").order_by("-created_at", "-pk")
    serializer_class = MeetingRoomSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        if self.action in ("join", "message", "messages", "token", "for_batch", "leave"):
            return [IsAuthenticated()]
        if self.request.method in ("POST", "PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        # For token requests, resolve the room first and return an explicit 403
        # for non-enrolled students in the token action instead of an ambiguous 404.
        if getattr(self, "action", None) == "token":
            return self.queryset
        if user.role == "ADMIN":
            return self.queryset
        if user.role == "TEACHER":
            return self.queryset.filter(Q(host=user) | Q(batch__teachers=user)).distinct()
        return self.queryset.filter(
            Q(batch__students=user) | Q(batch__enrollments__student=user, batch__enrollments__status__in=["ACTIVE", "COMPLETED"]),
            status__in=["SCHEDULED", "LIVE"],
        ).distinct()

    def perform_create(self, serializer):
        user = self.request.user
        if user.role not in ["ADMIN", "TEACHER"]:
            raise PermissionDenied("Only teachers and admins can host a classroom.")
        if user.role == "TEACHER" and user.teacher_status != "APPROVED":
            raise PermissionDenied("Teacher approval is required.")
        batch = serializer.validated_data.get("batch")
        if batch and user.role == "TEACHER" and not batch.teachers.filter(pk=user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save(host=user)

    def perform_update(self, serializer):
        self._host_check(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._host_check(instance)
        instance.delete()

    def _host_check(self, room):
        user = self.request.user
        allowed = user.role == "ADMIN" or room.host_id == user.id or (
            room.batch_id and room.batch.teachers.filter(pk=user.pk).exists()
        )
        if not allowed:
            raise PermissionDenied("Only the assigned teacher or an administrator can control this classroom.")

    def _student_enrolled(self, room, user):
        return bool(room.batch_id and Enrollment.objects.filter(
            student=user, batch=room.batch, status__in=["ACTIVE", "COMPLETED"]
        ).exists())

    def _today_schedule(self, batch):
        now = timezone.localtime()
        today = now.date()
        if today < batch.start_date or (batch.end_date and today > batch.end_date):
            raise PermissionDenied("This batch is outside its scheduled course dates.")
        if BatchLeave.objects.filter(batch=batch, leave_date=today).exists():
            raise PermissionDenied("There is no class today because the academy marked this date as a leave day.")
        session = BatchSession.objects.filter(batch=batch, session_date=today).first()
        if session and str(session.status).upper() in ("CANCELLED", "COMPLETED", "ATTENDANCE_COMPLETED"):
            raise PermissionDenied("Today's class is cancelled or has already ended.")
        start_time = session.start_time if session else batch.start_time
        if not start_time:
            raise ValidationError("The batch daily start time has not been configured.")
        duration = batch.duration_minutes or 60
        start = timezone.make_aware(__import__("datetime").datetime.combine(today, start_time), timezone.get_current_timezone())
        if session and session.end_time:
            end_time = session.end_time
            end = timezone.make_aware(__import__("datetime").datetime.combine(today, end_time), timezone.get_current_timezone())
        else:
            end = start + timedelta(minutes=duration)
        return now, start, end, session

    @action(detail=False, methods=["get"], url_path="for-batch")
    def for_batch(self, request):
        batch_id = request.query_params.get("batch")
        if not batch_id or not str(batch_id).isdigit():
            raise ValidationError({"batch": "A valid batch ID is required."})
        batch = get_object_or_404(Batch.objects.prefetch_related("teachers"), pk=batch_id)
        user = request.user
        if user.role == "STUDENT":
            if not self._student_enrolled_for_batch(batch, user):
                raise PermissionDenied("You are not enrolled in this batch.")
        elif user.role == "TEACHER":
            if not batch.teachers.filter(pk=user.pk).exists():
                raise PermissionDenied("You are not assigned to this batch.")
        elif user.role != "ADMIN":
            raise PermissionDenied("You cannot access this classroom.")
        room = ensure_batch_meeting_room(batch, user)
        if room is None:
            return Response({"detail": "Assign an approved teacher or administrator to this batch before starting its classroom."}, status=503)
        return Response(self.get_serializer(room).data)

    def _student_enrolled_for_batch(self, batch, user):
        return Enrollment.objects.filter(student=user, batch=batch, status__in=["ACTIVE", "COMPLETED"]).exists()

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        room = self.get_object()
        self._host_check(room)
        if not (settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET):
            return Response({"detail": "The self-hosted LiveKit media server is not configured. Set LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET in backend/.env."}, status=503)
        if not room.batch_id:
            raise ValidationError("This classroom is not linked to a batch.")
        now, start, end, session = self._today_schedule(room.batch)
        if now < start - timedelta(minutes=15):
            raise PermissionDenied("The teacher can open this classroom 15 minutes before the scheduled start time.")
        if now > end:
            raise PermissionDenied("The scheduled class duration has ended.")
        today_key = timezone.localdate().isoformat()
        metadata = dict(room.metadata or {})
        room_name = f"starvedic-batch-{room.batch_id}-{today_key}"
        metadata.update({"livekit_date": today_key, "livekit_room_name": room_name})
        room.metadata = metadata
        room.status = "LIVE"
        room.save(update_fields=["metadata", "status"])
        if session is None:
            class_number = BatchSession.objects.filter(
                batch=room.batch, session_date__lte=timezone.localdate()
            ).exclude(status__in=["CANCELLED"]).count() + 1
            session = BatchSession.objects.create(
                batch=room.batch, teacher=request.user if request.user.role == "TEACHER" else room.batch.teachers.first(),
                session_date=timezone.localdate(), start_time=room.batch.start_time,
                end_time=end.time(),
                status="LIVE", topic=f"{room.batch.name} - Class {class_number}",
                metadata={"meeting_room_id": room.pk, "livekit_room_name": room_name, "class_number": class_number},
            )
        elif session.status != "LIVE":
            class_number = (session.metadata or {}).get("class_number") or BatchSession.objects.filter(
                batch=room.batch, session_date__lte=session.session_date
            ).exclude(status="CANCELLED").count()
            session.status = "LIVE"
            session.topic = session.topic or f"{room.batch.name} - Class {class_number}"
            session.metadata = {**(session.metadata or {}), "meeting_room_id": room.pk, "livekit_room_name": room_name, "class_number": class_number}
            session.save(update_fields=["status", "topic", "metadata"])
        else:
            class_number = (session.metadata or {}).get("class_number") or BatchSession.objects.filter(
                batch=room.batch, session_date__lte=session.session_date
            ).exclude(status="CANCELLED").count()
            if not (session.metadata or {}).get("class_number"):
                session.metadata = {**(session.metadata or {}), "class_number": class_number}
                session.save(update_fields=["metadata"])
        return Response({"status": room.status, "room_uuid": str(room.room_uuid), "room_name": room_name, "session_id": session.pk, "batch_name": room.batch.name, "class_number": class_number, "display_title": f"{room.batch.name} · Class {class_number}"})

    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        room = self.get_object()
        self._host_check(room)
        room.status = "ENDED"
        room.save(update_fields=["status"])
        if room.batch_id:
            BatchSession.objects.filter(batch=room.batch, session_date=timezone.localdate(), status="LIVE").update(status="COMPLETED")
        return Response({"status": room.status})

    @action(detail=True, methods=["post"])
    def token(self, request, pk=None):
        room = self.get_object()
        if not room.batch_id:
            raise ValidationError("This classroom is not linked to a batch.")
        user = request.user
        is_host = user.role == "ADMIN" or room.host_id == user.pk or room.batch.teachers.filter(pk=user.pk).exists()
        if user.role == "STUDENT" and not self._student_enrolled(room, user):
            raise PermissionDenied("You are not enrolled in this batch.")
        if user.role not in ("ADMIN", "TEACHER", "STUDENT"):
            raise PermissionDenied("Your account cannot join this classroom.")
        if user.role == "TEACHER" and not is_host:
            raise PermissionDenied("You are not assigned to this batch.")
        now, start, end, session = self._today_schedule(room.batch)
        if is_host:
            if now < start - timedelta(minutes=15) or now > end:
                raise PermissionDenied("The classroom is available from 15 minutes before the scheduled class until its end.")
            if room.status != "LIVE":
                raise PermissionDenied("Start the classroom before connecting to the media server.")
        else:
            if now < start - timedelta(minutes=5) or now > end:
                raise PermissionDenied("The student join window opens 5 minutes before class and closes when the class ends.")
            if room.status != "LIVE":
                raise PermissionDenied("The teacher has not started the classroom yet. Please wait.")
        if not (settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET):
            return Response({"detail": "The self-hosted LiveKit media server is not configured. Set LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET in backend/.env."}, status=503)
        today_key = timezone.localdate().isoformat()
        room_metadata = room.metadata or {}
        if room.status != "LIVE" or room_metadata.get("livekit_date") != today_key:
            raise PermissionDenied("The teacher has not started today's classroom yet. Please wait.")
        room_name = f"starvedic-batch-{room.batch_id}-{today_key}"
        identity = f"sva-user-{user.pk}"
        display_name = user.get_full_name() or user.email or user.username
        issued = int(timezone.now().timestamp())
        expires = issued + settings.LIVEKIT_TOKEN_TTL_SECONDS
        payload = {
            "iss": settings.LIVEKIT_API_KEY,
            "sub": identity,
            "name": display_name,
            "nbf": issued - 5,
            "iat": issued,
            "exp": expires,
            "video": {"roomJoin": True, "room": room_name, "canPublish": True, "canSubscribe": True, "canPublishData": True},
            "metadata": __import__("json").dumps({"user_id": user.pk, "role": user.role, "name": display_name, "avatar_url": user.avatar or ""}),
        }
        token = jwt.encode(payload, settings.LIVEKIT_API_SECRET, algorithm="HS256")
        participant, _ = MeetingParticipant.objects.get_or_create(
            room=room, user=user,
            defaults={"role": "HOST" if is_host else "STUDENT", "joined_at": timezone.now()},
        )
        if participant.left_at:
            participant.left_at = None
            participant.joined_at = timezone.now()
            participant.save(update_fields=["left_at", "joined_at"])
        return Response({
            "url": settings.LIVEKIT_URL,
            "token": token,
            "room_name": room_name,
            "participant_id": participant.pk,
            "role": "HOST" if is_host else "STUDENT",
            "identity": identity,
            "name": display_name,
            "batch_name": room.batch.name,
            "class_number": (session.metadata or {}).get("class_number") or BatchSession.objects.filter(batch=room.batch, session_date__lte=timezone.localdate()).exclude(status="CANCELLED").count(),
            "display_title": f"{room.batch.name} · Class {(session.metadata or {}).get('class_number') or BatchSession.objects.filter(batch=room.batch, session_date__lte=timezone.localdate()).exclude(status='CANCELLED').count()}",
            "expires_at": expires,
            "scheduled_start": start.isoformat(),
            "scheduled_end": end.isoformat(),
        })

    @action(detail=True, methods=["post"])
    def join(self, request, pk=None):
        room = self.get_object()
        if room.batch_id and request.user.role == "STUDENT" and not self._student_enrolled(room, request.user):
            raise PermissionDenied("You are not enrolled in this batch.")
        participant, _ = MeetingParticipant.objects.get_or_create(
            room=room, user=request.user,
            defaults={"role": "HOST" if room.host_id == request.user.id else "STUDENT", "joined_at": timezone.now()},
        )
        if not participant.joined_at or participant.left_at:
            participant.joined_at = timezone.now()
            participant.left_at = None
            participant.save(update_fields=["joined_at", "left_at"])
        if request.user.role == "STUDENT" and room.batch_id:
            today = timezone.localdate()
            session = BatchSession.objects.filter(batch=room.batch, session_date=today).first()
            if session:
                Attendance.objects.update_or_create(
                    session=session, student=request.user,
                    defaults={"status": "PRESENT", "marked_by": None},
                )
        return Response({"room_uuid": str(room.room_uuid), "participant_id": participant.id, "role": participant.role})

    @action(detail=True, methods=["post"])
    def moderate(self, request, pk=None):
        room = self.get_object()
        self._host_check(room)
        action_name = str(request.data.get("action", "")).lower()
        identity = str(request.data.get("identity", "")).strip()
        if action_name not in ("remove", "mute", "unmute") or not identity:
            raise ValidationError("Provide action=remove|mute|unmute and a participant identity.")
        if not (settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET):
            return Response({"detail": "LiveKit server credentials are not configured."}, status=503)
        today_key = timezone.localdate().isoformat()
        room_name = f"starvedic-batch-{room.batch_id}-{today_key}"
        issued = int(timezone.now().timestamp())
        admin_token = jwt.encode({
            "iss": settings.LIVEKIT_API_KEY, "sub": f"sva-admin-{request.user.pk}",
            "nbf": issued - 5, "iat": issued, "exp": issued + 60,
            "video": {"roomAdmin": True, "room": room_name},
        }, settings.LIVEKIT_API_SECRET, algorithm="HS256")
        base = settings.LIVEKIT_URL.replace("wss://", "https://").replace("ws://", "http://").rstrip("/")
        if action_name == "remove":
            endpoint = "/twirp/livekit.RoomService/RemoveParticipant"
            payload = {"room": room_name, "identity": identity}
        else:
            track_sid = str(request.data.get("track_sid", "")).strip()
            if not track_sid:
                raise ValidationError("track_sid is required to mute a participant track.")
            endpoint = "/twirp/livekit.RoomService/MutePublishedTrack"
            payload = {"room": room_name, "identity": identity, "track_sid": track_sid, "muted": action_name == "mute"}
        req = URLRequest(base + endpoint, data=json.dumps(payload).encode(), headers={
            "Authorization": f"Bearer {admin_token}", "Content-Type": "application/json",
        }, method="POST")
        try:
            with urlopen(req, timeout=10) as response:
                result = json.loads(response.read().decode() or "{}")
        except (HTTPError, URLError, TimeoutError) as exc:
            raise ValidationError(f"LiveKit moderation request failed: {exc}")
        if action_name == "remove":
            raw_user_id = identity.removeprefix("sva-user-")
            if raw_user_id.isdigit():
                MeetingParticipant.objects.filter(room=room, user_id=int(raw_user_id)).update(left_at=timezone.now())
        return Response({"detail": "Participant moderation completed.", "result": result})

    @action(detail=True, methods=["post"])
    def leave(self, request, pk=None):
        room = get_object_or_404(MeetingRoom.objects.select_related("batch"), pk=pk)
        user = request.user
        if user.role == "STUDENT" and room.batch_id and not self._student_enrolled(room, user):
            raise PermissionDenied("You are not enrolled in this batch.")
        if user.role == "TEACHER" and room.batch_id and not (room.host_id == user.pk or room.batch.teachers.filter(pk=user.pk).exists()):
            raise PermissionDenied("You are not assigned to this batch.")
        MeetingParticipant.objects.filter(room=room, user=user).update(left_at=timezone.now())
        return Response({"detail": "You have left the classroom."})

    @action(detail=True, methods=["post"])
    def message(self, request, pk=None):
        room = self.get_object()
        if room.status != "LIVE" or (room.metadata or {}).get("livekit_date") != timezone.localdate().isoformat():
            raise PermissionDenied("Class chat is available only while today's classroom is live.")
        text = str(request.data.get("message", "")).strip()
        if not text:
            return Response({"detail": "Message cannot be empty."}, status=400)
        msg = MeetingMessage.objects.create(room=room, sender=request.user, message=text[:4000])
        return Response(MeetingMessageSerializer(msg).data, status=201)

    @action(detail=True, methods=["get"])
    def messages(self, request, pk=None):
        room = self.get_object()
        today = timezone.localdate()
        day_start = timezone.make_aware(datetime.combine(today, time.min))
        day_end = day_start + timedelta(days=1)
        messages = (
            room.messages.filter(created_at__gte=day_start, created_at__lt=day_end)
            .select_related("sender")
            .order_by("created_at")[:300]
        )
        return Response(MeetingMessageSerializer(messages, many=True).data)

class BatchLeaveViewSet(viewsets.ModelViewSet):
    queryset = BatchLeave.objects.select_related("batch", "created_by").all()
    serializer_class = BatchLeaveSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = self.queryset if user.role == "ADMIN" else (
            self.queryset.filter(batch__teachers=user) if user.role == "TEACHER"
            else self.queryset.filter(
                Q(batch__students=user) | Q(batch__enrollments__student=user, batch__enrollments__status__in=["ACTIVE", "COMPLETED"])
            ).distinct()
        )
        batch_id = self.request.query_params.get("batch")
        if batch_id:
            qs = qs.filter(batch_id=batch_id)
        return qs

    def get_permissions(self):
        if self.request.method in ("POST", "PUT", "PATCH", "DELETE"):
            return [IsTeacherOrAdmin()]
        return [IsAuthenticated()]

    def perform_create(self, serializer):
        batch = serializer.validated_data["batch"]
        if self.request.user.role == "TEACHER" and not batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        batch = serializer.validated_data.get("batch", serializer.instance.batch)
        if self.request.user.role == "TEACHER" and not batch.teachers.filter(pk=self.request.user.pk).exists():
            raise PermissionDenied("You are not assigned to this batch.")
        serializer.save()


@api_view(["GET", "PUT"])
@permission_classes([AllowAny])
def homepage_video_settings(request):
    if request.method == "GET":
        setting = SiteSetting.objects.filter(key="homepage_video").first()
        return Response(setting.value if setting else {"videos": []})
    if not request.user.is_authenticated or request.user.role != "ADMIN":
        raise PermissionDenied("Only administrators can update homepage settings.")
    value = request.data if isinstance(request.data, dict) else {}
    videos = value.get("videos", [])
    if not isinstance(videos, list):
        return Response({"detail": "videos must be a list."}, status=400)
    cleaned = []
    for item in videos[:50]:
        if not isinstance(item, dict) or not item.get("id") or not item.get("url"):
            continue
        url = str(item["url"]).strip()
        if not url.startswith("https://"):
            return Response({"detail": "Homepage video URLs must use HTTPS."}, status=400)
        cleaned.append({"id": str(item["id"])[:100], "title": str(item.get("title") or "")[:100], "url": url[:2048], "visible": bool(item.get("visible"))})
    if sum(1 for item in cleaned if item["visible"]) > 1:
        return Response({"detail": "Only one homepage video can be visible."}, status=400)
    setting, _ = SiteSetting.objects.update_or_create(
        key="homepage_video", defaults={"value": {"videos": cleaned}, "updated_by": request.user}
    )
    return Response(setting.value)


@api_view(["GET", "POST", "PUT", "DELETE"])
@permission_classes([AllowAny])
def homepage_promotions(request, promo_id=None):
    """Manage homepage hero slides containing either an uploaded image or video."""
    key = "homepage_promotions"
    setting = SiteSetting.objects.filter(key=key).first()
    items = setting.value.get("items", []) if setting and isinstance(setting.value, dict) else []
    is_admin = request.user.is_authenticated and request.user.role == "ADMIN"
    if request.method == "GET":
        return Response({"items": items if is_admin else [x for x in items if x.get("visible", True)]})
    if not is_admin:
        raise PermissionDenied("Only administrators can manage homepage promotions.")
    if request.method == "DELETE":
        target = next((x for x in items if x.get("id") == promo_id), None)
        if not target:
            return Response({"detail": "Promotion not found."}, status=404)
        if target.get("storage_name"):
            default_storage.delete(target["storage_name"])
        items = [x for x in items if x.get("id") != promo_id]
        _save_site_json(key, {"items": items}, request.user)
        return Response({"detail": "Promotion and uploaded media deleted."})

    existing = next((x for x in items if x.get("id") == promo_id), {}) if request.method == "PUT" else {}
    if request.method == "PUT" and not existing:
        return Response({"detail": "Promotion not found."}, status=404)
    title = str(request.data.get("title") or existing.get("title") or "").strip()[:180]
    message = str(request.data.get("message") or existing.get("message") or "").strip()[:600]
    if not title or not message:
        return Response({"detail": "Heading and supporting text are required."}, status=400)

    uploaded = request.FILES.get("file")
    media_type = str(request.data.get("media_type") or existing.get("media_type") or "").upper()
    storage_name = existing.get("storage_name", "")
    media_url = existing.get("media_url") or existing.get("video_url", "")
    if uploaded:
        ext = FilePath(uploaded.name).suffix.lower()
        image_exts = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
        video_exts = {".mp4", ".webm", ".mov", ".m4v"}
        if ext in image_exts:
            media_type = "IMAGE"
        elif ext in video_exts:
            media_type = "VIDEO"
        else:
            return Response({"detail": "Upload JPG, PNG, WebP, GIF, MP4, WebM or MOV media."}, status=415)
        limit = 12 * 1024 * 1024 if media_type == "IMAGE" else 100 * 1024 * 1024
        if uploaded.size > limit:
            return Response({"detail": f"{media_type.title()} files must be {limit // (1024 * 1024)} MB or smaller."}, status=413)
        new_name = default_storage.save(f"homepage/promotions/{uuid.uuid4().hex}{ext}", uploaded)
        if storage_name:
            default_storage.delete(storage_name)
        storage_name = new_name
        media_url = request.build_absolute_uri(default_storage.url(storage_name))
    if media_type not in {"IMAGE", "VIDEO"} or not storage_name:
        return Response({"detail": "Choose an image or video file."}, status=400)

    try:
        text_size = max(22, min(76, int(request.data.get("text_size", existing.get("text_size", 42)))))
    except (TypeError, ValueError):
        text_size = 42

    def safe_color(value, fallback):
        value = str(value or fallback).strip()
        import re
        return value if re.fullmatch(r"#[0-9a-fA-F]{6}", value) else fallback

    item = {
        "id": existing.get("id") or uuid.uuid4().hex,
        "title": title, "message": message, "media_type": media_type,
        "storage_name": storage_name, "media_url": media_url,
        "video_url": media_url if media_type == "VIDEO" else "",
        "image_url": media_url if media_type == "IMAGE" else "",
        "text_color": safe_color(request.data.get("text_color", existing.get("text_color")), "#f5e7bd"),
        "heading_color": safe_color(request.data.get("heading_color", existing.get("heading_color")), "#f5e7bd"),
        "message_color": safe_color(request.data.get("message_color", existing.get("message_color")), "#f0f4ef"),
        "panel_color": safe_color(request.data.get("panel_color", existing.get("panel_color")), "#103629"),
        "text_size": text_size,
        "visible": str(request.data.get("visible", existing.get("visible", "true"))).lower() not in {"false", "0", "off"},
    }
    items = [x for x in items if x.get("id") != item["id"]] + [item]
    _save_site_json(key, {"items": items}, request.user)
    return Response(item, status=201 if request.method == "POST" else 200)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def upload_asset(request):
    if request.user.role not in ("ADMIN", "TEACHER"):
        raise PermissionDenied("Only administrators and teachers can upload academy assets.")
    if request.user.role == "TEACHER" and request.user.teacher_status != "APPROVED":
        raise PermissionDenied("Teacher approval is required before uploading files.")
    uploaded = request.FILES.get("file")
    if not uploaded:
        return Response({"detail": "A file is required."}, status=400)
    from pathlib import Path as FilePath
    from django.core.files.storage import default_storage
    extension = FilePath(uploaded.name).suffix.lower()
    # This endpoint is only for public course/category artwork and preview media.
    # Never trust the browser-supplied MIME type: validate the file contents too.
    image_extensions = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
    video_extensions = {".mp4", ".webm", ".mov", ".m4v"}
    if extension not in image_extensions | video_extensions:
        return Response({"detail": "Upload a JPG, PNG, WebP, GIF, MP4, WebM or MOV file."}, status=415)
    is_image = extension in image_extensions
    size_limit = 12 * 1024 * 1024 if is_image else 100 * 1024 * 1024
    if uploaded.size > size_limit:
        return Response({"detail": f"{'Image' if is_image else 'Video'} files must be {size_limit // (1024 * 1024)} MB or smaller."}, status=413)

    uploaded.seek(0)
    header = uploaded.read(16)
    uploaded.seek(0)
    if is_image:
        try:
            from PIL import Image, UnidentifiedImageError
            with Image.open(uploaded) as image:
                expected_formats = {
                    ".jpg": {"JPEG"}, ".jpeg": {"JPEG"}, ".png": {"PNG"},
                    ".webp": {"WEBP"}, ".gif": {"GIF"},
                }
                if image.format not in expected_formats[extension]:
                    raise ValueError("Image format does not match its extension.")
                image.verify()
            uploaded.seek(0)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            return Response({"detail": "The uploaded image is invalid or its content does not match the file extension."}, status=415)
    else:
        valid_video = (
            (extension in {".mp4", ".mov", ".m4v"} and len(header) >= 8 and header[4:8] == b"ftyp")
            or (extension == ".webm" and header.startswith(b"\x1a\x45\xdf\xa3"))
        )
        if not valid_video:
            return Response({"detail": "The uploaded video is invalid or its content does not match the file extension."}, status=415)

    stored_name = default_storage.save(f"uploads/{request.user.pk}/{uuid.uuid4().hex}{extension}", uploaded)
    return Response({
        "name": FilePath(uploaded.name).name,
        "url": request.build_absolute_uri(default_storage.url(stored_name)),
        "size": uploaded.size,
        "content_type": uploaded.content_type or "",
    }, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
def health(request): return Response({"status":"ok","service":"starvedic-api"})


class CartItemViewSet(viewsets.ModelViewSet):
    serializer_class = CartItemSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        return CartItem.objects.filter(student=self.request.user).select_related("course").order_by("-created_at")

    def create(self, request, *args, **kwargs):
        if request.user.role != "STUDENT":
            raise PermissionDenied("Only students can add courses to a cart.")
        course_id = request.data.get("course")
        course = get_object_or_404(Course, pk=course_id, published=True)
        item, created = CartItem.objects.get_or_create(student=request.user, course=course)
        data = self.get_serializer(item).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


def _site_json(key, default):
    setting = SiteSetting.objects.filter(key=key).first()
    return setting.value if setting and isinstance(setting.value, dict) else default


def _save_site_json(key, value, actor):
    SiteSetting.objects.update_or_create(key=key, defaults={"value": value, "updated_by": actor})


def _purge_expired_homepage_statuses():
    value = _site_json("homepage_statuses", {"items": []})
    now = timezone.now()
    active, changed = [], False
    for item in value.get("items", []):
        try:
            expires = datetime.fromisoformat(item.get("expires_at", ""))
            if timezone.is_naive(expires):
                expires = timezone.make_aware(expires, timezone.get_current_timezone())
        except (TypeError, ValueError):
            expires = now
        if expires <= now:
            path = item.get("storage_name")
            if path:
                default_storage.delete(path)
            changed = True
        else:
            active.append(item)
    if changed:
        _save_site_json("homepage_statuses", {"items": active}, None)
    return active


@api_view(["GET", "POST", "DELETE"])
@permission_classes([AllowAny])
def homepage_statuses(request, status_id=None):
    items = _purge_expired_homepage_statuses()
    if request.method == "GET":
        return Response({"items": items})
    if not request.user.is_authenticated or request.user.role != "ADMIN":
        raise PermissionDenied("Only administrators can manage homepage status videos.")
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Choose a video file."}, status=400)
        ext = FilePath(uploaded.name).suffix.lower()
        if ext not in {".mp4", ".webm", ".mov"}:
            return Response({"detail": "Upload an MP4, WebM or MOV video."}, status=415)
        if uploaded.size > 50 * 1024 * 1024:
            return Response({"detail": "Status videos must be 50 MB or smaller."}, status=413)
        storage_name = default_storage.save(f"homepage/status/{uuid.uuid4().hex}{ext}", uploaded)
        now = timezone.now()
        item = {"id": uuid.uuid4().hex, "title": str(request.data.get("title") or uploaded.name)[:120], "url": request.build_absolute_uri(default_storage.url(storage_name)), "storage_name": storage_name, "created_at": now.isoformat(), "expires_at": (now + timedelta(hours=24)).isoformat()}
        items.append(item)
        _save_site_json("homepage_statuses", {"items": items}, request.user)
        return Response(item, status=201)
    item = next((entry for entry in items if entry.get("id") == status_id), None)
    if not item:
        return Response({"detail": "Status not found or expired."}, status=404)
    if item.get("storage_name"):
        default_storage.delete(item["storage_name"])
    remaining = [entry for entry in items if entry.get("id") != status_id]
    _save_site_json("homepage_statuses", {"items": remaining}, request.user)
    return Response({"detail": "Status video deleted."})


@api_view(["GET", "POST", "PUT", "DELETE"])
@permission_classes([AllowAny])
def homepage_event(request, event_id=None):
    key = "homepage_events"
    stored = _site_json(key, {"events": []})
    events = stored.get("events", []) if isinstance(stored, dict) else []
    legacy = _site_json("homepage_event", {})
    if not events and legacy.get("video_url"):
        legacy = {**legacy, "id": legacy.get("id") or uuid.uuid4().hex}
        events = [legacy]
    today = timezone.localdate().isoformat()
    is_admin = request.user.is_authenticated and request.user.role == "ADMIN"
    if request.method == "GET":
        visible = events if is_admin else [item for item in events if item.get("event_date") == today]
        active = next((item for item in visible if item.get("event_date") == today), None)
        return Response({"events": visible, "active_event": active})
    if not is_admin:
        raise PermissionDenied("Only administrators can manage homepage event banners.")
    if request.method == "DELETE":
        target = next((item for item in events if item.get("id") == event_id), None)
        if not target:
            return Response({"detail": "Event not found."}, status=404)
        if target.get("storage_name"):
            default_storage.delete(target["storage_name"])
        remaining = [item for item in events if item.get("id") != event_id]
        _save_site_json(key, {"events": remaining}, request.user)
        SiteSetting.objects.filter(key="homepage_event").delete()
        return Response({"detail": "Event deleted."})
    existing = next((item for item in events if item.get("id") == event_id), {}) if request.method == "PUT" else {}
    if request.method == "PUT" and not existing:
        return Response({"detail": "Event not found."}, status=404)
    title = str(request.data.get("title") or existing.get("title") or "").strip()[:120]
    message = str(request.data.get("message") or "").strip()[:1000]
    event_date = str(request.data.get("event_date") or existing.get("event_date") or "")
    if not title or not event_date:
        return Response({"detail": "Event title and date are required."}, status=400)
    try:
        from datetime import date as Date
        Date.fromisoformat(event_date)
    except ValueError:
        return Response({"detail": "Choose a valid event date (YYYY-MM-DD)."}, status=400)
    storage_name = existing.get("storage_name", "")
    uploaded = request.FILES.get("file")
    if uploaded:
        ext = FilePath(uploaded.name).suffix.lower()
        if ext not in {".mp4", ".webm", ".mov"}:
            return Response({"detail": "Upload an MP4, WebM or MOV video."}, status=415)
        if uploaded.size > 100 * 1024 * 1024:
            return Response({"detail": "Event hero videos must be 100 MB or smaller."}, status=413)
        new_storage = default_storage.save(f"homepage/events/{uuid.uuid4().hex}{ext}", uploaded)
        if storage_name:
            default_storage.delete(storage_name)
        storage_name = new_storage
    if not storage_name:
        return Response({"detail": "Upload a background video for this event."}, status=400)
    updated = {"id": existing.get("id") or uuid.uuid4().hex, "title": title, "message": message,
        "event_date": event_date, "storage_name": storage_name,
        "video_url": request.build_absolute_uri(default_storage.url(storage_name))}
    next_events = [item for item in events if item.get("id") != updated["id"]] + [updated]
    next_events.sort(key=lambda item: item.get("event_date", ""))
    _save_site_json(key, {"events": next_events}, request.user)
    SiteSetting.objects.filter(key="homepage_event").delete()
    return Response(updated, status=201 if request.method == "POST" else 200)


class GalleryItemViewSet(viewsets.ModelViewSet):
    serializer_class = GalleryItemSerializer
    permission_classes = [IsAdminOrReadOnly]
    queryset = GalleryItem.objects.all()
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        qs = GalleryItem.objects.all().order_by("sort_order", "-created_at")
        user = self.request.user
        if not (user.is_authenticated and user.is_superuser and getattr(user, "role", None) == "ADMIN"):
            qs = qs.filter(published=True)
        return qs

    def perform_create(self, serializer):
        serializer.save(uploaded_by=self.request.user)

    def perform_destroy(self, instance):
        stored_file = instance.file
        instance.delete()
        if stored_file:
            stored_file.delete(save=False)
