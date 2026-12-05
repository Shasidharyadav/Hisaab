# Cloudflare edge security for Hisaab

Use this runbook if an authorized staging hostname is proxied through Cloudflare.
The application still runs on Cloud Run and uses Firebase Authentication,
Firestore and Gemini. The baseline Cloud Armor and Cloud Run ingress controls
continue to cover the Google origin. This runbook records candidate policies and
acceptance tests. Account, plan, zone and live enforcement require staging access.
[Cloudflare skill and WAF reference](https://github.com/cloudflare/skills/tree/main/skills/cloudflare/references/waf)

## Origin and TLS

1. Scope changes to the staging hostname. Export the current zone rules and
   record the Google load balancer and Cloud Run revisions before change.
2. Proxy the staging hostname through Cloudflare to the external Google HTTPS
   load balancer. Use **Full (strict)** and a valid origin certificate for the
   hostname Cloudflare uses at the origin. Set `HISAAB_ORIGIN` and the Flutter
   API URL to the public staging HTTPS origin. Preserve Host, Origin,
   Authorization and WebSocket upgrade behavior.
3. Restrict Cloud Run to internal and Cloud Load Balancing ingress. Disable the
   default service URL where operationally compatible. Require Cloudflare-owned
   transport at the load balancer and verify it independently of Host. A shared
   Cloudflare IP allowlist is a network restriction. Zone-level origin
   authentication requires a separate verified control, such as origin mTLS
   with a dedicated client certificate when the plan and load balancer support
   it. Confirm both direct origin paths are denied before attaching traffic.
   Keep the private Cloud Tasks worker on its IAM-authenticated ingress.
   [Cloudflare Full (strict)](https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/full-strict/)
   [Authenticated Origin Pulls](https://developers.cloudflare.com/ssl/origin-configuration/authenticated-origin-pull/)
   [Cloud Run ingress](https://cloud.google.com/run/docs/securing/ingress)

## Staging rules

Apply these expressions only to the actual staging hostname. Replace
`staging.example.invalid` during review. Confirm plan-specific rule availability,
ordering and counting characteristics in the zone.

**Login rate-limit match**

```text
(http.host eq "staging.example.invalid" and http.request.method eq "POST" and
 http.request.uri.path in {"/api/login" "/api/mobile/login"})
```

Use a shared rule for both login routes. Review staging traffic before choosing
the threshold and recovery window, especially for carrier NAT. Preserve the
application's distributed per-account and global quotas. Verify the rate-limit
response is handled by both web and native clients. Avoid browser interstitials
on the native JSON authentication route. [Rate limiting parameters](https://developers.cloudflare.com/waf/rate-limiting-rules/parameters/)

**Dynamic traffic cache-bypass match**

```text
(http.host eq "staging.example.invalid" and
 (starts_with(http.request.uri.path, "/api/") or
  http.request.uri.path in {"/ws/live" "/healthz" "/sw.js"}))
```

Check the final effective cache policy for overlapping rules. Preserve the
origin's no-store policy on API responses, including localization and
unauthenticated responses. Preserve service-worker revalidation. Avoid logging
request bodies, cookies, bearer tokens, invoice images or audio in edge events.
[Cache rule settings](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)

Review managed rules with normal staging traffic. Scope any exception to the
specific rule and endpoint confirmed by a Security Event. Cloudflare WAF
inspects the initial WebSocket upgrade. Continue enforcing authentication,
periodic revocation checks, frame limits, session duration and provider quotas
in Hisaab once the connection is established.
[WAF troubleshooting](https://developers.cloudflare.com/waf/managed-rules/troubleshooting/)
[WebSockets](https://developers.cloudflare.com/network/websockets/)

## Acceptance and rollback

| Check | Required staging evidence |
|---|---|
| Origin restriction and TLS | Public staging hostname succeeds with validated HTTPS. Direct load balancer and default Cloud Run paths cannot reach application routes from unauthorized sources. |
| Web and mobile login | Both valid login clients work. Bounded test traffic triggers the shared edge rule and recovers after the window. App quotas remain enforced. |
| Cache isolation | Two isolated accounts receive their own state. Session, draft and other API responses are excluded from cache. Service-worker updates still reach clients. |
| Voice and streaming | Browser Origin and native bearer sessions connect. Invalid sessions are rejected. Streaming progress arrives incrementally. Cancellation and revocation work through the proxy. |
| Operations | Record Cloudflare rule/version and deployment revision, redacted request or Ray IDs, and results. Exercise rollback using previous reviewed rules and ingress restrictions. |

Adjust or revert only the affected staging rule if it breaks acceptance. Preserve
the origin restrictions during rollback. Repeat the corresponding test after the
change. Live verification remains pending.

## Interactive workflow checks

In staging, run a read-only shortcut, a streamed typed command and a live voice
request through the effective WAF policy. Capture time to the first NDJSON
progress event, first audio frame and draft separately. Confirm that the
`/api/agent/command/stream` response retains `Cache-Control: no-store` and delivers
events incrementally. Interrupt a voice request while its business tool is
running, then check that the client received no approval token for that turn.
Repeat after a browser sign-out with a second session. Use a redacted request ID
or Cloudflare Ray ID to correlate events. Live and typed admission controls stay
in the gateway. [Cloudflare WAF skill](https://github.com/cloudflare/skills/tree/main/skills/cloudflare/references/waf)
