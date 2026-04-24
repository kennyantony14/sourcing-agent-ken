"""
api_server.py — Local FastAPI server for the Sourcing Agent UI.
Run: uvicorn api_server:app --reload --port 8000
Open: http://localhost:8000
"""
import os, sys, json, hashlib, pathlib
from typing import List, Optional
from datetime import datetime

os.environ["LOCAL_MODE"] = "true"

from fastapi import FastAPI, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

sys.path.insert(0, os.path.dirname(__file__))
from agents.jd_fetcher import RecruiteeFetcher, JobDescription
from agents.candidate_sourcer import (
    GitHubSourcer, CandidateProfile, BehanceSourcer,
    _is_tech_role, _detect_ai_tag, _classify_location, lookup_company_size
)
from agents.scoring_engine import ScoringEngine, ScoreStore, CandidateScore

app = FastAPI(title="Lenskart Sourcing Agent", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)

def _make_id(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()[:16]

_UI_FILE = pathlib.Path(__file__).parent / "ui" / "standalone.html"

@app.get("/", include_in_schema=False)
def serve_ui():
    return FileResponse(str(_UI_FILE))

# ── Internal roles not publicly posted on Recruitee ───────────────────────────
_INTERNAL_ROLES = [
    {"jd_id": _make_id("internal-lead-backend"), "title": "Lead Backend Engineer", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "engineering",
     "skills_required": ["python","golang","microservices","kafka","kubernetes","distributed systems","aws"],
     "description_raw": "Lead a team of backend engineers building scalable systems. Own architecture for core platform services. 6+ years experience required.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-lead-data"), "title": "Lead Data Engineer", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "data_ai",
     "skills_required": ["python","spark","airflow","dbt","snowflake","bigquery","kafka","data pipelines"],
     "description_raw": "Lead the data engineering team. Design and build robust data pipelines. Own the data platform and lakehouse architecture.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-staff-pe"), "title": "Staff / Principal Engineer", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "engineering",
     "skills_required": ["system design","distributed systems","microservices","aws","golang","python","architecture"],
     "description_raw": "Staff/Principal Engineer to drive technical strategy and architecture across engineering. 10+ years required.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-devops-sre"), "title": "DevOps / SRE Engineer", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "engineering",
     "skills_required": ["kubernetes","docker","terraform","aws","ci/cd","github actions","prometheus","grafana","sre"],
     "description_raw": "Build and maintain cloud infrastructure. Improve reliability, scalability and observability of Lenskart platform.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-ml-platform"), "title": "ML Platform Engineer", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "data_ai",
     "skills_required": ["python","mlops","mlflow","kubeflow","aws sagemaker","feature store","model serving","kubernetes"],
     "description_raw": "Build the ML platform powering Lenskart AI. Own model training, serving, and monitoring infrastructure.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-genai-engineer"), "title": "Generative AI Engineer", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "data_ai",
     "skills_required": ["llm","langchain","rag","openai","bedrock","python","vector database","ai agents","generative ai"],
     "description_raw": "Build GenAI-powered products for customers and internal teams. Own LLM pipelines, RAG systems, and AI agents.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-ios-android"), "title": "Senior Mobile Engineer (iOS/Android)", "department": "Technology",
     "location": "Bengaluru", "employment_type": "full_time", "category": "engineering",
     "skills_required": ["swift","kotlin","ios","android","react native","mobile architecture","ci/cd"],
     "description_raw": "Senior mobile engineer for the Lenskart app. Own features end-to-end across iOS and Android.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
    {"jd_id": _make_id("internal-tp-manager"), "title": "Technical Program Manager", "department": "Technology",
     "location": "Bengaluru / Gurugram", "employment_type": "full_time", "category": "product",
     "skills_required": ["program management","agile","scrum","stakeholder management","technical roadmap","jira"],
     "description_raw": "Lead cross-functional technical programs across engineering, product, and business teams.",
     "remote_ok": False, "source": "internal", "posted_at": "2026-04-01"},
]

# ── In-memory state ───────────────────────────────────────────────────────────
_jds: List[dict] = []
_candidates: dict = {}       # jd_id -> List[dict]
_scores: dict = {}           # jd_id -> List[dict]
_status: dict = {}           # jd_id -> pending|running|done|error
_score_store = ScoreStore()
_engine = ScoringEngine()


