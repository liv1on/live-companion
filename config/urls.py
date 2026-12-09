from django.contrib import admin
from django.urls import path

from chat.api import api
from web.views import emotions, index

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    path("emotions/", emotions, name="emotions"),
    path("", index, name="index"),
]
