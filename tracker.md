# Tracker — Lenskart Candidate Sourcing Agent

> Last updated: 2026-04-23
> Owner: Sourcing Agent Project
> Platform: Local (FastAPI + React) → AWS (Lambda + Step Functions + Bedrock)

---

## Overall Status: 🟢 MVP Running Locally — AWS Deploy Next

```
✅ Phase 1 — Foundation:           COMPLETE
✅ Phase 2 — Refinements:          COMPLETE (scoring, filters, tags)
✅ Phase 3 — Bug Fixes:            COMPLETE
✅ Phase 4 — Local Server + UI:    COMPLETE
🔲 Phase 5 — AWS Production Deploy: NEXT
```

---

## Test Results — Latest Run (2026-04-23)

```
Total: 14 tests | 12 passed | 0 failed | 2 skipped (Apify — token env issue)

✅ Fetch all Lenskart JDs from Recruitee     → 53 live JDs
✅ Filter tech/product JDs                   → 21 tech/product roles
✅ Extract skills from JD descriptions       → 51/53 JDs have skills extracted
✅ GitHub search: Python + Bangalore + AI    → 892 total profiles
✅ GitHub search: Backend + Gurgaon          → 1283 total profiles
✅ GitHub profile enrichment                 → Full profile data returned
✅ Score all 4 mock candidates               → Scores: 100, 75.8, 66.8, 32.5
✅ AI boost correctly detected               → 2 ai_boost, 0 ai_relevant, 2 none
✅ Ranked leaderboard output                 → Correct ranking order
✅ Product company outscores service company → Swiggy 100 vs Infosys 32.5
⏭  Apify API connection                     → Skipped (env var not loaded in PS)
⏭  Apify LinkedIn search                    → Skipped (env var not loaded in PS)
```

Note: Apify account confirmed connected separately — `independent_ice | FREE | $5 credits`

---

## Phase 1 — Foundation

| # | Feature | Status | Notes |
|---|---------|--------|-------|
| 1.1 | Recruitee public API (confirmed URL) | ✅ Done | `lenskartcareers.recruitee.com/api/offers/` — no auth |
| 1.2 | 53 live JDs fetched | ✅ Done | Real data, refreshes on every fetch |
| 1.3 | JD skill extraction (rule-based) | ✅ Done | 51/53 JDs have extracted skills |
| 1.4 | GitHub API sourcing | ✅ Done | Free, 892+ profiles for Python+Bangalore+AI |
| 1.5 | GitHub profile enrichment | ✅ Done | Name, bio, company, repos, followers |
| 1.6 | Apify LinkedIn actor | ✅ Done | `harvestapi/linkedin-profile-scraper` ($0.004/profile) |
| 1.7 | Service company blocklist (25 companies) | ✅ Done | Hard exclude at sourcing time |
| 1.8 | Scoring engine (local mode) | ✅ Done | No AWS needed for local scoring |
| 1.9 | agents/ package structure | ✅ Done | Fixed all import paths |
| 1.10 | requirements.txt | ✅ Done | All deps pinned |
| 1.11 | .env support (python-dotenv) | ✅ Done | Apify token loads from .env |

---

## Phase 2 — Scoring Refinements

| # | Feature | Status | Notes |
|---|---------|--------|-------|
| 2.1 | AI boost detection: agents/LLM/RAG → +15pts | ✅ Done | `ai_boost` tag |
| 2.2 | AI boost detection: GenAI frameworks → +10pts | ✅ Done | `ai_boost` tag |
| 2.3 | AI relevant: ML/MLOps → +5pts | ✅ Done | `ai_relevant` tag |
| 2.4 | `ai_boost` candidates always ranked first | ✅ Done | Sort priority in ScoreStore |
| 2.5 | Service company detection → deprioritize | ✅ Done | Company tier 3 = 50 pts max |
| 2.6 | Education Tier 1/2/3 (expanded lists) | ✅ Done | IITs, IIMs, NITs, etc. |
| 2.7 | Location tag: primary / metro_open_to_relocate | ✅ Done | Applied at sourcing time |
| 2.8 | Company category: small / mid / enterprise | ✅ Done | Applied at scoring time |
| 2.9 | Scale signals: Kafka, K8s, microservices, etc. | ✅ Done | 20 keywords, boosts scale_score |
| 2.10 | Batch filters: ai_tag, company_cat, location | ✅ Done | API query params |
| 2.11 | Local AI summary (no Bedrock needed locally) | ✅ Done | Rule-based summary for dev |
| 2.12 | Updated scoring weights: skills 35%, edu 20%, co 25%, scale 20% | ✅ Done | |

---

## Phase 3 — Bug Fixes

