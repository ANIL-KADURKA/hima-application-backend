# KANYA application backend

Typed Django REST Framework backend managed with [`uv`](https://docs.astral.sh/uv/)
and PostgreSQL.

## Setup

Install `uv`, then create the environment and install application plus development
dependencies:

```shell
uv sync
cp .env.example .env
docker run --name kanya-postgres \
  -e POSTGRES_DB=kanya \
  -e POSTGRES_USER=kanya \
  -e POSTGRES_PASSWORD=kanya \
  -p 5432:5432 \
  -d postgres:16
uv run python src/manage.py migrate
uv run python src/manage.py runserver
```

The Django settings load `.env` automatically. Environment variables already
exported by the shell or CI take precedence over values in `.env`.

The PostgreSQL container is only needed once; start it again with
`docker start kanya-postgres` on subsequent runs.

The health endpoint is available at `GET /api/v1/health/`.

## Free deployment on Render

The root `render.yaml` defines a free Python web service that deploys only from
`deployment/render-free` and automatically deploys each commit pushed to that
branch. It runs migrations before starting Gunicorn and collects static files
with WhiteNoise. The deployment branch is pinned to Python 3.12.

For a free PostgreSQL database, use Supabase. Its free projects can pause after
one week without activity, so allow time for the database to resume:

1. Create a Supabase project and database, then copy its PostgreSQL connection
   string from **Connect**. Choose **Session pooler** (port `5432`), not
   **Transaction pooler** (port `6543`); the session pooler is compatible with
   persistent Django connections and supports IPv4-only clients. Keep the
   connection string private; do not put it in Git.
2. Sign in to Render with GitHub, authorize access to this repository, and
   create a Blueprint from the repository's `deployment/render-free` branch.
3. During setup, enter the Supabase connection string for the `DATABASE_URL`
   prompted by the Blueprint. Render generates `DJANGO_SECRET_KEY`; the
   Blueprint sets `DJANGO_DEBUG=false`.
4. Apply the Blueprint. Render builds and deploys the service, runs migrations,
   and exposes the health endpoint at `/api/v1/health/`.

For future releases, commit and push changes to `deployment/render-free`:

```shell
git switch deployment/render-free
git add .
git commit -m "feat: describe the change"
git push origin deployment/render-free
```

Render's free web services sleep after 15 minutes without traffic and can take
about a minute to wake. Supabase Free projects pause after a week without
activity.
Configure optional Google/Firebase, Agora, and Daily credentials directly in
the Render Dashboard; never commit them to the repository.

## Supabase GitHub integration

The Supabase CLI configuration lives in the root `supabase/` directory. In the
Supabase Dashboard, open **Project Settings → Integrations → GitHub
Integration**, authorize GitHub, select this repository, and set **Working
directory** to `.`. Enable the integration and, if desired, automatic
branching. Leave production deployment disabled unless you explicitly want
Supabase to deploy migrations to the production project.

Supabase branching applies SQL migrations from `supabase/migrations/`;
it does not run the Django migrations under `src/apps/*/migrations/`. Add
equivalent Supabase SQL migrations before relying on Supabase preview branches
to create the application's schema. Keep database connection strings and
other credentials out of Git.

## Inspecting PostgreSQL with pgweb

pgweb provides a browser-based interface for inspecting and querying the
PostgreSQL database. Start it after PostgreSQL is running:

```shell
pgweb \
  --host localhost \
  --port 5432 \
  --user kanya \
  --pass kanya \
  --db kanya \
  --listen 1234
```

Open `http://localhost:1234` in your browser. Replace the connection values with
the database settings from your `.env` file if they differ from the local setup.

- pgweb connects to the database on port `5432` and serves its web interface on
  port `1234`.
- Keep pgweb local and stop it when you are done; do not expose the database
  administration interface or its credentials to an untrusted network.

## Authentication and users

The shared PostgreSQL schema is owned by Django models and migrations in the
`apps/users` and `apps/authentication` feature apps. Apply it with:

```shell
uv run python src/manage.py migrate
```

After pulling backend changes, run migrations before starting the API. The
social, interest-category, and call APIs depend on the latest users and
communications migrations. Missing migrations can cause social-permission
`403` responses or database-related `500` responses. Check which migrations are
applied and update the database:

```shell
uv run python src/manage.py showmigrations users communications
uv run python src/manage.py migrate
```

A `403` may still be expected when the authenticated account's role does not
grant access to a role-restricted endpoint, such as creator/client discovery.

For Google sign-in, the client sends its Google ID token to
`POST /api/v1/auth/google/`. The backend validates the token audience against
`GOOGLE_CLIENT_ID`. For Firebase phone sign-in, the client completes Firebase's
SMS/OTP flow and sends the resulting Firebase ID token to
`POST /api/v1/auth/firebase/`. The backend validates it against
`FIREBASE_PROJECT_ID` using Firebase Application Default Credentials; in
deployment, provide credentials through `GOOGLE_APPLICATION_CREDENTIALS` or the
platform's workload identity. Do not commit provider credentials.

Both sign-in endpoints require `id_token` and `device_id`; `device_name`,
`platform`, and `app_version` are optional. The API returns a short-lived KANYA
bearer access token and a one-time opaque refresh token. Refresh tokens are
stored only as keyed hashes, rotated at `POST /api/v1/auth/refresh/`, and reuse
of an old token revokes its session. Revoke the current session with
`POST /api/v1/auth/logout/` and its bearer access token.

Authenticated user endpoints:

- `GET` / `PATCH /api/v1/users/me/` (name and username)
- `GET` / `PATCH /api/v1/users/me/profile/`
- `GET` / `PATCH /api/v1/users/me/preferences/`
- `GET /api/v1/users/creators/` for clients and `GET
  /api/v1/users/clients/` for creators
- `GET /api/v1/users/interest-categories/`; update profile interests with
  `PATCH /api/v1/users/me/profile/` and an `interests` array of category UUIDs
- `GET /api/v1/users/friends/?category=music` to filter accepted friends by an
  active interest category (omit `category` to list all friends)
- `GET /api/v1/users/me/followers/`, `GET
  /api/v1/users/me/following/`, `POST /api/v1/users/{id}/follow/`, and
  `DELETE /api/v1/users/{id}/follow/`
- `GET/POST /api/v1/users/friend-requests/` and
  `POST /api/v1/users/friend-requests/{id}/accept/` or `/reject/`

### Roles and administration

The users migration seeds the system roles `ADMIN`, `CREATOR`, and `CLIENT` and
their permissions. New and existing accounts receive `CLIENT` by default.
After the first user has signed in, grant the initial administrator role from
the deployment shell:

```shell
uv run python src/manage.py grant_admin_role --email admin@example.com
```

Admin endpoints require a valid KANYA bearer token and the relevant role
permission:

- `GET /api/v1/admin/users/` and `POST /api/v1/admin/users/{id}/status/`
  (suspend or restore with `{"action":"suspend","reason":"..."}` or
  `{"action":"restore"}`)
- `GET /api/v1/admin/roles/`, `POST /api/v1/admin/users/{id}/roles/`, and
  `DELETE /api/v1/admin/users/{id}/roles/` (body: `{"role_code":"CREATOR"}`)
- `GET/POST /api/v1/admin/interest-categories/` and
  `GET/PATCH/DELETE /api/v1/admin/interest-categories/{id}/` (DELETE
  deactivates the category without deleting saved profile interests)

Suspending an account revokes its active sessions. A suspended account cannot
authenticate or use existing access tokens.

### Chat, calls, live streams, and Agora

KANYA stores conversations, group participants, messages, call sessions, and
live-stream sessions. The communication provider interface is separate from
these records so a provider adapter and the active route can be replaced
without changing the KANYA domain models.

Available endpoints include:

- `GET/POST /api/v1/communications/conversations/`
- `GET /api/v1/communications/chat-contacts/` (other active users in a
  conversation with at least one non-deleted message)
- `GET/POST /api/v1/communications/conversations/{id}/messages/`
- `POST /api/v1/communications/chat/token/`
- `GET /api/v1/communications/calls/?category=incoming|missed|successful&call_type=audio|video`
  for call history; the filters can be used independently
- `POST /api/v1/communications/calls/`, then
  `POST /api/v1/communications/calls/{id}/join/`, `/leave/`, or `/end/`;
  `GET /api/v1/communications/calls/{id}/`; recipients can answer with `/join/`,
  decline with `/reject/`, or mark a timed-out ringing call missed with `/missed/`.
  The `incoming` history category returns one-to-one calls currently ringing for
  the authenticated recipient.
- `POST /api/v1/communications/live-streams/`, then
  `POST /api/v1/communications/live-streams/{id}/start/`, `/join/`, `/leave/`,
  `/co-hosts/`, or `/end/`

Call and live-stream creation accept an optional `Idempotency-Key` header
(1-128 characters) so clients can safely retry a creation request without
creating another provider room.

Agora remains installed and remains the seeded default route. KANYA chat stays
provider-independent and its existing Agora Chat token endpoint is unchanged.
Daily is an additional adapter for audio/video calls, group calls, and
interactive live rooms. Routes select one provider per capability and
environment; an administrator can switch a route without changing active
sessions, which continue using their stored provider mapping.

Configure Daily outside the database using `DAILY_API_KEY` and `DAILY_DOMAIN`.
Optional controls are `DAILY_API_BASE_URL`, `DAILY_HTTP_TIMEOUT_SECONDS`,
`DAILY_MEETING_TOKEN_TTL_SECONDS`, `DAILY_ROOM_TTL_SECONDS`, and
`DAILY_MAX_ROOM_PARTICIPANTS`. Configure the public Daily domain through
`PUT /api/v1/communications/admin/providers/daily/config/` with
`{"domain":"<your Daily domain>"}` (or omit `domain` to use `DAILY_DOMAIN`).
The API key is resolved only from the environment and is never returned or
stored in PostgreSQL. Daily rooms are private, expire, start with audio/video
off, and have Daily room chat disabled; KANYA conversations remain the chat
system. Hosts receive elevated room permissions; co-hosts and audience members
receive separate permissions, with audience publishing disabled.

Configure Agora as before: set `AGORA_APP_CERTIFICATE` outside the database and
`AGORA_TOKEN_TTL_SECONDS` (1-86400), then configure its public App ID through
`PUT /api/v1/communications/admin/providers/agora/config/` with
`{"app_identifier":"<32-character Agora App ID>"}`. Raw Agora certificates are
never accepted or stored by the API. Switch a supported capability with
`PUT
/api/v1/communications/admin/providers/routes/{capability}/` and
`{"provider_code":"daily","is_enabled":true}` or
`{"provider_code":"agora","is_enabled":true}`. Daily supports the `audio`,
`video`, and `live_stream` routes; `chat` remains Agora/KANYA-only. Set
`KANYA_ENVIRONMENT` to match the deployment; development routes are seeded for
Agora, so Daily must be configured and selected explicitly.

Register `POST /api/v1/communications/webhooks/daily/` as a Daily webhook and
set `DAILY_WEBHOOK_HMAC_SECRET` to the webhook's Base64 HMAC secret. The handler
verifies `X-Webhook-Signature` and `X-Webhook-Timestamp`, rejects stale
deliveries, and deduplicates Daily participant events by event type and
participant session ID. It stores verified webhook events for audit and updates
matching KANYA call/stream lifecycle records. Subscribe to `meeting.started`,
`meeting.ended`, `participant.joined`, and `participant.left` at minimum.

Daily rooms here are interactive meeting rooms. HLS/RTMP broadcasting is not
enabled: verify the Daily account's product entitlements and audience limits
before adding a broadcast path.

The frontend uses Agora RTM for live message notifications and the backend REST
API as the durable message history. It uses Agora RTC for audio/video media;
call invitations are discovered through the authenticated `incoming` history
endpoint while the app is active. The included `agora-token-builder` package
currently generates the compatible legacy AccessToken format; verify the token
format against the Agora project and deployed SDK versions before production
rollout. Agora recommends AccessToken2 for new token-server deployments.

The backend never receives the Firebase SMS code itself. The supplied
`auth_challenges` table remains for the email-OTP use case in the shared schema;
it is not used for Firebase phone verification.

Interactive API documentation is available at:

- Swagger UI: `http://127.0.0.1:8000/api/docs/`
- ReDoc: `http://127.0.0.1:8000/api/redoc/`
- OpenAPI schema: `http://127.0.0.1:8000/api/schema/`

Swagger documents the health check, authentication, user, admin, and
communication endpoints. Use the **Authorize** control in Swagger UI to enter
a KANYA access token for endpoints marked as requiring bearer authentication.

API errors use the same JSON envelope:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "details": {
      "id_token": ["This field is required."]
    }
  }
}
```

Validation errors include field-level `details`; other errors use `null`.
Unexpected server errors return a generic message, while diagnostic logs record
the request method/path, status, error code, and exception type without logging
request bodies or token values.

## Quality checks

The configured quality checks are:

```shell
uv run ruff check .
uv run ruff format --check .
uv run basedpyright
uv run mypy src
uv run pytest
uv run coverage run -m pytest
uv run python src/manage.py check
uv run python src/manage.py spectacular --file /tmp/kanya-openapi.yaml --validate
uv run bandit -c pyproject.toml -r src
uv run pip-audit
uv run pre-commit run --all-files
```

Install the hooks once per checkout:

```shell
uv run pre-commit install
```

## Architecture

Application code lives under `src/`. Persistence boundaries are represented by
interfaces in `apps/core/dao/interfaces.py`, with Django-backed implementations
in `apps/core/dao/impl.py`. API views depend on the interface rather than directly
on ORM details. The `apps/users` and `apps/authentication` feature apps follow the
linked practices guide's `services/interface/` and `services/impl/` structure.
Each service interface is a typed `Protocol`; the implementation is injected by
the view layer. Only layers used by a feature are present.
