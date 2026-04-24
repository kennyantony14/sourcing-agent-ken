<div align="center">

# 🤖 Sourcing Agent Ken
### AI-Powered Candidate Sourcing for Lenskart

[![Python](https://img.shields.io/badge/Python-3.12-3572A5?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![AWS](https://img.shields.io/badge/AWS-Lambda%20%2B%20Bedrock-FF9900?style=for-the-badge&logo=amazon-aws&logoColor=white)](https://aws.amazon.com)
[![Apify](https://img.shields.io/badge/Apify-LinkedIn%20Sourcing-00C4A1?style=for-the-badge)](https://apify.com)
[![GitHub API](https://img.shields.io/badge/GitHub%20API-Free-1C1D5E?style=for-the-badge&logo=github&logoColor=white)](https://docs.github.com/en/rest)
[![License](https://img.shields.io/badge/License-Internal-red?style=for-the-badge)](.)

> **Automatically sources, scores and ranks candidates from LinkedIn, GitHub and Behance for all open Lenskart roles — powered by AI.**

[Live Demo](#running-locally) · [Architecture](#architecture) · [Scoring System](#scoring-system) · [Deploy to AWS](#aws-deployment)

---

![Sourcing Agent Ken UI](https://img.shields.io/badge/UI-React%20%2B%20Tailwind-3562FD?style=flat-square)
![Matrix Animation](https://img.shields.io/badge/Sourcing-Matrix%20Animation-00FF41?style=flat-square)
![Candidates](https://img.shields.io/badge/Candidates-GitHub%20%2B%20LinkedIn%20%2B%20Behance-00BFA5?style=flat-square)

</div>

---

## What It Does

**Sourcing Agent Ken** is a fully automated recruiting pipeline that:

1. **Fetches all open Lenskart roles** live from [Recruitee](https://lenskartcareers.recruitee.com) — 53+ external roles + 8 internal roles
2. **Sources matching candidates** from LinkedIn (Apify), GitHub (free API) and Behance (design roles) — in parallel
3. **Scores every candidate** across 3 dimensions: Skills · Education · Company — with an AI boost for GenAI/LLM experience
4. **Ranks and delivers batches of 10** via a beautiful React dashboard with filters, pagination, and education modals
5. **Runs on AWS** in production — EventBridge → Lambda → Step Functions → Bedrock → DynamoDB → API Gateway

---

## Screenshots

| Dashboard | Role Detail | Sourcing (Matrix) |
|-----------|-------------|-------------------|
| 61 roles grouped by category | Candidate cards with scores & GitHub stats | Full Matrix rain animation |
| 3D floating stat cards | Battery progress bar | Real-time pipeline status |

---

## Architecture

```
                    ┌─────────────────────────────────────────────┐
                    │           AWS Production Pipeline            │
                    └─────────────────────────────────────────────┘

EventBridge (6h cron)
    │
    ▼
Lambda: fetch_jds
    ├── Recruitee Public API  ──► lenskartcareers.recruitee.com/api/offers/
    └── Internal roles DB     ──► 8 hardcoded internal/unlisted roles
    │
    ▼ (per JD, in parallel)
Step Functions State Machine
    ├── ParseJD      ──► AWS Bedrock (Claude 3.5 Sonnet) extracts skills/requirements
    ├── SourceCandidates ──► Lambda (concurrent threads)
    │       ├── LinkedIn  via Apify (harvestapi/linkedin-profile-scraper)
    │       ├── GitHub    via free public API (repos, stars, activity, AI signals)
    │       └── Behance   for design/UX roles
    ├── ScoreCandidate   ──► SQS → Lambda → Scoring Engine
    │       ├── Skills match  (35%)
    │       ├── Education tier (20%)
    │       ├── Company tier  (25%)
    │       └── AI Boost     (+15/+10/+5 additive)
    └── NotifyRecruiter  ──► SNS → recruiter email
    │
    ▼
DynamoDB
    ├── jd_table         (job descriptions)
    ├── candidate_table  (sourced profiles)
    └── scores_table     (ranked scores + GSI)
    │
    ▼
API Gateway  ──►  GET /batches?jd_id=...&dimension=total&ai_tag=ai_boost
```

```
                    ┌─────────────────────────────────────────────┐
                    │             Local Development                │
                    └─────────────────────────────────────────────┘

Browser (http://localhost:8000)
    │
    ▼
FastAPI (api_server.py)
    ├── GET  /api/jobs              ──► Recruitee public API (live)
    ├── POST /api/jobs/{id}/source  ──► GitHub + Apify (parallel threads)
    ├── GET  /api/jobs/{id}/batches ──► In-memory scoring + filters
    └── GET  /                      ──► Serves React UI (standalone.html)
```

---

## Sourcing Sources

| Source | Auth Required | Cost | What it returns |
|--------|--------------|------|----------------|
| **Recruitee** | ❌ Public API | Free | 53+ live Lenskart JDs with skills |
| **GitHub** | Optional token | Free | Profile, followers, stars, repos, languages, activity by year, AI repos |
| **LinkedIn** | Apify account | $0.004/profile | Full profile: skills, experience, education, connections, assessments |
| **Behance** | None | Free | Portfolio, appreciations, followers (design roles) |

---

## Scoring System

### Weights

| Dimension | Weight | How it scores |
|-----------|--------|--------------|
| **Skills** | 35% | Keyword match against JD required skills. Claude used for semantic bonus when sparse. |
| **Education** | 20% | Institution tier detected automatically (IITs/BITS = Tier 1, NITs/VIT = Tier 2) |
| **Company** | 25% | Product company tier — Swiggy/Razorpay/Zepto = Tier 1. Service cos hard excluded. |
| **AI Boost** | +pts | Additive bonus on top of weighted score, capped at 100 |

### AI Boost Points

| Signal detected | Boost | Tag |
|----------------|-------|-----|
| LLM pipelines, AI agents, RAG, LangChain, fine-tuning | **+15 pts** | `ai_boost ⚡` |
| GenAI frameworks: OpenAI, Bedrock, HuggingFace, LlamaIndex | **+10 pts** | `ai_boost ⚡` |
| ML/MLOps: PyTorch, TensorFlow, MLflow, model serving | **+5 pts** | `ai_relevant 🤖` |

> For senior backend/engineering roles, `ai_boost` candidates are **always ranked first**, regardless of equal total scores.

### Company Filtering

- ✅ **Always included:** Product companies (Swiggy, Zepto, Razorpay, Meesho, CRED, etc.)
- ❌ **Hard excluded:** TCS, Infosys, Wipro, HCL, Accenture, Cognizant, Capgemini, Tech Mahindra, and 20+ others
- 📊 **Size tags:** `Enterprise` (>10k) · `Mid-size` (1k–10k) · `Startup` (<1k)

### Location Filtering

| Tag | Locations |
|-----|----------|
| `BLR / GGN 🟢` | Bangalore, Bengaluru, Gurgaon, Gurugram |
| `Metro → Relocate` | Mumbai, Hyderabad, Chennai, Pune, Delhi, Kolkata, Noida |

### Education Tiers

| Tier | Institutions |
|------|-------------|
| **Tier 1** | IITs, IISc, IIMs, BITS Pilani, IIIT Hyderabad, NITs (Trichy/Warangal/Surathkal), Stanford, MIT, Harvard, Oxford, CMU |
| **Tier 2** | Other NITs, DTU, VIT, Manipal, SRM, PSG, COEP, Thapar, DAIICT, RVCE, BMSCE |
| **Tier 3** | All others |

---

## GitHub Signals

For GitHub-sourced candidates, the following signals are extracted and displayed:

```
👥 Followers    ⭐ Total Stars    📁 Public Repos    ⚡ AI Repos
📅 Last Active  📊 Activity by Year (bar chart)    Push events count
```

Top 5 repositories shown with: name · stars · forks · language · last push date · AI flag

---

## Internal Roles

These roles are **not publicly posted** on Recruitee but are actively being hired for at Lenskart:

| Role | Department | Location |
|------|-----------|---------|
| Lead Backend Engineer | Technology | Bengaluru |
| Lead Data Engineer | Technology | Bengaluru |
| Staff / Principal Engineer | Technology | Bengaluru |
| DevOps / SRE Engineer | Technology | Bengaluru |
| ML Platform Engineer | Technology | Bengaluru |
| Generative AI Engineer | Technology | Bengaluru |
| Senior Mobile Engineer (iOS/Android) | Technology | Bengaluru |
| Technical Program Manager | Technology | Bengaluru / Gurugram |

---

## Project Structure

```
Sourcing Agent/
│
├── agents/                        # Core business logic
│   ├── __init__.py
│   ├── jd_fetcher.py              # Recruitee public API + skill extraction
│   ├── candidate_sourcer.py       # LinkedIn (Apify) + GitHub + Behance
│   └── scoring_engine.py          # AI boost + weighted scoring + batch retrieval
│
├── ui/
│   └── standalone.html            # Full React UI (no Node.js needed)
│
├── config.py                      # Central config — weights, tiers, secrets
├── api_server.py                  # FastAPI local server (serves UI + API)
├── lambda_handlers.py             # AWS Lambda entrypoints (4 handlers)
├── cdk_stack.py                   # AWS CDK infrastructure stack
├── state_machine.json             # Step Functions ASL definition
├── test_local.py                  # Full test suite (12 tests)
├── test_apify.py                  # Apify connection test
├── requirements.txt               # Python dependencies
├── .env                           # Local secrets (not committed)
├── CLAUDE.md                      # AI assistant context file
└── tracker.md                     # Project tracker + open questions
```

---

## Running Locally

### Prerequisites

- Python 3.12+
- Apify account (free — [apify.com](https://apify.com))
- GitHub personal access token (optional, increases rate limit)

### 1. Clone and install

```bash
git clone <repo-url>
cd "Sourcing Agent"
pip install -r requirements.txt
```

### 2. Set up `.env`

```env
APIFY_API_TOKEN=apify_api_xxxxxxxxxxxxxxxxxxxxxxxx
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxx   # optional
LOCAL_MODE=true
```

### 3. Run tests

```bash
python -X utf8 test_local.py
```

Expected output:
```
✅ PASS  Fetch all Lenskart JDs from Recruitee    → 53 JDs
✅ PASS  Filter tech/product JDs                  → 21 tech roles
✅ PASS  GitHub search: Python + Bangalore + AI   → 892 profiles
✅ PASS  Score all 4 mock candidates
✅ PASS  AI boost correctly detected
✅ PASS  Product company outscores service company → Swiggy 100 vs Infosys 32.5
```

### 4. Start the server

```bash
python -m uvicorn api_server:app --reload --port 8000
```

### 5. Open the UI

```
http://localhost:8000
```

No Node.js required — the UI is a self-contained HTML file served directly by FastAPI.

---

## AWS Deployment

### Prerequisites

```bash
pip install aws-cdk-lib
npm install -g aws-cdk
```

### Store secrets in SSM

```bash
aws ssm put-parameter \
  --name "/candidate-sourcing/apify-api-token" \
  --value "apify_api_XXXX" \
  --type SecureString \
  --region ap-south-1

aws ssm put-parameter \
  --name "/candidate-sourcing/github-token" \
  --value "ghp_XXXX" \
  --type SecureString \
  --region ap-south-1
```

### Build Lambda layer

```bash
mkdir -p layer/python
pip install -r requirements.txt \
  -t layer/python \
  --platform manylinux2014_x86_64 \
  --only-binary=:all: \
  --python-version 3.12
```

### Deploy

```bash
cdk bootstrap aws://YOUR_ACCOUNT_ID/ap-south-1
cdk deploy CandidateSourcingStack
```

### Enable Bedrock

AWS Console → Bedrock → Model access → ap-south-1 → Request **Anthropic Claude 3.5 Sonnet**

### Deploy UI to S3 + CloudFront

```bash
# Build is not needed — standalone.html is the full UI
aws s3 cp ui/standalone.html s3://your-bucket/index.html
```

### Set Lambda environment variables

After deploy, set in Lambda console or CDK:

```
LOCAL_MODE = false
```

---

## API Reference

### Get all open roles
```http
GET /api/jobs
GET /api/jobs?category=engineering
GET /api/jobs?search=backend
GET /api/jobs?refresh=true          # Hard refresh from Recruitee
```

### Trigger sourcing for a role
```http
POST /api/jobs/{jd_id}/source
POST /api/jobs/{jd_id}/source?hard_refresh=true
```

### Poll sourcing status
```http
GET /api/jobs/{jd_id}/status
```
```json
{
  "jd_id": "abc123",
  "status": "done",
  "candidates_found": 24,
  "candidates_scored": 24
}
```

### Get ranked candidate batches
```http
GET /api/jobs/{jd_id}/batches
GET /api/jobs/{jd_id}/batches?dimension=skill
GET /api/jobs/{jd_id}/batches?ai_tag=ai_boost
GET /api/jobs/{jd_id}/batches?company_cat=enterprise
GET /api/jobs/{jd_id}/batches?location_tag=primary
GET /api/jobs/{jd_id}/batches?source=github
GET /api/jobs/{jd_id}/batches?batch=2            # Page 2 (next 10)
```

### Sample response
```json
{
  "jd_id": "b2c031454a9d9c26",
  "batch": 1,
  "total_pages": 3,
  "total": 24,
  "count": 10,
  "has_next": true,
  "candidates": [
    {
      "full_name": "Priya Sharma",
      "current_title": "Senior Backend Engineer",
      "current_company": "Swiggy",
      "location": "Bangalore",
      "total_score": 100.0,
      "skill_score": 92.0,
      "education_score": 85.0,
      "company_score": 95.0,
      "ai_boost_points": 15,
      "ai_tag": "ai_boost",
      "location_tag": "primary",
      "company_category": "enterprise",
      "education_tier": 1,
      "github_followers": 420,
      "github_total_stars": 1200,
      "github_ai_repos": 3,
      "ai_summary": "Strong fit — IIT + Swiggy + 3 AI repos. LangChain + RAG experience is a strong differentiator.",
      "github_url": "https://github.com/priyasharma",
      "linkedin_url": "https://linkedin.com/in/priyasharma"
    }
  ]
}
```

---

## Cost Estimate

### Local (Development)
| Service | Cost |
|---------|------|
| Recruitee public API | Free |
| GitHub API | Free |
| Apify LinkedIn | $0.004/profile (~$5 free/month) |
| **Total** | **~$0–5/month** |

### AWS (Production, ~50 JDs/day, ~100 candidates per JD)
| Service | Est. Monthly |
|---------|-------------|
| Lambda (4 functions) | ~$8 |
| DynamoDB (on-demand) | ~$15 |
| Bedrock Claude 3.5 Sonnet | ~$40 |
| SQS | ~$1 |
| Step Functions | ~$5 |
| API Gateway | ~$2 |
| Apify (~5000 profiles) | ~$20 |
| **Total** | **~$91/month** |

---

## Configuration

All tunable parameters are in `config.py`:

```python
# Scoring weights (must sum to 1.0)
weight_skills:    float = 0.35
weight_education: float = 0.20
weight_company:   float = 0.25
weight_scale:     float = 0.20

# AI boost points (additive, capped at 100 total)
ai_boost_points_agent: int = 15    # LLM pipelines, AI agents, RAG
ai_boost_points_genai: int = 10    # OpenAI, LangChain, Bedrock
ai_boost_points_ml:    int = 5     # PyTorch, TensorFlow, MLOps

# Batch size
batch_size: int = 10

# Apify actor (confirmed working, $0.004/profile)
apify_linkedin_profile_actor: str = "harvestapi/linkedin-profile-scraper"
```

---

## Key Design Decisions

| Decision | Reason |
|----------|--------|
| Recruitee **public** API (no auth) | `lenskartcareers.recruitee.com/api/offers/` is fully public — no token needed for reading jobs |
| GitHub over Naukri | GitHub is free, returns rich signals (stars, AI repos, activity). Naukri requires paid recruiter API |
| Apify over Proxycurl | Proxycurl has no free tier. Apify gives $5 free/month — enough for MVP testing |
| Concurrent sourcing | `ThreadPoolExecutor` runs LinkedIn + GitHub in parallel, cutting sourcing time in half |
| `LOCAL_MODE=true` | Skips all AWS calls (DynamoDB, SQS, Bedrock, SSM) — full pipeline runs with zero AWS setup |
| Service company **hard exclude** | 25+ service cos filtered at sourcing time — they never appear in scored results |
| AI boost as **additive** | AI boost points added on top of weighted score rather than part of the 100% — ensures AI candidates always surface |

---

## Roadmap

- [ ] Naukri recruiter API integration
- [ ] Automated LinkedIn InMail outreach
- [ ] Candidate deduplication across sources
- [ ] Recruiter feedback loop (thumbs up/down → weight adjustment)
- [ ] React/Next.js UI with persistent storage
- [ ] Recruitee write-back (auto-add shortlisted candidates)
- [ ] Multi-region support (Singapore for SEA hiring)
- [ ] Slack notifications for new batches

---

## Contributing

This is an internal Lenskart tool. For changes:

1. Update `agents/` for sourcing/scoring logic
2. Update `config.py` for weights, tiers, company lists
3. Run `python test_local.py` — all 12 tests must pass
4. Update `tracker.md` with what changed
5. The `CLAUDE.md` file provides context for AI assistants working on this codebase

---

<div align="center">

Built with ❤️ for the Lenskart Talent team · Powered by GitHub · Apify · AWS Bedrock

**[Back to top](#)**

</div>
