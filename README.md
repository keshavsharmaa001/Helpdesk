# Support Ticket System

Django and Django REST Framework, with PostgreSQL on Supabase.

## Setup

You need Python 3.12.

1. Create a virtual environment and install the packages:

       python -m venv venv
       venv\Scripts\activate          # Windows
       source venv/bin/activate       # macOS or Linux
       pip install -r requirements.txt

2. Copy `.env.example` to `.env` and fill it in.
   - `DJANGO_SECRET_KEY`: make one and paste it inside single quotes:

         python -c "import secrets; print(secrets.token_urlsafe(50))"

   - `DATABASE_URL`: in Supabase, open Connect > Session pooler and copy the string
     (port 5432). Replace the password placeholder. Percent-encode special characters
     in the password, such as `@` as `%40`.
3. In the Supabase project settings, disable the Data API. This project doesn't use it,
   and it can expose the tables Django creates in the `public` schema.
4. Create the tables and an admin, then start the server:

       python manage.py migrate
       python manage.py createsuperuser
       python manage.py runserver

5. Open http://127.0.0.1:8000/admin/ and set your own user's role to Admin.

## Tests

    python manage.py test

Tests use local SQLite and never touch Supabase.

## Auth endpoints

| Method | Path | Access |
| --- | --- | --- |
| POST | `/api/auth/register/` | open |
| POST | `/api/auth/login/` | open, returns access and refresh tokens |
| POST | `/api/auth/refresh/` | open |
| GET | `/api/auth/me/` | logged in |

## Ticket endpoints

| Method | Path | Access |
| --- | --- | --- |
| GET | `/api/tickets/` | own, assigned or all tickets, depending on role |
| POST | `/api/tickets/` | client |
| GET | `/api/tickets/{id}/` | anyone who can see the ticket |
| PATCH | `/api/tickets/{id}/` | owner edits text while open, admin edits priority |
| POST | `/api/tickets/{id}/status/` | depends on the move |
| POST | `/api/tickets/{id}/assign/` | admin |
| POST | `/api/tickets/{id}/comments/` | anyone who can see the ticket, until it is closed |
| GET | `/api/agents/` | admin |

The list takes `status`, `priority`, `search`, `ordering=created_at` and `page`.

## Frontend

Django serves the pages, and Alpine.js fills them from the API. There is no build step.
Pico CSS and Alpine.js are kept in `static/vendor/`, so the site doesn't depend on a CDN.

- `static/app.js`: the API helper (adds the token, refreshes it once on a 401) and one
  function per page.
- `static/app.css`: colours, layout, badges and dark mode on top of Pico.
- User text is always shown with `x-text`, never `x-html`, so it can't run as code.
- Hiding a button is only for convenience. The API checks every permission.
- Known limit: tokens are in `sessionStorage`, so an injected script could read them.

Pages: `/` (log in, register), `/tickets/`, `/tickets/new/`, `/tickets/<id>/`.
