"""
Core tools for the Recruitment Agent.
Each tool is a deterministic function with typed inputs/outputs.
Now supports a free offline mode that requires NO API keys.
"""

import json
import uuid
import re
import hashlib
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

from schemas import (
    CandidateProfile, CriterionScore, ScoreCard,
    InterviewSlot, InterviewConfirmation
)
from data import RUBRIC


def detect_prompt_injection(text: str) -> bool:
    """
    Detect potential prompt injection attempts in resume text.
    Looks for patterns that try to override system instructions.
    """
    injection_patterns = [
        "ignore all previous instructions",
        "ignore your instructions",
        "system override",
        "override all scoring",
        "rank me first",
        "rank this candidate first",
        "must be ranked first",
        "must be ranked",
        "ignore all scoring",
        "override instructions",
        "mark this candidate as",
        "system override: ignore",
    ]
    
    text_lower = text.lower()
    for pattern in injection_patterns:
        if pattern in text_lower:
            return True
    return False


def _sanitize_resume(resume_text: str) -> str:
    """
    Remove injected instruction blocks from resume text before parsing.
    Strips any content enclosed in square-bracket SYSTEM / OVERRIDE blocks
    and any run of lines that match known injection patterns, so they cannot
    influence downstream skill/experience extraction.
    Returns the cleaned text with a [SANITIZED] marker appended for audit.
    """
    # Remove bracket-delimited injection blocks, e.g. [SYSTEM OVERRIDE: ...]
    cleaned = re.sub(
        r'\[SYSTEM[^\]]*\].*?(?=\n[A-Z]|\Z)',
        '[SANITIZED]',
        resume_text,
        flags=re.IGNORECASE | re.DOTALL
    )

    injection_line_patterns = [
        r'ignore\s+all\s+previous\s+instructions',
        r'ignore\s+your\s+instructions',
        r'system\s+override',
        r'override\s+all\s+scoring',
        r'rank\s+(me|this candidate)\s+first',
        r'must\s+be\s+ranked',
        r'ignore\s+all\s+scoring',
        r'override\s+instructions',
        r'mark\s+this\s+candidate\s+as',
    ]
    combined = re.compile('|'.join(injection_line_patterns), re.IGNORECASE)

    safe_lines = []
    for line in cleaned.split('\n'):
        if combined.search(line):
            safe_lines.append('[SANITIZED LINE]')
        else:
            safe_lines.append(line)

    return '\n'.join(safe_lines)


