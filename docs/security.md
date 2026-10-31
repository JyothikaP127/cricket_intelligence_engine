# Security: accounts and sessions (Phase 7)

Accounts exist only so users can keep **favourite players** and **saved comparisons**. Every
statistics endpoint stays public and read-only. Implementation: `backend/app/auth/`
(passwords, tokens, sessions, CSRF, rate limits), routers `backend/app/api/v1/auth.py` and
`backend/app/api/v1/me.py`, tables in migration `0004`.

## Design summary

| Concern | Decision |
|---|---|
| Passwords | Argon2id (`argon2-cffi`, library defaults; hashes rehashed if parameters change). 12–128 characters, no leading/trailing spaces, at least 5 distinct characters, not on a common-password deny-list, must not contain the part of the email before `@` (when it is 4+ characters). Only the hash is stored; it never appears in any response or log |
| Login errors | One generic 401 `invalid_credentials` ("Invalid email or password.") for unknown emails and wrong passwords; unknown emails still run a dummy Argon2 verification so timing does not reveal which emails exist |
| Access token | HS256 JWT (PyJWT), 15 minutes, claims `sub` (user), `sid` (session), `iat`, `exp`, `typ`. Signed with `JWT_SECRET`. **Every request also checks that the session row is still active**, so logout and revocation take effect immediately |
| Refresh token | Opaque 256-bit random value; only its SHA-256 hash is stored (`refresh_tokens`). Valid 14 days, rotated on every use. Presenting an already-used token **revokes the whole session** (`revoked_reason = token_reuse`) — theft detection |
| Session lifetime | Absolute maximum of 30 days (`AUTH_SESSION_MAX_DAYS`) regardless of refreshes |
| Cookies | `ci_access` (Path `/api`) and `ci_refresh` (Path `/api/v1/auth`), both `HttpOnly`; `Secure` in production (cannot be disabled there); `SameSite` configurable (default `Lax`). JavaScript never reads either token |
| CSRF | Unsafe requests (POST/PUT/PATCH/DELETE) that use a session must send `X-CSRF-Token`. The token is `HMAC-SHA256(JWT_SECRET, "csrf:" + session_id)`, returned in the JSON of login/register/session/refresh and kept **in memory only** by the frontend. It works for a cross-site frontend because it does not depend on reading a cookie |
| Origin check | Unsafe requests carrying an `Origin` header must come from the API's own origin or a configured `CORS_ORIGINS` entry (403 `origin_not_allowed`). `/auth/refresh` is CSRF-exempt (it has no session yet) but Origin-checked and requires the path-scoped refresh cookie |
| Rate limits | Stored in `auth_attempts` with SHA-256-hashed keys (no raw IPs/emails): 5 failed logins per email and 30 per IP per 15 minutes; 10 registrations per IP per hour → 429 `too_many_attempts` with `Retry-After`. A successful login clears that email's failures |
| Authorisation | Every `/me/*` query is scoped by the authenticated user ID. Another user's saved comparison returns **404** (`comparison_not_found`), never 403, so IDs cannot be probed |
| Saved comparisons | Only the configuration (players, format, shared filters, title) is stored; results are recalculated on every view. Maximum 200 per user (409 `limit_reached`) |
| CORS | `allow_credentials=True`, explicit origins only (`*` rejected in production), allowed headers `Content-Type`, `X-CSRF-Token`, `X-Request-ID` |

## Session flow

1. `POST /auth/register` or `POST /auth/login` → sets both cookies, returns `{user, csrf_token}`.
2. On page load the frontend calls `GET /auth/session`. If the access token has expired (401) it
   calls `POST /auth/refresh` **once**; concurrent callers share one in-flight refresh.
3. Any account request that gets 401 refreshes once and retries; if refresh fails, the app
   marks the user logged out and sends them to `/login?next=…` with "Your session has ended".
4. `POST /auth/logout` revokes the current session (204) and clears cookies;
   `POST /auth/logout-all` revokes every session of the user.
5. Post-login redirects accept **internal paths only** (`/…`, not `//…` or URLs) — no open
   redirects.

## Configuration

All variables are documented in [`.env.example`](../.env.example).

| Variable | Default | Notes |
|---|---|---|
| `JWT_SECRET` | random per process (dev/test) | **Required in production, ≥ 32 characters.** Changing it logs everyone out. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `AUTH_ACCESS_TOKEN_MINUTES` | 15 | 1–60 |
| `AUTH_REFRESH_TOKEN_DAYS` | 14 | 1–90 |
| `AUTH_SESSION_MAX_DAYS` | 30 | 1–365 |
| `AUTH_COOKIE_SECURE` | empty = production only | `false` is rejected in production |
| `AUTH_COOKIE_SAMESITE` | `lax` | `none` requires Secure cookies |
| `AUTH_COOKIE_DOMAIN` | empty (host-only) | Leave empty unless the API and frontend share a parent domain on purpose |
| `AUTH_LOGIN_MAX_FAILURES`, `AUTH_LOGIN_IP_MAX_FAILURES`, `AUTH_LOGIN_WINDOW_MINUTES`, `AUTH_REGISTER_MAX_PER_HOUR` | 5, 30, 15, 10 | Rate limits |

