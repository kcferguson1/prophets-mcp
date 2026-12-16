# How claude.ai custom connectors sign in to a remote MCP server

Research for [#16](https://github.com/kcferguson1/prophets-mcp/issues/16) (map: [#12](https://github.com/kcferguson1/prophets-mcp/issues/12)). Sources read 2026-12-15.

**Library in use:** `server.py` imports `from mcp.server.mcpserver import MCPServer`, which is the official `mcp` Python SDK (the class formerly called FastMCP). `uv.lock` pins `mcp` 2.3.0 (released 2026-10-02). It is **not** the standalone `fastmcp` package.

## 1. Sign-in options claude.ai supports

Anthropic's developer docs list these authentication types for remote MCP servers ([Authentication for connectors][auth]):

| Type | What it is | Custom connector availability |
| - | - | - |
| `none` | No auth. "the server accepts requests from anyone who has its URL" | Default |
| `oauth_cimd` | OAuth 2.0 + Client ID Metadata Document (Claude's client hosted by Anthropic) | Default |
| `oauth_dcr` | OAuth 2.0 + Dynamic Client Registration (RFC 7591) | Default |
| Your own OAuth client | Client ID (+ optional secret) typed into the Add dialog; register `https://claude.ai/api/mcp/auth_callback` | Custom connectors ([add-unlisted][add]) |
| `static_headers` | Fixed API key / bearer token sent as a request header on every call, entered once by the person adding the connector | "Custom connectors on Free, Pro, Max, Ultra, Team, and Enterprise plans" |

Details from the same pages:

- **Static header**: standard names `authorization`, `x-api-key`, `x-auth-token` work without approval; other header names need Anthropic approval. The value is sent exactly as typed, so an `Authorization` value must include `Bearer ` (or pick "Send as: Authorization: Bearer"). Up to four headers. Settings can't be changed after adding; remove and re-add instead ([add-unlisted][add]).
- **OAuth specifics**: Claude needs a `401` (it ignores `WWW-Authenticate` on a `200`), uses only the first `authorization_servers` entry, always sends S256 PKCE, prefers CIMD only if the AS metadata advertises `client_id_metadata_document_supported: true` and `none` in `token_endpoint_auth_methods_supported` (else DCR), gives discovery/registration/token endpoints 10 s, and doesn't support `client_credentials` ([auth]).
- **Refresh**: Claude refreshes on `401` and up to 5 minutes before expiry; requests `offline_access` if listed in `scopes_supported` ([auth], [help]).

**Web vs phone.** One auth infrastructure "backs claude.ai, Claude Desktop, Claude mobile, Claude Code, and Cowork, so the requirements here apply to all of them" ([auth]). The hosted apps (web, desktop, mobile) all use the one callback `https://claude.ai/api/mcp/auth_callback` ([auth]). The "Claude mobile app" supports remote connectors ([getting started][where]), and connectors added in claude.ai "are saved to your account, so you have them in chat on the web, desktop, and mobile" ([extend overview][extend]). The documented *add* steps are web-only; I found no doc for adding a custom connector from the phone, so the safe instruction is **add on the web, then use on the phone**.

**By plan.** Custom connectors by URL work on Free, Pro, Max, Ultra, Team and Enterprise. **Free is limited to one custom connector.** On Team/Enterprise only an Owner (or an Enterprise custom role) can add one, for the whole org ([add-unlisted][add], [help]). On Team/Enterprise a static header is one shared credential for the whole org ([auth]). On Free/Pro/Max each person adds the connector to their own account, so each invitee can enter **their own** token.

## 2. Secret in the URL

- **Query token (`?token=`)**: Anthropic says "Never accept it in the URL: don't read tokens from query parameters ... URLs end up in server logs, proxies, and browser history" ([auth]). The MCP spec says access tokens "MUST NOT be included in the URI query string" ([spec, Token Requirements][spec]).
- **Unguessable path** (e.g. `/mcp/3f9c…`, with the server in `none` mode): not forbidden by name, and it would technically work, since claude.ai just calls the URL. But the docs describe `none` as "anyone with access to the server URL can use the connector" ([add-unlisted][add]). Risks:
  - The secret sits in request logs (Fly's proxy and app logs record paths), in any screenshot of the connector settings, and in anything an invitee pastes or forwards.
  - One shared path means you can't remove one person without re-inviting everyone. Per-person paths fix that, but then the "who is this" check is a hand-rolled router doing what the header option already does.
  - Anthropic's egress IPs are shared by all customers, so the IP can't stand in for identity ("don't use them as your only access control") ([IP addresses][ips]).
- **Verdict:** usable only as a stopgap. The static header option costs the same effort and keeps the secret out of URLs and logs.

## 3. Telling invitees apart and refusing everyone else

### Option A: per-invitee bearer token (static header), least code

Each invitee adds the connector on the web with **Sign-in: API key, Send as: Authorization: Bearer** and pastes a token you gave them. The server keeps a list of token hashes mapped to names and returns `401` for anything else.

With the `mcp` SDK already used, this is a `TokenVerifier` (an object with one `async verify_token(token) -> AccessToken | None` method, `mcp/server/auth/provider.py`) passed to `MCPServer(..., auth=AuthSettings(...), token_verifier=...)`. The SDK then wraps the MCP endpoint in `RequireAuthMiddleware`, which returns `401` without a valid token (`mcp/server/mcpserver/server.py`). `AuthSettings.issuer_url` is a required field even though no OAuth server exists; set it to a placeholder and leave `resource_server_url=None` so no OAuth discovery document is published. Tools can read who is calling with `mcp.server.auth.middleware.auth_context.get_access_token()` (its `client_id` holds the invitee name), which is also what per-user rate limits would key on.

Checked locally against `mcp` 2.3.0 with a throwaway script (not committed): no token → `401`, wrong token → `401`, listed token → `200` with the `initialize` result.

- **Pros**: about 10 lines, no dependency, no third-party account, no storage beyond an env var/secret (`fly secrets set`). Revoke one person by deleting their hash. Works on every plan, web and phone (the header is stored on the account).
- **Cons**: the token is a long-lived shared secret. If an invitee leaks it, anyone can use it until you remove it. Rotating means the invitee removes and re-adds the connector. No sign-in screen. On a Team plan it would be one token for the whole org (not relevant for individual invitees). Uses up a Free user's single custom-connector slot (true for every option).

### Option B: OAuth through a hosted provider, MCP server verifies JWTs

Point the server's protected resource metadata at a hosted authorization server that already speaks MCP (CIMD and/or DCR), and verify its JWTs in a `TokenVerifier`. This is the SDK's resource-server mode (`AuthSettings(issuer_url=..., resource_server_url="https://<app>.fly.dev/mcp", validate_token_resource=True)`; the SDK then serves `/.well-known/oauth-protected-resource` and adds `resource_metadata` to the `401`). The SDK's [`simple-auth` example][sdkex] shows the split AS/RS layout.

- **WorkOS AuthKit**: "First 1M MAUs" free ([pricing][workos-price]). MCP guide: enable CIMD (off by default) and/or DCR under Connect → Configuration; verify tokens against `https://<authkit_domain>/oauth2/jwks`; `aud` matches the requested `resource` ([AuthKit MCP][workos-mcp]). **Not confirmed**: the guide doesn't say the access token carries an `email` claim, or how to stop strangers signing up. You'd allowlist on `sub` (user ID) after each invitee's first sign-in, or look up the email via the WorkOS API.
- Others that market MCP auth with free tiers (Auth0, Descope, Stytch, Scalekit, Clerk): not checked against primary pricing pages in this pass.
- **Pros**: real sign-in (Google/GitHub/email), short-lived tokens with refresh, nothing secret to hand out, per-person identity.
- **Cons**: new dependency for JWT/JWKS verification (e.g. `PyJWT[crypto]`), a third-party account, and the allowlist is still yours to write. The provider will happily sign up anyone. Your server must refuse those who aren't on the list. More moving parts to debug (Claude's 10 s endpoint limits; AS must be reachable from Anthropic's egress range).

### Option C: GitHub/Google sign-in proxied by the server itself

The authorization server lives in the same Fly app and hands off to GitHub or Google (which have no DCR/CIMD of their own).

- **With the current `mcp` SDK**: implement `OAuthAuthorizationServerProvider` (register/authorize/exchange code/refresh/load token, about 9 methods), plus the upstream GitHub callback and persistent storage for clients and tokens. That's a few hundred lines; the SDK example is the template.
- **With the standalone `fastmcp` package** (would replace the `mcp` import, a dependency change): `GitHubProvider(client_id, client_secret, base_url)` extends `OAuthProxy`, which presents DCR and CIMD (CIMD from fastmcp 3.0.0) to Claude ([OAuth proxy docs][fmcp-proxy]). It needs persistent `client_storage` and an explicit `jwt_signing_key` "for production". With stateless Fly machines that means a volume or Redis. The docs describe **no email/user allowlist**, so you'd still add a check on the GitHub login in a verifier or middleware.
- **Pros**: free (GitHub/Google OAuth apps cost nothing), familiar sign-in, no third-party auth vendor.
- **Cons**: the most code or a library swap. Server becomes stateful (token store survives restarts). Security-sensitive code to own.

## 4. What claude.ai needs from the server

- **Public HTTPS on port 443**: "Claude connects to the server from Anthropic's infrastructure, so make sure that Claude can reach it from the public internet on port 443" ([add-unlisted][add]). Fly's `*.fly.dev` TLS meets this. OAuth endpoints and redirect URIs must be HTTPS ([spec, Communication Security][spec]).
- **Transport**: enter the HTTPS URL of the MCP endpoint, e.g. `https://mcp.example.com/mcp`. A URL ending in `/sse` selects the older SSE transport. "Advanced > Transport" should be left alone unless needed ([add-unlisted][add]). The current `streamable-http` + `stateless_http=True` fits.
- **Callback URL** (OAuth only): `https://claude.ai/api/mcp/auth_callback` for web, desktop and mobile. Claude Code uses its own CIMD and a loopback redirect on any port ([auth]).
- **IP allowlisting**: optional. Connector traffic comes from `160.79.104.0/21` or `153.61.216.0/21` (allow `153.61.208.0/20` to cover both). These "don't change without notice" but are shared by all Anthropic customers, so they're not access control on their own ([IP addresses][ips]). With OAuth, the authorization server must be reachable from the same range ([auth]).
- **OAuth only**: `401` + `WWW-Authenticate: Bearer resource_metadata="…"`. The PRM `resource` must equal the URL exactly as entered. S256 PKCE is advertised. `/token` accepts form-urlencoded. Refresh errors use `invalid_grant`. Rotate refresh tokens for public clients ([auth], [spec]).

## Recommendation

1. **Option A, per-invitee bearer token (recommended to start).** About 10 lines in `server.py` with the SDK already installed, $0, works for Free/Pro/Max invitees on web and phone, individually revocable, and it fits a small capped group. The main risk is a leaked token, which is mitigated by one token per person, logging the invitee name per call, and revoking on sight.
2. **Option B, hosted OAuth (WorkOS AuthKit free tier) + JWT verification and a `sub`/email allowlist.** Pick this if handing out secrets feels wrong or the group grows. Costs a dependency and a vendor account, still $0.
3. **Option C, self-hosted GitHub/Google OAuth proxy.** Pick this only if a vendor is unacceptable. Most code, or a switch to the `fastmcp` package, plus persistent token storage on Fly.

Rejected: no auth (violates invite-only), query-string token (forbidden by Anthropic and the MCP spec), secret path (works, but leaks via logs and can't revoke one person cleanly).

## Not confirmed

- Whether a custom connector can be **added** from the iOS/Android app (docs only show web steps; using one on mobile is documented).
- Whether WorkOS AuthKit access tokens include `email`, and whether AuthKit can block self sign-up for MCP sign-in.
- Free-tier terms of Auth0, Descope, Stytch, Scalekit and Clerk for MCP auth (not checked against primary pricing pages).
- Whether claude.ai will try OAuth discovery if a static-header connector gets a `401` (only matters for a wrong token, where failing is the goal anyway).

[auth]: https://claude.com/docs/connectors/building/authentication
[add]: https://claude.com/docs/connectors/custom/remote-mcp
[help]: https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp
[where]: https://claude.com/docs/connectors/getting-started#where-connectors-work
[extend]: https://claude.com/docs/extend/overview#where-your-connectors-skills-and-plugins-are-available
[ips]: https://platform.claude.com/docs/en/api/ip-addresses
[spec]: https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization
[sdkex]: https://github.com/modelcontextprotocol/python-sdk/tree/main/examples/servers/simple-auth
[workos-mcp]: https://workos.com/docs/authkit/mcp
[workos-price]: https://workos.com/pricing
[fmcp-proxy]: https://gofastmcp.com/docs/servers/auth/oauth-proxy
