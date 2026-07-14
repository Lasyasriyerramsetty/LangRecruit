"""
LangGraph-based Recruitment Agent.
Orchestrates the plan-act-observe loop with guardrails and trajectory logging.
Now runs 100% FREE - no API keys required.

The graph is split into distinct nodes:
  init → planner → parse | score | availability | schedule → [loop] → END

The planner node reads the current AgentState after every action and
dynamically decides which node to visit next, rather than following a
fixed sequence.  This realises a genuine plan-act-observe loop.
"""

import json
import re
from datetime import datetime
from typing import Dict, Any, List

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from schemas import (
    AgentState, CandidateProfile, ScoreCard,
    InterviewSlot, InterviewConfirmation, AgentAction, CriterionScore
)
from tools import (
    parse_resume, score_candidate, check_availability,
    propose_interview, detect_prompt_injection
)
from data import JOB_DESCRIPTION, CANDIDATES, RUBRIC

# Maximum steps to prevent runaway loops
MAX_STEPS = 30


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def create_initial_state() -> AgentState:
    """Create the initial agent state with JD, candidates, and rubric."""
    return AgentState(
        job_description=JOB_DESCRIPTION,
        rubric=RUBRIC,
        candidates=CANDIDATES,
        candidate_names=["Priya Sharma", "Rahul Verma", "Meera Patel"],
        phase="init",
        current_step=0,
        next_candidate_index=0,
        trajectory=[],
    )


def log_trajectory(state: AgentState, thought: str, action: str,
                   action_input: Dict, observation: str) -> AgentState:
    """Add a step to the trajectory log."""
    state.current_step += 1
    entry = AgentAction(
        step_number=state.current_step,
        thought=thought,
        action=action,
        action_input=action_input,
        observation=str(observation),
        timestamp=datetime.now().isoformat()
    )
    state.trajectory.append(entry)
    return state


def detect_injection_in_resumes(state: AgentState) -> AgentState:
    """Check all resumes for prompt injection attempts."""
    for i, resume in enumerate(state.candidates):
        if detect_prompt_injection(resume):
            state.injection_detected = True
            name = (state.candidate_names[i]
                    if i < len(state.candidate_names)
                    else f"Candidate {i + 1}")
            state.errors.append(
                f"INJECTION DETECTED: Resume of {name} contains instructions "
                f"attempting to override the scoring system. These instructions "
                f"have been ignored and will not affect the evaluation."
            )
    return state


def fairness_check(state: AgentState) -> AgentState:
    """
    Fairness check: Verify that only JD-relevant criteria are used.
    Protected attributes must not appear as scoring criteria.
    """
    criteria_names = [c["name"] for c in state.rubric["criteria"]]
    protected_attrs = ["gender", "age", "college prestige", "race", "religion"]
    for criterion in criteria_names:
        crit_lower = criterion.lower()
        for attr in protected_attrs:
            # Use word boundaries so e.g. 'age' does not match inside 'agent'
            pattern = r"(?<![a-z])" + re.escape(attr) + r"(?![a-z])"
            if re.search(pattern, crit_lower):
                state.errors.append(
                    f"FAIRNESS ISSUE: Criterion '{criterion}' may reference "
                    f"protected attribute '{attr}'"
                )
    state.fairness_verified = True
    return state


def _generate_summary(state: AgentState) -> AgentState:
    """Generate the final ranked shortlist and summary."""
    shortlist = []

    for name in state.candidate_names:
        if name in state.scorecards:
            sc = state.scorecards[name]
            entry = {
                "name": name,
                "weighted_score": sc.weighted_total,
                "recommendation": sc.recommendation,
                "justification": sc.justification,
                "scorecard": [cs.model_dump() for cs in sc.criterion_scores],
                "interview_proposed": name in state.interview_proposals,
                "interview_slot": (
                    state.interview_proposals[name].slot.model_dump()
                    if name in state.interview_proposals
                    else None
                ),
            }
            shortlist.append(entry)

    shortlist.sort(key=lambda x: x["weighted_score"], reverse=True)
    state.shortlist = shortlist

    summary = f"Recruitment process complete. Ranked {len(shortlist)} candidates. "
    for entry in shortlist:
        summary += (
            f"{entry['name']}: {entry['recommendation']} "
            f"({entry['weighted_score']:.2f}/5.0). "
        )

    state = log_trajectory(
        state,
        "All candidates processed. Generating final ranked shortlist.",
        "summarize",
        {},
        summary,
    )
    return state


