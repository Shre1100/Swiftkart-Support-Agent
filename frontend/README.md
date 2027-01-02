# SwiftKart frontend

React + Vite + Tailwind. Three screens: customer chat (with the agent trace), tickets dashboard
(cleaning report, raw vs cleaned text), and the escalation queue.

```
npm install
npm run dev        # http://localhost:5173  (the backend must run on http://localhost:8000)
npm test
npm run build
```

Set `VITE_API_URL` (see `.env.example`) if the backend runs somewhere else. Never put secrets in this folder:
everything in frontend code is visible to anyone who opens the site.
