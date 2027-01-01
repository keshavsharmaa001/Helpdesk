from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import User

from .models import StatusHistory, Ticket
from .services import change_status


class TicketTestCase(APITestCase):
    """Shared users and helpers."""

    @classmethod
    def setUpTestData(cls):
        def user(name, role):
            return User.objects.create_user(name, f"{name}@example.com", role=role)

        cls.client_a = user("client_a", "CLIENT")
        cls.client_b = user("client_b", "CLIENT")
        cls.agent = user("agent", "AGENT")
        cls.other_agent = user("other_agent", "AGENT")
        cls.admin = user("admin", "ADMIN")
        cls.ticket = cls.make_ticket()

    @classmethod
    def make_ticket(cls, **changes):
        values = {
            "title": "Cannot login",
            "description": "The page is blank",
            "created_by": cls.client_a,
            "assigned_to": cls.agent,
        }
        return Ticket.objects.create(**{**values, **changes})

    def url(self, name, ticket=None):
        return reverse(f"ticket-{name}", args=[(ticket or self.ticket).pk])

    def send(self, method, user, url, data=None):
        self.client.force_authenticate(user)
        return getattr(self.client, method)(url, data, format="json")

    def listed_ids(self, user, query=""):
        response = self.send("get", user, reverse("ticket-list") + query)
        self.assertEqual(response.status_code, 200)
        return {ticket["id"] for ticket in response.data["results"]}


class VisibilityTests(TicketTestCase):
    def test_login_is_required(self):
        for url in [reverse("ticket-list"), self.url("detail"), reverse("agents")]:
            self.assertEqual(self.client.get(url).status_code, 401)

    def test_each_role_lists_the_right_tickets(self):
        other = self.make_ticket(created_by=self.client_b, assigned_to=None)
        self.assertEqual(self.listed_ids(self.client_a), {self.ticket.id})
        self.assertEqual(self.listed_ids(self.client_b), {other.id})
        self.assertEqual(self.listed_ids(self.agent), {self.ticket.id})
        self.assertEqual(self.listed_ids(self.other_agent), set())
        self.assertEqual(self.listed_ids(self.admin), {self.ticket.id, other.id})

    def test_hidden_ticket_is_404_everywhere(self):
        for user in [self.client_b, self.other_agent]:
            requests = [
                ("get", "detail", None),
                ("patch", "detail", {"title": "x"}),
                ("post", "status", {"status": "IN_PROGRESS"}),
                ("post", "comments", {"message": "hi"}),
            ]
            for method, name, data in requests:
                with self.subTest(user=user.username, method=method, name=name):
                    response = self.send(method, user, self.url(name), data)
                    self.assertEqual(response.status_code, 404)


class CreateAndEditTests(TicketTestCase):
    def test_client_creates_ticket_and_cannot_set_protected_fields(self):
        data = {
            "title": "Printer",
            "description": "Broken",
            "status": "CLOSED",
            "created_by": self.client_b.id,
            "assigned_to": self.agent.id,
        }
        response = self.send("post", self.client_a, reverse("ticket-list"), data)
        self.assertEqual(response.status_code, 201)
        ticket = Ticket.objects.get(pk=response.data["id"])
        self.assertEqual(ticket.status, "OPEN")
        self.assertEqual(ticket.priority, "MEDIUM")
        self.assertEqual(ticket.created_by, self.client_a)
        self.assertIsNone(ticket.assigned_to)

    def test_agent_and_admin_cannot_create(self):
        for user in [self.agent, self.admin]:
            response = self.send(
                "post", user, reverse("ticket-list"), {"title": "x", "description": "y"}
            )
            self.assertEqual(response.status_code, 403)

    def test_owner_edits_text_only_while_open(self):
        response = self.send("patch", self.client_a, self.url("detail"), {"title": "New"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["title"], "New")
        working = self.make_ticket(status="IN_PROGRESS")
        response = self.send(
            "patch", self.client_a, self.url("detail", working), {"title": "New"}
        )
        self.assertEqual(response.status_code, 400)

    def test_only_owner_edits_text(self):
        for user in [self.agent, self.admin]:
            response = self.send("patch", user, self.url("detail"), {"title": "New"})
            self.assertEqual(response.status_code, 403)

    def test_only_admin_changes_priority(self):
        expected = [(self.client_a, 403), (self.agent, 403), (self.admin, 200)]
        for user, code in expected:
            response = self.send("patch", user, self.url("detail"), {"priority": "HIGH"})
            self.assertEqual(response.status_code, code)

    def test_patch_cannot_change_status(self):
        self.send("patch", self.admin, self.url("detail"), {"status": "CLOSED"})
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.status, "OPEN")

    def test_put_and_delete_are_not_offered(self):
        for method in ["put", "delete"]:
            response = self.send(method, self.admin, self.url("detail"))
            self.assertEqual(response.status_code, 405)


