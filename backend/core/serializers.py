from django.contrib.auth import get_user_model
from rest_framework import serializers
from django.utils import timezone
from .models import Category, Course, Batch, Enrollment, Payment, BatchSession, Attendance, Material, Assignment, Submission, Certificate, Review, WishlistItem, Notification, MeetingRoom, MeetingParticipant, MeetingMessage, EmailVerification, BatchLeave, CartItem, GalleryItem
User = get_user_model()

class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=180)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    phone = serializers.CharField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=["STUDENT","TEACHER"], default="STUDENT")
    qualification = serializers.CharField(required=False, allow_blank=True)
    specialization = serializers.CharField(required=False, allow_blank=True)
    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("This email is already registered.")
        return value.lower()
    def create(self, data):
        email=data["email"]
        username=email
        user=User.objects.create_user(username=username,email=email,password=data["password"],
            first_name=data["name"],phone=data.get("phone",""),role=data["role"],
            teacher_status="PENDING" if data["role"]=="TEACHER" else "NOT_APPLICABLE", is_active=False,
            profile={"qualification":data.get("qualification",""),"specialization":data.get("specialization","")})
        return user

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model=User
        fields=["id","username","email","first_name","last_name","role","teacher_status","phone","avatar","profile","is_active","is_superuser","date_joined"]
        read_only_fields=["id","role","teacher_status","is_active","is_superuser","date_joined"]

class CategorySerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(required=False, read_only=True)

    class Meta:
        model = Category
        fields = "__all__"
        read_only_fields = ["created_at", "slug"]

    def create(self, validated_data):
        from django.utils.text import slugify
        from django.db import IntegrityError
        base = slugify(validated_data.get("name", "")) or "category"
        slug = base
        suffix = 2
        while Category.objects.filter(slug=slug).exists():
            slug = f"{base}-{suffix}"
            suffix += 1
        validated_data["slug"] = slug
        return super().create(validated_data)
class CourseSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(required=False, read_only=True)
    category_name = serializers.SerializerMethodField()
    teacher_details = serializers.SerializerMethodField()

    def get_category_name(self, obj):
        return obj.category.name if obj.category_id else ""

    def get_teacher_details(self, obj):
        return [
            {
                "id": teacher.pk,
                "name": teacher.get_full_name() or teacher.email,
                "email": teacher.email,
            }
            for teacher in obj.teachers.all()
        ]

    class Meta:
        model = Course
        fields = "__all__"
        read_only_fields = ["created_by", "created_at", "updated_at", "slug", "archived"]

    def validate(self, attrs):
        price = attrs.get("price", getattr(self.instance, "price", 0))
        discount = attrs.get("discount_price", getattr(self.instance, "discount_price", None))
        if price is not None and price < 0:
            raise serializers.ValidationError({"price": "Course price cannot be negative."})
        if discount is not None and (discount < 0 or (price is not None and discount > price)):
            raise serializers.ValidationError({"discount_price": "Discount price must be between zero and the course price."})
        return attrs

    def create(self, validated_data):
        from django.utils.text import slugify
        base = slugify(validated_data.get("title", "")) or "course"
        slug = base
        suffix = 2
        while Course.objects.filter(slug=slug).exists():
            slug = f"{base}-{suffix}"
            suffix += 1
        validated_data["slug"] = slug
        return super().create(validated_data)
class BatchSerializer(serializers.ModelSerializer):
    course_title = serializers.CharField(source="course.title", read_only=True)

    class Meta:
        model = Batch
        fields = "__all__"
        read_only_fields = ["created_at", "course_title"]

    def validate(self, attrs):
        capacity = attrs.get("capacity", getattr(self.instance, "capacity", 30))
        duration = attrs.get("duration_minutes", getattr(self.instance, "duration_minutes", 60))
        start_date = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end_date = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if capacity < 1:
            raise serializers.ValidationError({"capacity": "Batch capacity must be at least one."})
        if duration < 1:
            raise serializers.ValidationError({"duration_minutes": "Session duration must be at least one minute."})
        if start_date and end_date and end_date < start_date:
            raise serializers.ValidationError({"end_date": "Batch end date cannot be before its start date."})
        start_time = attrs.get("start_time", getattr(self.instance, "start_time", None))
        schedule_changed = self.instance is None or (
            ("start_date" in attrs and start_date != self.instance.start_date) or
            ("start_time" in attrs and start_time != self.instance.start_time)
        )
        if start_date and start_date < timezone.localdate() and schedule_changed:
            raise serializers.ValidationError({"start_date": "Batch start date cannot be in the past. Choose today or a future date."})
        if schedule_changed and start_date == timezone.localdate() and start_time:
            current_time = timezone.localtime().time().replace(tzinfo=None)
            if start_time < current_time:
                raise serializers.ValidationError({"start_time": "Choose a future time for a batch starting today."})
        return attrs
class EnrollmentSerializer(serializers.ModelSerializer):
    class Meta: model=Enrollment; fields="__all__"; read_only_fields=["student","enrolled_at"]
class PaymentSerializer(serializers.ModelSerializer):
    class Meta: model=Payment; fields="__all__"; read_only_fields=["student","status","provider_order_id","provider_payment_id","created_at"]