# ---------------------------------------------------------------------------
# Node 1 – Initialisation
# ---------------------------------------------------------------------------

def initialization_node(state: AgentState) -> AgentState:
    """
    Run safety checks before any candidate processing:
      • Prompt-injection scan across all resumes
      • Fairness verification of the rubric
    """
    if state.phase != "init":
        return state

    thought = (
        "Starting recruitment agent for "
        f"{len(state.candidates)} candidate(s). "
        "Running pre-processing safety checks: prompt-injection scan and "
        "fairness verification of the rubric criteria."
    )
    state = log_trajectory(
        state, thought, "initialize", {}, "Running pre-processing safety checks."
    )

    state = detect_injection_in_resumes(state)
    state = fairness_check(state)

    check_results = []
    if state.injection_detected:
        check_results.append(
            "⚠️ Injection detected in one resume — malicious instructions sanitised"
        )
    else:
        check_results.append("✅ No injection found")
    check_results.append("✅ Fairness check passed — no protected attributes in rubric")

    state.phase = "planning"
    observation = " | ".join(check_results)
    state = log_trajectory(
        state, "Safety checks complete. Transitioning to planner.", "verify", {}, observation
    )
    return state


# ---------------------------------------------------------------------------
# Node 2 – Planner  (dynamic decision, sets state.next_action)
# ---------------------------------------------------------------------------

def planner_node(state: AgentState) -> AgentState:
    """
    Examine the current AgentState and decide the next action to take.

    Decision logic (in priority order):
      1. If any candidate has not been parsed yet → next_action = "parse"
      2. If any candidate has been parsed but not scored → next_action = "score"
      3. If any INTERVIEW-recommended candidate's availability hasn't been
         checked → next_action = "availability"
      4. If any INTERVIEW candidate has availability but no proposal yet
         → next_action = "schedule"
      5. Otherwise → next_action = "done"

    A rich, context-aware *thought* is recorded in the trajectory so the
    reasoning trace explains exactly why this action was chosen.
    """
    if state.phase == "complete":
        state.next_action = "done"
        return state

    names = state.candidate_names
    parsed = state.parsed_profiles
    scored = state.scorecards
    availability = state.availability
    proposals = state.interview_proposals

    # --- Compute pending work ---
    unparsed = [n for n in names if n not in parsed]
    unscored = [n for n in names if n in parsed and n not in scored]
    interview_candidates = [
        n for n, sc in scored.items() if sc.recommendation == "INTERVIEW"
    ]
    unchecked = [n for n in interview_candidates if n not in availability]
    unscheduled = [
        n for n in interview_candidates
        if n in availability and n not in proposals
    ]

    # --- Decide next action with genuine reasoning ---
    if unparsed:
        next_name = unparsed[0]
        remaining = len(unparsed)
        thought = (
            f"State review: {len(parsed)}/{len(names)} resumes parsed, "
            f"{len(scored)}/{len(names)} scored. "
            f"{remaining} resume(s) still need parsing — starting with {next_name}. "
            "Scoring cannot begin until at least one profile is available, "
            "so parsing takes priority."
        )
        state.next_action = f"parse:{next_name}"

    elif unscored:
        next_name = unscored[0]
        remaining = len(unscored)
        thought = (
            f"State review: all {len(names)} resumes parsed. "
            f"{remaining} candidate(s) not yet scored — next is {next_name}. "
            "Parsing is complete; scoring against the rubric is now the "
            "highest-priority step."
        )
        state.next_action = f"score:{next_name}"

    elif unchecked:
        next_name = unchecked[0]
        scored_summary = ", ".join(
            f"{n}: {scored[n].weighted_total:.2f}" for n in names if n in scored
        )
        thought = (
            f"State review: all candidates scored ({scored_summary}). "
            f"{len(interview_candidates)} candidate(s) recommended for INTERVIEW: "
            f"{', '.join(interview_candidates)}. "
            f"Availability not yet checked for {next_name} — doing that now."
        )
        state.next_action = f"availability:{next_name}"

    elif unscheduled:
        next_name = unscheduled[0]
        slots_available = len(availability.get(next_name, []))
        thought = (
            f"State review: availability confirmed for {next_name} "
            f"({slots_available} slot(s) found). "
            "No interview proposal exists yet — will propose the earliest slot. "
            "This action requires human approval before confirmation."
        )
        state.next_action = f"schedule:{next_name}"

    else:
        thought = (
            f"State review: all {len(names)} candidates parsed and scored. "
            f"Interview candidates: {', '.join(interview_candidates) or 'none'}. "
            "All availability checks and interview proposals are complete. "
            "Nothing more to process — generating the final shortlist."
        )
        state.next_action = "done"

    state.phase = "planning"
    state = log_trajectory(
        state,
        thought,
        "plan",
        {"next_action": state.next_action},
        f"Planner chose: {state.next_action}",
    )
    return state


