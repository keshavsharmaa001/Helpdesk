from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from accounts.models import User

from .models import Comment, StatusHistory, Ticket


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username"]


class CommentSerializer(serializers.ModelSerializer):
    author = UserSummarySerializer(read_only=True)

    class Meta:
        model = Comment
        fields = ["id", "author", "message", "created_at"]


class StatusHistorySerializer(serializers.ModelSerializer):
    changed_by = UserSummarySerializer(read_only=True)

    class Meta:
        model = StatusHistory
        fields = ["id", "old_status", "new_status", "changed_by", "changed_at"]


class TicketListSerializer(serializers.ModelSerializer):
    created_by = UserSummarySerializer(read_only=True)
    assigned_to = UserSummarySerializer(read_only=True)

    class Meta:
        model = Ticket
        fields = [
            "id", "title", "priority", "status",
            "created_by", "assigned_to", "created_at", "updated_at",
        ]


class TicketDetailSerializer(TicketListSerializer):
    comments = CommentSerializer(many=True, read_only=True)
    history = StatusHistorySerializer(many=True, read_only=True)

    class Meta(TicketListSerializer.Meta):
        fields = TicketListSerializer.Meta.fields + ["description", "comments", "history"]
        # Status only changes through /status/, where the rules are checked.
        read_only_fields = ["status"]

    def validate(self, attrs):
        ticket = self.instance
        if ticket is None:  # Creating a ticket: these are the rules for editing one.
            return attrs

        user = self.context["request"].user
        if "priority" in attrs and user.role != User.Role.ADMIN:
            raise PermissionDenied("Only an admin can change the priority.")
        if "title" in attrs or "description" in attrs:
            if ticket.created_by_id != user.id:
                raise PermissionDenied("Only the ticket's owner can edit its text.")
            if ticket.status != Ticket.Status.OPEN:
                raise serializers.ValidationError("Only an open ticket can be edited.")
        return attrs


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Ticket.Status.choices)


class AssignSerializer(serializers.Serializer):
    # The queryset does the check: any id that isn't an active agent gives a 400.
    agent_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.AGENT, is_active=True)
    )
