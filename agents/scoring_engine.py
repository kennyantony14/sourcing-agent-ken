"""
agents/scoring_engine.py
Scores each candidate against the JD using:
  - Skill match        (35%)
  - Education tier     (20%)
  - Company tier       (25%)
  - Scale/distributed  (20%)
  + AI/GenAI boost     (+15 / +10 / +5 additive bonus, cap at 100)

Uses Claude via AWS Bedrock for AI summary (skipped in local mode).
"""
import json
import re
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple
from datetime import datetime, timezone

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from config import CONFIG

# AI keyword sets for boost detection
_AI_AGENT_KEYWORDS = {
    "ai agent", "llm pipeline", "rag", "retrieval augmented", "fine-tun",
    "langchain", "llamaindex", "crewai", "autogen", "agentic", "multi-agent",
    "agent framework", "tool calling", "function calling",
}
_AI_GENAI_KEYWORDS = {
    "generative ai", "genai", "openai", "bedrock", "hugging face",
    "diffusion model", "gpt", "claude", "gemini", "llm", "vector db",
    "vector database", "embedding", "semantic search", "mistral", "llama",
}
_AI_ML_KEYWORDS = {
    "machine learning", "deep learning", "mlops", "model serving",
    "tensorflow", "pytorch", "scikit", "xgboost", "mlflow", "feature store",
    "recommendation system", "nlp", "computer vision",
}
_SCALE_KEYWORDS = {
    "distributed", "microservices", "kafka", "kubernetes", "k8s",
    "high availability", "fault tolerant", "event-driven", "grpc",
    "service mesh", "sharding", "cqrs", "eventual consistency",
    "horizontal scaling", "load balancing", "millions of users",
    "high throughput", "low latency", "real-time",
}


@dataclass
class CandidateScore:
    score_id: str
    candidate_id: str
    jd_id: str
    total_score: float
    skill_score: float
    education_score: float
    company_score: float
    scale_score: float
    ai_boost_points: float           # additive bonus applied
    ai_tag: str                      # ai_boost | ai_relevant | none
    skill_matches: List[str]
    missing_skills: List[str]
    company_tier: int
    education_tier: int
    location_tag: str                # primary | metro_open_to_relocate | other
    company_category: str            # small | mid | enterprise
    ai_summary: str
    scored_at: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# Bedrock Claude client (skipped in local mode)
# ---------------------------------------------------------------------------

class BedrockScorer:
    def __init__(self):
        if CONFIG.local_mode:
            return
        import boto3
        self.bedrock = boto3.client("bedrock-runtime", region_name=CONFIG.aws_region)
        self.model_id = CONFIG.bedrock_model_id

    def invoke(self, prompt: str, max_tokens: int = 1024) -> str:
        if CONFIG.local_mode:
            return ""
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        try:
            resp = self.bedrock.invoke_model(
                modelId=self.model_id,
                body=json.dumps(body),
                contentType="application/json",
                accept="application/json",
            )
            result = json.loads(resp["body"].read())
            return result["content"][0]["text"]
        except Exception as e:
            print(f"[Bedrock] Invoke error: {e}")
            return ""


# ---------------------------------------------------------------------------
# Scoring engine
# ---------------------------------------------------------------------------

