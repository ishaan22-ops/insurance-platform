# Frontend

React 19 + TypeScript + Vite single-page app for customers and adjusters.

| Who | Can |
|---|---|
| Customer | register, sign in, edit profile; quote and buy policies, renew or cancel; file claims, upload documents and watch them validate, follow claim progress; read notifications |
| Adjuster | work the claims queue; see the fraud assessment with its evidence; start review, clear or confirm a fraud review, approve (with amount), reject (with reason), close; re-check documents; read fraud alerts |

## Run

```bash
python scripts/dev.py          # from the repo root: all services + consumers, no Docker needed
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Sign in as the demo adjuster `adjuster@insurer.example` / `Adjuster123`, or register a customer.

The dev server proxies each API prefix to its service (`vite.config.ts`), so the browser talks
to one origin and the services need no CORS. `nginx.conf` does the same in the container.

## Test

```bash
npm test                                         # unit tests
E2E_BASE=http://localhost:5173 npm test          # + full UI journey against the running platform
npm run build                                    # typecheck + production build
```

The UI journey renders the real app in jsdom and drives it like a user: register, buy a
policy, file a high-risk claim, upload an FIR, then as adjuster see the fraud indicators, get
blocked by the review gate, clear it, approve, and check both notification inboxes.

## Structure

```
src/api/        types (mirror the specs), fetch client (error envelope -> ApiError), endpoints
src/auth.tsx    session from the JWT, route guards by role
src/pages/      customer screens; pages/staff/ adjuster screens
src/components/ layout, shared UI, claim timeline and documents
```

## Screenshots

```bash
node scripts/screenshots.mjs        # walks both journeys in headless Chrome -> ../.dev/screenshots/
```
Uses the locally installed Chrome (`CHROME_PATH` to override); `playwright-core` downloads no browsers.