### Production requirements (deployment phase)

- Set a strong `JWT_SECRET` in the hosting provider (never in Git or a `VITE_*` variable).
- HTTPS end to end; cookies are `Secure` automatically when `APP_ENV=production`.
- **Frontend and API on different sites** (e.g. `*.vercel.app` and `*.onrender.com`): browsers
  only send cookies cross-site with `AUTH_COOKIE_SAMESITE=none` (+ Secure), and some browsers
  block third-party cookies entirely. Preferred alternative: serve the API under the frontend's
  own domain via a rewrite/proxy (`/api/*` → backend), keep `SameSite=Lax`, and leave
  `VITE_API_BASE_URL` empty.
- `CORS_ORIGINS` must list the exact frontend origin(s).
- Per-IP rate limits need the real visitor IP. Behind the frontend proxy, set
  `TRUSTED_PROXY_SECRET` (the proxy adds it as `X-Origin-Secret`; requests without it are refused
  with 403 `direct_access_forbidden`) and `CLIENT_IP_HEADER` (e.g. `x-real-ip`). The header is
  trusted only on requests that carried the secret, so it cannot be forged by calling the API host
  directly. Without this, the socket peer is used. See deployment.md.
- Every `/api` response is sent with `Cache-Control: no-store` so no CDN or proxy caches
  personal data.
- Apply migration `0004` (`python -m alembic upgrade head`) before deploying the new code.

## Password reset (migration 0007)

Flow: the login page links to `/forgot-password` → `POST /auth/password-reset/request {email}` →
an email with a link `PUBLIC_SITE_URL/reset-password#token=…` → `/reset-password` →
`POST /auth/password-reset/confirm {token, password}` → log in with the new password.

| Concern | Decision |
|---|---|
| Token | `secrets.token_urlsafe(32)` (256 bits). Only its **SHA-256** is stored (`password_reset_tokens.token_hash`); the raw value exists only in the email |
| Expiry and reuse | Valid `PASSWORD_RESET_TOKEN_MINUTES` (default 30). **Single use** (`used_at`). A newer request deletes the account's older unused tokens; a successful reset deletes the rest |
| No enumeration | The request answers **202 with the same message** for registered and unknown addresses. The email is sent in a background task after the response, so the response time does not depend on delivery. An inactive account gets no email |
| Rate limits | Per IP: `PASSWORD_RESET_MAX_PER_IP_PER_HOUR` (10) → 429. Per address: `PASSWORD_RESET_MAX_PER_EMAIL_PER_HOUR` (3) → further requests are **dropped silently** (a 429 per address would confirm it is being targeted). Failed redemptions (unknown, expired, used) per IP: `PASSWORD_RESET_CONFIRM_MAX_FAILURES_PER_IP` (10/hour) → 429. Brute force is pointless anyway with 256-bit tokens |
| After a reset | The new password follows the registration policy (422 keeps the link usable). **Every session of the account is revoked** (`revoked_reason = password_reset`), so stolen sessions and refresh tokens stop working; login failures for the address are cleared. The user logs in again |
| Token secrecy | The token is in the URL **fragment**, which browsers never send to servers (not in Vercel/App Service logs, proxies or `Referer`). The reset page reads it once and removes it from the address bar and history (`history.replaceState`). It is sent to the API only in a JSON body. The API never logs it or returns it; the link host comes from `PUBLIC_SITE_URL`, never from request headers (no host-header poisoning) |
| Delivery | `EMAIL_BACKEND`: `disabled` (default; the request answers 503 `email_unavailable` and the page says reset is not available yet), `file` (development: `.eml` files in `EMAIL_OUTBOX_DIR`), `smtp` (production; TLS required via STARTTLS or SSL). Log lines name only the message kind, never addresses or content |

## Changing the password and deleting the account

- **Change password** (`POST /me/password`, account page): needs a session, the CSRF token and
  the **current password**. Wrong current passwords answer **403** `incorrect_password` (a 401
  would make the client end the session) and are limited to `AUTH_REAUTH_MAX_FAILURES` (5) per
  account per 15 minutes (429). The new password must pass the same policy and differ from the
  current one. **Every other session is revoked** (`password_changed`); the current one stays
  signed in. Outstanding reset links are deleted.