class AssignTests(TicketTestCase):
    def assign(self, user, target, ticket=None):
        return self.send("post", user, self.url("assign", ticket), {"agent_id": target.id})

    def test_only_admin_can_assign(self):
        for user in [self.client_a, self.agent]:
            self.assertEqual(self.assign(user, self.other_agent).status_code, 403)
        response = self.assign(self.admin, self.other_agent)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["assigned_to"]["username"], "other_agent")

    def test_target_must_be_an_agent(self):
        for target in [self.client_b, self.admin]:
            self.assertEqual(self.assign(self.admin, target).status_code, 400)

    def test_closed_ticket_cannot_be_assigned(self):
        closed = self.make_ticket(status="CLOSED")
        self.assertEqual(self.assign(self.admin, self.agent, closed).status_code, 400)

    def test_agent_list_is_admin_only(self):
        for user in [self.client_a, self.agent]:
            self.assertEqual(self.send("get", user, reverse("agents")).status_code, 403)
        response = self.send("get", self.admin, reverse("agents"))
        names = [agent["username"] for agent in response.data]
        self.assertEqual(names, ["agent", "other_agent"])


class StatusTests(TicketTestCase):
    def move(self, user, old, new):
        ticket = self.make_ticket(status=old)
        response = self.send("post", user, self.url("status", ticket), {"status": new})
        return ticket, response

    def test_every_possible_move(self):
        # Who may make each legal move. Every other move is a 400 for everyone.
        staff, owners = {"agent", "admin"}, {"client_a", "admin"}
        legal = {
            ("OPEN", "IN_PROGRESS"): staff,
            ("IN_PROGRESS", "RESOLVED"): staff,
            ("RESOLVED", "CLOSED"): owners,
            ("RESOLVED", "IN_PROGRESS"): owners,
        }
        for old in Ticket.Status.values:
            for new in Ticket.Status.values:
                for user in [self.client_a, self.agent, self.admin]:
                    with self.subTest(old=old, new=new, user=user.username):
                        if (old, new) not in legal:
                            code = 400
                        elif user.username in legal[(old, new)]:
                            code = 200
                        else:
                            code = 403
                        ticket, response = self.move(user, old, new)
                        self.assertEqual(response.status_code, code)
                        ticket.refresh_from_db()
                        self.assertEqual(ticket.status, new if code == 200 else old)
                        self.assertEqual(ticket.history.count(), 1 if code == 200 else 0)

    def test_history_records_the_change(self):
        ticket, response = self.move(self.agent, "OPEN", "IN_PROGRESS")
        entry = response.data["history"][0]
        self.assertEqual(entry["old_status"], "OPEN")
        self.assertEqual(entry["new_status"], "IN_PROGRESS")
        self.assertEqual(entry["changed_by"]["username"], "agent")

    def test_history_is_undone_if_saving_the_ticket_fails(self):
        with patch.object(Ticket, "save", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                change_status(self.ticket.pk, "IN_PROGRESS", self.agent)
        self.assertEqual(StatusHistory.objects.count(), 0)


class CommentTests(TicketTestCase):
    def test_everyone_on_the_ticket_can_comment(self):
        for user in [self.client_a, self.agent, self.admin]:
            response = self.send("post", user, self.url("comments"), {"message": "Hi"})
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.data["author"]["username"], user.username)
        detail = self.send("get", self.client_a, self.url("detail"))
        self.assertEqual(len(detail.data["comments"]), 3)

    def test_closed_ticket_and_blank_message_are_rejected(self):
        closed = self.make_ticket(status="CLOSED")
        for ticket, message in [(closed, "Hi"), (self.ticket, "  ")]:
            response = self.send(
                "post", self.client_a, self.url("comments", ticket), {"message": message}
            )
            self.assertEqual(response.status_code, 400)


class ListTests(TicketTestCase):
    def test_filter_search_and_order(self):
        high = self.make_ticket(title="Slow site", priority="HIGH")
        closed = self.make_ticket(title="Login again", status="CLOSED")
        self.assertEqual(
            self.listed_ids(self.admin, "?status=OPEN&search=login"), {self.ticket.id}
        )
        self.assertEqual(self.listed_ids(self.admin, "?priority=HIGH"), {high.id})
        response = self.send(
            "get", self.admin, reverse("ticket-list") + "?ordering=created_at"
        )
        ids = [ticket["id"] for ticket in response.data["results"]]
        self.assertEqual(ids, [self.ticket.id, high.id, closed.id])

    def test_pages_hold_ten_tickets(self):
        for _ in range(11):
            self.make_ticket()
        response = self.send("get", self.admin, reverse("ticket-list"))
        self.assertEqual(response.data["count"], 12)
        self.assertEqual(len(response.data["results"]), 10)
        self.assertEqual(len(self.listed_ids(self.admin, "?page=2")), 2)

    def test_list_query_count_does_not_grow(self):
        self.client.force_authenticate(self.admin)
        # One query counts the tickets, one fetches the page.
        with self.assertNumQueries(2):
            self.client.get(reverse("ticket-list"))
        for _ in range(9):
            self.make_ticket()
        with self.assertNumQueries(2):
            self.client.get(reverse("ticket-list"))


class PageTests(TicketTestCase):
    def test_pages_open_and_contain_no_ticket_data(self):
        urls = [
            reverse("login-page"),
            reverse("tickets-page"),
            reverse("new-page"),
            reverse("detail-page", args=[self.ticket.pk]),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertNotContains(response, self.ticket.title)