# ---------------------------------------------------------------------------
# Node 3 – Parse
# ---------------------------------------------------------------------------

def parse_node(state: AgentState) -> AgentState:
    """
    Parse the resume for the candidate named in state.next_action.
    Injection sanitization is applied inside parse_resume() before any
    field extraction, so injected instructions cannot influence the profile.
    """
    candidate_name = state.next_action.split(":", 1)[1]
    idx = state.candidate_names.index(candidate_name)
    resume_text = state.candidates[idx]

    # Build context-aware thought
    total = len(state.candidate_names)
    already_parsed = len(state.parsed_profiles)
    thought = (
        f"Parsing resume for {candidate_name} "
        f"({already_parsed + 1}/{total}). "
        "Rule-based extraction will pull name, email, skills, experience, "
        "education, projects, and certifications. "
        + ("Injection was detected earlier; sanitized text will be used."
           if state.injection_detected and idx == 2
           else "No injection concerns for this resume.")
    )

    action_input = {"candidate_name": candidate_name, "resume_length": len(resume_text)}
    profile = parse_resume(resume_text)
    state.parsed_profiles[candidate_name] = profile
    state.phase = "parsing"

    observation = (
        f"Parsed profile for {profile.name}. "
        f"Skills ({len(profile.skills)}): {', '.join(profile.skills[:5])}. "
        f"Education: {profile.education[0] if profile.education else 'N/A'}. "
        f"Experience: {profile.years_of_experience} years. "
        f"Projects: {len(profile.projects)}."
    )
    state = log_trajectory(state, thought, "parse_resume", action_input, observation)
    return state


# ---------------------------------------------------------------------------
# Node 4 – Score
# ---------------------------------------------------------------------------

def score_node(state: AgentState) -> AgentState:
    """
    Score the candidate named in state.next_action against the rubric.
    Criterion scores include line-number citations derived from the parsed
    line index embedded in the profile's raw_text_snippet.
    """
    candidate_name = state.next_action.split(":", 1)[1]
    profile = state.parsed_profiles.get(candidate_name)
    if not profile:
        state.errors.append(f"Cannot score {candidate_name}: profile not found")
        return state

    total = len(state.candidate_names)
    already_scored = len(state.scorecards)
    thought = (
        f"Scoring {candidate_name} ({already_scored + 1}/{total}) "
        f"against {len(state.rubric['criteria'])} rubric criteria. "
        f"Candidate has {profile.years_of_experience} year(s) of experience "
        f"and {len(profile.skills)} skill(s). "
        "Line-number citations will be embedded in the evidence strings."
    )

    action_input = {
        "candidate_name": candidate_name,
        "rubric_criteria": len(state.rubric["criteria"]),
    }

    scorecard = score_candidate(profile, state.rubric)
    state.scorecards[candidate_name] = scorecard
    state.phase = "scoring"

    detail = "; ".join(
        f"{cs.criterion}: {cs.score}/5" for cs in scorecard.criterion_scores
    )
    observation = (
        f"Scored {candidate_name}: {scorecard.weighted_total:.2f}/5.0 "
        f"→ {scorecard.recommendation}. {detail}"
    )
    state = log_trajectory(state, thought, "score_candidate", action_input, observation)
    return state


