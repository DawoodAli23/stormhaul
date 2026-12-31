from django.http import JsonResponse
from django.urls import path

from planner import views

urlpatterns = [
    path("api/places", views.places),
    path("api/plans", views.plans),
    path("api/corridor", views.corridor),
    path("api/health", lambda request: JsonResponse({"status": "ok"})),
]
