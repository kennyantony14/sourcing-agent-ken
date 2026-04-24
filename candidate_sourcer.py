"""
agents/candidate_sourcer.py
Sources candidates from:
  1. LinkedIn via Apify actors  (primary)
  2. Naukri.com (stub — requires recruiter API access)
  3. GitHub (for engineering roles — free public API)

Pushes each candidate profile into SQS for async scoring.
"""
import json
import time
import boto3
import requests
from apify_client import ApifyClient
from dataclasses import dataclass, asdict, field
from typing import List, Optional, Dict
from datetime import datetime, timezone

from config import CONFIG


@dataclass
class CandidateProfile:
    candidate_id: str
    full_name: str
    linkedin_url: str
    current_title: str
    current_company: str
    location: str
    years_experience: float
    skills: List[str]
    education: List[Dict]           # [{degree, institution, year}]
    work_history: List[Dict]        # [{company, title, duration_months, is_current}]
    summary: str = ""
    email: str = ""
    github_url: str = ""
    source: str = "linkedin_apify"
    fetched_at: str = ""
    # Enrichment tags (set after sourcing)
    location_tag: str = ""          # "primary" | "metro_open_to_relocate"
    ai_tag: str = ""                # "ai_boost" | "ai_relevant" | "none"
    company_category: str = ""      # "small" | "mid" | "enterprise"
    education_tier: str = ""        # "tier1" | "tier2" | "tier3"

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# LinkedIn via Apify
# ---------------------------------------------------------------------------

# Locations we source from — primary first, then metros open to relocate
_PRIMARY_LOCATIONS   = ["Bangalore", "Bengaluru", "Gurgaon", "Gurugram"]
_SECONDARY_LOCATIONS = ["Mumbai", "Hyderabad", "Chennai", "Pune", "Delhi", "Kolkata"]
_ALL_SOURCE_LOCATIONS = _PRIMARY_LOCATIONS + _SECONDARY_LOCATIONS

# Service companies to hard-exclude — never surface these candidates
_SERVICE_COMPANY_BLOCKLIST = {
    "tcs", "tata consultancy", "infosys", "wipro", "hcl", "accenture",
    "cognizant", "capgemini", "tech mahindra", "mphasis", "ltimindtree",
    "l&t infotech", "hexaware", "niit technologies", "mastech", "kpit",
    "mindtree", "persistent systems", "zensar", "cyient", "sonata software",
    "birlasoft", "sasken", "coforge", "firstsource", "wns", "genpact",
    "igate", "patni", "syntel", "infotech enterprises"
}

# AI/GenAI keywords for boost scoring
_AI_AGENT_KEYWORDS   = {"ai agent", "llm pipeline", "rag", "fine-tun", "langchain",
                         "llamaindex", "crewai", "autogen", "agentic"}
_AI_GENAI_KEYWORDS   = {"generative ai", "genai", "openai", "bedrock", "hugging face",
                         "diffusion", "gpt", "claude", "gemini", "llm", "vector db",
                         "embedding", "semantic search"}
_AI_ML_KEYWORDS      = {"machine learning", "deep learning", "mlops", "model serving",
                         "tensorflow", "pytorch", "scikit", "xgboost", "mlflow"}


