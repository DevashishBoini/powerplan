# NudgeBee runbook for the surge demo

1. Install the NudgeBee agent in the kind cluster (see NudgeBee's hacker guide) and confirm `deployment/powerplan` is listed.
2. Start the surge: `python scripts/surge.py --url http://localhost:8080 --duration 120 --concurrency 60`.
   Expect rising latency, CPU throttling at the 250m limit and readiness failures.
3. Create an approval-gated runbook with these steps:
   - `kubectl scale deployment/powerplan --replicas=3`
   - `FLAGSMITH_ADMIN_KEY=... FLAGSMITH_ENV_ID=... FLAGSMITH_FEATURE_ID=... scripts/waitlist_on.sh`
4. Approve it in the console; the board header shows **Waitlist mode ON** and latency recovers.
5. Reset after the demo: `scripts/waitlist_on.sh off` and `kubectl scale deployment/powerplan --replicas=1`.

Fallback: if automation isn't possible, let NudgeBee detect and explain, then run both commands by hand while narrating.
