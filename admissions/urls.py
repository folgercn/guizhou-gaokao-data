from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("logs/", views.crawl_logs, name="crawl_logs"),
]