class ApifyLinkedInSourcer:
    """
    Uses Apify actors to search LinkedIn for candidates matching a JD.
    Two-step:
      1. Search actor  → list of LinkedIn profile URLs
      2. Profile actor → structured profile data for each URL

    Apify free tier: $5/month credit (~50-100 profiles).
    Actor used: curious_coder/linkedin-search-scraper
    """

    def __init__(self):
        self.client = ApifyClient(CONFIG.apify_api_token)

    def search_candidates(
        self,
        jd: dict,
        max_results: int = CONFIG.max_candidates_per_jd
    ) -> List[CandidateProfile]:
        """Search LinkedIn for candidates matching a JD across all source locations."""
        profiles = []
        seen_urls = set()

        for location in _ALL_SOURCE_LOCATIONS:
            if len(profiles) >= max_results:
                break
            batch = self._search_location(jd, location, limit=20)
            for p in batch:
                if p.linkedin_url not in seen_urls:
                    seen_urls.add(p.linkedin_url)
                    profiles.append(p)

        # Tag location as primary or metro_open_to_relocate
        for p in profiles:
            p.location_tag = _classify_location(p.location)

        print(f"[Apify/LinkedIn] Sourced {len(profiles)} unique candidates for: {jd.get('title')}")
        return profiles[:max_results]

    def _search_location(self, jd: dict, location: str, limit: int = 20) -> List[CandidateProfile]:
        """Run one Apify search actor run for a specific location."""
        skills_query = " ".join(jd.get("skills_required", [])[:5])
        search_query = f"{jd.get('title', '')} {skills_query}"

        run_input = {
            "searchUrl": _build_linkedin_search_url(search_query, location),
            "maxResults": limit,
        }

        try:
            run = self.client.actor(CONFIG.apify_linkedin_search_actor).call(run_input=run_input)
            items = list(self.client.dataset(run["defaultDatasetId"]).iterate_items())
            print(f"[Apify] {len(items)} results for '{search_query}' in {location}")

            profiles = []
            for item in items:
                linkedin_url = item.get("profileUrl") or item.get("url") or item.get("linkedinUrl", "")
                if not linkedin_url:
                    continue
                profile = self._parse_search_result(item, linkedin_url)
                if profile and not _is_service_company(profile.current_company):
                    profile.ai_tag = _detect_ai_tag(profile)
                    profiles.append(profile)
                else:
                    if profile:
                        print(f"[Filter] Excluded service company: {profile.current_company}")

            return profiles

        except Exception as e:
            print(f"[Apify] Search error for {location}: {e}")
            return []

    def _parse_search_result(self, item: dict, linkedin_url: str) -> Optional[CandidateProfile]:
        """Parse a raw Apify search result into a CandidateProfile."""
        try:
            experiences  = item.get("positions", item.get("experiences", []))
            educations   = item.get("educations", item.get("education", []))

            work_history = [
                {
                    "company":         e.get("companyName", e.get("company", "")),
                    "title":           e.get("title", ""),
                    "duration_months": _months_from_str(e.get("tenure", "")),
                    "is_current":      e.get("endDate", "") == "" or e.get("isCurrent", False),
                }
                for e in (experiences if isinstance(experiences, list) else [])
            ]

            education_list = [
                {
                    "degree":      ed.get("degree", ed.get("degreeName", "")),
                    "institution": ed.get("schoolName", ed.get("school", "")),
                    "year":        ed.get("endYear", ed.get("endDate", "")),
                }
                for ed in (educations if isinstance(educations, list) else [])
            ]

            current = next(
                (e for e in (experiences if isinstance(experiences, list) else [])
                 if e.get("isCurrent", False) or not e.get("endDate")),
                {}
            )

            skills_raw = item.get("skills", [])
            skills = (
                [s.get("name", s) if isinstance(s, dict) else s for s in skills_raw]
                if isinstance(skills_raw, list) else []
            )

            location_str = (
                item.get("location", "")
                or item.get("geoLocation", "")
                or item.get("city", "")
            )

            return CandidateProfile(
                candidate_id    = _hash_url(linkedin_url),
                full_name       = item.get("fullName", item.get("name", "")).strip(),
                linkedin_url    = linkedin_url,
                current_title   = item.get("headline", current.get("title", "")),
                current_company = current.get("companyName", current.get("company", "")),
                location        = location_str,
                years_experience= item.get("yearsOfExperience", _calc_years(work_history)),
                skills          = skills,
                education       = education_list,
                work_history    = work_history,
                summary         = item.get("summary", item.get("about", "")),
                source          = "linkedin_apify",
                fetched_at      = datetime.now(timezone.utc).isoformat(),
            )
        except Exception as e:
            print(f"[Apify] Parse error: {e}")
            return None


# ---------------------------------------------------------------------------
# Naukri sourcer (engineering / ops roles)
# ---------------------------------------------------------------------------

class NaukriSourcer:
    """
    Naukri doesn't have a public API — uses their public search JSON endpoint.
    For production, use an official partnership or a scraping service.
    """
    SEARCH_URL = "https://www.naukri.com/jobapi/v3/search"

    def search_candidates_by_resume(
        self,
        skills: List[str],
        title: str,
        experience: int = 3
    ) -> List[dict]:
        # Naukri's RSD (Resume Search Database) requires a paid recruiter API.
        # This stub returns the query you'd POST to their Recruiter API.
        return {
            "note": "Naukri Recruiter API required",
            "endpoint": "https://www.naukri.com/recruiter-api/v1/candidates/search",
            "payload": {
                "keywords": " ".join(skills[:5]),
                "designation": title,
                "experienceMin": experience,
                "experienceMax": experience + 5,
                "location": "India",
                "noOfResults": CONFIG.max_candidates_per_jd,
            }
        }