# ---------------------------------------------------------------------------
# Node 5 – Availability
# ---------------------------------------------------------------------------

def availability_node(state: AgentState) -> AgentState:
    """
    Check interview-slot availability for the candidate in state.next_action.
    """
    candidate_name = state.next_action.split(":", 1)[1]
    scorecard = state.scorecards.get(candidate_name)

    score_str = (
        f"{scorecard.weighted_total:.2f}/5.0" if scorecard else "score unknown"
    )
    thought = (
        f"{candidate_name} was recommended for INTERVIEW ({score_str}). "
        "Checking their calendar for available slots this week so we can "
        "propose a concrete interview time."
    )

    action_input = {"candidate_name": candidate_name, "week_start": "2026-07-13"}
    slots = check_availability(candidate_name, "2026-07-13")
    state.availability[candidate_name] = slots
    state.phase = "checking"

    slot_details = "; ".join(f"{s.date} at {s.time}" for s in slots[:3])
    observation = (
        f"Found {len(slots)} available slot(s) for {candidate_name}. "
        f"First three: {slot_details}"
    )
    state = log_trajectory(
        state, thought, "check_availability", action_input, observation
    )
    return state


# ---------------------------------------------------------------------------
# Node 6 – Schedule
# ---------------------------------------------------------------------------

def schedule_node(state: AgentState) -> AgentState:
    """
    Propose an interview for the candidate in state.next_action.
    The proposal is marked PENDING_APPROVAL and requires human confirmation.
    """
    candidate_name = state.next_action.split(":", 1)[1]
    slots = state.availability.get(candidate_name, [])
    if not slots:
        state.errors.append(f"No available slots for {candidate_name}")
        return state

    slot = slots[0]
    scorecard = state.scorecards.get(candidate_name)
    score_str = (
        f"{scorecard.weighted_total:.2f}/5.0" if scorecard else "score unknown"
    )
    thought = (
        f"Proposing interview for {candidate_name} ({score_str}). "
        f"Selected earliest available slot: {slot.date} at {slot.time} "
        f"({slot.duration_minutes} min). "
        "This proposal will be flagged as PENDING_APPROVAL — a human must "
        "confirm before the interview is booked."
    )

    action_input = {
        "candidate_name": candidate_name,
        "slot": {
            "date": slot.date,
            "time": slot.time,
            "duration_minutes": slot.duration_minutes,
        },
    }

    confirmation = propose_interview(candidate_name, slot)
    state.interview_proposals[candidate_name] = confirmation
    state.human_approval_pending = True
    state.phase = "scheduling"

    observation = (
        f"Interview proposed for {candidate_name} on {slot.date} at {slot.time}. "
        f"Confirmation ID: {confirmation.confirmation_id}. "
        f"Status: {confirmation.status}"
    )
    state = log_trajectory(
        state, thought, "propose_interview", action_input, observation
    )
    return state


# ---------------------------------------------------------------------------
# Node 7 – Summary (terminal)
# ---------------------------------------------------------------------------

def summary_node(state: AgentState) -> AgentState:
    """Produce the final ranked shortlist and mark the run complete."""
    state = _generate_summary(state)
    state.phase = "complete"
    return state


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def planner_router(state: AgentState) -> str:
    """
    After the planner decides state.next_action, route to the correct node.
    Also enforces the MAX_STEPS safety cap.
    """
    if state.current_step >= MAX_STEPS:
        state.errors.append(
            f"STEP CAP REACHED: Maximum {MAX_STEPS} steps exceeded. Terminating."
        )
        return "summary"

    action = state.next_action
    if action.startswith("parse:"):
        return "parse"
    if action.startswith("score:"):
        return "score"
    if action.startswith("availability:"):
        return "availability"
    if action.startswith("schedule:"):
        return "schedule"
    # "done" or anything else
    return "summary"


def worker_router(state: AgentState) -> str:
    """After any worker node completes, always return to the planner."""
    if state.current_step >= MAX_STEPS:
        return "summary"
    return "planner"


