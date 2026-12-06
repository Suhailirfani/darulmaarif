import os
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

class Course(models.Model):
    title = models.CharField(max_length=255, help_text="Course Title, e.g. Al Mar'a")
    title_ml = models.CharField(max_length=255, blank=True, help_text="Malayalam Title, e.g. അൽ മർഅ")
    slug = models.SlugField(max_length=100, unique=True, help_text="URL slug, e.g. al-mara")
    code = models.CharField(max_length=10, blank=True, default="ALM", help_text="Short course code, e.g. ALM")
    subtitle = models.CharField(max_length=255, blank=True, help_text="Subtitle or target audience, e.g. വനിതകൾക്കൊരു ഓൺലൈൻ ദർസ്")
    description = models.TextField(blank=True)
    fee = models.PositiveIntegerField(default=500, help_text="Registration Fee in INR")
    fee_details = models.CharField(max_length=255, blank=True, default="₹500")
    poster_image = models.ImageField(upload_to='courses/posters/', blank=True, null=True)
    qr_code_image = models.ImageField(upload_to='courses/qr/', blank=True, null=True)
    registration_qr_image = models.ImageField(upload_to='courses/reg_qr/', blank=True, null=True, help_text="Auto-generated QR code for this course's registration link")
    upi_id = models.CharField(max_length=100, blank=True, default="dmic@upi")
    is_active = models.BooleanField(default=True, help_text="Show in public course catalog")
    is_registration_open = models.BooleanField(default=True, help_text="Allow new registrations")
    badge_text = models.CharField(max_length=50, blank=True, default="Admission Open")
    badge_color = models.CharField(max_length=20, blank=True, default="success")
    order = models.PositiveIntegerField(default=1, help_text="Display order on Home Page")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', 'id']

    def generate_registration_qr(self, registration_url, save=True):
        """Generate and store a PNG QR code pointing to this course's registration URL."""
        try:
            import io
            import qrcode
            from django.core.files.base import ContentFile
        except ImportError:
            return False

        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=4,
        )
        qr.add_data(registration_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        filename = f"{self.slug}_registration_qr.png"
        if self.registration_qr_image:
            self.registration_qr_image.delete(save=False)
        self.registration_qr_image.save(filename, ContentFile(buffer.getvalue()), save=save)
        return True

    def __str__(self):
        return f"{self.title} ({self.title_ml})" if self.title_ml else self.title


class Registration(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='registrations', null=True, blank=True)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='course_registrations')
    name = models.CharField(max_length=255)
    house_name = models.CharField(max_length=255)
    place = models.CharField(max_length=255)
    post = models.CharField(max_length=255)
    pin_code = models.CharField(max_length=15, blank=True, default="")
    district = models.CharField(max_length=255)
    mobile = models.CharField(max_length=20)
    whatsapp = models.CharField(max_length=20)
    is_paid = models.BooleanField(default=False)
    paid_amount = models.PositiveIntegerField(blank=True, null=True, help_text="Amount paid by applicant in INR")
    transaction_time_and_date = models.DateTimeField(blank=True, null=True)
    transaction_id = models.CharField(max_length=100, blank=True, null=True)
    screenshot = models.ImageField(upload_to='screenshots/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    application_num = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = (('course', 'mobile'), ('course', 'application_num'))

    @property
    def application_number(self):
        return f"{self.application_num:03d}" if self.application_num else ""

    @property
    def full_application_number(self):
        prefix = self.course.code if self.course and self.course.code else "ALM"
        return f"APP-{prefix}-{self.application_number}" if self.application_num else ""

    @property
    def screenshot_exists(self):
        if self.screenshot and hasattr(self.screenshot, 'path'):
            try:
                return os.path.isfile(self.screenshot.path)
            except Exception:
                return False
        return False

    @property
    def student_profile(self):
        """Backwards-compatible accessor for the student's UserProfile."""
        if self.user_id:
            try:
                return self.user.profile
            except UserProfile.DoesNotExist:
                pass
        return self.student_profiles.first()

    @property
    def has_existing_account(self):
        """Return True if this mobile/user already has an account from an earlier course registration."""
        q = models.Q(mobile=self.mobile)
        if self.user_id:
            q |= models.Q(user_id=self.user_id)
        other_paid_qs = Registration.objects.filter(q, is_paid=True)
        if self.pk:
            other_paid_qs = other_paid_qs.exclude(pk=self.pk)

        if not self.is_paid:
            return other_paid_qs.exists() or User.objects.filter(username=self.mobile).exists()

        if not other_paid_qs.exists():
            return False

        # Student has multiple paid courses: check whether their account password differs from this course's APP-XXX
        user = self.user or User.objects.filter(username=self.mobile).first()
        if user and self.application_num:
            if not user.check_password(f"APP-{self.application_number}"):
                return True
        return other_paid_qs.filter(id__lt=self.pk).exists() if self.pk else False

    def save(self, *args, **kwargs):
        if not self.course_id:
            default_c = Course.objects.filter(slug='al-mara').first() or Course.objects.first()
            if default_c:
                self.course = default_c
        if not self.application_num:
            # Find the smallest available positive integer gap starting from 1 for this course
            qs = Registration.objects.all()
            if self.course_id:
                qs = qs.filter(course_id=self.course_id)
            existing_numbers = set(qs.values_list('application_num', flat=True))
            num = 1
            while num in existing_numbers:
                num += 1
            self.application_num = num
        super().save(*args, **kwargs)

    def __str__(self):
        course_name = self.course.title if self.course else "Al Mar'a"
        return f"APP-{self.application_number} : {self.name} - {self.mobile} ({course_name})"

class UserProfile(models.Model):
    ROLE_CHOICES = (
        ('ADMIN', 'Admin'),
        ('MENTOR', 'Mentor'),
        ('STUDENT', 'Student'),
    )
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default='STUDENT')
    registration = models.ForeignKey(Registration, on_delete=models.SET_NULL, null=True, blank=True, related_name='student_profiles')
    mentor = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, limit_choices_to={'role': 'MENTOR'}, related_name='mentees')

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

