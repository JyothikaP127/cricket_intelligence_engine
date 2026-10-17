# Deployment templates

- `vercel.example.json` — copy to `frontend/vercel.json` and replace `BACKEND_HOST` with the
  backend's host name once it exists. It proxies `/api/*` to the backend (same-site cookies,
  no CORS), adds the `x-origin-secret` header from the Vercel environment variable
  `ORIGIN_SECRET` (same value as the backend's `TRUSTED_PROXY_SECRET`), disables CDN caching of
  proxied responses, serves built files, and falls back to `index.html` for client-side routes.

See [../docs/deployment.md](../docs/deployment.md) for the full procedure. Never commit secret
values: they are set only in each provider's dashboard.
