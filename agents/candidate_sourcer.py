"""
agents/candidate_sourcer.py — v3
Sources: LinkedIn (Apify) + GitHub (free, rich activity) + Behance/Dribbble (design)
"""
import json, time, hashlib, urllib.parse, requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, asdict, field
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, date

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import CONFIG

# ── AI keywords ──────────────────────────────────────────────────────────────
_AI_AGENT_KW = {"ai agent","llm pipeline","rag","retrieval augmented","fine-tun",
                 "langchain","llamaindex","crewai","autogen","agentic","multi-agent"}
_AI_GENAI_KW = {"generative ai","genai","openai","bedrock","hugging face",
                 "gpt","claude","gemini","llm","vector db","vector database",
                 "embedding","semantic search","mistral","llama"}
_AI_ML_KW    = {"machine learning","deep learning","mlops","model serving",
                 "tensorflow","pytorch","scikit","xgboost","mlflow","nlp","computer vision"}
_AI_REPO_KW  = {"llm","ai","ml","gpt","rag","langchain","agent","neural","bert",
                 "transformer","diffusion","chatbot","openai","bedrock","nlp",
                 "deeplearning","machine-learning","vision","recommend"}

# ── GitHub language mapping ───────────────────────────────────────────────────
# Maps framework/tool names → actual GitHub language for search queries
LANG_MAP = {
    "react":        "javascript",  "angular":    "javascript",  "vue":         "javascript",
    "node.js":      "javascript",  "nodejs":     "javascript",  "next.js":     "javascript",
    "nuxt":         "javascript",  "svelte":     "javascript",  "gatsby":      "javascript",
    "express":      "javascript",  "nestjs":     "typescript",  "deno":        "typescript",
    "spring":       "java",        "spring boot":"java",        "hibernate":   "java",
    "android":      "kotlin",      "kotlin":     "kotlin",      "java":        "java",
    "flutter":      "dart",        "dart":       "dart",
    "react native": "javascript",  "ionic":      "typescript",
    "fastapi":      "python",      "django":     "python",      "flask":       "python",
    "rails":        "ruby",        "ruby":       "ruby",
    "laravel":      "php",         "php":        "php",
    "go":           "go",          "golang":     "go",
    "rust":         "rust",        "c++":        "cpp",         "c#":          "csharp",
    "k8s":          "go",          "kubernetes": "go",          "terraform":   "hcl",
    "swift":        "swift",       "ios":        "swift",
    "scala":        "scala",       "kafka":      "scala",
    "data engineering":"python",   "spark":      "python",      "airflow":     "python",
    "machine learning":"python",   "deep learning":"python",
    "security":     "python",      "devsecops":  "python",
    "qe":           "python",      "qa":         "javascript",
    "frontend":     "javascript",  "backend":    "python",      "fullstack":   "javascript",
    "typescript":   "typescript",  "javascript": "javascript",  "python":      "python",
}

_LOCATION_URN = {
    "Bangalore":"105556990","Bengaluru":"105556990",
    "Gurgaon":"114226840","Gurugram":"114226840",
    "Mumbai":"105943994","Hyderabad":"105993029",
    "Chennai":"105943004","Pune":"105867041",
    "Delhi":"105763813","Kolkata":"105978745","Noida":"105763813",
}
_PRIMARY_LOC   = CONFIG.primary_locations
_SECONDARY_LOC = CONFIG.secondary_locations
_ALL_LOC       = _PRIMARY_LOC + _SECONDARY_LOC