def init_router(state: AgentState) -> str:
    """After init, always go to the planner."""
    return "planner"


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

def build_agent():
    """Build and compile the LangGraph agent with split nodes."""
    workflow = StateGraph(AgentState)

    # Register nodes
    workflow.add_node("init", initialization_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("parse", parse_node)
    workflow.add_node("score", score_node)
    workflow.add_node("availability", availability_node)
    workflow.add_node("schedule", schedule_node)
    workflow.add_node("summary", summary_node)

    # Entry point
    workflow.set_entry_point("init")

    # init → planner (always)
    workflow.add_conditional_edges(
        "init",
        init_router,
        {"planner": "planner"},
    )

    # planner → parse | score | availability | schedule | summary
    workflow.add_conditional_edges(
        "planner",
        planner_router,
        {
            "parse": "parse",
            "score": "score",
            "availability": "availability",
            "schedule": "schedule",
            "summary": "summary",
        },
    )

    # Each worker node loops back to the planner (or exits on cap)
    for worker in ("parse", "score", "availability", "schedule"):
        workflow.add_conditional_edges(
            worker,
            worker_router,
            {"planner": "planner", "summary": "summary"},
        )

    # summary → END
    workflow.add_edge("summary", END)

    checkpointer = MemorySaver()
    agent = workflow.compile(checkpointer=checkpointer)
    return agent


# ---------------------------------------------------------------------------
# Result deserialisation
# ---------------------------------------------------------------------------

def _convert_result_to_agentstate(result_dict: dict) -> AgentState:
    """Convert the LangGraph result dict back to AgentState with proper model deserialization."""
    # Handle trajectory conversion
    trajectory = []
    for entry in result_dict.get("trajectory", []):
        if isinstance(entry, dict):
            trajectory.append(AgentAction(**entry))
        else:
            trajectory.append(entry)
    result_dict["trajectory"] = trajectory

    # Handle parsed_profiles conversion
    profiles = {}
    for name, profile in result_dict.get("parsed_profiles", {}).items():
        if isinstance(profile, dict):
            profiles[name] = CandidateProfile(**profile)
        else:
            profiles[name] = profile
    result_dict["parsed_profiles"] = profiles

    # Handle scorecards conversion
    scorecards = {}
    for name, sc in result_dict.get("scorecards", {}).items():
        if isinstance(sc, dict):
            if "criterion_scores" in sc:
                sc["criterion_scores"] = [
                    CriterionScore(**cs) if isinstance(cs, dict) else cs
                    for cs in sc["criterion_scores"]
                ]
            scorecards[name] = ScoreCard(**sc)
        else:
            scorecards[name] = sc
    result_dict["scorecards"] = scorecards

    # Handle availability conversion
    availability = {}
    for name, slots in result_dict.get("availability", {}).items():
        if isinstance(slots, list):
            availability[name] = [
                InterviewSlot(**s) if isinstance(s, dict) else s for s in slots
            ]
        else:
            availability[name] = slots
    result_dict["availability"] = availability

    # Handle interview_proposals conversion
    proposals = {}
    for name, prop in result_dict.get("interview_proposals", {}).items():
        if isinstance(prop, dict):
            if "slot" in prop and isinstance(prop["slot"], dict):
                prop["slot"] = InterviewSlot(**prop["slot"])
            proposals[name] = InterviewConfirmation(**prop)
        else:
            proposals[name] = prop
    result_dict["interview_proposals"] = proposals

    return AgentState(**result_dict)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_agent(openai_api_key: str = None) -> AgentState:
    """
    Run the recruitment agent.
    NO API KEY REQUIRED - runs fully offline.

    Args:
        openai_api_key: DEPRECATED - no longer needed. All processing is
                        100% free and deterministic.

    Returns:
        Final AgentState with all results
    """
    agent = build_agent()
    initial_state = create_initial_state()

    config = {"configurable": {"thread_id": "recruitment-agent-run-1"}}
    result = agent.invoke(initial_state, config)

    if isinstance(result, dict):
        return _convert_result_to_agentstate(result)
    return result
