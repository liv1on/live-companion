from django.contrib import admin
from django.urls import path

from chat.api import api
from web.views import index

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("", index, name="index"),
]