# ── Company size lookup ───────────────────────────────────────────────────────
COMPANY_SIZE = {
    "google":"enterprise","meta":"enterprise","microsoft":"enterprise",
    "amazon":"enterprise","apple":"enterprise","netflix":"enterprise",
    "flipkart":"enterprise","infosys":"enterprise","wipro":"enterprise",
    "tcs":"enterprise","hcl":"enterprise","accenture":"enterprise",
    "cognizant":"enterprise","capgemini":"enterprise","ibm":"enterprise",
    "oracle":"enterprise","salesforce":"enterprise","adobe":"enterprise",
    "paytm":"enterprise","phonepe":"enterprise","swiggy":"enterprise",
    "zomato":"enterprise","ola":"enterprise","freshworks":"enterprise",
    "zoho":"enterprise","inmobi":"enterprise","myntra":"enterprise","nykaa":"enterprise",
    "razorpay":"mid","meesho":"mid","cred":"mid","zepto":"mid","blinkit":"mid",
    "urban company":"mid","sharechat":"mid","dream11":"mid","groww":"mid",
    "zerodha":"mid","slice":"mid","chargebee":"mid","clevertap":"mid",
    "moengage":"mid","browserstack":"mid","postman":"mid","unacademy":"mid",
    "scaler":"mid","upgrad":"mid","lenskart":"mid","caratLane":"mid",
    "boat":"mid","mamaearth":"mid","ninjacart":"mid","juspay":"mid",
    "cashfree":"mid","khatabook":"mid","zetwerk":"mid","moglix":"mid",
}
def lookup_company_size(company: str) -> str:
    name = (company or "").lower()
    for key, size in COMPANY_SIZE.items():
        if key in name:
            return size
    if any(t.lower() in name for t in CONFIG.tier1_companies[:15]):
        return "enterprise"
    if any(t.lower() in name for t in CONFIG.tier1_companies[15:] + CONFIG.tier2_companies):
        return "mid"
    return "small"


# ── CandidateProfile ─────────────────────────────────────────────────────────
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
    education: List[Dict]
    work_history: List[Dict]
    summary: str = ""
    email: str = ""
    github_url: str = ""
    behance_url: str = ""
    portfolio_url: str = ""
    source: str = "github"
    fetched_at: str = ""
    location_tag: str = ""
    ai_tag: str = ""
    company_category: str = ""
    # GitHub signals
    github_followers: int = 0
    github_following: int = 0
    github_public_repos: int = 0
    github_total_stars: int = 0
    github_ai_repos: int = 0
    github_top_repos: List[Dict] = field(default_factory=list)
    github_languages: List[str] = field(default_factory=list)
    github_last_active: str = ""
    github_activity_by_year: Dict = field(default_factory=dict)
    github_weekly_commits: int = 0
    github_streak_days: int = 0
    # LinkedIn signals
    linkedin_connections: int = 0
    linkedin_assessments: List[str] = field(default_factory=list)
    # Design signals
    behance_appreciations: int = 0
    behance_followers: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


# ── LinkedIn via Apify ────────────────────────────────────────────────────────
class ApifyLinkedInSourcer:
    def __init__(self):
        from apify_client import ApifyClient
        self.client = ApifyClient(CONFIG.apify_api_token)

    def search_candidates(self, jd: dict, max_results: int = 20) -> List[CandidateProfile]:
        profiles, seen = [], set()
        # Search primary locations first, then secondary
        for location in _ALL_LOC[:4]:
            if len(profiles) >= max_results:
                break
            batch = self._search_one(jd, location, limit=10)
            for p in batch:
                if p.linkedin_url not in seen:
                    seen.add(p.linkedin_url)
                    profiles.append(p)
        return profiles[:max_results]

    def _search_one(self, jd: dict, location: str, limit: int = 10) -> List[CandidateProfile]:
        skills_str = " ".join((jd.get("skills_required") or [])[:4])
        query = f"{jd.get('title','')} {skills_str}".strip()
        run_input = {
            "searchUrl": _build_linkedin_search_url(query, location),
            "maxResults": limit,
        }
        try:
            run   = self.client.actor(CONFIG.apify_linkedin_profile_actor).call(run_input=run_input)
            items = list(self.client.dataset(run["defaultDatasetId"]).iterate_items())
            results = []
            for item in items:
                p = _parse_apify_item(item)
                if p and not _is_service_company(p.current_company):
                    p.location_tag    = _classify_location(p.location)
                    p.ai_tag          = _detect_ai_tag(p)
                    p.company_category = lookup_company_size(p.current_company)
                    results.append(p)
            return results
        except Exception as e:
            print(f"[Apify] Error ({location}): {e}")
            return []


