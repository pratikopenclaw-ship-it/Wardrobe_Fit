# Comment for #179 (upgrade instructions)

Post at https://github.com/Anyesh/wardrowbe/issues/179. Text below the line.

---

The README has an Upgrading section now (backup, pull, `up -d`, `alembic upgrade head`), which covers most of what this issue asks for. I've been following those steps on my own instance and there's one gap I keep hitting.

After `docker compose up -d` recreates the backend, every API call returns 502 until I restart nginx. I think the cause is the `upstream backend { server ${BACKEND_HOST}:${BACKEND_INTERNAL_PORT}; }` block in `nginx/templates/default.conf.template`: nginx looks up the backend's address once at startup and keeps it. The new backend container usually gets a new IP, and Compose doesn't restart nginx, because nothing in its own config changed.

Two ways to fix it, whichever you prefer:

1. Docs only: add `docker compose restart nginx` as step 5 of Upgrading.
2. Config: let nginx look the address up again. Recent nginx (1.27.3 and later, which `nginx:alpine` is) supports `resolve` on upstream servers, with `resolver 127.0.0.11 valid=10s;` and a `zone` in the upstream block. Then no restart is needed.

I'm happy to open a PR for either one. I'd lean towards 2, but 1 is a one-line change if you'd rather keep nginx as it is.
