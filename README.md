# PowerPlan 🪔

**Voice-first order desk that stops a home baker overselling on Diwali — and keeps itself up when Diwali traffic hits.**

Built for Festive Hacks (25 Nov 2026) using **Sarvam AI**, **Flagsmith** and **NudgeBee**.

## Problem
Small festive vendors (home bakers, caterers, gift sellers) take orders as rambling, code-mixed voice notes
(Hinglish, Kannada-English…). They oversell on peak days, miss cutoffs, and apologise to customers late — in English,
to people who think in Hindi or Kannada. PowerPlan turns each voice note into a structured order, shows capacity per
day, flags at-risk orders, and replies to the customer in their own language, by voice.

## How it works
```
Voice note → Sarvam STT → Sarvam chat (JSON) → Order board ⇄ Flagsmith rules → Sarvam translate + TTS → Customer
Surge → K8s metrics → NudgeBee incident → approved runbook → scale + Flagsmith waitlist_mode
```

## Sponsor tools
| Tool | What it does here |
|---|---|
| **Sarvam AI** | `app/sarvam.py`: speech-to-text for code-mixed notes, chat model extracts order JSON, translate + TTS produce the customer's voice reply |
| **Flagsmith** | `app/flags.py`: live business rules (capacity, cutoff, waitlist kill switch), A/B message tone, % rollout of voice replies, segment override for caterers |
| **NudgeBee** | Watches the `powerplan` workload on Kubernetes, raises the surge incident, proposes an approval-gated runbook (scale + flip `waitlist_mode`) |

## Flagsmith features used
Create these in project `PowerPlan` → environment `Development`:

| Feature key | Type | Default | Purpose |
|---|---|---|---|
| `daily_capacity` | Remote config (int) | `20` | Units/day the vendor can make |
| `order_cutoff_time` | Remote config (string) | `"18:00"` | After this, next-day orders are at risk |
| `waitlist_mode` | Boolean (kill switch) | off | New orders are waitlisted; flipped by NudgeBee runbook |
| `delay_message_tone` | Multivariate `apologetic` / `discount_offer` (50/50) | — | A/B test of the customer delay message (per customer identity) |
| `voice_replies` | Boolean with **% rollout** (e.g. 30%) | on | Gradual rollout of TTS replies, per customer identity |
| `kannada_support` | Boolean | on | Language feature gating |

**Segment:** `caterers` (trait `vendor_type == caterer`) overrides `daily_capacity = 100`. Run with `VENDOR_TYPE=caterer` to see it.
Vendors are identified by `VENDOR_ID`; customers by `cust-<name>`. Changing a flag in the dashboard re-flags the board in ~2–4 s, no redeploy.

## Setup
Prerequisites: Python 3.9+ (3.11 in Docker), and for the cluster part Docker, kind, kubectl.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # fill SARVAM_API_KEY and FLAGSMITH_ENV_KEY
python scripts/seed.py      # optional demo orders
uvicorn app.main:app --reload
```
Open http://localhost:8000. Without `FLAGSMITH_ENV_KEY` the app uses local defaults and you can emulate flag changes with
`curl -XPOST localhost:8000/api/dev/flags -H 'content-type: application/json' -d '{"daily_capacity":2}'`.
Without `SARVAM_API_KEY`, only `X-Load-Test` orders work.

### On Kubernetes (kind)
```bash
kind create cluster --name powerplan
docker build -t powerplan:dev . && kind load docker-image powerplan:dev --name powerplan
kubectl create secret generic powerplan-secrets \
  --from-literal=SARVAM_API_KEY=... --from-literal=FLAGSMITH_ENV_KEY=...
kubectl apply -f k8s/
kubectl port-forward svc/powerplan 8080:80
```
### NudgeBee
Install the NudgeBee agent into the cluster following its official docs / the hackathon guide, then confirm the
`powerplan` deployment is listed. Configure an approval-gated runbook with two steps:
1. `kubectl scale deployment/powerplan --replicas=3`
2. `scripts/waitlist_on.sh` (needs `FLAGSMITH_ADMIN_KEY`, `FLAGSMITH_ENV_ID`, `FLAGSMITH_FEATURE_ID`)

### Surge
```bash
python scripts/surge.py --url http://localhost:8080 --duration 120 --concurrency 60
```
Use `SURGE_DELAY_MS` on the deployment to amplify latency. Surge traffic sends `X-Load-Test: 1`, which skips Sarvam.

## API
`POST /api/voice-order` (multipart `file`) · `POST /api/text-order` `{text}` · `GET /api/board` · `GET /api/flags` ·
`POST /api/orders/{id}/notify` · `POST /api/orders/{id}/accept` · `GET /api/experiments` · `GET /metrics` · `GET /healthz`

## Demo script (≤3 min)
1. Problem in 15 s: baker oversold on Diwali.
2. Play a code-mixed voice note → order appears, capacity bar fills.
3. Flagsmith dashboard: lower `daily_capacity` → board flags at-risk instantly.
4. Notify customer → Hindi/Kannada voice reply plays; show the A/B tone tally.
5. Run surge → NudgeBee incident → approve runbook → pods scale + waitlist mode ON → recovery.
6. Recap: three tools, one loop.

## Status & limitations
Be honest with judges: see `docs/PLAN.md` for the full plan, `docs/NUDGEBEE.md` for the surge runbook. Run tests with `pip install -r requirements-dev.txt && pytest`.
- Sarvam endpoint shapes follow the docs at time of writing and are isolated in `app/sarvam.py`; verify against a real key.
- The NudgeBee runbook wiring is configured in its console, not in this repo. If automation isn't possible, NudgeBee detects/explains and a human runs the steps.
- Next: WhatsApp Business API, real inventory, multi-vendor.

## Team
_Add names here._