# ── GitHub Sourcer ────────────────────────────────────────────────────────────
class GitHubSourcer:
    SEARCH_URL   = "https://api.github.com/search/users"
    USER_URL     = "https://api.github.com/users/{}"
    REPOS_URL    = "https://api.github.com/users/{}/repos"
    EVENTS_URL   = "https://api.github.com/users/{}/events/public"

    def __init__(self):
        self.headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if CONFIG.github_token:
            self.headers["Authorization"] = f"Bearer {CONFIG.github_token}"

    def _resolve_language(self, skills: List[str]) -> str:
        """Map skill/framework names to actual GitHub language names."""
        for skill in skills:
            key = skill.lower().strip()
            if key in LANG_MAP:
                return LANG_MAP[key]
        # Try substring match
        for skill in skills:
            key = skill.lower().strip()
            for pattern, lang in LANG_MAP.items():
                if pattern in key:
                    return lang
        return "python"  # safe fallback

    def search_by_skills(
        self,
        skills: List[str],
        title: str = "",
        locations: Optional[List[str]] = None,
        max_results: int = 25,
    ) -> List[dict]:
        locations = locations or _PRIMARY_LOC
        lang = self._resolve_language(skills)

        results, seen = [], set()
        ai_signal = any(ai in " ".join(skills).lower() for ai in ["ai","ml","llm","genai","machine learning","deep learning"])
        title_lower = title.lower()

        for attempt, loc in enumerate(locations[:3]):
            if len(results) >= max_results:
                break

            # Build progressively broader queries
            queries = [
                f"location:{loc} language:{lang}",
                f"location:{loc} language:{lang} {'AI' if ai_signal else ''}",
            ]
            # Fallback: just location + language
            if attempt >= 1:
                queries = [f"location:{loc} language:{lang}"]

            for query in queries:
                if len(results) >= max_results:
                    break
                try:
                    resp = requests.get(
                        self.SEARCH_URL,
                        params={"q": query.strip(), "per_page": min(max_results-len(results), 15), "sort": "followers"},
                        headers=self.headers, timeout=12,
                    )
                    if resp.status_code == 403:
                        print(f"[GitHub] Rate limited on '{query}'")
                        break
                    if resp.status_code != 200:
                        continue
                    for user in resp.json().get("items", []):
                        username = user.get("login","")
                        if username and username not in seen:
                            seen.add(username)
                            profile = self._enrich_user(username, skills, title_lower)
                            if profile:
                                results.append(profile)
                            time.sleep(0.1)
                except Exception as e:
                    print(f"[GitHub] Error: {e}")

        # If still empty, try very broad fallback
        if not results:
            results = self._broad_fallback(lang, max_results)

        return results[:max_results]

    def _broad_fallback(self, lang: str, max_results: int) -> List[dict]:
        """When targeted search fails, do a broad search in Bangalore."""
        print(f"[GitHub] Trying broad fallback for language:{lang}")
        results = []
        try:
            resp = requests.get(
                self.SEARCH_URL,
                params={"q": f"location:bangalore language:{lang} followers:>10", "per_page": max_results, "sort": "followers"},
                headers=self.headers, timeout=12,
            )
            if resp.status_code == 200:
                for user in resp.json().get("items", [])[:max_results]:
                    username = user.get("login","")
                    if username:
                        profile = self._enrich_user(username, [], "")
                        if profile:
                            results.append(profile)
                        time.sleep(0.1)
        except Exception as e:
            print(f"[GitHub] Fallback error: {e}")
        return results

    def _enrich_user(self, username: str, skills: List[str], title: str) -> Optional[dict]:
        try:
            # User profile
            ur = requests.get(self.USER_URL.format(username), headers=self.headers, timeout=8)
            if ur.status_code != 200:
                return None
            u = ur.json()

            # Top repos
            rr = requests.get(
                self.REPOS_URL.format(username),
                params={"sort": "stargazers", "per_page": 10, "type": "owner"},
                headers=self.headers, timeout=8,
            )
            repos = rr.json() if rr.status_code == 200 and isinstance(rr.json(), list) else []

            # Activity (events)
            er = requests.get(
                self.EVENTS_URL.format(username),
                params={"per_page": 100},
                headers=self.headers, timeout=8,
            )
            events = er.json() if er.status_code == 200 and isinstance(er.json(), list) else []

            # Compute signals
            total_stars = sum(r.get("stargazers_count", 0) for r in repos)
            languages   = list(dict.fromkeys(r.get("language") for r in repos if r.get("language")))[:6]
            ai_repos    = [r for r in repos if any(kw in (r.get("name","") + " " + (r.get("description") or "")).lower() for kw in _AI_REPO_KW)]

            top_repos = [
                {
                    "name":        r.get("name",""),
                    "description": (r.get("description") or "")[:100],
                    "stars":       r.get("stargazers_count", 0),
                    "forks":       r.get("forks_count", 0),
                    "language":    r.get("language",""),
                    "url":         r.get("html_url",""),
                    "is_ai":       any(kw in (r.get("name","") + " " + (r.get("description") or "")).lower() for kw in _AI_REPO_KW),
                    "updated_at":  r.get("pushed_at","")[:10] if r.get("pushed_at") else "",
                }
                for r in sorted(repos, key=lambda x: x.get("stargazers_count",0), reverse=True)[:5]
            ]

            # Activity analysis
            activity_by_year: Dict[str, int] = {}
            event_types: Dict[str, int] = {}
            last_active = ""
            for ev in events:
                created = ev.get("created_at","")
                year = created[:4]
                if year:
                    activity_by_year[year] = activity_by_year.get(year, 0) + 1
                etype = ev.get("type","")
                if etype:
                    event_types[etype] = event_types.get(etype, 0) + 1
                if not last_active and created:
                    last_active = created[:10]

            push_events = event_types.get("PushEvent", 0)

            # Streak: days since last active
            streak_days = 0
            if last_active:
                try:
                    last_dt = datetime.strptime(last_active, "%Y-%m-%d")
                    streak_days = (datetime.now() - last_dt).days
                except:
                    streak_days = 999

            bio = u.get("bio","") or ""
            ai_text = bio.lower() + " ".join(r.get("name","") for r in repos).lower()
            ai_tag = "ai_boost" if (len(ai_repos) >= 2 or any(kw in ai_text for kw in _AI_GENAI_KW | _AI_AGENT_KW)) \
                     else "ai_relevant" if (len(ai_repos) == 1 or any(kw in ai_text for kw in _AI_ML_KW)) \
                     else "none"

            return {
                "candidate_id":         f"gh-{username}",
                "full_name":            u.get("name") or username,
                "github_url":           u.get("html_url",""),
                "github_username":      username,
                "current_company":      (u.get("company") or "").replace("@","").strip(),
                "location":             u.get("location",""),
                "summary":              bio,
                "skills":               languages,
                "github_followers":     u.get("followers", 0),
                "github_following":     u.get("following", 0),
                "github_public_repos":  u.get("public_repos", 0),
                "github_total_stars":   total_stars,
                "github_ai_repos":      len(ai_repos),
                "github_top_repos":     top_repos,
                "github_languages":     languages,
                "github_last_active":   last_active,
                "github_activity_by_year": activity_by_year,
                "github_weekly_commits":push_events,
                "github_streak_days":   streak_days,
                "ai_tag":               ai_tag,
                "source":               "github",
            }
        except Exception as e:
            print(f"[GitHub] Enrich error ({username}): {e}")
            return None

    def as_candidate_profiles(self, github_users: List[dict]) -> List[CandidateProfile]:
        profiles = []
        for u in github_users:
            if not u:
                continue
            company = u.get("current_company","")
            if _is_service_company(company):
                continue
            p = CandidateProfile(
                candidate_id            = u.get("candidate_id", f"gh-{u.get('github_username','')}"),
                full_name               = u.get("full_name",""),
                linkedin_url            = "",
                current_title           = _infer_title(u),
                current_company         = company,
                location                = u.get("location",""),
                years_experience        = 0.0,
                skills                  = u.get("skills",[]),
                education               = [],
                work_history            = [{"company":company,"title":"Engineer","is_current":True,"duration_months":0}] if company else [],
                summary                 = u.get("summary",""),
                github_url              = u.get("github_url",""),
                source                  = "github",
                fetched_at              = datetime.now(timezone.utc).isoformat(),
                location_tag            = _classify_location(u.get("location","")),
                ai_tag                  = u.get("ai_tag","none"),
                company_category        = lookup_company_size(company),
                github_followers        = u.get("github_followers", 0),
                github_following        = u.get("github_following", 0),
                github_public_repos     = u.get("github_public_repos", 0),
                github_total_stars      = u.get("github_total_stars", 0),
                github_ai_repos         = u.get("github_ai_repos", 0),
                github_top_repos        = u.get("github_top_repos",[]),
                github_languages        = u.get("github_languages",[]),
                github_last_active      = u.get("github_last_active",""),
                github_activity_by_year = u.get("github_activity_by_year",{}),
                github_weekly_commits   = u.get("github_weekly_commits",0),
                github_streak_days      = u.get("github_streak_days",0),
            )
            profiles.append(p)
        return profiles