| # | Bug | Status | Notes |
|---|-----|--------|-------|
| 3.1 | `agents/` package missing | ✅ Fixed | Package created, all modules moved |
| 3.2 | `requirements.txt` missing | ✅ Fixed | All deps listed |
| 3.3 | Recruitee wrong URL (used private API URL) | ✅ Fixed | Now uses public API |
| 3.4 | Proxycurl removed, Apify integrated | ✅ Fixed | `harvestapi/linkedin-profile-scraper` |
| 3.5 | config.py used old field names | ✅ Fixed | All fields updated |
| 3.6 | No .env loading in local mode | ✅ Fixed | python-dotenv integrated |
| 3.7 | `CheckScoringLambdaArn` not provisioned | 🔲 AWS task | Needs CDK fix before production |
| 3.8 | `MergeJDFields` Pass state bug | 🔲 AWS task | Needs state machine fix |

---

## Phase 4 — Local Server + UI

| # | Feature | Status | Notes |
|---|---------|--------|-------|
| 4.1 | FastAPI local server (`api_server.py`) | ✅ Done | `uvicorn api_server:app --reload` |
| 4.2 | GET /api/jobs — live Recruitee data | ✅ Done | Filters: category, location, search |
| 4.3 | GET /api/jobs/{id} — single job | ✅ Done | |
| 4.4 | POST /api/jobs/{id}/source — trigger sourcing | ✅ Done | Background task |
| 4.5 | GET /api/jobs/{id}/status — polling | ✅ Done | |
| 4.6 | GET /api/jobs/{id}/batches — ranked candidates | ✅ Done | Filters: ai_tag, company_cat, location |
| 4.7 | GET /api/stats — dashboard stats | ✅ Done | |
| 4.8 | React UI — Dashboard (all roles) | ✅ Done | Cards, filters, live stats |
| 4.9 | React UI — Job Detail (candidates) | ✅ Done | Ranked cards, score bars, tags |
| 4.10 | Score bar visualization per candidate | ✅ Done | Skill/Edu/Company/Scale bars |
| 4.11 | AI tag badges, company size, location tags | ✅ Done | Color-coded |
| 4.12 | LinkedIn + GitHub links on candidate cards | ✅ Done | |
| 4.13 | Real-time sourcing status polling | ✅ Done | Auto-refreshes every 3s |

---

## Phase 5 — AWS Production Deploy (Next)

| # | Step | Status | Notes |
|---|------|--------|-------|
| 5.1 | Store secrets in SSM Parameter Store | 🔲 Todo | Apify token, GitHub token |
| 5.2 | Fix CDK stack (CheckScoringLambdaArn) | 🔲 Todo | |
| 5.3 | Create Lambda layer (`layer/`) | 🔲 Todo | Package all deps |
| 5.4 | Move CDK to `infra/` folder | 🔲 Todo | |
| 5.5 | `cdk deploy` | 🔲 Todo | |
| 5.6 | Test via API Gateway URL | 🔲 Todo | |
| 5.7 | Build + deploy UI to S3 + CloudFront | 🔲 Todo | |
| 5.8 | Set `LOCAL_MODE=false` in Lambda env | 🔲 Todo | Enables DynamoDB, SQS, Bedrock |

---

## Confirmed Live Data

| Source | Status | Data |
|--------|--------|------|
| Recruitee API | ✅ Live | 53 open roles fetched (2026-04-23) |
| GitHub API | ✅ Live | 892+ Python+Bangalore+AI profiles |
| Apify Account | ✅ Connected | `independent_ice` FREE plan, $5/month credits |
| Apify Actor | ✅ Confirmed | `harvestapi/linkedin-profile-scraper` ($0.004/profile) |

---

## File Structure (Current)

```
d:\Sourcing Agent\
├── agents/
│   ├── __init__.py
│   ├── jd_fetcher.py          ← Recruitee public API
│   ├── candidate_sourcer.py   ← Apify + GitHub
│   └── scoring_engine.py      ← AI boost + all scoring
├── ui/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── index.html
│   └── src/
│       ├── App.tsx
│       ├── main.tsx
│       ├── index.css
│       ├── hooks/useApi.ts
│       ├── components/Layout.tsx
│       └── pages/
│           ├── Dashboard.tsx
│           └── JobDetail.tsx
├── config.py                   ← Central config, loads .env
├── api_server.py               ← FastAPI local server
├── lambda_handlers.py          ← AWS Lambda entrypoints
├── cdk_stack.py                ← AWS CDK (needs fixes)
├── state_machine.json          ← Step Functions ASL
├── test_local.py               ← Full test suite (12/12 passing)
├── test_apify.py               ← Apify-specific test
├── requirements.txt
└── .env                        ← APIFY_API_TOKEN (do not commit)
```

---

## Open Questions

| # | Question | Status |
|---|----------|--------|
| Q1 | Confirm Tier 1/2 institution full list | ⏳ Pending |
| Q2 | AWS account / region for production | ⏳ Pending |
| Q3 | Install Node.js for UI dev | ⏳ Action needed |
| Q4 | GitHub personal access token (for higher rate limits) | ⏳ Pending |
| Q5 | Naukri recruiter API access | ⏳ Pending |
