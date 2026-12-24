// Deployed proxy/worker.js — the Cloudflare Worker backing My Team's FPL
// import (/fpl/<path> passthrough, since fantasy.premierleague.com sends no
// CORS headers of its own). Deployed 2026-09-18 from proxy/ via `wrangler deploy`.
export const PROXY_URL = 'https://xabi-proxy.xabis-longxo.workers.dev';
