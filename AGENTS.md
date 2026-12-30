# blood-wishlist

A Blood rewrite of `../wishlists` (Rails 8.1 + SQLite + the Hearth Auth gem).
Same features, same UI: the CSS, JS bundle, and assets are copied verbatim
from the Rails app, and the Blood views render the same markup. It runs on
**http://localhost:4200** (the Rails app's 3200 + 1000).

## Run

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood build
PORT=4200 BLOOD_ENV=development ./blood_wishlist
```

On an empty database in development it seeds demo data (The Smiths: Dana,
Jim, Sarah; The Garcias: Olivia; password `wishlists-dev-123`). Production
(`BLOOD_ENV=production`) skips seeding; `/setup` asks for the setup code
printed in the server log at boot. `blood check` and `blood test` after
edits (both auto-sync disk). `blood guide` / `blood guide std` for syntax.

## The one rule

**The owner of a wish never sees its purchases.** Nothing on a page the
owner can see may depend on who bought what: no counts, no "bought by",
no changes when someone buys. Cross-space or missing records are 404s,
never 403s. Verify by diffing an owner's `/wishes` before and after
another user buys one of their wishes (strip CSRF tokens first).

## Conventions

- American English everywhere. Hearth voice: plain, kind, specific;
  "Never mind" not Cancel; flashes name the thing ("Added X to your list.").
- Invite-only, one space per user. Admins see who is in each space, never
  their private data. Secrets (settings, SMTP) are encrypted with
  AES-256-GCM keyed by SHA-256 of `SECRET_KEY_BASE`.
- Keep dependencies to a minimum and write it yourself: the auth, TOTP,
  WebAuthn, QR, and CSV code are hand-written ports of the Rails gem,
  not pulled in from packages.
- No third-party scripts or fonts; no browser `confirm()` dialogs.
- Pages showing a secret (two-step setup, recovery codes) are `no-store`
  with `turbo-cache-control: no-cache` (`html_page_nocache`).
- Rate limits key on visitor IP, IPv6 collapsed to its /64.
- Christmas mode is an admin setting (off by default), not date-driven.

## Structure

- `main.blood`: migrate, seed, serve, daily-jobs tick.
- `server.blood`: HTTP layer, `Ctx`, routes (numeric `route_id`), dispatch
  CSRF/setup gates, static assets.
- `handlers.blood` / `auth_handlers.blood`: page and auth handlers.
- `domain*.blood`: wishes, purchases, gifts, CSV import, daily jobs.
- `auth_data.blood`: sessions, invitations, sign-in links, passkeys,
  TOTP state, setup code. `passkey.blood`: CBOR/COSE verification.
  `qr.blood`: inline-SVG QR encoder. `db.blood`: bsqlite wrapper.
- `views.blood` / `views2.blood`: layout, pages, auth pages.
- `util_tests.blood`: unit tests (dates, price, TOTP, multipart, …).
