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

One package (`blood_wishlist`, one namespace) split into topic folders;
files in subfolders keep the parent namespace, so handlers, domain and
views still call each other by short name. Entry is `blood_wishlist.main`.

- `main.blood`: migrate, seed, serve, daily-jobs tick.
- `server/`: HTTP layer. `context.blood` (`Ctx`, responses, flashes, CSRF,
  parsing), `assets.blood` (static files), `routes.blood` (per-request
  setup and the route table, numeric `route_id`s).
- `handlers/`: page handlers by area (home, wishes, purchases, people,
  import, media, invitations, helpers) plus `dispatch.blood` (daily-jobs
  tick and request dispatch). `handlers/auth/`: sign-in, passwords,
  email sign-in, setup, invitations, account, passkeys, admin.
- `domain/`: wishes, tracking, purchases, status/list counts, gifts,
  CSV import, daily-jobs selection.
- `store/`: SQLite store by table: settings, users, spaces, photos.
- `db/`: bsqlite wrapper (`db.blood`) and secret-key/encryption
  (`secrets.blood`).
- `auth/`: auth data layer: sessions, invitations, sign-in links,
  passkeys, password reset/remember-me, two-step verification.
- `passkey/`: WebAuthn: CBOR/COSE verification (`cbor.blood`) and
  ceremonies (`ceremony.blood`).
- `views/`: HTML views by page: layout, home, wishes, people, shared,
  auth, account, admin.
- `util/`: shared helpers (text, money, date, link, encoding, crypto,
  forms) and `util_tests.blood` (unit tests: dates, price, TOTP,
  multipart, …).
- Root single-purpose files: `mail.blood`, `icons.blood`, `theme.blood`,
  `wreath.blood`, `qr.blood` (inline-SVG QR encoder), `backup/`
  (backup/restore, including Rails-backup import).
