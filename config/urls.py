from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("tickets.urls")),
    # Pages. They hold no data: the browser asks the API for it, and the API checks access.
    path("", TemplateView.as_view(template_name="login.html"), name="login-page"),
    path("tickets/", TemplateView.as_view(template_name="tickets.html"), name="tickets-page"),
    path("tickets/new/", TemplateView.as_view(template_name="ticket_new.html"), name="new-page"),
    path(
        "tickets/<int:ticket_id>/",
        TemplateView.as_view(template_name="ticket_detail.html"),
        name="detail-page",
    ),
]
