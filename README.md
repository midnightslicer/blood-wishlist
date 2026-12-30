# blood-wishlist

Family wishlists that keep the surprise, rewritten in
[Blood](https://blood-lang.org) from the Rails app in `../wishlists`.
Same features and the same UI: the stylesheet, JavaScript bundle, and
assets are copied verbatim from the Rails app.

The one rule: the owner of a wish never sees its purchases. Accounts are
by invitation only; the first account is made on `/setup`.

## Run

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood build
PORT=4200 BLOOD_ENV=development ./blood_wishlist
```

Open http://localhost:4200. In development, an empty database is seeded
with demo data (The Smiths and The Garcias; password
`wishlists-dev-123`). In production (`BLOOD_ENV=production`), no data is
seeded and `/setup` first asks for the setup code printed in the server
log at boot.

## Checks

```sh
blood check
blood test
```

## Deploy

Not deployed yet. The Rails original uses Kamal; this rewrite is a single
binary that reads `PORT` and `BLOOD_DB_PATH` (default
`storage/wishlist.sqlite3`).