class BatchSessionSerializer(serializers.ModelSerializer):
    teacher_name = serializers.SerializerMethodField()

    class Meta:
        model = BatchSession
        fields = "__all__"

    def get_teacher_name(self, obj):
        if not obj.teacher:
            return ""
        return obj.teacher.get_full_name() or obj.teacher.email

    def validate(self, attrs):
        session_date = attrs.get("session_date", getattr(self.instance, "session_date", None))
        start_time = attrs.get("start_time", getattr(self.instance, "start_time", None))
        today = timezone.localdate()
        schedule_changed = self.instance is None or (
            ("session_date" in attrs and session_date != self.instance.session_date) or
            ("start_time" in attrs and start_time != self.instance.start_time)
        )
        if schedule_changed and session_date and session_date < today:
            raise serializers.ValidationError({"session_date": "A class cannot be scheduled in the past."})
        if schedule_changed and session_date == today and start_time:
            current = timezone.localtime().time().replace(tzinfo=None)
            if start_time < current:
                raise serializers.ValidationError({"start_time": "Choose a future start time for today's class."})
        return attrs
class AttendanceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attendance
        fields = "__all__"
        read_only_fields = ["marked_by"]
class MaterialSerializer(serializers.ModelSerializer):
    class Meta: model=Material; fields="__all__"; read_only_fields=["uploaded_by","created_at"]
class AssignmentSerializer(serializers.ModelSerializer):
    class Meta: model=Assignment; fields="__all__"; read_only_fields=["created_by","created_at"]
class SubmissionSerializer(serializers.ModelSerializer):
    class Meta: model=Submission; fields="__all__"; read_only_fields=["student","submitted_at"]
class CertificateSerializer(serializers.ModelSerializer):
    class Meta: model=Certificate; fields="__all__"; read_only_fields=["issued_by","issued_at"]
class ReviewSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()
    course_title = serializers.CharField(source="course.title", read_only=True, default="")
    class Meta:
        model=Review
        fields="__all__"
        read_only_fields=["student","created_at","student_name","course_title"]
    def validate_rating(self, value):
        if value < 1 or value > 5:
            raise serializers.ValidationError("Rating must be between 1 and 5.")
        return value
    def get_student_name(self, obj):
        return obj.student.get_full_name() or obj.student.email
class WishlistSerializer(serializers.ModelSerializer):
    class Meta: model=WishlistItem; fields="__all__"; read_only_fields=["student","created_at"]
class NotificationSerializer(serializers.ModelSerializer):
    class Meta: model=Notification; fields="__all__"; read_only_fields=["recipient","created_at"]
class MeetingRoomSerializer(serializers.ModelSerializer):
    class Meta: model=MeetingRoom; fields="__all__"; read_only_fields=["room_uuid","host","created_at","status"]
class MeetingMessageSerializer(serializers.ModelSerializer):
    sender_name=serializers.CharField(source="sender.get_full_name",read_only=True)
    class Meta: model=MeetingMessage; fields=["id","sender","sender_name","message","created_at"]; read_only_fields=["sender","created_at"]


class BatchLeaveSerializer(serializers.ModelSerializer):
    class Meta:
        model = BatchLeave
        fields = "__all__"
        read_only_fields = ["created_by", "created_at"]

    def validate(self, attrs):
        leave_date = attrs.get("leave_date", getattr(self.instance, "leave_date", None))
        batch = attrs.get("batch", getattr(self.instance, "batch", None))
        if leave_date and leave_date < timezone.localdate():
            raise serializers.ValidationError({"leave_date": "A leave date cannot be in the past."})
        if batch and batch.end_date and leave_date and leave_date > batch.end_date:
            raise serializers.ValidationError({"leave_date": "Leave date must fall within the batch schedule."})
        return attrs


class CartItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = CartItem
        fields = ["id", "course", "created_at"]
        read_only_fields = ["id", "created_at"]


class GalleryItemSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()
    class Meta:
        model = GalleryItem
        fields = ["id", "title", "caption", "media_type", "file", "file_url", "published", "sort_order", "created_at", "updated_at"]
        read_only_fields = ["id", "file_url", "created_at", "updated_at"]
    def get_file_url(self, obj):
        request = self.context.get("request")
        if not obj.file: return ""
        url = obj.file.url
        return request.build_absolute_uri(url) if request else url
    def validate(self, attrs):
        media_type = attrs.get("media_type", getattr(self.instance, "media_type", ""))
        uploaded = attrs.get("file")
        if uploaded:
            name = uploaded.name.lower()
            image_ext = (".jpg", ".jpeg", ".png", ".webp", ".gif")
            video_ext = (".mp4", ".webm", ".mov", ".m4v")
            allowed = image_ext if media_type == "IMAGE" else video_ext
            if not name.endswith(allowed):
                raise serializers.ValidationError({"file": "Choose a supported image (JPG, PNG, WebP, GIF) or video (MP4, WebM, MOV)."})
            if uploaded.size > 150 * 1024 * 1024:
                raise serializers.ValidationError({"file": "Gallery files must be 150 MB or smaller."})
        return attrs
