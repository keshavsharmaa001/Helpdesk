from django.contrib import admin

from .models import Comment, StatusHistory, Ticket


class ReadOnly:
    """View only: changes go through the API, so its rules and history always apply."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class CommentInline(ReadOnly, admin.TabularInline):
    model = Comment


class StatusHistoryInline(ReadOnly, admin.TabularInline):
    model = StatusHistory


@admin.register(Ticket)
class TicketAdmin(ReadOnly, admin.ModelAdmin):
    list_display = ["id", "title", "status", "priority", "created_by", "assigned_to"]
    list_filter = ["status", "priority"]
    list_select_related = ["created_by", "assigned_to"]
    search_fields = ["title", "description"]
    inlines = [CommentInline, StatusHistoryInline]