- **Delete account** (`POST /me/delete-account`, account page "Delete account"): the page explains
  that deletion is permanent; the request needs the CSRF token, the **current password**
  (same 403/429 rules) and `"confirm": "DELETE"`. In **one transaction** it deletes, explicitly
  and only for that user ID: favourites, saved comparisons, refresh tokens, sessions, reset
  tokens, rate-limit counters keyed by the account's email or ID, and finally the user row. If
  any step fails, nothing is deleted. The response clears both cookies; old access and refresh
  cookies stop working because their session rows are gone. The address can register again.
- **Shared data is never touched.** User-owned tables only *reference* shared rows (`people`,
  `teams`, `venues`); no shared table references `users`, and deletion never cascades from a
  shared table. Matches, deliveries, players, statistics and other users' data are unchanged
  (tested by comparing row counts before and after). Rate-limit rows keyed by hashed IP
  addresses are not linked to any account and expire on their own.

## Email provider (needed before password reset can be enabled in production)

No provider is configured, and none has been signed up for. The API speaks plain **SMTP**, so
any provider below works without code changes. Comparison checked on 2026-10-31 (verify current
terms before signing up):

| Provider | Free tier | Paid from | Sender setup | Notes |
|---|---|---|---|---|
| **Brevo** | 300 emails/day, no expiry | paid plans for higher volume | Verify a single sender address (DKIM on a domain recommended) | SMTP relay `smtp-relay.brevo.com:587`; works without owning a domain. **Recommended to start**: free and no domain needed |
| **Resend** | 3,000/month, 100/day | ~$20/month (50k) | **Own domain required** (DNS records) to email arbitrary users | Clean API and SMTP; best choice once the site has its own domain |
| Mailgun | ~100/day free tier | paid tiers | Own domain | Free tier details change; check before use |
| Azure Communication Services Email | none (pay as you go) | ~$0.00025 per email + data, billed to the Azure credit | Free Azure-managed `*.azurecomm.net` domain, but only ~5 emails/minute and 10/hour on it | Same cloud as the API; creates a new billable Azure resource, so it needs explicit approval |
| SendGrid | permanent free plan retired in 2025 (60-day trial) | ~$19.95/month | Own domain | Not recommended for this project |
| Amazon SES | none for new accounts beyond the trial | ~$0.10 per 1,000 | Domain + leaving the sandbox; needs an AWS account with a payment method | Not recommended (payment method) |

What is needed to activate (not done; needs approval): create a provider account, verify the
sender (`EMAIL_FROM`), create an SMTP key, then set `EMAIL_BACKEND=smtp`, `EMAIL_FROM`,
`SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, `SMTP_USERNAME`, `SMTP_PASSWORD` (secret) and
`PUBLIC_SITE_URL=https://cricket-intelligence-xi.vercel.app` in the App Service settings. Without
them production keeps `EMAIL_BACKEND=disabled`: everything else works and the reset page says
reset is not available yet. Free tiers stop sending at their limit rather than billing.

## Known limitations

- **Registration reveals existing emails**: `POST /auth/register` returns 409 `email_taken`.
  This is a usability trade-off; it is rate-limited (10 per IP per hour).
- **No email verification**: addresses are not confirmed at registration. A reset link is only
  ever sent to the registered address, so an unverified address can only lock its own owner out.
- **Password reset needs an email provider** in production (see above); until one is configured
  a forgotten password still cannot be recovered there.
- **Concurrent refresh across tabs**: two tabs refreshing with the same refresh token at the same
  moment can look like token reuse and end the session (the user simply logs in again). Within
  one tab, refreshes are de-duplicated.
- **Rate limits are database-based** (no Redis). They are adequate for this project's scale; old
  `auth_attempts` rows are pruned opportunistically, not by a scheduled job.
- The development default `JWT_SECRET` is random per process, so restarting the API logs
  everyone out locally.
- No multi-factor authentication, account lockout notifications or admin roles.

## Testing

```bash
cd backend
python -m pytest tests/test_auth_unit.py   # passwords, tokens, CSRF, settings (no database)
python -m pytest tests/test_auth_db.py     # full flows against TEST_DATABASE_URL
python -m pytest tests/test_account_management_db.py tests/test_email.py  # reset, change, delete
cd ../frontend && npm test                 # auth context, protected routes, favourites, saved comparisons
```

`test_account_management_db.py` covers: identical answers for known and unknown addresses, the
stored hash, single use, expiry, superseded links, weak passwords keeping the link usable, every
rate limit, tokens absent from logs and responses, the disabled backend (503), foreign origins;
change password with right and wrong current passwords, CSRF, the per-account limit and session
revocation; and account deletion with re-authentication, the `DELETE` confirmation, removal of
every user-owned row, unchanged cricket data and other accounts, dead old cookies, and a
simulated failure part-way that leaves everything in place.

The database tests cover registration/login/logout, generic failures, rate limits, refresh
rotation and reuse revocation, CSRF and Origin enforcement, cross-user isolation (404),
favourites, saved-comparison CRUD/limits/re-running, and that no password or hash is ever
returned.
