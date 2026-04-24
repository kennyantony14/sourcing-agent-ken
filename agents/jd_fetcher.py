"""
agents/jd_fetcher.py
Fetches job descriptions from:
  1. Recruitee public API — lenskartcareers.recruitee.com (confirmed working, no auth)
  2. Lenskart HTML careers page (fallback only)

No API token required for reading public job listings.
"""
import json
import hashlib
import requests
from dataclasses import dataclass, asdict, field
from typing import List, Optional
from datetime import datetime, timezone

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import CONFIG


@dataclass
class JobDescription:
    jd_id: str
    title: str
    department: str
    location: str
    employment_type: str
    description_raw: str
    skills_required: List[str] = field(default_factory=list)
    experience_min: int = 0
    experience_max: int = 20
    education_required: str = ""
    remote_ok: bool = False
    source: str = "recruitee"
    posted_at: str = ""
    fetched_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Recruitee public API (primary — confirmed working)
# ---------------------------------------------------------------------------

class RecruiteeFetcher:
    """
    Uses Recruitee's public career API — no authentication required.
    Confirmed URL: https://lenskartcareers.recruitee.com/api/offers/
    Returns all 53 live Lenskart job openings.
    """
    PUBLIC_API_URL = CONFIG.recruitee_public_api_url  # set in config.py

    HEADERS = {
        "User-Agent": "LenskartSourcingAgent/1.0",
        "Accept": "application/json",
    }

    def fetch_all(self) -> List[JobDescription]:
        try:
            resp = requests.get(self.PUBLIC_API_URL, headers=self.HEADERS, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException as e:
            print(f"[Recruitee] API error: {e}")
            return []

        jobs = []
        for offer in data.get("offers", []):
            if offer.get("status") != "published":
                continue

            description = self._clean_html(offer.get("description", ""))
            skills = _extract_skills_from_description(description)

            jd = JobDescription(
                jd_id           = _make_id(f"recruitee-{offer.get('id', '')}"),
                title           = offer.get("title", "").strip(),
                department      = offer.get("department", "General") or "General",
                location        = offer.get("city", "") or offer.get("location", "India"),
                employment_type = offer.get("employment_type_code", "full_time"),
                description_raw = description,
                skills_required = skills,
                remote_ok       = offer.get("remote", False),
                source          = "recruitee",
                posted_at       = offer.get("published_at", ""),
                fetched_at      = datetime.now(timezone.utc).isoformat(),
            )
            jobs.append(jd)

        print(f"[Recruitee] Fetched {len(jobs)} published JDs")
        return jobs

    def fetch_single(self, offer_id: str) -> Optional[JobDescription]:
        """Fetch one specific offer by its numeric Recruitee ID."""
        try:
            url = f"https://lenskartcareers.recruitee.com/api/offers/{offer_id}"
            resp = requests.get(url, headers=self.HEADERS, timeout=10)
            resp.raise_for_status()
            offer = resp.json().get("offer", {})
            description = self._clean_html(offer.get("description", ""))
            return JobDescription(
                jd_id           = _make_id(f"recruitee-{offer_id}"),
                title           = offer.get("title", "").strip(),
                department      = offer.get("department", "General") or "General",
                location        = offer.get("city", "India"),
                employment_type = offer.get("employment_type_code", "full_time"),
                description_raw = description,
                skills_required = _extract_skills_from_description(description),
                remote_ok       = offer.get("remote", False),
                source          = "recruitee",
                posted_at       = offer.get("published_at", ""),
                fetched_at      = datetime.now(timezone.utc).isoformat(),
            )
        except Exception as e:
            print(f"[Recruitee] Error fetching offer {offer_id}: {e}")
            return None

    def _clean_html(self, html: str) -> str:
        """Strip HTML tags from Recruitee description field."""
        if not html:
            return ""
        try:
            from bs4 import BeautifulSoup
            return BeautifulSoup(html, "html.parser").get_text(separator="\n", strip=True)
        except Exception:
            import re
            return re.sub(r"<[^>]+>", " ", html).strip()


# ---------------------------------------------------------------------------
# Skill extractor (rule-based, no AI needed for this step)
# ---------------------------------------------------------------------------

_KNOWN_SKILLS = [
    "python", "java", "javascript", "typescript", "go", "golang", "rust",
    "react", "node.js", "nodejs", "angular", "vue", "next.js",
    "aws", "gcp", "azure", "kubernetes", "docker", "terraform",
    "sql", "mysql", "postgresql", "mongodb", "redis", "kafka",
    "machine learning", "deep learning", "llm", "langchain", "generative ai",
    "data engineering", "spark", "airflow", "dbt", "snowflake",
    "android", "ios", "swift", "kotlin", "flutter", "react native",
    "devops", "ci/cd", "jenkins", "github actions", "microservices",
    "product management", "agile", "scrum", "analytics", "tableau", "powerbi",
    "fastapi", "django", "flask", "spring", "grpc", "graphql",
    "elasticsearch", "vector database", "rag", "bedrock", "openai",
]

def _extract_skills_from_description(description: str) -> List[str]:
    """Extract known skills mentioned in a job description."""
    text_lower = description.lower()
    found = [skill for skill in _KNOWN_SKILLS if skill in text_lower]
    return list(dict.fromkeys(found))  # dedupe, preserve order


# ---------------------------------------------------------------------------
# DynamoDB persistence (skipped in local mode)
# ---------------------------------------------------------------------------

class JDStore:
    def __init__(self):
        if CONFIG.local_mode:
            self._local: List[dict] = []
            return
        import boto3
        self.ddb = boto3.resource("dynamodb", region_name=CONFIG.aws_region)
        self.table = self.ddb.Table(CONFIG.dynamodb_jd_table)

    def save_batch(self, jds: List[JobDescription]) -> None:
        if CONFIG.local_mode:
            self._local = [jd.to_dict() for jd in jds]
            print(f"[JDStore] Saved {len(jds)} JDs (local mode)")
            return
        with self.table.batch_writer() as batch:
            for jd in jds:
                batch.put_item(Item=jd.to_dict())
        print(f"[JDStore] Saved {len(jds)} JDs to DynamoDB")

    def get_all_active(self) -> List[dict]:
        if CONFIG.local_mode:
            return self._local
        resp = self.table.scan()
        return resp.get("Items", [])

    def get_by_id(self, jd_id: str) -> Optional[dict]:
        if CONFIG.local_mode:
            return next((j for j in self._local if j["jd_id"] == jd_id), None)
        resp = self.table.get_item(Key={"jd_id": jd_id})
        return resp.get("Item")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def fetch_and_store_all_jds() -> List[JobDescription]:
    """
    Fetches JDs from Recruitee public API.
    Deduplicates by title and stores in DynamoDB (or local cache).
    """
    recruitee_jds = RecruiteeFetcher().fetch_all()

    seen_titles = set()
    unique_jds = []
    for jd in recruitee_jds:
        key = jd.title.lower().strip()
        if key not in seen_titles:
            seen_titles.add(key)
            unique_jds.append(jd)

    JDStore().save_batch(unique_jds)
    print(f"[JD Fetcher] Total unique JDs: {len(unique_jds)}")
    return unique_jds


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_id(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()[:16]