def _infer_title(u: dict) -> str:
    langs = u.get("github_languages",[])
    ai    = u.get("github_ai_repos", 0)
    if ai >= 2:
        return "AI/ML Engineer"
    if "Python" in langs and ai >= 1:
        return "ML Engineer"
    if "Jupyter Notebook" in langs:
        return "Data Scientist"
    if "TypeScript" in langs:
        return "Frontend/Full Stack Engineer"
    if "JavaScript" in langs:
        return "JavaScript Developer"
    if "Kotlin" in langs:
        return "Android Developer"
    if "Swift" in langs:
        return "iOS Developer"
    if "Dart" in langs:
        return "Flutter Developer"
    if "Java" in langs:
        return "Backend Engineer (Java)"
    if "Go" in langs:
        return "Backend Engineer (Go)"
    if "Python" in langs:
        return "Python Engineer"
    return "Software Engineer"


# ── Behance Sourcer ───────────────────────────────────────────────────────────
class BehanceSourcer:
    def search_portfolios(self, skills: List[str], max_results: int = 10) -> List[dict]:
        return []  # Behance requires auth now; returning empty gracefully

    def as_candidate_profiles(self, users: List[dict]) -> List[CandidateProfile]:
        return []


# ── SQS + DynamoDB stores ─────────────────────────────────────────────────────
class CandidateQueue:
    def __init__(self):
        self._local: List[dict] = []
        if CONFIG.local_mode: return
        import boto3
        self.sqs = boto3.client("sqs", region_name=CONFIG.aws_region)
        self.queue_url = CONFIG.sqs_queue_url

    def publish_batch(self, candidates: List[CandidateProfile], jd_id: str) -> None:
        if CONFIG.local_mode:
            self._local.extend([{"candidate": c.to_dict(), "jd_id": jd_id} for c in candidates])
            return
        import boto3
        entries = [{"Id":str(i),"MessageBody":json.dumps({"candidate":c.to_dict(),"jd_id":jd_id})} for i,c in enumerate(candidates)]
        for chunk in _chunks(entries, 10):
            self.sqs.send_message_batch(QueueUrl=self.queue_url, Entries=chunk)


