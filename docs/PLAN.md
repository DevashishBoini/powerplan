# PowerPlan — End-to-End Build Plan (Festive Hacks, 25 Nov 2026)

> **For the executing agent:** Follow this plan top to bottom. Each phase has a timebox, concrete tasks, and an
> **acceptance check**. Do not move on until the check passes or the timebox expires; if it expires, take the
> listed **fallback** and continue. Prefer the simplest working thing. Never block the whole build on one tool.
> Where this plan gives an API shape, **verify it against the official docs before relying on it** (links below).

---

## 0. Hard constraints (do not violate)

- **Submission deadline: 5:00 PM IST today.** Hard stop for coding at **4:15 PM**.
- Must use **all three** sponsor tools: **Sarvam AI, Flagsmith, NudgeBee**. Missing one = ineligible for the grand prize.
- Submission = **public GitHub repo + README someone else can set up from + demo video**.
- Built in person today. Team size ≤ 4.
- Prizes: Grand (all three tools), 2nd = **Best use of Flagsmith** → Flagsmith must be deep, not a toggle.

## 1. Product summary (what we're building)

**PowerPlan** — a voice-first order desk for small festive vendors (home bakers, caterers, gift sellers).

1. Vendor uploads/records a **code-mixed voice note** (Hinglish, Kannada-English, etc.).
2. **Sarvam** transcribes it → Sarvam chat model extracts a structured order (JSON).
3. Order lands on a **board** with a **capacity bar** per day. Orders over capacity / past cutoff are flagged **at risk**.
4. For at-risk or confirmed orders, PowerPlan generates a **customer update** → **Sarvam translate + TTS** → playable audio in the customer's language.
5. **Flagsmith** controls the business rules live (capacity, cutoff, waitlist mode, message tone A/B, rollout of voice replies).
6. App runs on **Kubernetes (kind/k3d)**. A load script simulates a "Diwali-eve surge". **NudgeBee** detects the incident and proposes an **approval-gated runbook**: scale the deployment and/or flip the Flagsmith `waitlist_mode` flag.

**One-line pitch:** *Voice-first order desk that stops a home baker overselling on Diwali — and keeps itself up when Diwali traffic hits.*

## 2. Tech stack (fixed — don't bikeshed)

| Layer | Choice | Why |
|---|---|---|
| Backend | **Python 3.11 + FastAPI + Uvicorn** | Fast to write, good SDKs |
| DB | **SQLite** via `sqlite3` or SQLModel | Zero setup |
| Frontend | **Single `index.html` + vanilla JS** (served by FastAPI, poll every 2s) | No build step |
| HTTP client | `httpx` | Sarvam REST calls |
| Flags | `flagsmith` Python SDK | Official |
| Metrics | `prometheus-fastapi-instrumentator` → `/metrics` | Gives NudgeBee/Prometheus a signal |
| Container | Docker | |
| Cluster | **kind** (or k3d if already installed) | Local K8s for NudgeBee |
| Load test | `hey` or a Python `asyncio` + `httpx` script | Surge simulation |

## 3. Repo layout

```
powerplan/
├── app/
│   ├── main.py            # FastAPI app, routes, static serving
│   ├── sarvam.py          # STT, chat-extract, translate, TTS wrappers
│   ├── flags.py           # Flagsmith client + helpers + local fallback defaults
│   ├── orders.py          # DB models, capacity/risk logic
│   ├── messages.py        # customer update text templates (A/B tones)
│   └── static/
│       ├── index.html     # board UI
│       └── audio/         # generated TTS files
├── samples/               # 3–5 sample voice notes (.wav/.mp3) for demo
├── k8s/
│   ├── deployment.yaml
│   ├── service.yaml
│   └── hpa.yaml           # optional
├── scripts/
│   ├── surge.py           # Diwali-eve load generator
│   └── seed.py            # seed demo vendor + a few orders
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```

## 4. Environment variables (`.env.example`)

```
SARVAM_API_KEY=
FLAGSMITH_ENV_KEY=          # server-side environment key
VENDOR_ID=sharma-sweets     # used as Flagsmith identity
DB_PATH=./powerplan.db
SURGE_DELAY_MS=0            # artificial per-request latency used to make surge visible
```

