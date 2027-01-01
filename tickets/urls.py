from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import AgentListView, TicketViewSet

router = DefaultRouter()
router.register("tickets", TicketViewSet, basename="ticket")

urlpatterns = [
    path("agents/", AgentListView.as_view(), name="agents"),
] + router.urls
