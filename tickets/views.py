from rest_framework import generics, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import User

from .models import Ticket
from .permissions import IsAdminRole, IsClientRole
from .serializers import (
    AssignSerializer,
    CommentSerializer,
    StatusChangeSerializer,
    TicketDetailSerializer,
    TicketListSerializer,
    UserSummarySerializer,
)
from .services import change_status


class TicketViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "head", "options"]  # no PUT or DELETE
    filterset_fields = ["status", "priority"]
    search_fields = ["title", "description"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        # Users only ever query tickets they may see, so any other ticket is a 404.
        # select_related fetches both users in the same query as the tickets.
        queryset = Ticket.objects.select_related("created_by", "assigned_to")
        user = self.request.user
        if user.role == User.Role.CLIENT:
            queryset = queryset.filter(created_by=user)
        elif user.role == User.Role.AGENT:
            queryset = queryset.filter(assigned_to=user)
        if self.action != "list":
            queryset = queryset.prefetch_related("comments__author", "history__changed_by")
        return queryset

    def get_serializer_class(self):
        return TicketListSerializer if self.action == "list" else TicketDetailSerializer

    def get_permissions(self):
        if self.action == "create":
            return [IsClientRole()]
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def ticket_response(self):
        # Load the ticket again, so the response shows what was just saved.
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"])
    def status(self, request, pk=None):
        ticket = self.get_object()
        data = StatusChangeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        change_status(ticket.pk, data.validated_data["status"], request.user)
        return self.ticket_response()

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def assign(self, request, pk=None):
        ticket = self.get_object()
        if ticket.status == Ticket.Status.CLOSED:
            raise ValidationError("A closed ticket can't be assigned.")
        data = AssignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        ticket.assigned_to = data.validated_data["agent_id"]
        ticket.save(update_fields=["assigned_to", "updated_at"])
        return self.ticket_response()

    @action(detail=True, methods=["post"])
    def comments(self, request, pk=None):
        ticket = self.get_object()
        if ticket.status == Ticket.Status.CLOSED:
            raise ValidationError("A closed ticket can't get new comments.")
        serializer = CommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(ticket=ticket, author=request.user)
        return Response(serializer.data, status=201)


class AgentListView(generics.ListAPIView):
    """Fills the admin's "assign to" dropdown, so it returns every agent on one page."""

    queryset = User.objects.filter(role=User.Role.AGENT, is_active=True).order_by("username")
    serializer_class = UserSummarySerializer
    permission_classes = [IsAdminRole]
    pagination_class = None