class ScoringEngine:
    def __init__(self):
        self.bedrock = BedrockScorer()

    def score_skills(
        self,
        candidate_skills: List[str],
        required_skills: List[str],
        description: str = "",
    ) -> Tuple[float, List[str], List[str]]:
        if not required_skills:
            return 50.0, [], []

        c_skills_lower = {s.lower() for s in candidate_skills}
        matched, missing = [], []

        for req in required_skills:
            req_lower = req.lower()
            if any(req_lower in cs or cs in req_lower for cs in c_skills_lower):
                matched.append(req)
            else:
                missing.append(req)

        ai_bonus = 0.0
        if not CONFIG.local_mode and len(matched) < len(required_skills) * 0.5 and description:
            prompt = _skill_prompt(candidate_skills, required_skills, description)
            ai_text = self.bedrock.invoke(prompt, max_tokens=300)
            ai_bonus = _parse_ai_skill_bonus(ai_text)

        base_score = (len(matched) / max(len(required_skills), 1)) * 100
        return round(min(100.0, base_score + ai_bonus), 1), matched, missing

    def score_education(self, education: List[dict]) -> Tuple[float, int]:
        if not education:
            return 30.0, 3

        best_tier = 3
        for ed in education:
            institution = ed.get("institution", ed.get("schoolName", "")).strip().lower()
            degree = ed.get("degree", ed.get("degreeName", "")).lower()

            if any(t in institution for t in CONFIG.tier1_universities):
                best_tier = min(best_tier, 1)
            elif any(t in institution for t in CONFIG.tier2_universities):
                best_tier = min(best_tier, 2)
            elif institution:
                best_tier = min(best_tier, 2)

            if "phd" in degree or "doctor" in degree:
                return 100.0, best_tier
            if "master" in degree or "mba" in degree or "m.tech" in degree or "ms " in degree:
                return (95.0 if best_tier == 1 else 80.0), best_tier
            if "bachelor" in degree or "b.tech" in degree or "b.e" in degree or "be " in degree:
                return (85.0 if best_tier == 1 else 65.0 if best_tier == 2 else 50.0), best_tier

        score_map = {1: 85.0, 2: 65.0, 3: 45.0}
        return score_map[best_tier], best_tier

    def score_company(self, work_history: List[dict]) -> Tuple[float, int]:
        best_tier = 3
        for job in work_history:
            company = (job.get("company", "") or job.get("companyName", "")).lower()
            if any(t.lower() in company for t in CONFIG.tier1_companies):
                best_tier = min(best_tier, 1)
            elif any(t.lower() in company for t in CONFIG.tier2_companies):
                best_tier = min(best_tier, 2)
        score_map = {1: 95.0, 2: 75.0, 3: 50.0}
        return score_map[best_tier], best_tier

    def score_scale(self, candidate: dict) -> float:
        """Score based on distributed systems and scale keywords."""
        text = " ".join(candidate.get("skills", [])).lower()
        text += " " + (candidate.get("summary", "") or "").lower()
        for job in candidate.get("work_history", []):
            text += " " + (job.get("title", "") or "").lower()

        hits = sum(1 for kw in _SCALE_KEYWORDS if kw in text)
        if hits >= 5:
            return 90.0
        elif hits >= 3:
            return 70.0
        elif hits >= 1:
            return 50.0

        years = candidate.get("years_experience", 0) or 0
        return 55.0 if float(years) >= 5 else 35.0

    def detect_ai_boost(self, candidate: dict) -> Tuple[float, str]:
        """Returns (bonus_points, ai_tag)."""
        text = " ".join(candidate.get("skills", [])).lower()
        text += " " + (candidate.get("summary", "") or "").lower()
        for job in candidate.get("work_history", []):
            text += " " + (job.get("title", "") or "").lower()

        if any(kw in text for kw in _AI_AGENT_KEYWORDS):
            return float(CONFIG.ai_boost_points_agent), "ai_boost"
        if any(kw in text for kw in _AI_GENAI_KEYWORDS):
            return float(CONFIG.ai_boost_points_genai), "ai_boost"
        if any(kw in text for kw in _AI_ML_KEYWORDS):
            return float(CONFIG.ai_boost_points_ml), "ai_relevant"
        return 0.0, "none"

    def classify_company_category(self, work_history: List[dict]) -> str:
        """Classify current company as small / mid / enterprise."""
        current_company = ""
        for job in work_history:
            if job.get("is_current") or job.get("isCurrent"):
                current_company = (job.get("company") or job.get("companyName", "")).lower()
                break
        if not current_company and work_history:
            current_company = (
                work_history[0].get("company") or work_history[0].get("companyName", "")
            ).lower()

        if any(t.lower() in current_company for t in CONFIG.tier1_companies[:15]):
            return "enterprise"
        if any(t.lower() in current_company for t in CONFIG.tier1_companies[15:]):
            return "mid"
        if any(t.lower() in current_company for t in CONFIG.tier2_companies):
            return "mid"
        return "small"

    def generate_local_summary(self, candidate: dict, jd: dict, scores: dict) -> str:
        """Rule-based summary for local mode (no Bedrock needed)."""
        name = candidate.get("full_name", "Candidate")
        title = candidate.get("current_title", "")
        company = candidate.get("current_company", "")
        ai_tag = scores.get("ai_tag", "none")
        total = scores.get("total", 0)

        ai_note = ""
        if ai_tag == "ai_boost":
            ai_note = " Strong AI/GenAI experience is a key differentiator."
        elif ai_tag == "ai_relevant":
            ai_note = " Has relevant ML/data science background."

        strength = "skills" if scores.get("skill", 0) >= 70 else \
                   "company pedigree" if scores.get("company", 0) >= 75 else \
                   "educational background"

        return (
            f"{name} ({title} at {company}) scores {total:.0f}/100 overall, "
            f"strongest in {strength}.{ai_note}"
        )

    def score_candidate(self, candidate: dict, jd: dict) -> CandidateScore:
        skill_score, matched, missing = self.score_skills(
            candidate.get("skills", []),
            jd.get("skills_required", []),
            jd.get("description_raw", ""),
        )
        edu_score, edu_tier    = self.score_education(candidate.get("education", []))
        company_score, co_tier = self.score_company(candidate.get("work_history", []))
        scale_score            = self.score_scale(candidate)
        ai_bonus, ai_tag       = self.detect_ai_boost(candidate)

        weighted_total = (
            skill_score   * CONFIG.weight_skills   +
            edu_score     * CONFIG.weight_education +
            company_score * CONFIG.weight_company   +
            scale_score   * CONFIG.weight_scale
        )
        total = round(min(100.0, weighted_total + ai_bonus), 1)

        company_category = self.classify_company_category(candidate.get("work_history", []))
        location_tag = candidate.get("location_tag", "other")

        scores_dict = {
            "skill": skill_score, "education": edu_score,
            "company": company_score, "scale": scale_score,
            "total": total, "ai_tag": ai_tag,
        }

        if CONFIG.local_mode:
            summary = self.generate_local_summary(candidate, jd, scores_dict)
        else:
            prompt = _summary_prompt(candidate, jd, scores_dict)
            summary = self.bedrock.invoke(prompt, max_tokens=150).strip()[:400]
            if not summary:
                summary = self.generate_local_summary(candidate, jd, scores_dict)

        return CandidateScore(
            score_id         = f"{jd['jd_id']}#{candidate['candidate_id']}",
            candidate_id     = candidate["candidate_id"],
            jd_id            = jd["jd_id"],
            total_score      = total,
            skill_score      = skill_score,
            education_score  = edu_score,
            company_score    = company_score,
            scale_score      = scale_score,
            ai_boost_points  = ai_bonus,
            ai_tag           = ai_tag,
            skill_matches    = matched,
            missing_skills   = missing,
            company_tier     = co_tier,
            education_tier   = edu_tier,
            location_tag     = location_tag,
            company_category = company_category,
            ai_summary       = summary,
            scored_at        = datetime.now(timezone.utc).isoformat(),
        )