# ---------------------------------------------------------------------------
# GitHub sourcer (for engineering roles)
# ---------------------------------------------------------------------------

class GitHubSourcer:
    SEARCH_URL = "https://api.github.com/search/users"

    def search_by_skills(self, skills: List[str], location: str = "India") -> List[dict]:
        tech_skills = [s for s in skills if s.lower() in _TECH_SKILLS]
        if not tech_skills:
            return []

        query = f"location:{location} language:{tech_skills[0]}"
        try:
            resp = requests.get(
                self.SEARCH_URL,
                params={"q": query, "per_page": 20},
                headers={"Accept": "application/vnd.github+json"},
                timeout=10
            )
            items = resp.json().get("items", [])
            return [
                {
                    "github_url": u.get("html_url"),
                    "username":   u.get("login"),
                    "avatar":     u.get("avatar_url"),
                    "source":     "github",
                }
                for u in items
            ]
        except Exception as e:
            print(f"[GitHub] Error: {e}")
            return []


_TECH_SKILLS = {
    "python", "java", "javascript", "typescript", "go", "rust",
    "kotlin", "swift", "scala", "ruby", "php", "c++", "c#"
}


# ---------------------------------------------------------------------------
# SQS Publisher
# ---------------------------------------------------------------------------

class CandidateQueue:
    def __init__(self):
        self.sqs = boto3.client("sqs", region_name=CONFIG.aws_region)
        self.queue_url = CONFIG.sqs_queue_url

    def publish(self, candidate: CandidateProfile, jd_id: str) -> None:
        """Push a candidate + the JD context to SQS for scoring."""
        message = {
            "candidate": candidate.to_dict(),
            "jd_id":     jd_id,
        }
        self.sqs.send_message(
            QueueUrl    = self.queue_url,
            MessageBody = json.dumps(message),
            MessageAttributes={
                "jd_id": {"DataType": "String", "StringValue": jd_id},
            }
        )

    def publish_batch(self, candidates: List[CandidateProfile], jd_id: str) -> None:
        """Batch publish up to 10 messages at a time (SQS limit)."""
        entries = [
            {
                "Id":          str(i),
                "MessageBody": json.dumps({"candidate": c.to_dict(), "jd_id": jd_id}),
            }
            for i, c in enumerate(candidates)
        ]
        for chunk in _chunks(entries, 10):
            self.sqs.send_message_batch(
                QueueUrl=self.queue_url,
                Entries=chunk
            )
        print(f"[Queue] Published {len(candidates)} candidates for JD {jd_id}")


# ---------------------------------------------------------------------------
# Candidate DynamoDB store
# ---------------------------------------------------------------------------

class CandidateStore:
    def __init__(self):
        self.ddb = boto3.resource("dynamodb", region_name=CONFIG.aws_region)
        self.table = self.ddb.Table(CONFIG.dynamodb_candidates_table)

    def save(self, candidate: CandidateProfile) -> None:
        self.table.put_item(Item=candidate.to_dict())

    def save_batch(self, candidates: List[CandidateProfile]) -> None:
        with self.table.batch_writer() as writer:
            for c in candidates:
                writer.put_item(Item=c.to_dict())
        print(f"[CandidateStore] Saved {len(candidates)} profiles")

    def get(self, candidate_id: str) -> Optional[dict]:
        resp = self.table.get_item(Key={"candidate_id": candidate_id})
        return resp.get("Item")


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

def source_candidates_for_jd(jd: dict) -> List[CandidateProfile]:
    """
    Main sourcing entry point for a single JD.
    Called by the Step Function / Lambda.
    """
    sourcer = ApifyLinkedInSourcer()
    queue   = CandidateQueue()
    store   = CandidateStore()

    candidates = sourcer.search_candidates(jd)

    # Also enrich with GitHub signals for tech roles
    if _is_tech_role(jd.get("title", "")):
        github  = GitHubSourcer()
        gh_hits = github.search_by_skills(jd.get("skills_required", []))
        print(f"[GitHub] {len(gh_hits)} additional signals for {jd.get('title')}")
        # Cross-reference: if a LinkedIn candidate also has a strong GitHub, boost note
        _cross_reference_github(candidates, gh_hits)

    store.save_batch(candidates)
    queue.publish_batch(candidates, jd["jd_id"])
    return candidates


