from .models import Course


def active_courses(request):
    """Expose active courses for the global navbar Courses dropdown."""
    try:
        courses = list(Course.objects.filter(is_active=True).order_by('order', 'id'))
    except Exception:
        courses = []
    return {'nav_courses': courses}