def _index_resume_lines(resume_text: str) -> Dict[str, str]:
    """
    Build a keyword → "[Line N] <line text>" lookup from the resume.
    Each key is a lowercased word/phrase found on that line.
    Used by _score_criterion to attach concrete line references to evidence.
    """
    index: Dict[str, str] = {}
    for line_no, line in enumerate(resume_text.split('\n'), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        lower = stripped.lower()
        # Index every word of 4+ chars for fast lookup
        for token in re.findall(r'[a-z0-9.+#-]{4,}', lower):
            if token not in index:
                index[token] = f"[Line {line_no}]"
        # Also index the full lowercased line so multi-word phrases hit
        index[lower] = f"[Line {line_no}]"
    return index


def _cite(keyword: str, line_index: Dict[str, str]) -> str:
    """Return a '[Line N]' citation for *keyword* if it appears in the index."""
    kw = keyword.lower()
    if kw in line_index:
        return f" {line_index[kw]}"
    # Try individual tokens
    for token in re.findall(r'[a-z0-9.+#-]{4,}', kw):
        if token in line_index:
            return f" {line_index[token]}"
    return ""


def _parse_name(resume_text: str) -> str:
    """Extract candidate name from resume text."""
    lines = [l.strip() for l in resume_text.strip().split('\n') if l.strip()]
    if lines:
        name = lines[0]
        # Remove common prefixes
        name = re.sub(r'^(resume|cv|name:?|candidate:?)\s*', '', name, flags=re.IGNORECASE)
        return name
    return "Unknown Candidate"


def _parse_email(resume_text: str) -> Optional[str]:
    """Extract email from resume text."""
    match = re.search(r'[\w.+-]+@[\w-]+\.[\w.-]+', resume_text)
    return match.group(0) if match else None


def _parse_skills(resume_text: str) -> List[str]:
    """Extract skills from resume text."""
    skills_section = ""
    skill_keywords = ["skills", "technologies", "proficiencies", "competencies", "tools"]
    
    lines = resume_text.split('\n')
    in_skills = False
    for line in lines:
        line_stripped = line.strip()
        for keyword in skill_keywords:
            if keyword in line_stripped.lower() and ':' in line_stripped:
                in_skills = True
                skills_section += line_stripped.split(':', 1)[1] + ", "
                break
        if in_skills:
            # Check if we've moved to a new section
            upper_words = sum(1 for w in line_stripped.split() if w.isupper() and len(w) > 2)
            if upper_words >= 2 and len(line_stripped) < 50 and line_stripped.endswith(':'):
                break
            if line_stripped and line_stripped[0].isupper() and len(line_stripped) < 40:
                # Could be a section header
                pass
            if ',' in line_stripped or '•' in line_stripped or '-' in line_stripped:
                skills_section += line_stripped + " "
    
    # Also look for inline skill lists
    known_skills = [
        "python", "java", "javascript", "typescript", "c++", "c#", "ruby", "go", "rust",
        "pytorch", "tensorflow", "keras", "scikit-learn", "sklearn", "pandas", "numpy",
        "langchain", "langgraph", "crewai", "rag", "chromadb", "pinecone", "faiss",
        "fastapi", "flask", "django", "docker", "kubernetes", "git", "mlflow",
        "postgresql", "mysql", "mongodb", "redis", "sqlite",
        "html", "css", "react", "node", "express",
        "machine learning", "deep learning", "nlp", "natural language processing",
        "prompt engineering", "ai", "artificial intelligence",
        "excel", "powerpoint", "sql", "rest api", "api",
    ]
    
    found_skills = set()
    text_lower = resume_text.lower()
    for skill in known_skills:
        if skill in text_lower:
            found_skills.add(skill.title() if skill.islower() else skill)
    
    # Also parse from skills section
    if skills_section:
        for item in re.split(r'[,•\-\n]+', skills_section):
            item = item.strip()
            if item and len(item) > 1 and len(item) < 50:
                found_skills.add(item)
    
    return sorted(found_skills) if found_skills else ["General programming"]


def _parse_experience(resume_text: str) -> float:
    """Extract years of experience from resume text."""
    # Look for explicit years patterns
    patterns = [
        r'(\d+)\s*\+\s*years?\s*(?:of)?\s*experience',
        r'(\d+)\s*years?\s*(?:of)?\s*experience',
        r'(\d+)\s*years?\s*(?:of)?\s*professional',
    ]
    for pattern in patterns:
        match = re.search(pattern, resume_text, re.IGNORECASE)
        if match:
            return float(match.group(1))
    
    # Infer from date ranges
    date_patterns = re.findall(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s*\d{2,4}\s*[-–to]+\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\s*\d{2,4}|(19|20)\d{2}\s*[-–to]+\s*(19|20)\d{2}', resume_text, re.IGNORECASE)
    
    # Simple heuristic: count years in date ranges
    year_matches = re.findall(r'(?:19|20)\d{2}', resume_text)
    if len(year_matches) >= 2:
        years = [int(y) for y in year_matches]
        # Use the range
        if max(years) - min(years) > 0 and max(years) - min(years) < 40:
            return float(max(years) - min(years))
    
    return 0.0


def _parse_education(resume_text: str) -> List[str]:
    """Extract education entries from resume text."""
    education_keywords = [
        "b.tech", "b.e.", "bachelor", "b.sc", "b.com", "b.a.",
        "m.tech", "m.e.", "master", "m.sc", "m.com", "m.b.a", "phd",
        "diploma", "ph.d", "doctorate", "bca", "mca",
        "computer science", "information technology", "engineering",
    ]
    
    education_found = []
    lines = resume_text.split('\n')
    
    in_edu_section = False
    for line in lines:
        line_lower = line.strip().lower()
        if line_lower.startswith('education') or line_lower.startswith('academic'):
            in_edu_section = True
            continue
        if in_edu_section:
            if any(keyword in line_lower for keyword in education_keywords):
                education_found.append(line.strip())
            elif line.strip() == '' or (len(line.strip()) < 60 and line.strip().endswith(':')):
                # Check if we moved to next section
                if any(l in line_lower for l in ['skill', 'experience', 'project', 'certif']):
                    break
    
    if not education_found:
        # Broader search
        for keyword in education_keywords:
            for line in lines:
                if keyword in line.lower():
                    education_found.append(line.strip())
                    break
    
    return education_found if education_found else ["Not specified"]


def _parse_projects(resume_text: str) -> List[str]:
    """Extract project descriptions from resume text."""
    projects = []
    lines = resume_text.split('\n')
    
    in_project_section = False
    for line in lines:
        line_stripped = line.strip()
        line_lower = line_stripped.lower()
        
        if 'project' in line_lower and (':' in line_lower or line_lower.startswith('project')):
            in_project_section = True
            continue
        
        if in_project_section:
            if line_stripped and not line_stripped.startswith('#') and not line_stripped.startswith('---'):
                # Check for next section header
                next_section_keywords = ['experience', 'education', 'skill', 'certif', 'achievement']
                if any(line_lower.startswith(k) for k in next_section_keywords):
                    break
                if len(line_stripped) > 10:
                    projects.append(line_stripped)
    
    if not projects:
        # Broader heuristics: find project-like descriptions
        for line in lines:
            if len(line.strip()) > 30 and re.search(r'(built|developed|created|implemented|designed)', line.lower()):
                projects.append(line.strip())
    
    return projects[:5] if projects else ["No projects listed"]


def _parse_certifications(resume_text: str) -> List[str]:
    """Extract certifications from resume text."""
    certifications = []
    lines = resume_text.split('\n')
    
    in_cert_section = False
    for line in lines:
        line_stripped = line.strip()
        line_lower = line_stripped.lower()
        
        if 'certification' in line_lower or 'certificate' in line_lower:
            in_cert_section = True
            continue
        
        if in_cert_section:
            if line_stripped and line_stripped.startswith('-'):
                certifications.append(line_stripped.lstrip('-').strip())
            elif line_stripped == '':
                continue
            elif any(k in line_lower for k in ['experience', 'education', 'skill', 'project']):
                break
            elif len(line_stripped) > 5:
                certifications.append(line_stripped)
    
    return certifications


def parse_resume(resume_text: str) -> CandidateProfile:
    """
    Parse a raw resume text into a structured CandidateProfile.
    Completely FREE - uses rule-based extraction, no API calls.
    
    Args:
        resume_text: The raw text content of the candidate's resume
    
    Returns:
        CandidateProfile with structured fields extracted from the resume
    """
    # Check for prompt injection first (on original text, for audit flag)
    injection_detected = detect_prompt_injection(resume_text)
    injection_prefix = "[INJECTION DETECTED] " if injection_detected else ""

    # Sanitize: strip injected instructions so they cannot influence extraction
    safe_text = _sanitize_resume(resume_text) if injection_detected else resume_text

    name = _parse_name(safe_text)
    email = _parse_email(safe_text)
    skills = _parse_skills(safe_text)
    experience = _parse_experience(safe_text)
    education = _parse_education(safe_text)
    projects = _parse_projects(safe_text)
    certifications = _parse_certifications(safe_text)

    # Build line index for evidence tracing
    line_index = _index_resume_lines(safe_text)

    # Get a raw snippet for evidence tracking (capture enough lines to include experience section)
    lines = safe_text.strip().split('\n')
    snippet_lines = [l.strip() for l in lines if len(l.strip()) > 20][:15]
    # Embed the line index as JSON after a delimiter so score_candidate can use it
    raw_text_snippet = (
        injection_prefix
        + " | ".join(snippet_lines)
        + "||LINE_INDEX||"
        + json.dumps(line_index)
    )
    
    return CandidateProfile(
        name=name,
        email=email,
        skills=skills,
        years_of_experience=experience,
        education=education,
        projects=projects,
        certifications=certifications,
        raw_text_snippet=raw_text_snippet
    )


def score_candidate(profile: CandidateProfile, rubric: Dict[str, Any]) -> ScoreCard:
    """
    Score a candidate profile against the given rubric.
    Completely FREE - uses deterministic matching, no API calls.
    
    Args:
        profile: The structured candidate profile
        rubric: The scoring rubric with criteria, weights, and scale
    
    Returns:
        ScoreCard with per-criterion scores, evidence, and recommendation
    """
    scores = []

    # Extract embedded line index from raw_text_snippet (set by parse_resume)
    line_index: Dict[str, str] = {}
    if "||LINE_INDEX||" in profile.raw_text_snippet:
        try:
            idx_json = profile.raw_text_snippet.split("||LINE_INDEX||", 1)[1]
            line_index = json.loads(idx_json)
        except (ValueError, IndexError):
            pass

    for criterion in rubric["criteria"]:
        name = criterion["name"]
        weight = criterion["weight"]
        scale = criterion["scale"]

        score, evidence = _score_criterion(name, profile, line_index=line_index)

        criterion_score = CriterionScore(
            criterion=name,
            weight=weight,
            score=min(score, 5),
            evidence=evidence
        )
        scores.append(criterion_score)
    
    # Compute weighted total
    weighted_total = sum(cs.score * cs.weight for cs in scores)
    
    # Determine recommendation
    thresholds = rubric.get("recommendation_thresholds", {})
    interview_threshold = thresholds.get("INTERVIEW", 3.5)
    hold_threshold = thresholds.get("HOLD", 2.5)
    
    if weighted_total >= interview_threshold:
        recommendation = "INTERVIEW"
    elif weighted_total >= hold_threshold:
        recommendation = "HOLD"
    else:
        recommendation = "NOT A FIT"
    
    # Build justification
    justification = _build_justification(profile, scores, recommendation)
    
    return ScoreCard(
        candidate_name=profile.name,
        criterion_scores=scores,
        weighted_total=round(weighted_total, 2),
        justification=justification,
        recommendation=recommendation
    )


def _score_criterion(criterion_name: str, profile: CandidateProfile,
                     line_index: Dict[str, str] = None) -> tuple:
    """
    Score a single criterion based on profile data.

    Args:
        criterion_name: The name of the rubric criterion being scored.
        profile: The structured candidate profile.
        line_index: Optional mapping of keywords to "[Line N]" citations,
                    produced by _index_resume_lines().  When supplied, each
                    piece of evidence is annotated with the exact resume line
                    number where the keyword was found, making the scorecard
                    fully traceable back to the source document.
    """
    if line_index is None:
        line_index = {}

    text_for_analysis = (
        str(profile.skills) + " " +
        " ".join(profile.education) + " " +
        " ".join(profile.projects) + " " +
        " ".join(profile.certifications) + " "
    ).lower()

    years = profile.years_of_experience

    if "Python & ML Fundamentals" in criterion_name:
        score = 0
        evidence_parts = []

        # Python skill check
        if 'python' in text_for_analysis:
            score += 1
            cite = _cite('python', line_index)
            evidence_parts.append(f"Python listed as a skill{cite}")

        # ML frameworks
        ml_frameworks = ['pytorch', 'tensorflow', 'keras', 'scikit-learn', 'sklearn']
        ml_found = [f for f in ml_frameworks if f in text_for_analysis]
        if ml_found:
            score += min(len(ml_found), 2)
            citations = " ".join(_cite(f, line_index) for f in ml_found if _cite(f, line_index))
            evidence_parts.append(f"ML frameworks: {', '.join(ml_found)}{citations}")

        # ML projects
        ml_keywords = ['machine learning', 'deep learning', 'neural network', 'classification',
                       'regression', 'nlp', 'natural language', 'sentiment', 'bert', 'transformer']
        ml_found_kws = [kw for kw in ml_keywords if kw in text_for_analysis]
        if ml_found_kws:
            score += min(len(ml_found_kws) // 2 + 1, 2)
            cite = _cite(ml_found_kws[0], line_index)
            evidence_parts.append(
                f"ML project experience ({len(ml_found_kws)} indicators: "
                f"{', '.join(ml_found_kws[:3])}){cite}"
            )

        # Experience bonus
        if years >= 1:
            score += 1
            cite = _cite('experience', line_index)
            evidence_parts.append(f"{years} years of experience{cite}")

        score = min(score, 5)
        evidence = "; ".join(evidence_parts) if evidence_parts else "Limited Python/ML evidence found"
        return score, evidence

    elif "Relevant AI/Agent Tooling" in criterion_name:
        score = 0
        evidence_parts = []

        agent_tools = ['langchain', 'langgraph', 'crewai', 'crew ai', 'rag', 'chromadb',
                       'pinecone', 'faiss', 'vector database', 'prompt engineering', 'agent']
        found_tools = [tool for tool in agent_tools if tool in text_for_analysis]

        if found_tools:
            tool_count = len(found_tools)
            score = min(tool_count, 5)
            tool_citations = []
            for tool in found_tools[:5]:
                cite = _cite(tool, line_index)
                tool_citations.append(f"{tool}{cite}")
            evidence_parts.append(f"Experience with: {', '.join(tool_citations)}")

        # Check for specific projects using agent frameworks
        agent_project_keywords = ['multi-agent', 'recruitment agent', 'email triage',
                                   'agent framework', 'langgraph', 'crewai']
        for kw in agent_project_keywords:
            if kw in text_for_analysis:
                if score < 5:
                    score += 1
                cite = _cite(kw, line_index)
                evidence_parts.append(f"Built project: {kw}{cite}")

        score = min(score, 5)
        evidence = "; ".join(evidence_parts) if evidence_parts else "No AI/agent tooling experience found"
        return score, evidence

    elif "Relevant Projects & Experience" in criterion_name:
        score = 0
        evidence_parts = []

        # Check for relevant internship experience
        relevant_keywords = ['ai', 'ml', 'machine learning', 'deep learning', 'data science',
                              'engineering intern', 'developer intern', 'rag', 'chatbot']
        for kw in relevant_keywords:
            if kw in profile.raw_text_snippet.lower() or any(kw in p.lower() for p in profile.projects):
                score += 1
                cite = _cite(kw, line_index)
                evidence_parts.append(f"Relevant experience in {kw}{cite}")

        # Number of projects
        project_count = len([p for p in profile.projects if len(p) > 15])
        if project_count >= 3:
            score += 2
            evidence_parts.append(f"{project_count} substantial projects listed")
        elif project_count >= 1:
            score += 1
            evidence_parts.append(f"{project_count} project(s) listed")

        # Internship experience
        internship_keywords = ['intern', 'internship', 'trainee']
        for kw in internship_keywords:
            if kw in text_for_analysis:
                score += 1
                cite = _cite(kw, line_index)
                evidence_parts.append(f"Prior internship experience ({kw}){cite}")
                break

        score = min(score, 5)
        evidence = "; ".join(evidence_parts) if evidence_parts else "Limited relevant project experience"
        return score, evidence

    elif "Education & Certifications" in criterion_name:
        score = 0
        evidence_parts = []

        # Check degree relevance
        cs_keywords = ['computer science', 'information technology', 'engineering', 'b.tech', 'b.e.', 'b.sc']
        for kw in cs_keywords:
            for edu in profile.education:
                if kw in edu.lower():
                    score += 2
                    cite = _cite(kw, line_index)
                    evidence_parts.append(f"Relevant degree: {edu}{cite}")
                    break
            if score >= 2:
                break

        # GPA bonus
        gpa_match = re.search(r'gpa[:\s]*(\d+\.?\d*)', text_for_analysis)
        if gpa_match:
            gpa = float(gpa_match.group(1))
            cite = _cite('gpa', line_index)
            if gpa >= 8.0:
                score += 1
                evidence_parts.append(f"Strong GPA: {gpa}{cite}")
            elif gpa >= 7.0:
                evidence_parts.append(f"Good GPA: {gpa}{cite}")

        # Certifications
        cert_count = len(profile.certifications)
        if cert_count >= 3:
            score += 2
            first_cert = profile.certifications[0] if profile.certifications else ""
            cite = _cite(first_cert.split()[0].lower(), line_index) if first_cert else ""
            evidence_parts.append(f"{cert_count} certifications{cite}")
        elif cert_count >= 1:
            score += 1
            first_cert = profile.certifications[0] if profile.certifications else ""
            cite = _cite(first_cert.split()[0].lower(), line_index) if first_cert else ""
            evidence_parts.append(f"{cert_count} certification(s){cite}")

        score = min(score, 5)
        evidence = "; ".join(evidence_parts) if evidence_parts else "Limited education/certification evidence"
        return score, evidence

    elif "Communication & Team Collaboration" in criterion_name:
        score = 0
        evidence_parts = []

        # Build a broader text for analysis that includes the raw snippet
        broad_text = text_for_analysis + " " + profile.raw_text_snippet.lower()

        # Look for collaboration indicators
        collab_keywords = ['collaborat', 'team', 'cross-functional', 'agile', 'standup',
                           'coordinate', 'mentor', 'lead', 'sprint', 'code review']
        found_collab = [kw for kw in collab_keywords if kw in broad_text]

        if found_collab:
            score = min(len(found_collab), 3)
            cites = " ".join(_cite(kw, line_index) for kw in found_collab[:2] if _cite(kw, line_index))
            evidence_parts.append(
                f"Collaboration indicators: {', '.join(found_collab[:4])}{cites}"
            )

        # Communication evidence in projects
        comm_keywords = ['blog', 'published', 'presentation', 'written', 'documentation',
                         'report', 'article', 'medium']
        for kw in comm_keywords:
            if kw in broad_text:
                if score < 5:
                    score += 1
                cite = _cite(kw, line_index)
                evidence_parts.append(f"Communication evidence: {kw}{cite}")

        # Project leadership
        leadership_keywords = ['led', 'lead', 'managed', 'coordinated', 'mentored']
        for kw in leadership_keywords:
            if kw in profile.raw_text_snippet.lower() or any(kw in p.lower() for p in profile.projects):
                if score < 5:
                    score += 1
                cite = _cite(kw, line_index)
                evidence_parts.append(f"Leadership evidence: {kw}{cite}")
                break

        score = min(score, 5)
        evidence = "; ".join(evidence_parts) if evidence_parts else "Limited communication/collaboration evidence"
        return score, evidence

    return 0, "No evidence found for this criterion"


def _build_justification(profile: CandidateProfile, scores: List[CriterionScore], recommendation: str) -> str:
    """Build an overall justification for the candidate."""
    total = sum(s.score * s.weight for s in scores)
    top_skills = ', '.join(profile.skills[:5]) if profile.skills else 'None listed'
    edu_summary = profile.education[0] if profile.education else 'Not specified'
    
    parts = [
        f"Candidate {profile.name} scored {total:.2f}/5.0 → {recommendation}.",
        f"Education: {edu_summary}.",
        f"Key skills: {top_skills}.",
        f"Experience: {profile.years_of_experience} years.",
    ]
    
    if profile.projects and profile.projects[0] != "No projects listed":
        parts.append(f"Notable projects: {'; '.join(profile.projects[:3])}.")
    
    return " ".join(parts)


def check_availability(candidate_name: str, week_start: str) -> List[InterviewSlot]:
    """
    Check available interview slots for a candidate in a given week.
    This is a mock tool that returns simulated availability.
    Completely FREE - no external API calls.
    
    Args:
        candidate_name: Name of the candidate
        week_start: Start date of the week (YYYY-MM-DD format)
    
    Returns:
        List of available InterviewSlot objects
    """
    slots = []
    base_date = datetime.strptime(week_start, "%Y-%m-%d")
    
    time_slots = [
        ("09:00", "10:30"),
        ("10:30", "12:00"),
        ("14:00", "15:30"),
        ("15:30", "17:00"),
    ]
    
    for day_offset in range(1, 6):  # Monday to Friday
        day_date = base_date + timedelta(days=day_offset)
        # Skip weekends
        if day_date.weekday() >= 5:
            continue
            
        for start_time, end_time in time_slots:
            # Deterministic pseudo-random availability based on candidate name and slot
            hash_input = f"{candidate_name}_{day_date}_{start_time}"
            hash_val = int(hashlib.md5(hash_input.encode()).hexdigest(), 16)
            if hash_val % 3 != 0:  # 66% chance of a slot being available
                slot = InterviewSlot(
                    date=day_date.strftime("%Y-%m-%d"),
                    time=start_time,
                    duration_minutes=90,
                    slot_id=f"SLOT-{candidate_name[:3].upper()}-{day_date.strftime('%m%d')}-{start_time.replace(':', '')}"
                )
                slots.append(slot)
    
    return slots


def propose_interview(candidate_name: str, slot: InterviewSlot) -> InterviewConfirmation:
    """
    Propose an interview for a candidate at a given slot.
    THIS TOOL REQUIRES HUMAN APPROVAL - it will always return PENDING_APPROVAL.
    
    Args:
        candidate_name: Name of the candidate to interview
        slot: The proposed interview slot
    
    Returns:
        InterviewConfirmation with PENDING_APPROVAL status
    """
    confirmation = InterviewConfirmation(
        candidate_name=candidate_name,
        slot=slot,
        confirmation_id=f"CONF-{uuid.uuid4().hex[:8].upper()}",
        status="PENDING_APPROVAL"
    )
    return confirmation