def _cross_reference_github(candidates: List[CandidateProfile], gh_hits: List[dict]) -> None:
    """If a candidate's name appears in GitHub results, attach their GitHub URL."""
    gh_by_name = {h.get("username", "").lower(): h.get("github_url", "") for h in gh_hits}
    for c in candidates:
        first = c.full_name.split()[0].lower() if c.full_name else ""
        if first in gh_by_name:
            c.github_url = gh_by_name[first]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hash_url(url: str) -> str:
    import hashlib
    return hashlib.md5(url.encode()).hexdigest()[:16]

def _months(start: Optional[dict], end: Optional[dict]) -> int:
    if not start:
        return 0
    s_year  = start.get("year", 2000)
    s_month = start.get("month", 1)
    e_year  = end.get("year",  datetime.now().year)  if end else datetime.now().year
    e_month = end.get("month", datetime.now().month) if end else datetime.now().month
    return max(0, (e_year - s_year) * 12 + (e_month - s_month))

def _months_from_str(tenure: str) -> int:
    """Parse '2 yrs 3 mos' or '1 yr' style strings into months."""
    import re
    years  = re.search(r'(\d+)\s*yr', tenure or "")
    months = re.search(r'(\d+)\s*mo', tenure or "")
    return (int(years.group(1)) * 12 if years else 0) + (int(months.group(1)) if months else 0)

def _calc_years(work_history: list) -> float:
    total = sum(w.get("duration_months", 0) for w in work_history)
    return round(total / 12, 1)

def _is_tech_role(title: str) -> bool:
    tech_keywords = ["engineer", "developer", "data", "ml", "ai", "devops", "backend", "frontend", "analytics"]
    return any(k in title.lower() for k in tech_keywords)

def _is_service_company(company_name: str) -> bool:
    """Return True if the company is on the service company blocklist."""
    name_lower = (company_name or "").lower()
    return any(blocked in name_lower for blocked in _SERVICE_COMPANY_BLOCKLIST)

def _classify_location(location: str) -> str:
    """Tag candidate as primary (BLR/GGN) or metro open to relocate."""
    loc_lower = (location or "").lower()
    if any(p.lower() in loc_lower for p in _PRIMARY_LOCATIONS):
        return "primary"
    if any(s.lower() in loc_lower for s in _SECONDARY_LOCATIONS):
        return "metro_open_to_relocate"
    return "other"

def _detect_ai_tag(profile: CandidateProfile) -> str:
    """Detect AI experience level from skills and summary."""
    text = " ".join(profile.skills).lower() + " " + (profile.summary or "").lower()
    if any(kw in text for kw in _AI_AGENT_KEYWORDS):
        return "ai_boost"
    if any(kw in text for kw in _AI_GENAI_KEYWORDS):
        return "ai_boost"
    if any(kw in text for kw in _AI_ML_KEYWORDS):
        return "ai_relevant"
    return "none"

def _build_linkedin_search_url(query: str, location: str) -> str:
    """Build a LinkedIn people search URL for the Apify actor."""
    import urllib.parse
    base = "https://www.linkedin.com/search/results/people/"
    params = urllib.parse.urlencode({
        "keywords": query,
        "origin":   "GLOBAL_SEARCH_HEADER",
        "geoUrn":   f'["urn:li:fs_geo:{_LOCATION_URN.get(location, "105556990")}"]',
    })
    return f"{base}?{params}"

# LinkedIn geo URNs for Indian cities
_LOCATION_URN = {
    "Bangalore":  "105556990",
    "Bengaluru":  "105556990",
    "Gurgaon":    "114226840",
    "Gurugram":   "114226840",
    "Mumbai":     "105943994",
    "Hyderabad":  "105993029",
    "Chennai":    "105943004",
    "Pune":       "105867041",
    "Delhi":      "105763813",
    "Kolkata":    "105978745",
}

def _chunks(lst, n):
    for i in range(0, len(lst), n):
        yield lst[i:i + n]
