# Operations dashboard

React Router renders Overview, Assets, Discovery and Run history in the
existing Tailwind shell. Other integration pages remain placeholders.
Overview shows the [API](api.md) summary, first 100 provider instances
and five recent outcomes. Type totals, descriptions and diagnostic
messages aren't in the API. Use Apply filters to search, then select an
asset for reconciled attributes, identifiers and historical evidence.

React Query keys reads by path and filters. Lists request five rows plus
one lookahead. The shared fetch client aborts stale reads and times out
after five seconds. Zod validates JSON at runtime because TypeScript
alone cannot validate untrusted data. Errors show safe local messages.
Refresh explicitly after a failure. Health checks for providers are manual.

Start discovery sends only an enabled provider identity. A 202 opens
the run page. It polls every 1.5 seconds for up to two minutes while
visible, then offers manual refresh. Navigation stops tracking. Cancellation
is cooperative. Terminal results invalidate inventory queries. Check history
before resubmitting after a timeout or conflict. Writes never retry automatically.

## Local trust boundary

Use the [development guide](../development.md). A small Node server serves
only built assets and selected same-origin operations. This keeps Vite
source serving and hot reload outside the bearer boundary. It binds IPv4
loopback, checks Host and Origin, requires a custom request header and
exact Origin on writes, disables framing and provides no CORS grants.
Only the configured loopback API port receives credentials. Redirects,
arbitrary methods, target fields and client headers aren't forwarded.

Every local process and browser user is trusted. Headers prevent browser
cross-site writes but cannot authenticate local clients. Keep both ports
private, never forward them, and use a trusted backend. External deployment
requires TLS, browser authentication, per-user authorization, session and
CSRF controls, audit logs and rate limits. See [security](security.md).
