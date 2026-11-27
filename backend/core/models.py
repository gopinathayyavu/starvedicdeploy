import uuid
from django.db import models
from django.contrib.auth.models import AbstractUser
from django.conf import settings
from django.utils import timezone

class User(AbstractUser):
    ROLE_CHOICES = [("ADMIN","Admin"),("TEACHER","Teacher"),("STUDENT","Student"),("PARENT","Parent")]
    TEACHER_STATUS = [("NOT_APPLICABLE","Not applicable"),("PENDING","Pending"),("APPROVED","Approved"),("REJECTED","Rejected")]
    role = models.CharField(max_length=12, choices=ROLE_CHOICES, default="STUDENT", db_index=True)
    teacher_status = models.CharField(max_length=16, choices=TEACHER_STATUS, default="NOT_APPLICABLE", db_index=True)
    phone = models.CharField(max_length=30, blank=True)
    avatar = models.URLField(blank=True)
    profile = models.JSONField(default=dict, blank=True)
    def save(self, *args, **kwargs):
        if self.is_superuser or self.is_staff:
            self.role = "ADMIN"
            self.teacher_status = "APPROVED"
        super().save(*args, **kwargs)

class Category(models.Model):
    name = models.CharField(max_length=160, unique=True)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    image_url = models.URLField(blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

class Course(models.Model):
    title = models.CharField(max_length=240)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    short_description = models.CharField(max_length=500, blank=True)
    thumbnail = models.URLField(blank=True)
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="courses")
    price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    duration_weeks = models.PositiveIntegerField(default=0)
    published = models.BooleanField(default=False)
    # Soft deletion preserves payment, enrollment, batch and certificate history.
    archived = models.BooleanField(default=False, db_index=True)
    featured = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_courses")
    teachers = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="teaching_courses", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class Batch(models.Model):
    STATUS = [("UPCOMING","Upcoming"),("ACTIVE","Active"),("COMPLETED","Completed"),("CANCELLED","Cancelled")]
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="batches")
    name = models.CharField(max_length=200)
    teachers = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="teaching_batches", blank=True)
    students = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="student_batches", blank=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=60)
    recurrence = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="UPCOMING")
    capacity = models.PositiveIntegerField(default=30)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class Enrollment(models.Model):
    STATUS = [("PENDING","Pending"),("ACTIVE","Active"),("COMPLETED","Completed"),("CANCELLED","Cancelled"),("REFUNDED","Refunded")]
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="enrollments")
    batch = models.ForeignKey(Batch, null=True, blank=True, on_delete=models.SET_NULL, related_name="enrollments")
    status = models.CharField(max_length=12, choices=STATUS, default="PENDING")
    enrolled_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(default=dict, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["student","course"], name="unique_student_course")]

class Payment(models.Model):
    STATUS = [("CREATED","Created"),("PAID","Paid"),("FAILED","Failed"),("REFUNDED","Refunded")]
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payments")
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    enrollment = models.ForeignKey(Enrollment, null=True, blank=True, on_delete=models.SET_NULL)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=10, choices=STATUS, default="CREATED")
    provider_order_id = models.CharField(max_length=120, unique=True, null=True, blank=True)
    provider_payment_id = models.CharField(max_length=120, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class BatchSession(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="sessions")
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="teaching_sessions")
    session_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField(null=True, blank=True)
    status = models.CharField(max_length=16, default="SCHEDULED")
    topic = models.CharField(max_length=240, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["batch","session_date"], name="unique_batch_session_date")]

class Attendance(models.Model):
    STATUS = [("PRESENT","Present"),("ABSENT","Absent"),("LATE","Late"),("EXCUSED","Excused")]
    session = models.ForeignKey(BatchSession, on_delete=models.CASCADE, related_name="attendance")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=STATUS, default="PRESENT")
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="marked_attendance")
    notes = models.CharField(max_length=500, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["session","student"], name="unique_session_student")]

class Material(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="materials")
    title = models.CharField(max_length=240)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to="materials/%Y/%m/")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

class Assignment(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="assignments")
    title = models.CharField(max_length=240)
    instructions = models.TextField(blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

class Submission(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="submissions")
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    answer = models.TextField(blank=True)
    file = models.FileField(upload_to="submissions/%Y/%m/", blank=True)
    score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    feedback = models.TextField(blank=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["assignment","student"], name="unique_assignment_submission")]

class Certificate(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="certificates")
    course = models.ForeignKey(Course, on_delete=models.PROTECT)
    certificate_number = models.UUIDField(default=uuid.uuid4, unique=True)
    file = models.FileField(upload_to="certificates/%Y/%m/", blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="issued_certificates")
    issued_at = models.DateTimeField(auto_now_add=True)

class Review(models.Model):
    STATUS = [("PENDING","Pending"),("APPROVED","Approved"),("REJECTED","Rejected"),("HIDDEN","Hidden")]
    TYPE = [("course","Course"),("academy","Academy")]
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="reviews", null=True, blank=True)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField()
    comment = models.TextField(blank=True)
    review_type = models.CharField(max_length=12, choices=TYPE, default="course", db_index=True)
    status = models.CharField(max_length=12, choices=STATUS, default="PENDING", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["course","student"], name="unique_course_review")]

class WishlistItem(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wishlist_items")
    course = models.ForeignKey(Course, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["student","course"], name="unique_student_wishlist_course")]

class Notification(models.Model):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=180)
    message = models.TextField()
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class MeetingRoom(models.Model):
    STATUS = [("SCHEDULED","Scheduled"),("LIVE","Live"),("ENDED","Ended"),("CANCELLED","Cancelled")]
    batch = models.ForeignKey(Batch, null=True, blank=True, on_delete=models.CASCADE, related_name="meeting_rooms")
    title = models.CharField(max_length=220)
    room_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=12, choices=STATUS, default="SCHEDULED")
    scheduled_start = models.DateTimeField(null=True, blank=True)
    scheduled_end = models.DateTimeField(null=True, blank=True)
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="hosted_rooms")
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

class MeetingParticipant(models.Model):
    room = models.ForeignKey(MeetingRoom, on_delete=models.CASCADE, related_name="participants")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    role = models.CharField(max_length=12, default="STUDENT")
    joined_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["room","user"], name="unique_room_participant")]

class MeetingMessage(models.Model):
    room = models.ForeignKey(MeetingRoom, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    message = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["room", "created_at"], name="meetmsg_room_created_idx"),
        ]


class EmailVerification(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="email_verification")
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)

    @property
    def is_valid(self):
        return self.verified_at is None and self.expires_at > timezone.now()


class SiteSetting(models.Model):
    key = models.CharField(max_length=120, unique=True)
    value = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

class BatchLeave(models.Model):
    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name="leave_days")
    leave_date = models.DateField()
    reason = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["batch", "leave_date"], name="unique_batch_leave_date")]
        ordering = ["leave_date"]


class CartItem(models.Model):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart_items")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="cart_items")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["student", "course"], name="unique_student_cart_course")]
        ordering = ["-created_at"]


class GalleryItem(models.Model):
    MEDIA_TYPES = [("IMAGE", "Image"), ("VIDEO", "Video")]
    title = models.CharField(max_length=180, blank=True)
    caption = models.CharField(max_length=500, blank=True)
    media_type = models.CharField(max_length=8, choices=MEDIA_TYPES)
    file = models.FileField(upload_to="gallery/%Y/%m/")
    published = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="gallery_uploads")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "-created_at"]

    def __str__(self):
        return self.title or f"{self.media_type.title()} #{self.pk}"
