from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import *
from django.contrib.auth import get_user_model
User=get_user_model()
@admin.register(User)
class AcademyUserAdmin(UserAdmin):
    list_display=("username","email","role","teacher_status","is_staff","is_active")
    list_filter=("role","teacher_status","is_staff","is_active")
    fieldsets=UserAdmin.fieldsets + (("Academy",{"fields":("role","teacher_status","phone","avatar","profile")}),)
for model in [Category,Course,Batch,Enrollment,Payment,BatchSession,Attendance,Material,Assignment,Submission,Certificate,Review,WishlistItem,Notification,MeetingRoom,MeetingParticipant,MeetingMessage,SiteSetting,BatchLeave]:
    admin.site.register(model)