Never commit real keys. Read via `os.getenv` (use `python-dotenv` locally).

---

## 5. Phases & timeline

Current time at plan creation: ~12:10 PM IST.

| # | Phase | Timebox | Ends by |
|---|---|---|---|
| P0 | Accounts, keys, skeleton repo | 20 min | 12:30 |
| P1 | **NudgeBee + cluster (riskiest — do first)** | 45 min | 1:15 |
| P2 | Sarvam pipeline: voice → order | 60 min | 2:15 |
| P3 | Board UI + capacity/risk logic | 30 min | 2:45 |
| P4 | Flagsmith deep integration | 45 min | 3:30 |
| P5 | Customer voice reply (translate + TTS) | 20 min | 3:50 |
| P6 | Surge script + NudgeBee runbook wired to Flagsmith | 25 min | 4:15 |
| P7 | README, demo video, submit | 45 min | 5:00 |

**If the team has 2+ people, parallelise:** Person A = P1 + P6 (infra). Person B = P2 + P3 + P5 (app). Person C = P4 + P7.

---

### P0 — Setup (12:10–12:30)

Tasks:
1. Create GitHub repo `powerplan` (public). Scaffold the layout in §3.
2. Get keys: **Sarvam** dashboard → API key. **Flagsmith** (app.flagsmith.com) → create project `PowerPlan`, environment `Development`, copy server-side env key.
3. `requirements.txt`:
   ```
   fastapi
   uvicorn[standard]
   httpx
   python-dotenv
   flagsmith
   python-multipart
   prometheus-fastapi-instrumentator
   ```
4. Minimal `main.py` with `GET /healthz` → `{"ok": true}` and static mount for `index.html`.

✅ **Acceptance:** `uvicorn app.main:app --reload` serves `/healthz` and a blank index page.

---

### P1 — Cluster + NudgeBee (12:30–1:15) ⚠️ highest risk

Tasks:
1. Write `Dockerfile`:
   ```dockerfile
   FROM python:3.11-slim
   WORKDIR /app
   COPY requirements.txt .
   RUN pip install --no-cache-dir -r requirements.txt
   COPY app ./app
   CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
   ```
2. `kind create cluster --name powerplan`; `docker build -t powerplan:dev .`; `kind load docker-image powerplan:dev --name powerplan`.
3. `k8s/deployment.yaml`: 1 replica, image `powerplan:dev`, `imagePullPolicy: IfNotPresent`, env from a Secret `powerplan-secrets` (SARVAM_API_KEY, FLAGSMITH_ENV_KEY), resources `requests: cpu 100m, mem 128Mi; limits: cpu 250m, mem 256Mi` (low limits make the surge visible), readiness probe on `/healthz`. Label `app: powerplan`.
4. `k8s/service.yaml`: ClusterIP port 80 → 8000. Use `kubectl port-forward svc/powerplan 8080:80` for demo.
5. **Install NudgeBee** following its official docs / the sponsor's hacker guide (agent/helm chart into the cluster, connect to the NudgeBee console). Ask the NudgeBee booth on the floor immediately if stuck >15 min.
6. Confirm NudgeBee sees the `powerplan` deployment, its pods, and events/metrics.

✅ **Acceptance:** App pod Running in kind; NudgeBee console lists the cluster and the `powerplan` workload.

🔁 **Fallback (if not done by 1:15):** Keep going with P2 locally via uvicorn. Return to NudgeBee in P6 with whatever's working. Minimum viable NudgeBee use = it **watches the workload and surfaces the incident/root cause during the surge**; the Flagsmith flip is then done by a human in the demo while narrating NudgeBee's recommendation. Do **not** drop NudgeBee entirely.

---

### P2 — Sarvam pipeline: voice → structured order (1:15–2:15)

Docs: https://docs.sarvam.ai — **verify endpoint paths, model names, field names before coding.** Expected shapes (confirm):

- **Speech-to-text:** `POST https://api.sarvam.ai/speech-to-text`, header `api-subscription-key: <key>`, multipart `file=<audio>`, `model=saarika:v2.5` (or current), `language_code=unknown` for auto-detect. Returns `transcript`, `language_code`.
  - Alternative: `/speech-to-text-translate` (saaras model) returns English directly — useful for extraction.
