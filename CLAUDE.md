# CLAUDE.md — Lenskart Candidate Sourcing Agent

> This file is the primary context document for any AI assistant (Claude, Cursor, etc.) working on this project.
> Read this **before** writing or modifying any code.

---

## 1. Project Purpose

Build an **automated candidate sourcing agent** for Lenskart's open roles. The agent:

1. Fetches live Job Descriptions (JDs) from **Lenskart Careers** and **Recruitee**.
2. Sources candidates from **LinkedIn** (via Proxycurl), **Naukri**, and **GitHub**.
3. Scores and ranks candidates across multiple dimensions.
4. Returns **batches of 10 ranked candidates** to recruiters via API and SNS notifications.
5. Runs on **AWS** (Lambda + Step Functions + Bedrock + DynamoDB + SQS).

---

## 2. Architecture Overview

```
EventBridge (6hr cron)
        │
        ▼
Lambda: fetch_jds
  ├── Scrape Lenskart Careers (HTML)
  └── Recruitee REST API
        │
        ▼
DynamoDB: jd_table  ←──── JDStore persists unique JDs
        │
        ▼ (per JD)
Step Functions State Machine
  ├── ParseJD        → Bedrock (Claude): extract skills, level, requirements
  ├── MergeJDFields  → Pass state (merge Bedrock output into execution input)
  ├── SourceCandidates → Lambda: LinkedIn + Naukri + GitHub search
  ├── WaitForScoring   → 120s wait
  ├── CheckScoringComplete → Lambda polling loop
  └── NotifyRecruiter  → SNS → recruiters
        │
        ▼
SQS: scoring_queue
        │
        ▼
Lambda: score_candidate (SQS trigger, batch=1)
  └── ScoringEngine → Bedrock AI summary + weighted score → DynamoDB: scores_table
        │
        ▼
DynamoDB: scores_table  (GSI: jd_id-total_score-index)
        │
        ▼
API Gateway: GET /batches → Lambda: get_batch
```

---

## 3. Module Map

| File | Role |
|------|------|
| `config.py` | Central config: weights, tiers, AWS resources, secrets via SSM |
| `jd_fetcher.py` | Lenskart + Recruitee scraping; `JDStore` DynamoDB ops |
| `candidate_sourcer.py` | LinkedIn (Proxycurl) + Naukri + GitHub search; `CandidateStore`; SQS publish |
| `scoring_engine.py` | Weighted scoring; Bedrock AI summary; `ScoreStore`; batch retrieval |
| `lambda_handlers.py` | AWS Lambda entrypoints for all four handlers |
| `cdk_stack.py` | AWS CDK stack (DynamoDB, SQS, Lambda, Step Functions, EventBridge, API GW) |
| `state_machine.json` | Step Functions ASL definition |
| `test_local.py` | Local tests (pytest) for scoring engine |

**⚠️ Import path mismatch:** `lambda_handlers.py` imports `from agents.jd_fetcher import ...` but the `agents/` package does not exist on disk. Modules are currently at root. Fix: either create `agents/__init__.py` or update imports to root-level.

---

## 4. Scoring Dimensions & Weights (current `config.py`)

| Dimension | Weight | Notes |
|-----------|--------|-------|
| Skills match | 35% | Keyword overlap + optional Bedrock semantic bonus |
| Education tier | 20% | Tier 1 / 2 / 3 institutions |
| Company tier | 25% | Tier 1 / 2 / 3 companies |
| Scale/growth | 20% | Heuristic on company size / growth signals |

**Total score = weighted sum (0–100)**. Top candidates per JD retrieved via DynamoDB GSI.

---

## 5. Candidate Sourcing Parameters (Refined Requirements)

### 5a. Company Filter — Product Companies Only

- **ALWAYS include:** Top-tier product companies (startups, unicorns, FAANG-equivalent).
- **ALWAYS exclude:** Service/IT outsourcing companies (Infosys, TCS, Wipro, HCL, Accenture, Cognizant, Capgemini, Tech Mahindra, Mphasis, LTIMindtree, etc.).
- **Company size categories** (used for scoring and batching):

| Category | Signals |
|----------|---------|
| `small` | < 200 employees, seed/Series A |
| `mid` | 200–2000 employees, Series B–D |
| `enterprise` | > 2000 employees, late-stage/public |

### 5b. Education Tier

| Tier | Institutions |
|------|-------------|
| **Tier 1** | IITs, IISc, IIMs, BITS Pilani, NIT Trichy/Warangal/Surathkal, IIIT Hyderabad, top global universities (MIT, Stanford, etc.) |
| **Tier 2** | Other NITs, IIIT campuses, DCE/DTU, VIT, Manipal, SRM, PSG, COEP, DAIICT |
| **Tier 3** | All other recognized universities and colleges |

### 5c. Location Preferences

- **Primary target locations:** Bangalore, Gurgaon.
- **Acceptable source locations:** All Indian metros (Mumbai, Hyderabad, Chennai, Pune, Delhi NCR, Kolkata).
- **Relocation requirement:** Candidates must be **open to join Bangalore or Gurgaon** offices.
- Filter/flag candidates who are outside primary but willing to relocate.

### 5d. AI / GenAI / Agents — Deal Breaker for Engineering Roles

For **backend and engineering roles**, AI/GenAI/Agents experience is a **top priority signal**:

