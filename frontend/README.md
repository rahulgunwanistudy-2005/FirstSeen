# FirstSeen web app

Next.js 16 (App Router) front end for the FirstSeen API. See the repository README for the
whole system.

```bash
cp .env.example .env.local
npm install
npm run dev        # http://localhost:3000, expects the API on :8000
```

`npm run snapshot` saves the demo files from a running API into `src/lib/snapshot.json`.
The deployed site falls back to that copy when the free-tier API is asleep, and says so on
the page.