class CandidateStore:
    def __init__(self):
        self._local: List[dict] = []
        if CONFIG.local_mode: return
        import boto3
        self.ddb = boto3.resource("dynamodb", region_name=CONFIG.aws_region)
        self.table = self.ddb.Table(CONFIG.dynamodb_candidates_table)

    def save_batch(self, candidates: List[CandidateProfile]) -> None:
        if CONFIG.local_mode:
            self._local.extend([c.to_dict() for c in candidates])
            return
        with self.table.batch_writer() as w:
            for c in candidates: w.put_item(Item=c.to_dict())

    def get(self, candidate_id: str) -> Optional[dict]:
        if CONFIG.local_mode:
            return next((c for c in self._local if c["candidate_id"] == candidate_id), None)
        resp = self.table.get_item(Key={"candidate_id": candidate_id})
        return resp.get("Item")


# ── Orchestrator ──────────────────────────────────────────────────────────────
def source_candidates_for_jd(jd: dict) -> List[CandidateProfile]:
    store, queue = CandidateStore(), CandidateQueue()
    all_candidates: List[CandidateProfile] = []
    title = jd.get("title","")
    is_tech   = _is_tech_role(title)
    is_design = any(k in title.lower() for k in ["design","ux","ui","creative","brand","visual"])

    tasks = []
    with ThreadPoolExecutor(max_workers=2) as ex:
        if CONFIG.apify_api_token:
            tasks.append(ex.submit(_source_linkedin_task, jd))
        if is_tech:
            tasks.append(ex.submit(_source_github_task, jd))

        for t in as_completed(tasks):
            try:
                all_candidates.extend(t.result())
            except Exception as e:
                print(f"[Sourcer] Task error: {e}")

    store.save_batch(all_candidates)
    queue.publish_batch(all_candidates, jd["jd_id"])
    return all_candidates


def _source_linkedin_task(jd: dict) -> List[CandidateProfile]:
    try:
        return ApifyLinkedInSourcer().search_candidates(jd, max_results=20)
    except Exception as e:
        print(f"[LinkedIn task] {e}")
        return []


def _source_github_task(jd: dict) -> List[CandidateProfile]:
    try:
        github = GitHubSourcer()
        users = github.search_by_skills(
            skills=jd.get("skills_required",[]) or [],
            title=jd.get("title",""),
            max_results=25,
        )
        return github.as_candidate_profiles(users)
    except Exception as e:
        print(f"[GitHub task] {e}")
        return []