| Signal | Category | Impact |
|--------|----------|--------|
| Built/deployed AI agents, LLM pipelines, RAG systems | `ai_boost` | **+15 pts** to total score |
| Hands-on GenAI frameworks (LangChain, LlamaIndex, CrewAI, AutoGen, Bedrock, OpenAI API) | `ai_boost` | **+10 pts** |
| AI/ML experience (classical ML, MLOps, model serving) | `ai_relevant` | **+5 pts** |
| No AI exposure | — | No change |

- **Deal breaker:** For senior backend/engineering roles, candidates with `ai_boost` are always ranked above equally-scored candidates without it.
- AI boost also applies to product roles (PM, TPM) when they have hands-on AI product experience.

### 5e. Scalability / Distributed Systems

- Flag candidates with distributed systems keywords: `distributed`, `microservices`, `Kafka`, `Kubernetes`, `k8s`, `high availability`, `fault tolerant`, `event-driven`, `gRPC`, `service mesh`, `sharding`, `CQRS`, `eventual consistency`.
- Scalability signals should contribute to the **Scale dimension** (currently 20% weight).

### 5f. Batch Structure

- **Batch size:** 10 candidates per batch.
- **Sub-batches:** Within each batch, candidates are grouped and tagged:
  - `company_category`: `small` / `mid` / `enterprise`
  - `education_tier`: `tier1` / `tier2` / `tier3`
  - `location_tag`: `primary` / `metro_open_to_relocate`
  - `ai_tag`: `ai_boost` / `ai_relevant` / `none`

---

## 6. Key External APIs & Secrets

| Service | How accessed | SSM param |
|---------|-------------|-----------|
| Recruitee | REST API `GET /offers` | `/candidate-sourcing/recruitee-api-token` |
| Proxycurl (LinkedIn) | `GET /proxycurl/api/v2/linkedin` | `/candidate-sourcing/proxycurl-api-key` |
| AWS Bedrock | boto3 (Claude via InvokeModel) | IAM role |
| Lenskart Careers | HTML scrape (no auth) | — |
| Naukri | Stub — recruiter REST API (not yet implemented) | — |
| GitHub | REST API public search (no auth, rate limited) | — |

---

## 7. AWS Infrastructure

| Resource | Name/Config |
|----------|------------|
| DynamoDB | `jd_table`, `candidate_table`, `scores_table` |
| SQS | `scoring_queue` + DLQ |
| Lambda | `fetch_jds`, `source_candidates`, `score_candidate`, `get_batch` |
| Step Functions | Per-JD state machine |
| EventBridge | Cron every 6 hours |
| API Gateway | REST `GET /batches` |
| SNS | Recruiter notification topic |
| Bedrock | Claude model (model ID in `config.py`) |
| SSM Parameter Store | API keys/tokens |

CDK stack is in `cdk_stack.py` (currently at root, should be in `infra/`).

---

## 8. Known Gaps & Bugs (must fix before production)

1. **`agents/` package missing** — `lambda_handlers.py` will fail at import. Create `agents/__init__.py` and move/symlink modules.
2. **`requirements.txt` missing** — Add all Python deps (`boto3`, `requests`, `beautifulsoup4`, `pydantic`, `pytest`, etc.).
3. **`CheckScoringLambdaArn` not provisioned** — Referenced in `state_machine.json` but not in `cdk_stack.py`.
4. **`MergeJDFields` Pass state** — Does not actually merge Bedrock output into the `jd` field; downstream sourcing uses original JD data.
5. **GitHub sourcing incomplete** — Results logged but not converted to `CandidateProfile` or queued.
6. **Naukri sourcing is a stub** — Returns a dict describing a future API, not actual candidates.
7. **Service company exclusion not implemented** — `scoring_engine.py` has no blocklist for service companies.
8. **AI boost scoring not implemented** — No `ai_boost` dimension in current `scoring_engine.py`.
9. **Location filtering not implemented** — No candidate location filter in `candidate_sourcer.py`.
10. **`infra/`, `tests/`, `layer/` directories referenced in README but not created on disk.**

---

## 9. Coding Conventions

- **Language:** Python 3.11+
- **Dataclasses:** Use `@dataclass` or `pydantic.BaseModel` for structured data.
- **Config:** All tunable values live in `config.py` — no magic strings scattered in business logic.
- **Secrets:** Always via SSM Parameter Store, never hardcoded.
- **Logging:** Use Python `logging` module; log at INFO for key events, DEBUG for payloads.
- **Error handling:** Lambda handlers must catch and log exceptions; Step Functions handles retries.
- **Tests:** pytest; mock AWS services with `moto` or `unittest.mock`.
- **CDK:** Python CDK (`aws-cdk-lib`); stack in `infra/cdk_stack.py`.

---

## 10. Scoring Formula (target state)

```
total_score = (
    skills_score    * 0.35 +
    education_score * 0.20 +
    company_score   * 0.25 +
    scale_score     * 0.20
) + ai_boost_points    # additive bonus, not weighted

# ai_boost_points: +15 (agents/LLM pipelines), +10 (GenAI frameworks), +5 (ML/MLOps), 0 (none)
# total_score capped at 100
```

---

## 11. Questions Outstanding (Pending Answers from Hiring Team)

See `tracker.md` for the full list of open questions that need answers before implementation can be finalized.