class CourseClass(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='classes', null=True, blank=True)
    title = models.CharField(max_length=255)
    youtube_video_id = models.CharField(max_length=50, help_text="The ID from the YouTube URL (e.g. dQw4w9WgXcQ)")
    order = models.PositiveIntegerField(help_text="The sequence number of the class")
    description = models.TextField(blank=True)
    publish_at = models.DateTimeField(null=True, blank=True, help_text="Date and time when class is displayed to students (blank for immediate display)")

    class Meta:
        ordering = ['order']
        unique_together = ('course', 'order')

    def save(self, *args, **kwargs):
        if not self.course_id:
            default_c = Course.objects.filter(slug='al-mara').first() or Course.objects.first()
            if default_c:
                self.course = default_c
        super().save(*args, **kwargs)

    @property
    def thumbnail_url(self):
        if self.youtube_video_id:
            return f"https://img.youtube.com/vi/{self.youtube_video_id}/hqdefault.jpg"
        return ""

    @property
    def is_published(self):
        if self.publish_at:
            from django.utils import timezone
            return timezone.now() >= self.publish_at
        return True

    def __str__(self):
        course_prefix = f"[{self.course.title}] " if self.course else ""
        return f"{course_prefix}Class {self.order}: {self.title}"

class StudentProgress(models.Model):
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='progress')
    course_class = models.ForeignKey(CourseClass, on_delete=models.CASCADE, related_name='student_progress')
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('student', 'course_class')

    def __str__(self):
        return f"{self.student.username} - {self.course_class.title} - {'Completed' if self.is_completed else 'Pending'}"

# Signal to auto-create User when Registration is_paid becomes True or sync details
@receiver(post_save, sender=Registration)
def create_student_user(sender, instance, created, **kwargs):
    if getattr(instance, '_skip_user_sync', False):
        return

    if instance.is_paid:
        # First check if this registration already has an associated profile or user
        profile = UserProfile.objects.filter(registration=instance).first()
        user = instance.user or (profile.user if profile else None)

        if user:
            # Sync user details
            updated = False
            if user.first_name != instance.name:
                user.first_name = instance.name
                updated = True
            if not getattr(instance, '_skip_username_sync', False):
                if user.username != instance.mobile:
                    conflicting_user = User.objects.filter(username=instance.mobile).exclude(pk=user.pk).first()
                    if conflicting_user:
                        UserProfile.objects.filter(user=conflicting_user).exclude(pk=getattr(profile, 'pk', None)).delete()
                        conflicting_user.delete()
                    user.username = instance.mobile
                    updated = True
            if updated:
                user.save()
            if instance.user_id != user.id:
                Registration.objects.filter(pk=instance.pk).update(user=user)
            if profile and profile.registration != instance:
                profile.registration = instance
                profile.save()
            return

        # Check if User with username=instance.mobile exists
        user = User.objects.filter(username=instance.mobile).first()
        if not user:
            user = User.objects.create_user(
                username=instance.mobile,
                password=f"APP-{instance.application_number}",
                first_name=instance.name
            )
        else:
            if not user.first_name and instance.name:
                user.first_name = instance.name
                user.save()

        # Link registration to user
        if instance.user_id != user.id:
            Registration.objects.filter(pk=instance.pk).update(user=user)

        # Profile check & creation
        profile = UserProfile.objects.filter(user=user).first()
        if not profile:
            UserProfile.objects.create(
                user=user,
                role='STUDENT',
                registration=instance
            )
        else:
            if not profile.registration:
                profile.registration = instance
                profile.save()

class AppSetting(models.Model):
    key = models.CharField(max_length=50, unique=True)
    value_bool = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.key}: {self.value_bool}"


