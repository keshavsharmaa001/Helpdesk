// ---------- Theme ----------
// Runs before the page is drawn, so there is no flash of the wrong theme.
const savedTheme = localStorage.getItem("theme");
const systemTheme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
document.documentElement.dataset.theme = savedTheme || systemTheme;

function toggleTheme() {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  localStorage.setItem("theme", next);
}

// ---------- API helper ----------
function saveTokens(tokens) {
  for (const [name, value] of Object.entries(tokens)) sessionStorage.setItem(name, value);
}

function logout() {
  sessionStorage.clear();
  location.href = "/";
}

function send(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth) headers.Authorization = `Bearer ${sessionStorage.getItem("access")}`;
  return fetch(path, { method, headers, body: body && JSON.stringify(body) });
}

// The access token is short-lived. This swaps the refresh token for a new one.
async function refreshAccess() {
  const refresh = sessionStorage.getItem("refresh");
  if (!refresh) return false;
  const response = await send("/api/auth/refresh/", {
    method: "POST", body: { refresh }, auth: false,
  });
  if (response.ok) saveTokens(await response.json());
  return response.ok;
}

// Every API call goes through here. It returns the data, or throws an Error to show the user.
async function api(path, options = {}) {
  let response;
  try {
    response = await send(path, options);
    if (response.status === 401 && options.auth !== false) {
      if (!(await refreshAccess())) {
        logout();
        return new Promise(() => {}); // Never finishes: the browser is leaving this page.
      }
      response = await send(path, options);
    }
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorText(data, response.status));
  return data;
}

// The API sends errors as {"detail": "..."}, {"field": ["..."]} or ["..."].
function errorText(data, status) {
  if (status === 404) return "This ticket doesn't exist, or you don't have access to it.";
  if (!data) return "Something went wrong. Please try again.";
  if (data.detail) return data.detail;
  if (Array.isArray(data)) return data.join(" ");
  return Object.entries(data)
    .map(([field, messages]) => {
      const text = [].concat(messages).join(" ");
      return field === "non_field_errors" ? text : `${label(field)}: ${text}`;
    })
    .join("\n");
}

// ---------- Display helpers ----------
// "IN_PROGRESS" becomes "In progress".
function label(value) {
  const text = value.replaceAll("_", " ").toLowerCase();
  return text[0].toUpperCase() + text.slice(1);
}