- **Chat:** `POST https://api.sarvam.ai/v1/chat/completions` (OpenAI-style), model `sarvam-m` (or current). Header per docs.
- **Translate:** `POST https://api.sarvam.ai/translate` with `input`, `source_language_code`, `target_language_code`.
- **TTS:** `POST https://api.sarvam.ai/text-to-speech` with `text`/`inputs`, `target_language_code`, `speaker`, model `bulbul:v2` (or current). Returns base64 audio.

Tasks:
1. `sarvam.py`:
   - `transcribe(audio_bytes, filename) -> {"transcript": str, "language_code": str}`
   - `extract_order(transcript) -> dict` — call chat with a strict system prompt:
     ```
     You extract food/gift orders from Indian vendor voice notes (may mix Hindi/English/Kannada/Tamil).
     Return ONLY JSON: {"customer_name": str|null, "items":[{"name": str, "qty": number, "unit": str}],
     "due_date": "YYYY-MM-DD"|null, "due_time": "HH:MM"|null, "notes": str|null,
     "customer_language": "<BCP-47 like hi-IN>"}
     Today is {today}. Resolve relative dates ("Friday", "kal", "parso") to absolute dates.
     ```
     Parse JSON robustly (strip code fences; on failure retry once with "return valid JSON only").
   - `translate(text, src, tgt) -> str`
   - `tts(text, lang) -> bytes` (decode base64, save to `static/audio/<order_id>.wav`)
2. `POST /api/voice-order` (multipart audio) → transcribe → extract → create order(s) → return order JSON incl. transcript.
3. Record 3–5 **sample voice notes** in `samples/` (real team voices, code-mixed). Examples:
   - "Sharma ji ke liye 2 kilo kaju katli, Friday shaam 6 baje tak chahiye."
   - "Bhaiya 50 people ka catering hai, Saturday lunch, veg only, paneer zaroor."
   - "Naale 3 gift hampers beku, Diwali special, address WhatsApp madtini." (Kannada-English)
4. Also add `POST /api/text-order` (same extraction from typed text) — useful for demo backup and load tests.

✅ **Acceptance:** `curl -F file=@samples/1.wav localhost:8000/api/voice-order` returns a correct structured order.

🔁 **Fallback:** If STT is flaky, use `/api/text-order` with the transcript pre-filled; still call Sarvam chat for extraction.

---

### P3 — Board UI + capacity/risk logic (2:15–2:45)

Data model (`orders` table):
```
id, vendor_id, customer_name, items_json, units (int), due_date, due_time,
customer_language, transcript, status ('confirmed'|'at_risk'|'waitlisted'|'delayed'),
variant (A/B tone used), audio_url, created_at
```

Capacity logic (`orders.py`):
- `units` = sum of item qty normalised (simple rule: 1 kg = 1 unit, 1 hamper = 1 unit, catering = people/10).
- `capacity = flags.daily_capacity` (from Flagsmith remote config).
- For the order's due date: `load = sum(units of non-waitlisted orders that day)`.
- If `waitlist_mode` flag ON → status `waitlisted`.
- Else if `load + units > capacity` → `at_risk`.
- Else if order created after `order_cutoff_time` for a same-day/next-day order → `at_risk`.
- Else `confirmed`.
- `GET /api/board` recomputes statuses **every request** using current flag values (so flag changes reflect instantly).

UI (`index.html`, vanilla JS, poll `/api/board` every 2s):
- Header: vendor name, **flag status chips** (waitlist mode ON/OFF, capacity value, cutoff).
- Per-day **capacity bar** (green <80%, amber 80–100%, red >100%).
- Order cards: items, customer, due, status badge, transcript (collapsible), ▶ play customer voice reply.
- Upload/record button for a voice note; textarea for text order.
- Festive styling: warm colours, diya emoji in header — keep it light.

✅ **Acceptance:** Upload 3 samples → board shows orders; lowering capacity in code flips an order to at_risk.

---

