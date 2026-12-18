from django.conf import settings


def demo(request):
    """Public navigation and the isolated demo banner."""
    return {
        "public_demo": settings.PUBLIC_DEMO_ENABLED,
        "public_demo_url": settings.PUBLIC_DEMO_URL,
    }
