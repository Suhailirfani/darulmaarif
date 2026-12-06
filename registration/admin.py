from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .models import Course, Registration, UserProfile, CourseClass, StudentProgress, AppSetting

@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ('title', 'title_ml', 'code', 'slug', 'fee', 'is_active', 'is_registration_open', 'order')
    prepopulated_fields = {'slug': ('title',)}
    list_editable = ('is_active', 'is_registration_open', 'order')
    search_fields = ('title', 'title_ml', 'code')
    readonly_fields = ('registration_qr_preview',)

    def registration_qr_preview(self, obj):
        if obj and obj.registration_qr_image:
            return format_html(
                '<a href="{}" download><img src="{}" style="max-height: 180px; border: 1px solid #ddd; border-radius: 8px; padding: 4px;" /></a>',
                obj.registration_qr_image.url,
                obj.registration_qr_image.url,
            )
        return "Will be auto-generated when the course is saved."
    registration_qr_preview.short_description = "Registration Link QR Code"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change or not obj.registration_qr_image or 'slug' in form.changed_data:
            registration_url = request.build_absolute_uri(
                reverse('course_register', kwargs={'slug': obj.slug})
            )
            obj.generate_registration_qr(registration_url)

@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin):
    list_display = ('application_number', 'name', 'course', 'mobile', 'whatsapp', 'is_paid', 'paid_amount', 'created_at')
    list_filter = ('course', 'is_paid', 'district')
    search_fields = ('name', 'mobile', 'whatsapp', 'district', 'transaction_id')

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'mentor')
    list_filter = ('role',)
    search_fields = ('user__username', 'user__first_name')

@admin.register(CourseClass)
class CourseClassAdmin(admin.ModelAdmin):
    list_display = ('course', 'order', 'title', 'youtube_video_id', 'publish_at')
    list_filter = ('course',)
    ordering = ('course', 'order')

@admin.register(StudentProgress)
class StudentProgressAdmin(admin.ModelAdmin):
    list_display = ('student', 'course_class', 'is_completed', 'completed_at')
    list_filter = ('is_completed', 'course_class__course')
    search_fields = ('student__username',)

@admin.register(AppSetting)
class AppSettingAdmin(admin.ModelAdmin):
    list_display = ('key', 'value_bool')