def _jd_category(title: str) -> str:
    t = title.lower()
    if any(k in t for k in ["engineer","developer","devops","sde","sre","architect","security","backend","frontend"]):
        return "engineering"
    if any(k in t for k in ["data","analytics","ml","ai","intelligence","scientist"]):
        return "data_ai"
    if ("product" in t and "manager" in t) or " pm " in t or t.startswith("pm ") or "product manager" in t:
        return "product"
    if any(k in t for k in ["design","ux","ui","creative","brand","visual"]):
        return "design"
    return "other"


# ── Jobs ──────────────────────────────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat(), "mode": "local"}


@app.get("/api/jobs")
def get_jobs(
    category: Optional[str] = None,
    location: Optional[str] = None,
    search:   Optional[str] = None,
    refresh:  bool = False,
):
    global _jds
    if not _jds or refresh:
        raw = RecruiteeFetcher().fetch_all()
        _jds = [jd.to_dict() for jd in raw]
        for jd in _jds:
            jd["category"] = _jd_category(jd["title"])
        # Add internal roles
        for role in _INTERNAL_ROLES:
            if not any(j["jd_id"] == role["jd_id"] for j in _jds):
                _jds.append(role)

    result = []
    for jd in _jds:
        jd = dict(jd)
        jd["sourcing_status"]  = _status.get(jd["jd_id"], "pending")
        jd["candidates_found"] = len(_candidates.get(jd["jd_id"], []))
        jd["candidates_scored"]= len(_scores.get(jd["jd_id"], []))

        if category and jd.get("category") != category:
            continue
        if location and location.lower() not in jd.get("location","").lower():
            continue
        if search and search.lower() not in jd.get("title","").lower():
            continue
        result.append(jd)

    return {"total": len(result), "jobs": result}


@app.get("/api/jobs/{jd_id}")
def get_job(jd_id: str):
    global _jds
    if not _jds:
        get_jobs()
    jd = next((j for j in _jds if j["jd_id"] == jd_id), None)
    if not jd:
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    out = dict(jd)
    out["sourcing_status"]   = _status.get(jd_id, "pending")
    out["candidates_found"]  = len(_candidates.get(jd_id, []))
    out["candidates_scored"] = len(_scores.get(jd_id, []))
    return out


# ── Sourcing ──────────────────────────────────────────────────────────────────
@app.post("/api/jobs/{jd_id}/source")
def trigger_sourcing(jd_id: str, background_tasks: BackgroundTasks, hard_refresh: bool = False):
    global _jds
    if not _jds:
        get_jobs()
    jd = next((j for j in _jds if j["jd_id"] == jd_id), None)
    if not jd:
        return JSONResponse(status_code=404, content={"error": "Job not found"})
    if _status.get(jd_id) == "running":
        return {"message": "Already running", "status": "running"}

    if hard_refresh:
        _candidates.pop(jd_id, None)
        _scores.pop(jd_id, None)
        if jd_id in _score_store._local:
            _score_store._local.pop(jd_id, None)

    _status[jd_id] = "running"
    background_tasks.add_task(_run_sourcing, jd)
    return {"message": "Sourcing started", "jd_id": jd_id, "status": "running"}


@app.delete("/api/jobs/{jd_id}/cache")
def clear_cache(jd_id: str):
    """Hard clear — wipes candidates and scores for this job."""
    _candidates.pop(jd_id, None)
    _scores.pop(jd_id, None)
    _status.pop(jd_id, None)
    if hasattr(_score_store, '_local'):
        _score_store._local.pop(jd_id, None)
    return {"message": "Cache cleared", "jd_id": jd_id}


