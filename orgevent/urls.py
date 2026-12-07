"""
URL configuration for OrgEventManager project.
"""

from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('admin/', admin.site.urls),
    # Accounts: authentication, profiles, role dashboards
    path('', include('accounts.urls')),
    # Events: Phase 2 event management stubs
    path('events/', include('events.urls')),
]

# Custom error handlers (active when DEBUG=False)
handler404 = 'orgevent.views.custom_404'
handler500 = 'orgevent.views.custom_500'

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