# ---------------------------------------------------------------------------
# Score store
# ---------------------------------------------------------------------------

class ScoreStore:
    def __init__(self):
        self._local: Dict[str, List[dict]] = {}
        if CONFIG.local_mode:
            return
        import boto3
        self.ddb = boto3.resource("dynamodb", region_name=CONFIG.aws_region)
        self.table = self.ddb.Table(CONFIG.dynamodb_scores_table)

    def save(self, score: CandidateScore) -> None:
        if CONFIG.local_mode:
            jd_id = score.jd_id
            self._local.setdefault(jd_id, [])
            self._local[jd_id].append(score.to_dict())
            return
        self.table.put_item(Item=score.to_dict())

    def get_top_batch(
        self,
        jd_id: str,
        batch_number: int = 1,
        filter_by: str = "total",
        filter_ai: str = "",
        filter_company_cat: str = "",
        filter_location: str = "",
        batch_size: int = CONFIG.batch_size,
    ) -> List[dict]:
        if CONFIG.local_mode:
            all_scores = self._local.get(jd_id, [])
        else:
            from boto3.dynamodb.conditions import Key
            resp = self.table.query(
                IndexName="jd_id-total_score-index",
                KeyConditionExpression=Key("jd_id").eq(jd_id),
                ScanIndexForward=False,
            )
            all_scores = resp.get("Items", [])

        # Apply filters
        if filter_ai:
            all_scores = [s for s in all_scores if s.get("ai_tag") == filter_ai]
        if filter_company_cat:
            all_scores = [s for s in all_scores if s.get("company_category") == filter_company_cat]
        if filter_location:
            all_scores = [s for s in all_scores if s.get("location_tag") == filter_location]

        sort_key = f"{filter_by}_score" if filter_by != "total" else "total_score"
        all_scores.sort(key=lambda x: float(x.get(sort_key, 0)), reverse=True)

        # For engineering roles: ai_boost always surfaces first
        ai_boost = [s for s in all_scores if s.get("ai_tag") == "ai_boost"]
        rest = [s for s in all_scores if s.get("ai_tag") != "ai_boost"]
        all_scores = ai_boost + rest

        start = (batch_number - 1) * batch_size
        return all_scores[start: start + batch_size]


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

def _skill_prompt(candidate_skills, required_skills, description):
    return f"""You are a technical recruiter assistant.
Candidate skills: {', '.join(candidate_skills[:30])}
Required skills: {', '.join(required_skills)}
JD excerpt: {description[:600]}

Some required skills may be implied or closely related to what the candidate has listed.
Return JSON only: {{"semantic_match_bonus": <integer 0-25>, "reasoning": "<one sentence>"}}"""


def _parse_ai_skill_bonus(text: str) -> float:
    try:
        data = json.loads(text)
        return float(data.get("semantic_match_bonus", 0))
    except Exception:
        match = re.search(r'"semantic_match_bonus"\s*:\s*(\d+)', text)
        return float(match.group(1)) if match else 0.0


def _summary_prompt(candidate, jd, scores):
    return f"""You are a recruiter assistant. Write exactly 2 sentences (max 80 words total) 
summarizing why this candidate is or isn't a strong fit for the role.

Role: {jd.get('title')} | Location: {jd.get('location')}
Candidate: {candidate.get('full_name')}, {candidate.get('years_experience')} yrs exp, 
  {candidate.get('current_title')} at {candidate.get('current_company')}
AI tag: {scores.get('ai_tag')} | Company category: {scores.get('company_category', '')}
Scores: skill={scores['skill']:.0f} edu={scores['education']:.0f} company={scores['company']:.0f} scale={scores['scale']:.0f} total={scores['total']:.0f}/100

Return only the 2-sentence summary."""
