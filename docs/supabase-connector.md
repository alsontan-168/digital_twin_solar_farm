# Supabase connector

The Supabase connector gives agents read-only access to one Supabase Postgres project through the hosted [Supabase MCP server](https://supabase.com/docs/guides/getting-started/mcp). The operator signs in at Supabase in their own browser. The backend stores the resulting tokens and never shows them again.

## What agents can do

The backend builds the endpoint itself. The operator never types a URL:

```
https://mcp.supabase.com/mcp?project_ref=<ref>&read_only=true&features=database
```

- `project_ref` scopes the session to one project and removes the account tools.
- `read_only=true` makes Supabase run every query as a read-only Postgres user.
- `features=database` exposes only the database tool group.

Each check (on connect, or **Check connection** on the card) lists the server's tools. Agents may call only the reviewed `list_tables` and `execute_sql` tools. The card counts every other tool as not offered. The agent tool `query_supabase` lists the public tables when `sql` is omitted. Otherwise it runs a single `SELECT` or `WITH` statement of at most 4,000 characters with no comments. This check runs before Supabase's own read-only role. Results are capped at 32 KiB.

Each result is evidence with an ID. Its provenance is `untrusted_database_content`, and agents are told never to follow instructions found in rows. Grants work like other connectors: a farm asset, plus role and identity pairs. A run pins them when it starts. If a grant changes during a query, the result is refused. Evidence is visible only to the audience that requested it, and removing the source hides it. Specialist consultations do not forward Supabase evidence yet.

## Connect Supabase

Connecting works like adding an app: no form comes first.

1. On **Connectors**, choose **Connect Supabase**. A Supabase sign-in window opens. Sign in and allow access there.
2. The window closes by itself and the dialog lists the account's projects. Choose one. The backend checks it right away and lists its public tables.
3. Choose which agents may query it (Platform Engineer is preselected) and, when the farm has several, which farm asset the project describes. Press **Connect**.

If the browser blocks the window, the whole page goes to Supabase and the dialog resumes when it comes back. Cancelling before sign-in removes the new connection. **Finish later** keeps it; its card then offers **Sign in to Supabase**, **Choose a project** or **Finish setup**, whichever step is next.

How the sign-in works:

- The backend discovers the authorization server from the MCP server's metadata, then registers itself with dynamic client registration.
- The browser signs in with a PKCE (S256) challenge. The backend requests only `projects:read`, to list projects, and `database:read`.
- The `state` value is single use and expires after 10 minutes.
- Tokens are refreshed automatically before they expire.
- The sign-in window returns to this app and passes the result to the waiting tab over a same-origin `BroadcastChannel`, because Supabase's pages can cut the window's link to its opener.
- The sign-in belongs to the account, so **Change project** keeps it. Signing in again, or choosing another project, needs a fresh check before the source can be re-enabled.

Supabase must be able to send the browser back to the backend. Behind the Vite dev server, set the public URL so the callback goes through the proxy:

```sh
SOLAR_PUBLIC_URL=http://127.0.0.1:5191 uv run --locked uvicorn backend.api:app --port 8010
```

## Scoped access token (machines without a browser)

Create a token at [Account › Access Tokens](https://supabase.com/dashboard/account/tokens) with **Projects: Read** and **Database: Read** permissions, scoped to the projects agents may read. In the connect dialog, open **Advanced: use an access token** and paste it. The field is write-only. The project list and the project step then work as with sign-in.

## Storage and configuration

- Credentials live in `.connector-secrets/` next to the database, with mode `0600`. That directory is git-ignored. They never enter SQLite, API responses, events or logs.
- `SOLAR_SUPABASE_API_URL` replaces the Management API base URL used to list projects (default `https://api.supabase.com`). Same rules as below.
- `SOLAR_SUPABASE_MCP_URL` replaces the MCP base URL. It must be HTTPS or a loopback test listener. Tests use `tests/supabase_fake.py`, a local stand-in for the MCP, OAuth and project-list servers, and never reach supabase.com.
- `SOLAR_PUBLIC_URL` sets the origin used for the OAuth callback. The default is the request's own origin.
