# Research Canvas history API tests

Run these requests against an isolated Host with the [local auth fixture](../e2e/fixtures/canvas-auth.mjs) and [draft fixture](graph-fixture.mjs). The auth fixture gives its first guest 25 saved threads with identical timestamps. The second guest starts with an empty history. The draft fixture lets the test open, rename, and complete a simulated turn on the oldest thread.

From `1-fe-host`, start each fixture and the Host in separate terminals.

```sh
FIXTURE_PORT=46292 FIXTURE_FIRST_GUEST_THREADS=25 node tests/e2e/fixtures/canvas-auth.mjs
```

```sh
FIXTURE_PORT=46293 node tests/bruno-research-canvas-history/graph-fixture.mjs
```

```sh
NEXT_DIST_DIR=.next-bruno-history NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:46292 \
  NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=test-key FASTAPI_RUNTIME_API_URL=http://127.0.0.1:46293 \
  pnpm dev --port 46291
```

From `1-fe-host`, create the two sessions and run Bruno.

```sh
base_url=http://127.0.0.1:46291
create_guest_cookie() {
  curl --silent --show-error --request POST --dump-header - --output /dev/null "$base_url/api/auth/guest" |
    awk 'tolower($1) == "set-cookie:" { split($2, cookie, ";"); if (n++) printf "; "; printf "%s", cookie[1]; }'
}

export CANVAS_COOKIE=$(create_guest_cookie)
export CANVAS_OTHER_COOKIE=$(create_guest_cookie)
(cd tests/bruno-research-canvas-history && bru run --env-var baseUrl="$base_url" --disable-cookies)
unset CANVAS_COOKIE CANVAS_OTHER_COOKIE
```

Restart both fixtures before rerunning so the first guest receives the seeded history and the draft starts at its original revision. Stop the owned servers when finished and remove the temporary Next output and its generated TypeScript references.
