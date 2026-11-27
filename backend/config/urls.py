from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from core.views import (
    RegisterView, VerifyEmailView, ResendVerificationView, PasswordResetRequestView, PasswordResetConfirmView, MeView, EmailTokenObtainPairView, UserViewSet,
    CategoryViewSet, CourseViewSet, BatchViewSet, EnrollmentViewSet,
    PaymentViewSet, BatchSessionViewSet, AttendanceViewSet, MaterialViewSet,
    AssignmentViewSet, SubmissionViewSet, CertificateViewSet, ReviewViewSet,
    WishlistViewSet, CartItemViewSet, NotificationViewSet, MeetingRoomViewSet, BatchLeaveViewSet, GalleryItemViewSet, homepage_video_settings, homepage_statuses, homepage_event, homepage_promotions, upload_asset, health,
)
router=DefaultRouter()
router.register("users",UserViewSet,basename="users")
router.register("categories",CategoryViewSet,basename="categories")
router.register("courses",CourseViewSet,basename="courses")
router.register("batches",BatchViewSet,basename="batches")
router.register("enrollments",EnrollmentViewSet,basename="enrollments")
router.register("payments",PaymentViewSet,basename="payments")
router.register("sessions",BatchSessionViewSet,basename="sessions")
router.register("attendance",AttendanceViewSet,basename="attendance")
router.register("materials",MaterialViewSet,basename="materials")
router.register("assignments",AssignmentViewSet,basename="assignments")
router.register("submissions",SubmissionViewSet,basename="submissions")
router.register("certificates",CertificateViewSet,basename="certificates")
router.register("reviews",ReviewViewSet,basename="reviews")
router.register("wishlist",WishlistViewSet,basename="wishlist")
router.register("cart",CartItemViewSet,basename="cart")
router.register("notifications",NotificationViewSet,basename="notifications")
router.register("meetings",MeetingRoomViewSet,basename="meetings")
router.register("batch-leaves",BatchLeaveViewSet,basename="batch-leaves")
router.register("gallery",GalleryItemViewSet,basename="gallery")
urlpatterns=[
    path("admin/",admin.site.urls),
    path("api/auth/register/",RegisterView.as_view(),name="register"),
    path("api/auth/verify-email/",VerifyEmailView.as_view(),name="verify-email"),
    path("api/auth/resend-verification/",ResendVerificationView.as_view(),name="resend-verification"),
    path("api/auth/password-reset/",PasswordResetRequestView.as_view(),name="password-reset"),
    path("api/auth/password-reset/confirm/",PasswordResetConfirmView.as_view(),name="password-reset-confirm"),
    path("api/auth/me/",MeView.as_view(),name="me"),
    path("api/token/",EmailTokenObtainPairView.as_view(),name="token"),
    path("api/token/refresh/",TokenRefreshView.as_view(),name="token-refresh"),
    path("api/schema/",SpectacularAPIView.as_view(),name="schema"),
    path("api/docs/",SpectacularSwaggerView.as_view(url_name="schema"),name="swagger-ui"),
    path("api/health/",health,name="health"),
    path("api/site-settings/homepage-video/",homepage_video_settings,name="homepage-video-settings"),
    path("api/homepage/promotions/", homepage_promotions, name="homepage-promotions"),
    path("api/homepage/promotions/<str:promo_id>/", homepage_promotions, name="homepage-promotion-detail"),
    path("api/homepage/status/", homepage_statuses, name="homepage-statuses"),
    path("api/homepage/status/<str:status_id>/", homepage_statuses, name="homepage-status-delete"),
    path("api/homepage/event/", homepage_event, name="homepage-event"),
    path("api/homepage/event/<str:event_id>/", homepage_event, name="homepage-event-detail"),
    path("api/uploads/",upload_asset,name="upload-asset"),
    path("api/",include(router.urls)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
