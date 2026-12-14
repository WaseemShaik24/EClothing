from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.shortcuts import redirect

urlpatterns = [
    path("", lambda request: redirect("indexpage"), name="root_redirect"),
    path("admin/", admin.site.urls),
    path("Store/", include("Store.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