# ── Helpers ───────────────────────────────────────────────────────────────────
def _parse_apify_item(item: dict) -> Optional[CandidateProfile]:
    try:
        linkedin_url = (item.get("profileUrl") or item.get("url") or item.get("linkedinUrl",""))
        if not linkedin_url:
            return None
        experiences = item.get("positions", item.get("experiences",[]))
        educations  = item.get("educations", item.get("education",[]))
        work_history = []
        if isinstance(experiences, list):
            for e in experiences:
                work_history.append({"company":e.get("companyName",e.get("company","")),"title":e.get("title",""),
                                      "duration_months":_months_from_str(e.get("tenure","")),"is_current":not e.get("endDate") or e.get("isCurrent",False)})
        education_list = []
        if isinstance(educations, list):
            for ed in educations:
                education_list.append({"degree":ed.get("degree",ed.get("degreeName","")),"institution":ed.get("schoolName",ed.get("school","")),"year":ed.get("endYear",""),"field":ed.get("fieldOfStudy","")})
        current = next((e for e in (experiences if isinstance(experiences,list) else []) if not e.get("endDate") or e.get("isCurrent")),
                       (experiences[0] if isinstance(experiences,list) and experiences else {}))
        skills_raw = item.get("skills",[])
        skills = [s.get("name",s) if isinstance(s,dict) else s for s in skills_raw] if isinstance(skills_raw,list) else []
        assessments = [a.get("name","") for a in item.get("certifications",item.get("assessments",[])) if isinstance(a,dict)]
        return CandidateProfile(
            candidate_id=_hash(linkedin_url), full_name=(item.get("fullName") or item.get("name") or "").strip(),
            linkedin_url=linkedin_url, current_title=item.get("headline",current.get("title","")),
            current_company=current.get("companyName",current.get("company","")),
            location=item.get("location",item.get("geoLocation","")),
            years_experience=float(item.get("yearsOfExperience") or _calc_years(work_history)),
            skills=skills, education=education_list, work_history=work_history,
            summary=item.get("summary",item.get("about","")),
            source="linkedin_apify", fetched_at=datetime.now(timezone.utc).isoformat(),
            linkedin_connections=item.get("connectionCount",item.get("connections",0)) or 0,
            linkedin_assessments=assessments,
        )
    except Exception as e:
        print(f"[Apify parse] {e}")
        return None


_TECH_SKILLS = {"python","java","javascript","typescript","go","rust","kotlin","swift","scala","ruby","c++","c#","dart"}

def _is_tech_role(title: str) -> bool:
    t = title.lower()
    return any(k in t for k in {
        "engineer","developer","data","ml","ai","devops","backend","frontend",
        "analytics","architect","sde","sre","qa","qe","security","fullstack",
        "full stack","platform","infra","cloud","mobile","android","ios",
        "intelligence","scientist","analyst"
    })

def _is_service_company(company: str) -> bool:
    name = (company or "").lower()
    return any(b in name for b in CONFIG.service_company_blocklist)

def _classify_location(location: str) -> str:
    loc = (location or "").lower()
    if any(p.lower() in loc for p in _PRIMARY_LOC): return "primary"
    if any(s.lower() in loc for s in _SECONDARY_LOC): return "metro_open_to_relocate"
    return "other"

def _detect_ai_tag(p: CandidateProfile) -> str:
    text = " ".join(p.skills).lower() + " " + (p.summary or "").lower()
    if any(kw in text for kw in _AI_AGENT_KW | _AI_GENAI_KW): return "ai_boost"
    if any(kw in text for kw in _AI_ML_KW): return "ai_relevant"
    return "none"

def _build_linkedin_search_url(query: str, location: str) -> str:
    geo = _LOCATION_URN.get(location,"105556990")
    params = urllib.parse.urlencode({"keywords":query,"geoUrn":f'["{geo}"]',"origin":"GLOBAL_SEARCH_HEADER"})
    return f"https://www.linkedin.com/search/results/people/?{params}"

def _hash(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()[:16]

def _months_from_str(tenure: str) -> int:
    import re
    y = re.search(r"(\d+)\s*yr", tenure or "")
    m = re.search(r"(\d+)\s*mo", tenure or "")
    return (int(y.group(1))*12 if y else 0) + (int(m.group(1)) if m else 0)

def _calc_years(work_history: list) -> float:
    return round(sum(w.get("duration_months",0) for w in work_history)/12, 1)

def _chunks(lst, n):
    for i in range(0, len(lst), n): yield lst[i:i+n]
