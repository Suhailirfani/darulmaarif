from django.db import migrations

def populate_al_mara(apps, schema_editor):
    Course = apps.get_model('registration', 'Course')
    Registration = apps.get_model('registration', 'Registration')
    CourseClass = apps.get_model('registration', 'CourseClass')
    User = apps.get_model('auth', 'User')

    # Create default Al Mar'a course
    al_mara_course, _ = Course.objects.get_or_create(
        slug='al-mara',
        defaults={
            'title': "Al Mar'a",
            'title_ml': "അൽ മർഅ",
            'code': "ALM",
            'subtitle': "വനിതകൾക്കൊരു ഓൺലൈൻ ദർസ്",
            'description': "ദാറുൽ മആരിഫ് ഇസ്‌ലാമിക് സെന്റർ (DMIC) സംഘടിപ്പിക്കുന്ന വനിതകൾക്കായുള്ള സമഗ്ര ഓൺലൈൻ പഠന പദ്ധതി. വിശുദ്ധ ഖുർആൻ, ഹദീസ്, കർമ്മശാസ്ത്രം, ഇസ്‌ലാമിക ചരിത്രം, കുടുംബജീവിത പാഠങ്ങൾ എന്നിവ അടങ്ങിയ കോഴ്സ്.",
            'fee': 500,
            'fee_details': "₹500 (രജിസ്ട്രേഷൻ ഫീസ്)",
            'is_active': True,
            'is_registration_open': True,
            'badge_text': "Admission Open",
            'badge_color': "success",
            'order': 1,
        }
    )

    # Link all existing unassigned registrations to Al Mar'a
    for reg in Registration.objects.filter(course__isnull=True):
        reg.course = al_mara_course
        # Link user if matching mobile user exists
        matching_user = User.objects.filter(username=reg.mobile).first()
        if matching_user:
            reg.user = matching_user
        reg.save()

    # Link all existing unassigned course classes to Al Mar'a
    CourseClass.objects.filter(course__isnull=True).update(course=al_mara_course)

def backwards(apps, schema_editor):
    pass

class Migration(migrations.Migration):

    dependencies = [
        ('registration', '0008_course_registration_user_alter_courseclass_order_and_more'),
    ]

    operations = [
        migrations.RunPython(populate_al_mara, backwards),
    ]
