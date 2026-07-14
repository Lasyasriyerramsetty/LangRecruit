"""
Pydantic schemas for the Recruitment Agent.
Defines all data models used throughout the system.
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from enum import Enum


class CandidateProfile(BaseModel):
    """Structured profile extracted from a resume."""
    name: str = Field(description="Full name of the candidate")
    email: Optional[str] = Field(default=None, description="Email address")
    skills: List[str] = Field(default_factory=list, description="List of technical and soft skills")
    years_of_experience: float = Field(default=0.0, description="Total years of professional experience")
    education: List[str] = Field(default_factory=list, description="List of educational qualifications")
    projects: List[str] = Field(default_factory=list, description="List of relevant projects with brief descriptions")
    certifications: List[str] = Field(default_factory=list, description="Relevant certifications")
    raw_text_snippet: str = Field(default="", description="Key snippet from resume for evidence tracking")


class CriterionScore(BaseModel):
    """Score for a single criterion with evidence."""
    criterion: str = Field(description="Name of the scoring criterion")
    weight: float = Field(description="Weight of this criterion (0-1)")
    score: int = Field(description="Score on 0-5 scale")
    evidence: str = Field(description="Specific line/resume evidence justifying the score")
    max_score: int = Field(default=5, description="Maximum possible score")


class ScoreCard(BaseModel):
    """Complete scorecard for a candidate."""
    candidate_name: str = Field(description="Name of the candidate")
    criterion_scores: List[CriterionScore] = Field(default_factory=list, description="Scores per criterion")
    weighted_total: float = Field(default=0.0, description="Weighted total score (0-5)")
    justification: str = Field(default="", description="Overall justification citing resume evidence")
    recommendation: str = Field(default="NOT A FIT", description="INTERVIEW / HOLD / NOT A FIT")


class InterviewSlot(BaseModel):
    """Available interview time slot."""
    date: str = Field(description="Date of the slot")
    time: str = Field(description="Time of the slot")
    duration_minutes: int = Field(default=45, description="Duration in minutes")
    slot_id: str = Field(description="Unique identifier for the slot")


class InterviewConfirmation(BaseModel):
    """Confirmation of an interview booking."""
    candidate_name: str = Field(description="Name of the candidate")
    slot: InterviewSlot = Field(description="The booked slot")
    confirmation_id: str = Field(description="Unique confirmation ID")
    status: str = Field(default="PENDING_APPROVAL", description="Status of the booking")


class AgentAction(BaseModel):
    """Record of a single agent action for the trajectory."""
    step_number: int = Field(description="Step number in the trajectory")
    thought: str = Field(description="What the agent decided to do")
    action: str = Field(description="Which tool was called")
    action_input: Dict[str, Any] = Field(default_factory=dict, description="Arguments to the tool")
    observation: str = Field(description="What the tool returned")
    timestamp: str = Field(description="When this step occurred")


class AgentState(BaseModel):
    """State carried through the LangGraph agent."""
    job_description: str = Field(description="The job description text")
    rubric: Dict[str, Any] = Field(description="Scoring rubric with criteria and weights")
    candidates: List[str] = Field(description="List of raw resume texts")
    candidate_names: List[str] = Field(default_factory=list, description="Names of candidates")
    parsed_profiles: Dict[str, CandidateProfile] = Field(
        default_factory=dict, description="Parsed profiles keyed by candidate name"
    )
    scorecards: Dict[str, ScoreCard] = Field(
        default_factory=dict, description="Scorecards keyed by candidate name"
    )
    shortlist: List[Dict[str, Any]] = Field(
        default_factory=list, description="Ranked shortlist with recommendations"
    )
    availability: Dict[str, List[InterviewSlot]] = Field(
        default_factory=dict, description="Available slots per candidate"
    )
    interview_proposals: Dict[str, InterviewConfirmation] = Field(
        default_factory=dict, description="Proposed interviews pending approval"
    )
    trajectory: List[AgentAction] = Field(
        default_factory=list, description="Full reasoning trace"
    )
    current_step: int = Field(default=0, description="Current step in the trajectory")
    next_candidate_index: int = Field(default=0, description="Index of next candidate to process")
    phase: str = Field(default="init", description="Current phase: init/parsing/scoring/checking/scheduling/complete")
    next_action: str = Field(default="", description="Next action chosen by the planner node")
    injection_detected: bool = Field(default=False, description="Whether prompt injection was detected")
    fairness_verified: bool = Field(default=False, description="Whether fairness check passed")
    human_approval_pending: bool = Field(default=False, description="Whether human approval is needed")
    errors: List[str] = Field(default_factory=list, description="Any errors encountered")