function fullDate(value) {
  return new Date(value).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function timeAgo(value) {
  const seconds = (Date.now() - new Date(value)) / 1000;
  const format = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (seconds < 60) return "just now";
  if (seconds < 3600) return format.format(-Math.floor(seconds / 60), "minute");
  if (seconds < 86400) return format.format(-Math.floor(seconds / 3600), "hour");
  if (seconds < 86400 * 30) return format.format(-Math.floor(seconds / 86400), "day");
  return new Date(value).toLocaleDateString(undefined, { dateStyle: "medium" });
}

// ---------- Shared state ----------
document.addEventListener("alpine:init", () => {
  // The logged-in user. The header and the page both read it from here.
  Alpine.store("session", {
    user: null,
    async load() {
      if (!sessionStorage.getItem("access")) {
        logout();
        return new Promise(() => {});
      }
      this.user = await api("/api/auth/me/");
      return this.user;
    },
  });

  // Small messages that appear in the corner and go away by themselves.
  Alpine.store("toasts", {
    items: [],
    add(text, type = "success") {
      const id = Date.now() + Math.random();
      this.items.push({ id, text, type });
      setTimeout(() => (this.items = this.items.filter((item) => item.id !== id)), 4000);
    },
  });
});

// ---------- Login page ----------
function authPage() {
  return {
    mode: "login",
    form: { username: "", email: "", password: "" },
    showPassword: false,
    busy: false,
    error: "",

    init() {
      if (sessionStorage.getItem("access")) location.replace("/tickets/");
    },

    async submit() {
      this.busy = true;
      this.error = "";
      try {
        if (this.mode === "register") {
          await api("/api/auth/register/", { method: "POST", body: this.form, auth: false });
          this.mode = "login"; // If the login below fails, don't try to register twice.
        }
        const { username, password } = this.form;
        saveTokens(await api("/api/auth/login/", {
          method: "POST", body: { username, password }, auth: false,
        }));
        location.href = "/tickets/";
      } catch (error) {
        this.error = error.message;
        this.busy = false;
      }
    },
  };
}

// ---------- Ticket list page ----------
function ticketList() {
  const query = new URLSearchParams(location.search);
  return {
    statuses: ["", "OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"],
    filters: {
      status: query.get("status") || "",
      priority: query.get("priority") || "",
      search: query.get("search") || "",
      ordering: query.get("ordering") || "-created_at",
    },
    page: Number(query.get("page")) || 1,
    tickets: [],
    count: 0,
    hasNext: false,
    loading: true,
    error: "",
    requestId: 0,

    async init() {
      try {
        await this.$store.session.load();
      } catch (error) {
        this.error = error.message;
        this.loading = false;
        return;
      }
      await this.load();
      this.$watch("filters", () => this.goTo(1)); // Any filter change starts at page 1.
    },

    goTo(page) {
      this.page = page;
      return this.load();
    },

    async load() {
      const params = new URLSearchParams({ ...this.filters, page: this.page });
      for (const [name, value] of [...params]) if (!value) params.delete(name);
      // Keep the filters in the address, so reload, back and shared links work.
      history.replaceState(null, "", `?${params}`);

      // If a newer search has started, ignore this one's late answer.
      const id = ++this.requestId;
      this.loading = true;
      this.error = "";
      try {
        const data = await api(`/api/tickets/?${params}`);
        if (id !== this.requestId) return;
        this.tickets = data.results;
        this.count = data.count;
        this.hasNext = Boolean(data.next);
      } catch (error) {
        if (id !== this.requestId) return;
        this.tickets = [];
        this.error = error.message;
      }
      this.loading = false;
    },

    get isFiltered() {
      return Boolean(this.filters.status || this.filters.priority || this.filters.search);
    },

    clearFilters() {
      this.filters = { ...this.filters, status: "", priority: "", search: "" };
    },

    get emptyText() {
      if (this.isFiltered) return "No tickets match these filters.";
      const role = this.$store.session.user?.role;
      if (role === "CLIENT") return "You haven't raised any tickets yet.";
      if (role === "AGENT") return "No tickets are assigned to you right now.";
      return "No tickets have been raised yet.";
    },
  };
}

// ---------- New ticket page ----------
function ticketForm() {
  return {
    form: { title: "", description: "", priority: "MEDIUM" },
    busy: false,
    error: "",

    async init() {
      try {
        const user = await this.$store.session.load();
        if (user.role !== "CLIENT") location.replace("/tickets/");
      } catch (error) {
        this.error = error.message;
      }
    },

    async submit() {
      this.busy = true;
      this.error = "";
      try {
        const ticket = await api("/api/tickets/", { method: "POST", body: this.form });
        location.href = `/tickets/${ticket.id}/`;
      } catch (error) {
        this.error = error.message;
        this.busy = false;
      }
    },
  };
}

// ---------- Ticket detail page ----------
function ticketDetail(id) {
  return {
    steps: ["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"],
    ticket: null,
    agents: [],
    comment: "",
    editing: false,
    draft: { title: "", description: "" },
    busy: null, // The name of the running action. Not "", which Alpine treats as true in :disabled.
    error: "",

    async init() {
      try {
        const user = await this.$store.session.load();
        if (user.role === "ADMIN") this.agents = await api("/api/agents/");
        this.ticket = await api(`/api/tickets/${id}/`);
        document.title = `#${id} ${this.ticket.title}`;
      } catch (error) {
        this.error = error.message;
      }
    },

    get user() {
      return this.$store.session.user;
    },
    get isAdmin() {
      return this.user.role === "ADMIN";
    },
    get canEdit() {
      return this.ticket.status === "OPEN" && this.ticket.created_by.id === this.user.id;
    },

    // The same rules as services.py. This only decides which buttons to show;
    // the API checks every change again.
    get moves() {
      const isStaff = this.isAdmin || this.ticket.assigned_to?.id === this.user.id;
      const isOwner = this.isAdmin || this.ticket.created_by.id === this.user.id;
      const { status } = this.ticket;
      if (status === "OPEN" && isStaff) return [{ to: "IN_PROGRESS", text: "Start work" }];
      if (status === "IN_PROGRESS" && isStaff) return [{ to: "RESOLVED", text: "Mark as resolved" }];
      if (status === "RESOLVED" && isOwner) {
        return [
          { to: "CLOSED", text: "Close ticket" },
          { to: "IN_PROGRESS", text: "Reopen", secondary: true },
        ];
      }
      return [];
    },

    get nextStepText() {
      if (this.ticket.status === "CLOSED") return "This ticket is closed.";
      if (this.ticket.status === "RESOLVED") {
        return `Waiting for ${this.ticket.created_by.username} to close or reopen it.`;
      }
      if (!this.ticket.assigned_to) return "Waiting for an admin to assign an agent.";
      return `${this.ticket.assigned_to.username} is handling this ticket.`;
    },

    // Runs one change, disables the buttons meanwhile, and reports the result.
    async run(name, work, message) {
      this.busy = name;
      try {
        await work();
        this.$store.toasts.add(message);
        return true;
      } catch (error) {
        this.$store.toasts.add(error.message, "error");
        return false;
      } finally {
        this.busy = null;
      }
    },

    choose(move) {
      // Closing can't be undone, so ask first.
      if (move.to === "CLOSED") this.$refs.closeDialog.showModal();
      else this.changeStatus(move.to);
    },

    changeStatus(status) {
      return this.run(status, async () => {
        this.ticket = await api(`/api/tickets/${id}/status/`, { method: "POST", body: { status } });
      }, `Ticket is now ${label(status).toLowerCase()}`);
    },

    async assign(select) {
      const agentId = Number(select.value);
      const saved = await this.run("assign", async () => {
        this.ticket = await api(`/api/tickets/${id}/assign/`, {
          method: "POST", body: { agent_id: agentId },
        });
      }, "Agent assigned");
      if (!saved) select.value = this.ticket.assigned_to?.id ?? ""; // Put the old choice back.
    },

    async setPriority(select) {
      const saved = await this.run("priority", async () => {
        this.ticket = await api(`/api/tickets/${id}/`, {
          method: "PATCH", body: { priority: select.value },
        });
      }, "Priority updated");
      if (!saved) select.value = this.ticket.priority;
    },

    startEdit() {
      this.draft = { title: this.ticket.title, description: this.ticket.description };
      this.editing = true;
    },

    async saveEdit() {
      const saved = await this.run("edit", async () => {
        this.ticket = await api(`/api/tickets/${id}/`, { method: "PATCH", body: this.draft });
      }, "Ticket updated");
      if (saved) this.editing = false;
    },

    async addComment() {
      const saved = await this.run("comment", async () => {
        const comment = await api(`/api/tickets/${id}/comments/`, {
          method: "POST", body: { message: this.comment },
        });
        this.ticket.comments.push(comment);
      }, "Comment added");
      if (saved) this.comment = "";
    },
  };
}
