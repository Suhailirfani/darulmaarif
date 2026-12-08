from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from registration.models import Registration, UserProfile, CourseClass, StudentProgress

class RegistrationEditTestCase(TestCase):
    def setUp(self):
        self.client = Client()
        # Create admin user
        self.admin_user = User.objects.create_superuser(
            username='admin_test',
            password='password123',
            email='admin@example.com'
        )
        UserProfile.objects.create(user=self.admin_user, role='ADMIN')

        # Create a paid student registration
        self.reg = Registration.objects.create(
            name='Test Student',
            house_name='Test House',
            place='Test Place',
            post='Test Post',
            pin_code='673001',
            district='Calicut',
            mobile='9876543210',
            whatsapp='9876543210',
            is_paid=True
        )

    def test_edit_registration_mobile_update_and_signal_sync(self):
        self.client.login(username='admin_test', password='password123')
        
        # Verify initial User and UserProfile exist
        user = User.objects.get(username='9876543210')
        self.assertEqual(user.first_name, 'Test Student')
        profile = UserProfile.objects.get(registration=self.reg)
        self.assertEqual(profile.user, user)

        # Edit mobile number via admin_edit_registration_view
        response = self.client.post(reverse('admin_edit_registration'), {
            'reg_id': self.reg.id,
            'name': 'Test Student Updated',
            'mobile': '9876543299',
            'house_name': 'Test House',
            'place': 'Test Place',
            'post': 'Test Post',
            'pin_code': '673001',
            'district': 'Calicut',
            'whatsapp': '9876543299',
        })
        self.assertEqual(response.status_code, 302)

        # Refresh from DB
        self.reg.refresh_from_db()
        self.assertEqual(self.reg.mobile, '9876543299')
        self.assertEqual(self.reg.name, 'Test Student Updated')

        # Verify User username was updated to new mobile without throwing IntegrityError
        user.refresh_from_db()
        self.assertEqual(user.username, '9876543299')
        self.assertEqual(user.first_name, 'Test Student Updated')
        
        # Ensure only 1 profile exists for this registration
        self.assertEqual(UserProfile.objects.filter(registration=self.reg).count(), 1)

    def test_service_worker_endpoint(self):
        response = self.client.get(reverse('service_worker'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/javascript')

    def test_student_login_and_dashboard_access(self):
        # Login with student credentials
        login_success = self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")
        self.assertTrue(login_success)

        # Access dashboard router
        response = self.client.get(reverse('dashboard'))
        self.assertRedirects(response, reverse('student_dashboard'))

        # Access student dashboard page
        response = self.client.get(reverse('student_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'My Classroom')

    def test_student_without_userprofile_auto_heals_and_reaches_dashboard(self):
        # Create a user with no UserProfile attached (e.g. created manually or orphaned)
        orphan_user = User.objects.create_user(
            username='9988776655',
            password='password123',
            first_name='Orphan Student'
        )
        self.assertFalse(hasattr(orphan_user, 'profile'))

        # Login as orphan user
        self.client.login(username='9988776655', password='password123')

        # Access dashboard router -> should self-heal profile and redirect to student_dashboard (not landing)
        response = self.client.get(reverse('dashboard'))
        self.assertRedirects(response, reverse('student_dashboard'))

        # Verify profile was automatically created
        orphan_user.refresh_from_db()
        self.assertTrue(hasattr(orphan_user, 'profile'))
        self.assertEqual(orphan_user.profile.role, 'STUDENT')

        # Directly hitting student_dashboard also renders successfully without redirecting to landing
        response = self.client.get(reverse('student_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'My Classroom')

    def test_phone_changed_student_login_and_dashboard_flow(self):
        # Admin changes mobile of student
        self.client.login(username='admin_test', password='password123')
        self.client.post(reverse('admin_edit_registration'), {
            'reg_id': self.reg.id,
            'name': 'Updated Name',
            'mobile': '9111222333',
            'house_name': 'Test House',
            'place': 'Test Place',
            'post': 'Test Post',
            'pin_code': '673001',
            'district': 'Calicut',
            'whatsapp': '9111222333',
        })
        self.client.logout()

        # Student logs in with new mobile number
        login_success = self.client.login(username='9111222333', password=f"APP-{self.reg.application_number}")
        self.assertTrue(login_success)

        # Student reaches dashboard
        response = self.client.get(reverse('dashboard'))
        self.assertRedirects(response, reverse('student_dashboard'))

    def test_stale_profile_conflict_resolution(self):
        # Suppose an old user profile holds registration=self.reg
        old_user = User.objects.get(username='9876543210')
        old_profile = UserProfile.objects.get(registration=self.reg)
        self.assertEqual(old_profile.user, old_user)

        # Old user changes or is archived, new user is registered with this mobile
        old_user.username = '9876543210_archived'
        old_user.save()

        new_user = User.objects.create_user(
            username='9876543210',
            password='password123',
            first_name='New User'
        )
        self.client.force_login(new_user)

        # When new_user accesses /dashboard/, it should resolve the registration conflict without raising IntegrityError
        response = self.client.get(reverse('dashboard'))
        self.assertRedirects(response, reverse('student_dashboard'))

        # Verify new_user now has the profile linked to self.reg and old_profile was disassociated
        new_user.refresh_from_db()
        self.assertTrue(hasattr(new_user, 'profile'))
        self.assertEqual(new_user.profile.registration, self.reg)

        old_profile.refresh_from_db()
        self.assertIsNone(old_profile.registration)

    def test_admin_scheduled_class_display_and_visibility(self):
        from datetime import timedelta
        from django.utils import timezone
        from registration.models import CourseClass

        # Admin creates class 1 (Immediate) and class 2 (Future scheduled)
        class1 = CourseClass.objects.create(
            title='Class 1 Immediate',
            youtube_video_id='vid1',
            order=1,
            publish_at=None
        )
        future_time = timezone.now() + timedelta(days=2)
        class2 = CourseClass.objects.create(
            title='Class 2 Scheduled',
            youtube_video_id='vid2',
            order=2,
            publish_at=future_time
        )

        # Student logs in
        self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")

        # Student dashboard should show Class 1, but NOT Class 2
        response = self.client.get(reverse('student_dashboard'))
        self.assertContains(response, 'Class 1 Immediate')
        self.assertNotContains(response, 'Class 2 Scheduled')

        # Direct attempt to enter class 2 should redirect back to dashboard
        response = self.client.get(reverse('classroom', args=[class2.id]))
        self.assertRedirects(response, reverse('student_dashboard'))

        # Admin logs in
        self.client.login(username='admin_test', password='password123')

        # Admin viewing student dashboard (preview mode) sees all classes
        response = self.client.get(reverse('student_dashboard'))
        self.assertContains(response, 'Class 1 Immediate')
        self.assertContains(response, 'Class 2 Scheduled')

        # Admin edits class 2 using 12-hour AM/PM fields to release in the past
        past_time = timezone.now() - timedelta(hours=1)
        self.client.post(reverse('admin_manage_class'), {
            'action': 'edit',
            'class_id': class2.id,
            'title': 'Class 2 Scheduled',
            'order': 2,
            'youtube_video_id': 'vid2',
            'publish_date': past_time.strftime('%Y-%m-%d'),
            'publish_hour': past_time.strftime('%I'),
            'publish_minute': past_time.strftime('%M'),
            'publish_ampm': past_time.strftime('%p'),
        })

        # Student logs in again -> now Class 2 is visible
        self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")
        response = self.client.get(reverse('student_dashboard'))
        self.assertContains(response, 'Class 2 Scheduled')

    def test_user_profile_edit_for_student(self):
        # Student logs in
        self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")

        # Access profile edit page
        response = self.client.get(reverse('user_profile_edit'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f"APP-{self.reg.application_number}")
        self.assertContains(response, "പ്രൊഫൈൽ വിവരങ്ങൾ തിരുത്തുക")

        # Edit name, mobile, and password
        response = self.client.post(reverse('user_profile_edit'), {
            'name': 'Student Renamed',
            'username': '9876543210_updated',
            'mobile': '9876543210',
            'whatsapp': '9876543210',
            'password': 'newpassword123',
            'confirm_password': 'newpassword123',
        })
        self.assertRedirects(response, reverse('user_profile_edit'))

        # Verify user and registration updated
        user = User.objects.get(username='9876543210_updated')
        self.assertEqual(user.first_name, 'Student Renamed')
        self.assertTrue(user.check_password('newpassword123'))

        self.reg.refresh_from_db()
        self.assertEqual(self.reg.name, 'Student Renamed')

        # Test leave password blank -> password stays unchanged
        response = self.client.post(reverse('user_profile_edit'), {
            'name': 'Student Renamed Again',
            'username': '9876543210_updated',
            'mobile': '9876543210',
            'whatsapp': '9876543210',
            'password': '',
            'confirm_password': '',
        })
        self.assertRedirects(response, reverse('user_profile_edit'))

        user.refresh_from_db()
        self.assertEqual(user.first_name, 'Student Renamed Again')
        self.assertTrue(user.check_password('newpassword123'))

    def test_user_profile_edit_for_admin_and_mentor(self):
        # Admin logs in
        self.client.login(username='admin_test', password='password123')

        response = self.client.get(reverse('user_profile_edit'))
        self.assertEqual(response.status_code, 200)

        # Admin edits details
        response = self.client.post(reverse('user_profile_edit'), {
            'name': 'Super Admin Updated',
            'username': 'admin_updated',
            'mobile': '1234567890',
            'password': 'newadminpass123',
            'confirm_password': 'newadminpass123',
        })
        self.assertRedirects(response, reverse('user_profile_edit'))

        self.admin_user.refresh_from_db()
        self.assertEqual(self.admin_user.username, 'admin_updated')
        self.assertEqual(self.admin_user.first_name, 'Super Admin Updated')
        self.assertTrue(self.admin_user.check_password('newadminpass123'))

    def test_csrf_failure_view(self):
        from registration.views import csrf_failure_view
        from django.test import RequestFactory
        factory = RequestFactory()
        request = factory.post('/accounts/login/')
        response = csrf_failure_view(request, reason="CSRF token missing.")
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "സുരക്ഷാ പരിശോധന പരാജയപ്പെട്ടു", status_code=403)
        self.assertContains(response, "ലോഗിൻ വീണ്ടും ശ്രമിക്കുക", status_code=403)


    def test_registration_paid_amount_flows(self):
        import tempfile
        from django.test import override_settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from registration.models import Course

        course = Course.objects.filter(slug='al-mara').first()
        if not course:
            course = Course.objects.create(title="Al Mar'a", slug='al-mara', fee=500, is_active=True, is_registration_open=True)

        base_data = {
            'name': 'Amount Test Student',
            'house_name': 'Test House',
            'place': 'Test Place',
            'post': 'Test Post',
            'pin_code': '673001',
            'district': 'Calicut',
            'mobile': '9876500001',
            'whatsapp': '9876500001',
        }

        import io
        from PIL import Image
        img_buf = io.BytesIO()
        Image.new('RGB', (10, 10), color='white').save(img_buf, format='PNG')
        png_bytes = img_buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                # 1. paid_amount > 0 without screenshot -> validation error
                resp = self.client.post(reverse('course_register', kwargs={'slug': course.slug}), {
                    **base_data,
                    'paid_amount': '500',
                })
                self.assertEqual(resp.status_code, 200)
                self.assertContains(resp, 'Screenshot is required')

                # 2. paid_amount > 0 with screenshot -> saved directly (is_paid=False pending verification)
                dummy_img = SimpleUploadedFile('receipt.png', png_bytes, content_type='image/png')
                resp = self.client.post(reverse('course_register', kwargs={'slug': course.slug}), {
                    **base_data,
                    'paid_amount': '500',
                    'screenshot': dummy_img,
                })
                self.assertEqual(resp.status_code, 302)
                reg1 = Registration.objects.get(mobile='9876500001')
                self.assertEqual(reg1.paid_amount, 500)
                self.assertFalse(reg1.is_paid)

                # 3. paid_amount == 0 -> redirects to course_payment step, which saves paid_amount
                resp = self.client.post(reverse('course_register', kwargs={'slug': course.slug}), {
                    **base_data,
                    'mobile': '9876500002',
                    'whatsapp': '9876500002',
                    'paid_amount': '0',
                })
                self.assertRedirects(resp, reverse('course_payment', kwargs={'slug': course.slug}))

                dummy_img2 = SimpleUploadedFile('receipt2.png', png_bytes, content_type='image/png')
                resp = self.client.post(reverse('course_payment', kwargs={'slug': course.slug}), {
                    'paid_amount': '400',
                    'transaction_time_and_date': '2026-12-06T10:30',
                    'transaction_id': 'UTR12345',
                    'screenshot': dummy_img2,
                })
                self.assertEqual(resp.status_code, 302)
                reg2 = Registration.objects.get(mobile='9876500002')
                self.assertEqual(reg2.paid_amount, 400)
                self.assertFalse(reg2.is_paid)

                # 4. Admin dashboard & Excel export render cleanly with both None and numeric paid_amount
                self.client.login(username='admin_test', password='password123')
                dash_resp = self.client.get(reverse('admin_dashboard'))
                self.assertEqual(dash_resp.status_code, 200)
                self.assertContains(dash_resp, '₹500')
                self.assertContains(dash_resp, '₹400')

                excel_resp = self.client.get(reverse('export_excel'))
                self.assertEqual(excel_resp.status_code, 200)


    def test_new_course_auto_generates_registration_qr(self):
        import os
        import tempfile
        from django.test import override_settings
        from registration.models import Course

        self.client.login(username='admin_test', password='password123')

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                # 1. Create new course via Admin Dashboard
                resp = self.client.post(reverse('admin_create_course'), {
                    'title': 'Tajweed Course',
                    'title_ml': 'തജ്‌വീദ് കോഴ്സ്',
                    'slug': 'tajweed-course',
                    'code': 'TJW',
                    'fee': '500',
                    'subtitle': 'Online Tajweed',
                    'description': 'Learn Tajweed online.',
                })
                self.assertEqual(resp.status_code, 302)
                self.assertEqual(resp['Location'], '/dashboard/admin/?course=tajweed-course&show_qr=1')

                course = Course.objects.get(slug='tajweed-course')
                self.assertTrue(bool(course.registration_qr_image))
                self.assertTrue(os.path.isfile(course.registration_qr_image.path))

                # 2. Dashboard renders QR modal & registration URL
                dash = self.client.get(resp['Location'])
                self.assertEqual(dash.status_code, 200)
                self.assertContains(dash, 'courseRegQrModal')
                self.assertContains(dash, '/courses/tajweed-course/register/')

                # 3. QR endpoint returns valid PNG & supports download=1
                qr_url = reverse('admin_course_registration_qr', kwargs={'slug': course.slug})
                qr_resp = self.client.get(qr_url)
                self.assertEqual(qr_resp.status_code, 200)
                self.assertEqual(qr_resp['Content-Type'], 'image/png')
                self.assertTrue(qr_resp.content.startswith(b'\x89PNG'))

                dl_resp = self.client.get(f"{qr_url}?download=1")
                self.assertEqual(dl_resp.status_code, 200)
                self.assertIn('attachment; filename="tajweed-course-registration-qr.png"', dl_resp['Content-Disposition'])

                # 4. Regenerate via POST works
                regen_resp = self.client.post(qr_url)
                self.assertEqual(regen_resp.status_code, 302)
                course.refresh_from_db()
                self.assertTrue(os.path.isfile(course.registration_qr_image.path))

                # 5. Creating a course via Django Admin also generates QR
                admin_add_resp = self.client.post('/admin/registration/course/add/', {
                    'title': 'Fiqh Basics',
                    'title_ml': 'ഫിഖ്ഹ്',
                    'slug': 'fiqh-basics',
                    'code': 'FQH',
                    'subtitle': 'Basics',
                    'description': 'Fiqh course',
                    'fee': '400',
                    'fee_details': '₹400',
                    'upi_id': 'dmic@upi',
                    'is_active': 'on',
                    'is_registration_open': 'on',
                    'badge_text': 'Admission Open',
                    'badge_color': 'success',
                    'order': '3',
                })
                self.assertEqual(admin_add_resp.status_code, 302)
                fiqh = Course.objects.get(slug='fiqh-basics')
                self.assertTrue(bool(fiqh.registration_qr_image))
                self.assertTrue(os.path.isfile(fiqh.registration_qr_image.path))


    def test_student_course_isolation_and_multi_course_switcher(self):
        from registration.models import Course

        course_a = Course.objects.filter(slug='al-mara').first() or Course.objects.create(
            title="Al Mar'a", title_ml="അൽ മർഅ", slug='al-mara', is_active=True, is_registration_open=True
        )
        course_b = Course.objects.create(
            title="Tajweed", title_ml="തജ്‌വീദ്", slug='tajweed', code='TJW', is_active=True, is_registration_open=True
        )
        course_c = Course.objects.create(
            title="Fiqh", title_ml="ഫിഖ്ഹ്", slug='fiqh', code='FQH', is_active=True, is_registration_open=True
        )

        cls_a = CourseClass.objects.create(course=course_a, title="Al Mara Lesson 1", youtube_video_id="vidA1", order=1)
        cls_b = CourseClass.objects.create(course=course_b, title="Tajweed Lesson 1", youtube_video_id="vidB1", order=1)
        cls_c = CourseClass.objects.create(course=course_c, title="Fiqh Lesson 1", youtube_video_id="vidC1", order=1)

        # Student (self.reg) is enrolled & paid ONLY in Al Mar'a
        self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")

        # Sees Al Mar'a class, no switcher clutter, cannot see Tajweed via query param
        resp = self.client.get(reverse('student_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Al Mara Lesson 1")
        self.assertNotContains(resp, "Tajweed Lesson 1")
        self.assertNotContains(resp, "My Courses:")

        resp_other = self.client.get(f"{reverse('student_dashboard')}?course=tajweed")
        self.assertEqual(resp_other.status_code, 200)
        self.assertContains(resp_other, "Al Mara Lesson 1")
        self.assertNotContains(resp_other, "Tajweed Lesson 1")

        # Direct classroom URL for unenrolled course is blocked
        resp_cls_b = self.client.get(reverse('classroom', args=[cls_b.id]))
        self.assertRedirects(resp_cls_b, reverse('student_dashboard'))

        # Now enroll the same student in Tajweed (course_b) as paid
        Registration.objects.create(
            course=course_b,
            name=self.reg.name,
            house_name=self.reg.house_name,
            place=self.reg.place,
            post=self.reg.post,
            pin_code=self.reg.pin_code,
            district=self.reg.district,
            mobile=self.reg.mobile,
            whatsapp=self.reg.whatsapp,
            is_paid=True,
        )

        # Dashboard now shows switcher with Al Mar'a & Tajweed (and NOT Fiqh)
        resp_multi = self.client.get(reverse('student_dashboard'))
        self.assertEqual(resp_multi.status_code, 200)
        self.assertContains(resp_multi, "My Courses:")
        self.assertContains(resp_multi, "അൽ മർഅ")
        self.assertContains(resp_multi, "തജ്‌വീദ്")
        self.assertNotContains(resp_multi, "ഫിഖ്ഹ്")

        # Switching to Tajweed shows Tajweed class and allows classroom access
        resp_b = self.client.get(f"{reverse('student_dashboard')}?course=tajweed")
        self.assertEqual(resp_b.status_code, 200)
        self.assertContains(resp_b, "Tajweed Lesson 1")
        self.assertNotContains(resp_b, "Al Mara Lesson 1")

        resp_cls_b_ok = self.client.get(reverse('classroom', args=[cls_b.id]))
        self.assertEqual(resp_cls_b_ok.status_code, 200)

        # Fiqh (unenrolled) is still blocked
        resp_cls_c = self.client.get(reverse('classroom', args=[cls_c.id]))
        self.assertRedirects(resp_cls_c, reverse('student_dashboard'))

    def test_attendance_pending_and_admin_dashboard_multi_course(self):
        from registration.models import Course

        course_a = Course.objects.filter(slug='al-mara').first() or Course.objects.create(
            title="Al Mar'a", slug='al-mara', is_active=True, is_registration_open=True
        )
        cls_a = CourseClass.objects.create(course=course_a, title="Class 1", youtube_video_id="vid111", order=1)

        self.client.login(username='admin_test', password='password123')

        # Attendance list & Excel export must not crash with student_profile FieldError
        att_resp = self.client.get(reverse('attendance_list'))
        self.assertEqual(att_resp.status_code, 200)
        att_filtered = self.client.get(f"{reverse('attendance_list')}?course=al-mara")
        self.assertEqual(att_filtered.status_code, 200)

        exp_resp = self.client.get(f"{reverse('export_attendance_excel')}?course=al-mara")
        self.assertEqual(exp_resp.status_code, 200)

        # Pending payments filtered by course
        pend_resp = self.client.get(f"{reverse('admin_pending_payments')}?course=al-mara")
        self.assertEqual(pend_resp.status_code, 200)

        # Admin dashboard (all courses + filtered)
        dash_all = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(dash_all.status_code, 200)
        self.assertContains(dash_all, "Course-wise Registration Status")

        dash_c = self.client.get(f"{reverse('admin_dashboard')}?course=al-mara")
        self.assertEqual(dash_c.status_code, 200)


    def test_existing_account_password_message_for_repeat_registration(self):
        from registration.models import Course

        course_b = Course.objects.create(
            title="New Course", title_ml="പുതിയ കോഴ്സ്", slug='new-course', code='NEW', fee=500, is_active=True, is_registration_open=True
        )

        # First registration (Al Mar'a) should NOT be flagged as existing account
        self.assertFalse(self.reg.has_existing_account)
        succ1 = self.client.get(reverse('register_success', args=[self.reg.pk]))
        self.assertEqual(succ1.status_code, 200)
        self.assertNotContains(succ1, 'ആദ്യത്തെ കോഴ്സിൽ ഉപയോഗിച്ചിരുന്ന അതേ പാസ്‌വേഡ്')

        # Second registration with same mobile (unpaid first) -> flagged as existing account
        reg2 = Registration.objects.create(
            course=course_b,
            name=self.reg.name,
            house_name=self.reg.house_name,
            place=self.reg.place,
            post=self.reg.post,
            pin_code=self.reg.pin_code,
            district=self.reg.district,
            mobile=self.reg.mobile,
            whatsapp=self.reg.whatsapp,
            is_paid=False,
        )
        self.assertTrue(reg2.has_existing_account)
        succ2 = self.client.get(reverse('register_success', args=[reg2.pk]))
        self.assertEqual(succ2.status_code, 200)
        self.assertContains(succ2, 'ആദ്യത്തെ കോഴ്സിൽ ഉപയോഗിച്ചിരുന്ന അതേ പാസ്‌വേഡ്')

        # After admin approves payment for second course -> still flagged as existing account
        reg2.is_paid = True
        reg2.save()
        reg2.refresh_from_db()
        self.assertTrue(reg2.has_existing_account)
        self.assertFalse(self.reg.has_existing_account)

        # Admin dashboard passes 'True' for reg2 WhatsApp message
        self.client.login(username='admin_test', password='password123')
        dash = self.client.get(f"{reverse('admin_dashboard')}?course=new-course")
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "'True')")


    def test_admin_reset_student_password_and_forgot_login_modal(self):
        # 1. Login page contains Forgot Password modal
        login_page = self.client.get(reverse('login'))
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, 'forgotPasswordModal')

        # 2. Student cannot call admin password reset
        self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")
        unauth_resp = self.client.post(reverse('admin_reset_student_password'), {
            'reg_id': self.reg.id,
            'new_password': 'hacked123',
        })
        self.assertRedirects(unauth_resp, reverse('home'), target_status_code=302)
        student_user = User.objects.get(username='9876543210')
        self.assertFalse(student_user.check_password('hacked123'))

        # 3. Admin resets student password to a custom password
        self.client.login(username='admin_test', password='password123')
        reset_resp = self.client.post(reverse('admin_reset_student_password'), {
            'reg_id': self.reg.id,
            'new_password': 'dmic2026',
        })
        self.assertEqual(reset_resp.status_code, 302)

        student_user.refresh_from_db()
        self.assertTrue(student_user.check_password('dmic2026'))

        # Admin dashboard displays the WhatsApp reply banner once
        dash = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'dmic2026')
        self.assertContains(dash, 'Send New Password on WhatsApp')

        # 4. Admin resets with blank password -> restores default APP-XXX
        self.client.post(reverse('admin_reset_student_password'), {
            'reg_id': self.reg.id,
            'new_password': '',
        })
        student_user.refresh_from_db()
        self.assertTrue(student_user.check_password(f"APP-{self.reg.application_number}"))


    def test_signed_in_user_opening_site_redirects_to_dashboard(self):
        # 1. Anonymous user sees Home page normally
        anon_resp = self.client.get(reverse('home'))
        self.assertEqual(anon_resp.status_code, 200)

        # 2. Signed-in student opening '/' goes straight to student dashboard
        self.client.login(username='9876543210', password=f"APP-{self.reg.application_number}")
        stu_resp = self.client.get(reverse('home'), follow=True)
        self.assertRedirects(stu_resp, reverse('student_dashboard'))

        # Signed-in student can still browse courses via ?browse=1
        browse_resp = self.client.get(f"{reverse('home')}?browse=1")
        self.assertEqual(browse_resp.status_code, 200)

        # 3. Signed-in admin opening '/' goes straight to admin dashboard
        self.client.login(username='admin_test', password='password123')
        adm_resp = self.client.get(reverse('home'), follow=True)
        self.assertRedirects(adm_resp, reverse('admin_dashboard'))

        # 4. Signed-in mentor opening '/' goes straight to mentor dashboard
        mentor_user = User.objects.create_user(username='9000011111', password='password123', first_name='Mentor One')
        UserProfile.objects.create(user=mentor_user, role='MENTOR')
        self.client.login(username='9000011111', password='password123')
        men_resp = self.client.get(reverse('home'), follow=True)
        self.assertRedirects(men_resp, reverse('mentor_dashboard'))


    def test_navbar_shows_all_active_courses_dropdown(self):
        from registration.models import Course

        Course.objects.create(
            title="New Nav Course",
            title_ml="പുതിയ നാവിഗേഷൻ കോഴ്സ്",
            slug="new-nav-course",
            code="NNC",
            is_active=True,
            is_registration_open=True,
        )
        Course.objects.create(
            title="Hidden Inactive Course",
            slug="hidden-inactive",
            code="HID",
            is_active=False,
        )

        resp = self.client.get(reverse('login'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'navCoursesDropdown')
        self.assertContains(resp, 'പുതിയ നാവിഗേഷൻ കോഴ്സ്')
        self.assertContains(resp, '/courses/new-nav-course/')
        self.assertContains(resp, 'All Courses (എല്ലാ കോഴ്സുകളും)')
        self.assertNotContains(resp, 'Hidden Inactive Course')


    def test_creator_course_dedicated_landing_page(self):
        from registration.models import Course

        creator_course = Course.objects.create(
            title="Does The Universe Have A Creator",
            title_ml="ഈ പ്രപഞ്ചത്തിന് ഒരു സ്രഷ്ടാവുണ്ടോ ?",
            slug="aqeeda",
            code="HLKMS",
            fee=500,
            fee_details="₹500 (കിത്താബ് ഫ്രീ)",
            is_active=True,
            is_registration_open=True,
        )
        other_course = Course.objects.create(
            title="Tajweed Basics",
            title_ml="തജ്‌വീദ്",
            slug="tajweed-basics",
            code="TJW",
            fee=400,
            is_active=True,
            is_registration_open=True,
        )

        resp = self.client.get(reverse('course_landing', kwargs={'slug': creator_course.slug}))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'هل للكون من صانع')
        self.assertContains(resp, 'കോടമ്പുഴ ബാവ ഉസ്താദ്')
        self.assertContains(resp, 'കിത്താബ് ഫ്രീ')
        self.assertContains(resp, reverse('course_register', kwargs={'slug': 'aqeeda'}))

        other_resp = self.client.get(reverse('course_landing', kwargs={'slug': other_course.slug}))
        self.assertEqual(other_resp.status_code, 200)
        self.assertNotContains(other_resp, 'هل للكون من صانع')


    def test_hero_courses_latest_first_max_five_and_more_link(self):
        from registration.models import Course

        # Create 6 active courses
        for i in range(1, 7):
            Course.objects.create(
                title=f"Course {i}",
                title_ml=f"കോഴ്സ് {i}",
                slug=f"course-{i}",
                code=f"C{i}",
                is_active=True,
                is_registration_open=True,
            )

        resp = self.client.get(reverse('home'))
        self.assertEqual(resp.status_code, 200)
        hero_courses = list(resp.context['hero_courses'])
        self.assertEqual(len(hero_courses), 5)
        self.assertEqual(hero_courses[0].slug, 'course-6')  # Latest on top
        self.assertTrue(resp.context['has_more_courses'])
        self.assertContains(resp, 'More Courses')