def _run_sourcing(jd: dict):
    jd_id = jd["jd_id"]
    title = jd.get("title","").lower()
    is_tech   = _is_tech_role(jd.get("title",""))
    is_design = any(k in title for k in ["design","ux","ui","product design","creative","brand"])

    try:
        candidates: List[CandidateProfile] = []
        apify_token = os.getenv("APIFY_API_TOKEN","")

        # LinkedIn via Apify
        if apify_token:
            try:
                from agents.candidate_sourcer import ApifyLinkedInSourcer
                apify = ApifyLinkedInSourcer()
                linkedin = apify.search_candidates(jd, max_results=15)
                candidates.extend(linkedin)
                print(f"[API] Apify: {len(linkedin)} candidates")
            except Exception as e:
                print(f"[API] Apify failed: {e}")

        # GitHub (tech roles)
        if is_tech:
            github = GitHubSourcer()
            gh_users = github.search_by_skills(
                jd.get("skills_required",[]) or ["python"],
                max_results=20,
            )
            gh_profiles = github.as_candidate_profiles(gh_users)
            candidates.extend(gh_profiles)
            print(f"[API] GitHub: {len(gh_profiles)} candidates")

        # Behance (design/product)
        if is_design:
            behance = BehanceSourcer()
            bh_users = behance.search_portfolios(jd.get("skills_required",[]))
            bh_profiles = behance.as_candidate_profiles(bh_users)
            candidates.extend(bh_profiles)
            print(f"[API] Behance: {len(bh_profiles)} candidates")

        _candidates[jd_id] = [c.to_dict() for c in candidates]

        # Score
        scored = []
        for c in candidates:
            try:
                score = _engine.score_candidate(c.to_dict(), jd)
                _score_store.save(score)
                scored.append({**score.to_dict(), **_profile_overlay(c.to_dict())})
            except Exception as e:
                print(f"[API] Score error: {e}")
        _scores[jd_id] = scored
        _status[jd_id] = "done"
        print(f"[API] Done: {jd.get('title')} — {len(candidates)} sourced, {len(scored)} scored")

    except Exception as e:
        _status[jd_id] = "error"
        print(f"[API] Sourcing error: {e}")


def _profile_overlay(c: dict) -> dict:
    """Fields to merge from profile into scored result."""
    return {k: c.get(k) for k in [
        "full_name","current_title","current_company","linkedin_url",
        "github_url","behance_url","dribbble_url","portfolio_url",
        "location","skills","years_experience","source","education",
        "work_history","summary","location_tag","ai_tag","company_category",
        "github_followers","github_following","github_public_repos",
        "github_total_stars","github_ai_repos","github_top_repos","github_languages",
        "linkedin_connections","linkedin_assessments",
        "behance_appreciations","behance_followers","behance_project_views",
    ]}


@app.get("/api/jobs/{jd_id}/status")
def sourcing_status(jd_id: str):
    return {
        "jd_id":              jd_id,
        "status":             _status.get(jd_id, "pending"),
        "candidates_found":   len(_candidates.get(jd_id, [])),
        "candidates_scored":  len(_scores.get(jd_id, [])),
    }


# ── Batches ────────────────────────────────────────────────────────────────────
@app.get("/api/jobs/{jd_id}/batches")
def get_batches(
    jd_id: str,
    batch:        int = Query(1, ge=1),
    dimension:    str = Query("total"),
    ai_tag:       Optional[str] = None,
    company_cat:  Optional[str] = None,
    location_tag: Optional[str] = None,
    source:       Optional[str] = None,
):
    scored = list(_scores.get(jd_id, []))

    if ai_tag:       scored = [s for s in scored if s.get("ai_tag") == ai_tag]
    if company_cat:  scored = [s for s in scored if s.get("company_category") == company_cat]
    if location_tag: scored = [s for s in scored if s.get("location_tag") == location_tag]
    if source:       scored = [s for s in scored if s.get("source","").startswith(source)]

    sort_key = f"{dimension}_score" if dimension != "total" else "total_score"
    scored.sort(key=lambda x: float(x.get(sort_key, 0)), reverse=True)

    # AI boost always surfaces first
    ai_first = [s for s in scored if s.get("ai_tag") == "ai_boost"]
    rest      = [s for s in scored if s.get("ai_tag") != "ai_boost"]
    scored    = ai_first + rest

    batch_size  = 10
    total_pages = max(1, (len(scored) + batch_size - 1) // batch_size)
    start       = (batch - 1) * batch_size
    page        = scored[start: start + batch_size]

    return {
        "jd_id":       jd_id,
        "batch":       batch,
        "total_pages": total_pages,
        "dimension":   dimension,
        "total":       len(scored),
        "count":       len(page),
        "has_next":    batch < total_pages,
        "has_prev":    batch > 1,
        "candidates":  page,
    }


@app.get("/api/jobs/{jd_id}/candidates")
def get_candidates(jd_id: str):
    c = _candidates.get(jd_id, [])
    return {"jd_id": jd_id, "count": len(c), "candidates": c}


@app.get("/api/stats")
def get_stats():
    return {
        "total_jobs":       len(_jds),
        "jobs_sourced":     sum(1 for s in _status.values() if s == "done"),
        "jobs_running":     sum(1 for s in _status.values() if s == "running"),
        "total_candidates": sum(len(v) for v in _candidates.values()),
        "total_scored":     sum(len(v) for v in _scores.values()),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api_server:app", host="0.0.0.0", port=8000, reload=True)
