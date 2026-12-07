"""
Project-level error handler views for OrgEventManager.
"""

from django.http import HttpResponseServerError
from django.shortcuts import render
from django.template import loader


def custom_404(request, exception):
    """Render clean custom 404 Page Not Found template."""
    return render(request, '404.html', status=404)


def custom_500(request):
    """
    Render clean custom 500 Server Error template.
    Falls back to context-free rendering if request context processors fail.
    """
    try:
        return render(request, '500.html', status=500)
    except Exception:
        template = loader.get_template('500.html')
        return HttpResponseServerError(template.render({}))