### P4 — Flagsmith deep integration (2:45–3:30) 🎯 targets 2nd prize

Create these in the Flagsmith dashboard (project `PowerPlan`):

| Feature key | Type | Default | Purpose |
|---|---|---|---|
| `daily_capacity` | Remote config (int) | `20` | Units/day the vendor can make |
| `order_cutoff_time` | Remote config (string) | `"18:00"` | After this, next-day orders are at risk |
| `waitlist_mode` | Boolean flag (kill switch) | off | Stop confirming new orders — NudgeBee/vendor pulls this |
| `delay_message_tone` | **Multivariate**: `apologetic` / `discount_offer` (50/50) | — | A/B test customer delay message |
| `voice_replies` | Boolean, **% rollout** (e.g. 30% of identities) | on | Gradually roll out TTS replies to customers |
| `kannada_support` | Boolean | on | Example of language feature gating |

**Segments:** create segment `caterers` (trait `vendor_type == caterer`) with override `daily_capacity = 100`; default (home bakers) = 20.

`flags.py`:
```python
from flagsmith import Flagsmith
fs = Flagsmith(environment_key=os.getenv("FLAGSMITH_ENV_KEY"))
DEFAULTS = {...}  # local fallback if Flagsmith unreachable

def vendor_flags(vendor_id, vendor_type):
    f = fs.get_identity_flags(identifier=vendor_id, traits={"vendor_type": vendor_type})
    return {
      "daily_capacity": int(f.get_feature_value("daily_capacity") or DEFAULTS[...]),
      "order_cutoff_time": f.get_feature_value("order_cutoff_time") or "18:00",
      "waitlist_mode": f.is_feature_enabled("waitlist_mode"),
    }

def customer_flags(customer_id):
    f = fs.get_identity_flags(identifier=f"cust-{customer_id}")
    return {"tone": f.get_feature_value("delay_message_tone") or "apologetic",
            "voice_replies": f.is_feature_enabled("voice_replies")}
```
(**Verify SDK method names** against https://docs.flagsmith.com — Python SDK.)
Keep fetches cheap: cache for ~2s or use the SDK's local-evaluation mode if quick to set up.

Extra endpoints:
- `GET /api/flags` → current resolved values (UI chips use this).
- `GET /api/experiments` → counts per `delay_message_tone` variant + "accepted" clicks (add a simple "customer accepted" button on each at-risk card to simulate response). Show a tiny A/B tally in the UI.
- Optional: track via Flagsmith analytics if supported.

✅ **Acceptance:** Change `daily_capacity` in Flagsmith dashboard → within ~2–4s board re-flags orders **with no redeploy**. Toggle `waitlist_mode` → new orders become `waitlisted`. Two customers get different tones.

---

### P5 — Customer voice reply (3:30–3:50)

`messages.py`:
- Templates in English, by status and tone:
  - confirmed: "Hi {name}, your {items} will be ready on {date} at {time}. Happy Diwali!"
  - at_risk / apologetic: "Hi {name}, we're very sorry — due to festive demand, your {items} may be late. Can we deliver on {alt_date}?"
  - at_risk / discount_offer: "Hi {name}, festive rush! Your {items} can be ready on {alt_date} — and we'll take 10% off for waiting."
  - waitlisted: "Hi {name}, we're fully booked right now. You're on our waitlist and we'll confirm soon."
- `POST /api/orders/{id}/notify` → pick tone via `customer_flags` → render → **Sarvam translate** to `customer_language` → if `voice_replies` enabled, **Sarvam TTS** → save audio → return `{text_en, text_local, audio_url, variant}`.
- UI: "Notify customer" button on each card → shows translated text + audio player.

✅ **Acceptance:** Notify on a Hindi order plays a Hindi voice message; a Kannada order plays Kannada.

---

### P6 — Surge + NudgeBee runbook wired to Flagsmith (3:50–4:15)

1. `scripts/surge.py`: async fire ~500 `POST /api/text-order` (pre-written transcripts, skip Sarvam to save credits — add header `X-Load-Test: 1` that bypasses the Sarvam call and uses a canned order) + heavy `GET /api/board` at high concurrency against the port-forwarded service for ~2 min. Low CPU limits from P1 should cause latency spikes / restarts / readiness failures.
   - Optionally set `SURGE_DELAY_MS` to amplify latency.
2. In **NudgeBee**: configure (per its docs) detection on the `powerplan` workload and an **approval-gated runbook** with steps:
   - `kubectl scale deployment/powerplan --replicas=3`
   - Flip Flagsmith `waitlist_mode` ON via Flagsmith Admin API (needs an **Admin API key**, not the env key — verify endpoint in Flagsmith docs: update feature state for environment), e.g. a small script `scripts/waitlist_on.sh` the runbook invokes.
3. Run surge → NudgeBee raises incident with root cause → human clicks **approve** → pods scale + board shows "Waitlist mode ON" chip → latency recovers.

✅ **Acceptance:** End-to-end surge → NudgeBee recommendation → approval → recovery, captured on screen.

🔁 **Fallback:** If runbook automation isn't possible in time, NudgeBee only detects + explains; a human runs `kubectl scale` and flips `waitlist_mode` in Flagsmith while narrating "NudgeBee recommended this". Mention honestly in README.

---

### P7 — README, demo video, submit (4:15–5:00)

**Freeze code at 4:15.** Record a backup video by 4:30.

README sections:
1. **PowerPlan** — one-line pitch + 1 screenshot/GIF.
2. **Problem** (3 lines) and **Who it's for**.
3. **How it works** — diagram (ASCII or Mermaid):
   `Voice note → Sarvam STT → Sarvam chat (JSON) → Order board ⇄ Flagsmith rules → Sarvam translate+TTS → Customer`
   `Surge → K8s metrics → NudgeBee incident → approved runbook → scale + Flagsmith waitlist_mode`
4. **Sponsor tools** table (Sarvam / Flagsmith / NudgeBee — exactly what each does).
5. **Flagsmith features used** — list all 6 flags + segment + A/B + % rollout (judges for 2nd prize read this).
6. **Setup** — prerequisites (Python 3.11, Docker, kind, kubectl), `.env` setup, Flagsmith flags to create (table), run locally, run on kind, install NudgeBee (link), run surge.
7. **Demo script** (below).
8. **Limitations / what's next** (WhatsApp Business API integration, real inventory, multi-vendor).
9. Team.

**Demo video (≤3 min) script:**
1. (0:00) Problem in 15s — baker oversold on Diwali.
2. (0:15) Play code-mixed voice note → order appears, capacity bar fills.
3. (0:45) Flagsmith dashboard: lower `daily_capacity` → board instantly flags at-risk.
4. (1:10) Notify customer → Hindi/Kannada voice reply plays; show A/B tone tally.
5. (1:40) Run surge → NudgeBee incident → approve runbook → pods scale + waitlist mode ON → recovery.
6. (2:30) Recap: three tools, one loop. End.

Submit: public repo link, README, video link — **before 5:00 PM**.

---

## 6. Risk register

| Risk | Mitigation |
|---|---|
| NudgeBee install slow | Done first (P1); ask booth early; fallback = detect-only |
| Sarvam API shape differs from plan | Read docs first; wrappers isolated in `sarvam.py` |
| Sarvam credits burn in load test | `X-Load-Test` header bypasses Sarvam |
| Flagsmith unreachable on venue Wi-Fi | `DEFAULTS` fallback in `flags.py`; hotspot backup |
| Venue Wi-Fi poor for video upload | Record early, upload while finishing README |
| Live demo breaks | Backup video recorded by 4:30 |

## 7. Definition of done

- [ ] Voice note → structured order via Sarvam (≥2 languages demonstrated)
- [ ] Board with capacity bar + at-risk flags driven by Flagsmith remote config
- [ ] `waitlist_mode` kill switch, `delay_message_tone` A/B, `voice_replies` % rollout, caterer segment all working
- [ ] Customer voice reply via Sarvam translate + TTS
- [ ] App on kind; surge script; NudgeBee detects + (ideally) approval-gated runbook scales + flips flag
- [ ] README with setup another person can follow
- [ ] Demo video ≤3 min
- [ ] Repo public, submitted before 5:00 PM IST
