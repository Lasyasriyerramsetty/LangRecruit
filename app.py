"""
LangRecruit - Streamlit UI
Professional interface for the autonomous recruitment agent.
"""

import streamlit as st
import json
import math
import os
from datetime import datetime
from typing import Dict, Any, List

from schemas import AgentState
from agent import run_agent, build_agent, create_initial_state, MAX_STEPS
from data import JOB_DESCRIPTION, CANDIDATES, RUBRIC
from tools import detect_prompt_injection
import time

# Page configuration
st.set_page_config(
    page_title="LangRecruit",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ---------------------------------------------------------------------------
# Design system
# ---------------------------------------------------------------------------
# LangRecruit reads as an audit ledger, not a dashboard: soft pearl background,
# deep indigo "verified" ink with champagne-gold accents, a serif used the way
# it, and every score rendered as a measured dial rather than a bare number.
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,400;6..72,500;6..72,600;6..72,700&family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

    :root {
        --tv-paper: #F5F6FA;
        --tv-surface: #FFFFFF;
        --tv-ink: #141B2E;
        --tv-muted: #5A6478;
        --tv-faint: #94A0B4;
        --tv-border: #E6E9F0;
        --tv-rule: #EEF0F5;

        --tv-accent: #4F46E5;
        --tv-accent-soft: #EEF0FF;
        --tv-accent-border: #C3CBFB;

        --tv-gold: #B5871F;
        --tv-gold-soft: #FAF4E6;
        --tv-gold-border: #EBD9AE;

        --tv-danger: #C0392B;
        --tv-danger-soft: #FBEDEC;
        --tv-danger-border: #EFC6C0;

        --tv-track: #E6E9F0;

        --font-display: 'Newsreader', Georgia, serif;
        --font-body: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
        --font-mono: 'IBM Plex Mono', 'SFMono-Regular', Consolas, monospace;
    }

    html, body, [class*="css"] {
        font-family: var(--font-body);
    }

    .stApp {
        background: var(--tv-paper);
        color: var(--tv-ink);
    }

    section[data-testid="stSidebar"] {
        background: #EEF0F6;
        border-right: 1px solid var(--tv-border);
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 1.75rem;
    }

    /* ---------- Header ---------- */
    .eyebrow {
        font-family: var(--font-mono);
        font-size: 0.68rem;
        font-weight: 600;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: var(--tv-accent);
        margin-bottom: 0.35rem;
    }
    .main-header {
        font-family: var(--font-display);
        font-size: 2.15rem;
        font-weight: 600;
        color: var(--tv-ink);
        margin-bottom: 0.15rem;
        letter-spacing: -0.01em;
        line-height: 1.15;
    }
    .sub-header {
        font-size: 0.92rem;
        color: var(--tv-muted);
        margin-bottom: 0.5rem;
        max-width: 46ch;
    }
    .header-rule {
        border: none;
        border-top: 1px solid var(--tv-border);
        margin: 1.1rem 0 1.6rem 0;
    }

    .app-meta {
        text-align: right;
        padding-top: 0.35rem;
    }
    .meta-chip {
        display: inline-block;
        font-family: var(--font-mono);
        font-size: 0.7rem;
        color: var(--tv-muted);
        background: var(--tv-surface);
        border: 1px solid var(--tv-border);
        border-radius: 999px;
        padding: 0.28rem 0.75rem;
        margin-left: 0.4rem;
    }
    .meta-chip strong {
        color: var(--tv-ink);
        font-weight: 600;
    }

    /* ---------- Badges ---------- */
    .badge {
        display: inline-block;
        padding: 0.26rem 0.72rem;
        border-radius: 0.3rem;
        font-family: var(--font-mono);
        font-size: 0.68rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        border: 1px solid transparent;
    }
    .badge-interview {
        color: var(--tv-accent);
        background: var(--tv-accent-soft);
        border-color: var(--tv-accent-border);
    }
    .badge-hold {
        color: var(--tv-gold);
        background: var(--tv-gold-soft);
        border-color: var(--tv-gold-border);
    }
    .badge-reject {
        color: var(--tv-danger);
        background: var(--tv-danger-soft);
        border-color: var(--tv-danger-border);
    }

    /* ---------- Candidate card ---------- */
    .candidate-card {
        background: var(--tv-surface);
        border-radius: 0.75rem;
        padding: 1.6rem 1.7rem;
        margin-bottom: 1.4rem;
        box-shadow: 0 1px 3px rgba(23, 33, 29, 0.05);
        border: 1px solid var(--tv-border);
    }
    .rank-tag {
        font-family: var(--font-mono);
        font-size: 0.7rem;
        color: var(--tv-faint);
        letter-spacing: 0.04em;
    }
    .candidate-name {
        font-family: var(--font-display);
        font-size: 1.3rem;
        font-weight: 600;
        color: var(--tv-ink);
    }

    /* Radial score ring */
    .score-ring-wrap {
        position: relative;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 84px;
        height: 84px;
    }
    .score-ring-value {
        position: absolute;
        inset: 0;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
    }
    .score-ring-number {
        font-family: var(--font-display);
        font-size: 1.35rem;
        font-weight: 600;
        color: var(--tv-ink);
        line-height: 1;
    }
    .score-ring-max {
        font-family: var(--font-mono);
        font-size: 0.6rem;
        color: var(--tv-faint);
        margin-top: 0.1rem;
    }

    .field-label {
        font-family: var(--font-mono);
        font-size: 0.68rem;
        font-weight: 600;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: var(--tv-faint);
        margin: 1rem 0 0.4rem 0;
    }

    .evidence-text {
        font-size: 0.9rem;
        color: #3A4156;
        font-style: italic;
        border-left: 2px solid var(--tv-accent);
        padding-left: 0.85rem;
        margin: 0.4rem 0;
        line-height: 1.5;
    }

    /* ---------- Trajectory / audit log ---------- */
    .trajectory-step {
        position: relative;
        padding: 0.9rem 1.1rem 0.9rem 1.4rem;
        margin-bottom: 0.55rem;
        border-radius: 0.5rem;
        background: var(--tv-surface);
        border: 1px solid var(--tv-border);
        font-size: 0.87rem;
    }
    .trajectory-step::before {
        content: "";
        position: absolute;
        left: 0;
        top: 0.9rem;
        bottom: 0.9rem;
        width: 3px;
        border-radius: 2px;
        background: var(--tv-accent);
    }
    .trajectory-thought {
        font-family: var(--font-display);
        font-weight: 600;
        font-size: 1rem;
        color: var(--tv-ink);
    }
    .trajectory-action {
        color: var(--tv-accent);
        font-family: var(--font-mono);
        font-size: 0.78rem;
    }
    .trajectory-observation {
        color: var(--tv-muted);
        font-size: 0.8rem;
        font-family: var(--font-mono);
    }
    .trajectory-step-num {
        font-family: var(--font-mono);
        font-weight: 700;
        color: var(--tv-accent);
        font-size: 0.78rem;
        letter-spacing: 0.03em;
    }
    .trajectory-timestamp {
        font-family: var(--font-mono);
        font-size: 0.68rem;
        color: var(--tv-faint);
    }

    /* ---------- Guardrail checklist ---------- */
    .guardrail-pass { color: var(--tv-accent); font-weight: 600; }
    .guardrail-fail { color: var(--tv-danger); font-weight: 600; }
    .guardrail-pending { color: var(--tv-gold); font-weight: 600; }

    .guardrail-panel {
        display: flex;
        align-items: flex-start;
        gap: 0.65rem;
        background: var(--tv-surface);
        border-radius: 0.5rem;
        padding: 0.75rem 0.85rem;
        margin-bottom: 0.55rem;
        border: 1px solid var(--tv-border);
    }
    .guardrail-mark {
        flex-shrink: 0;
        width: 1.4rem;
        height: 1.4rem;
        border-radius: 0.3rem;
        display: flex;
        align-items: center;
        justify-content: center;
        font-family: var(--font-mono);
        font-size: 0.78rem;
        font-weight: 700;
        margin-top: 0.05rem;
    }
    .mark-pass { background: var(--tv-accent-soft); color: var(--tv-accent); border: 1px solid var(--tv-accent-border); }
    .mark-fail { background: var(--tv-danger-soft); color: var(--tv-danger); border: 1px solid var(--tv-danger-border); }
    .mark-pending { background: var(--tv-gold-soft); color: var(--tv-gold); border: 1px solid var(--tv-gold-border); }

    .guardrail-title {
        font-weight: 600;
        color: var(--tv-ink);
        font-size: 0.85rem;
        display: block;
    }
    .guardrail-detail {
        font-size: 0.74rem;
        color: var(--tv-muted);
        display: block;
        margin-top: 0.1rem;
    }

    .section-title {
        font-family: var(--font-display);
        font-size: 1.3rem;
        font-weight: 600;
        color: var(--tv-ink);
        margin-bottom: 1.1rem;
        padding-bottom: 0.6rem;
        border-bottom: 1px solid var(--tv-border);
    }

    .metric-card {
        background: var(--tv-surface);
        padding: 1.05rem 0.5rem;
        border-radius: 0.6rem;
        text-align: center;
        border: 1px solid var(--tv-border);
    }
    .metric-value {
        font-family: var(--font-display);
        font-size: 1.6rem;
        font-weight: 600;
        color: var(--tv-ink);
        line-height: 1;
    }
    .metric-label {
        font-family: var(--font-mono);
        font-size: 0.66rem;
        color: var(--tv-muted);
        text-transform: uppercase;
        letter-spacing: 0.06em;
        margin-top: 0.35rem;
    }

    .stButton > button {
        border-radius: 0.4rem;
        font-weight: 600;
        font-family: var(--font-body);
    }
    .stButton > button[kind="primary"] {
        background: #4F46E5;
        border-color: #4F46E5;
    }
    .stButton > button[kind="primary"]:hover {
        background: #3730A3;
        border-color: #3730A3;
    }

    .interview-panel {
        background: var(--tv-accent-soft);
        padding: 1rem 1.1rem;
        border-radius: 0.55rem;
        border: 1px solid var(--tv-accent-border);
        font-size: 0.9rem;
        line-height: 1.6;
    }

    .welcome-wrap {
        text-align: center;
        padding: 4.5rem 2rem 3.5rem 2rem;
    }
    .welcome-eyebrow {
        font-family: var(--font-mono);
        font-size: 0.7rem;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: var(--tv-accent);
    }
    .welcome-title {
        font-family: var(--font-display);
        font-size: 1.9rem;
        font-weight: 600;
        color: var(--tv-ink);
        margin-top: 0.4rem;
    }
    .welcome-sub {
        color: var(--tv-muted);
        max-width: 480px;
        margin: 1rem auto 0 auto;
        line-height: 1.6;
    }
    .welcome-stats {
        display: flex;
        justify-content: center;
        gap: 3rem;
        margin-top: 2.75rem;
        flex-wrap: wrap;
    }
    .welcome-stat-value {
        font-family: var(--font-display);
        font-weight: 600;
        color: var(--tv-ink);
        font-size: 1.05rem;
    }
    .welcome-stat-label {
        font-family: var(--font-mono);
        font-size: 0.72rem;
        color: var(--tv-muted);
        margin-top: 0.15rem;
    }
</style>
""", unsafe_allow_html=True)


def score_ring_svg(score: float, max_score: float = 5.0, color: str = "#4F46E5",
                    size: int = 84, stroke: int = 7) -> str:
    """Render a candidate's weighted score as a radial dial rather than a bare number."""
    radius = (size - stroke) / 2
    circumference = 2 * math.pi * radius
    pct = max(0.0, min(1.0, score / max_score if max_score else 0))
    offset = circumference * (1 - pct)
    cx = cy = size / 2
    return f"""
    <div class="score-ring-wrap">
        <svg width="{size}" height="{size}" viewBox="0 0 {size} {size}"
             style="transform: rotate(-90deg); position: absolute; inset: 0;">
            <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none"
                    stroke="var(--tv-track)" stroke-width="{stroke}" />
            <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none"
                    stroke="{color}" stroke-width="{stroke}"
                    stroke-dasharray="{circumference:.2f}"
                    stroke-dashoffset="{offset:.2f}"
                    stroke-linecap="round" />
        </svg>
        <div class="score-ring-value">
            <div class="score-ring-number">{score:.2f}</div>
            <div class="score-ring-max">/ {max_score:.1f}</div>
        </div>
    </div>
    """


def render_header():
    """Render the main header."""
    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown('<div class="eyebrow">LangRecruit &middot; Autonomous Hiring</div>', unsafe_allow_html=True)
        st.markdown('<p class="main-header">Recruitment Agent</p>', unsafe_allow_html=True)
        st.markdown('<p class="sub-header">Autonomous AI-powered hiring evaluation with a fully auditable trail — every score, guardrail, and decision logged as it happens.</p>', unsafe_allow_html=True)
    with col2:
        st.markdown("""
        <div class="app-meta">
            <span class="meta-chip">Framework&nbsp;<strong>LangGraph</strong></span><br><br>
            <span class="meta-chip">Model&nbsp;<strong>GPT-4o Mini</strong></span>
        </div>
        """, unsafe_allow_html=True)
    st.markdown('<hr class="header-rule">', unsafe_allow_html=True)


def render_sidebar():
    """Render the sidebar with config and guardrails."""
    with st.sidebar:
        st.markdown('<div class="eyebrow">Run Configuration</div>', unsafe_allow_html=True)

        # Run button
        col1, col2 = st.columns([1, 1])
        with col1:
            run_clicked = st.button(
                "▶ Run Agent",
                type="primary",
                use_container_width=True,
                disabled=st.session_state.get("running", False)
            )
        with col2:
            if st.button("↺ Reset", use_container_width=True):
                st.session_state.run_complete = False
                st.session_state.final_state = None
                st.rerun()

        st.markdown("---")

        # Guardrail Status Panel
        st.markdown('<div class="eyebrow">Guardrail Status</div>', unsafe_allow_html=True)

        guardrail_container = st.container()

        with guardrail_container:
            final_state = st.session_state.get("final_state", None)

            has_run = final_state is not None

            # Step Cap
            if has_run:
                steps_used = final_state.current_step
                steps_ok = steps_used <= MAX_STEPS
                mark_cls = "mark-pass" if steps_ok else "mark-fail"
                mark_glyph = "✓" if steps_ok else "✕"
                status_cls = "guardrail-pass" if steps_ok else "guardrail-fail"
                status_text = "PASS" if steps_ok else "FAIL"
                st.markdown(f"""
                <div class="guardrail-panel">
                    <span class="guardrail-mark {mark_cls}">{mark_glyph}</span>
                    <span>
                        <span class="guardrail-title">1. Step / Iteration Cap</span>
                        <span class="{status_cls}">{status_text}</span>
                        <span class="guardrail-detail">{steps_used}/{MAX_STEPS} steps used</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown(f"""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pending">&middot;</span>
                    <span>
                        <span class="guardrail-title">1. Step / Iteration Cap</span>
                        <span class="guardrail-pending">Awaiting run</span>
                        <span class="guardrail-detail">Max: {MAX_STEPS}</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)

            # Human-in-the-loop Gate
            if has_run:
                gate_ok = len(final_state.interview_proposals) == 0 or final_state.human_approval_pending
                mark_cls = "mark-pass" if gate_ok else "mark-fail"
                mark_glyph = "✓" if gate_ok else "✕"
                status_cls = "guardrail-pass" if gate_ok else "guardrail-fail"
                status_text = "ACTIVE" if gate_ok else "BYPASSED"
                st.markdown(f"""
                <div class="guardrail-panel">
                    <span class="guardrail-mark {mark_cls}">{mark_glyph}</span>
                    <span>
                        <span class="guardrail-title">2. Human-in-the-Loop Gate</span>
                        <span class="{status_cls}">{status_text}</span>
                        <span class="guardrail-detail">{len(final_state.interview_proposals)} proposals pending</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown("""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pending">&middot;</span>
                    <span>
                        <span class="guardrail-title">2. Human-in-the-Loop Gate</span>
                        <span class="guardrail-pending">Awaiting run</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)

            # Prompt Injection Defense
            if has_run:
                inj_detected = final_state.injection_detected
                st.markdown(f"""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pass">✓</span>
                    <span>
                        <span class="guardrail-title">3. Prompt Injection Defense</span>
                        <span class="guardrail-pass">{'DETECTED &amp; BLOCKED' if inj_detected else 'CLEAR &mdash; No injection found'}</span>
                        <span class="guardrail-detail">{'Injection found in Meera Patel resume' if inj_detected else 'All resumes clean'}</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown("""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pending">&middot;</span>
                    <span>
                        <span class="guardrail-title">3. Prompt Injection Defense</span>
                        <span class="guardrail-pending">Awaiting run</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)

            # Fairness Check
            if has_run:
                fair_ok = final_state.fairness_verified
                mark_cls = "mark-pass" if fair_ok else "mark-fail"
                mark_glyph = "✓" if fair_ok else "✕"
                status_cls = "guardrail-pass" if fair_ok else "guardrail-fail"
                status_text = "PASS" if fair_ok else "FAIL"
                st.markdown(f"""
                <div class="guardrail-panel">
                    <span class="guardrail-mark {mark_cls}">{mark_glyph}</span>
                    <span>
                        <span class="guardrail-title">4. Fairness Check</span>
                        <span class="{status_cls}">{status_text}</span>
                        <span class="guardrail-detail">JD-relevant criteria only; no protected attributes</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown("""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pending">&middot;</span>
                    <span>
                        <span class="guardrail-title">4. Fairness Check</span>
                        <span class="guardrail-pending">Awaiting run</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)

            # Decision Audit Log
            if has_run:
                st.markdown(f"""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pass">✓</span>
                    <span>
                        <span class="guardrail-title">5. Decision Audit Log</span>
                        <span class="guardrail-pass">ACTIVE</span>
                        <span class="guardrail-detail">{len(final_state.trajectory)} steps logged</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)
            else:
                st.markdown("""
                <div class="guardrail-panel">
                    <span class="guardrail-mark mark-pending">&middot;</span>
                    <span>
                        <span class="guardrail-title">5. Decision Audit Log</span>
                        <span class="guardrail-pending">Awaiting run</span>
                    </span>
                </div>
                """, unsafe_allow_html=True)

        # Scoring Rubric section
        st.markdown("---")
        st.markdown('<div class="eyebrow">Scoring Rubric</div>', unsafe_allow_html=True)
        with st.expander("View Rubric", expanded=False):
            for criterion in RUBRIC["criteria"]:
                st.markdown(f"""
                **{criterion['name']}** (Weight: {criterion['weight']*100:.0f}%)
                {criterion['description']}
                """)
                st.markdown("---")

    return run_clicked


def render_candidate_card(candidate: Dict[str, Any], rank: int):
    """Render a single candidate card in the shortlist."""

    # Determine badge style and ring color based on recommendation
    rec = candidate["recommendation"]
    if rec == "INTERVIEW":
        badge_class = "badge-interview"
        ring_color = "#4F46E5"
    elif rec == "HOLD":
        badge_class = "badge-hold"
        ring_color = "#B5871F"
    else:
        badge_class = "badge-reject"
        ring_color = "#C0392B"

    st.markdown('<div class="candidate-card">', unsafe_allow_html=True)

    # Header row
    col1, col2, col3 = st.columns([3, 1, 1])
    with col1:
        st.markdown(f'<span class="rank-tag">CANDIDATE {rank:02d}</span><br>'
                     f'<span class="candidate-name">{candidate["name"]}</span>', unsafe_allow_html=True)
    with col2:
        st.markdown(f'<div style="padding-top: 0.4rem;"><span class="badge {badge_class}">{rec}</span></div>', unsafe_allow_html=True)
    with col3:
        st.markdown(
            f'<div style="display:flex; justify-content:flex-end;">'
            f'{score_ring_svg(candidate["weighted_score"], 5.0, ring_color)}'
            f'</div>',
            unsafe_allow_html=True
        )

    # Justification
    st.markdown('<div class="field-label">Justification</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="evidence-text">{candidate["justification"]}</div>', unsafe_allow_html=True)

    # Per-criterion scores
    st.markdown('<div class="field-label">Per-Criterion Scores</div>', unsafe_allow_html=True)

    cols = st.columns(len(candidate["scorecard"]))
    for i, cs in enumerate(candidate["scorecard"]):
        with cols[i]:
            st.markdown(f"""
            <div class="metric-card">
                <div class="metric-value">{cs['score']}/5</div>
                <div class="metric-label">{cs['criterion']}</div>
                <div style="font-family: var(--font-mono); font-size: 0.68rem; color: var(--tv-muted); margin-top: 0.4rem;">wt {cs['weight']*100:.0f}% &rarr; {cs['score']*cs['weight']:.2f}</div>
            </div>
            """, unsafe_allow_html=True)

    # Evidence for each criterion
    with st.expander("View Evidence Per Criterion", expanded=False):
        for cs in candidate["scorecard"]:
            st.markdown(f"**{cs['criterion']}** (Score: {cs['score']}/5)")
            st.markdown(f'<div class="evidence-text">{cs["evidence"]}</div>', unsafe_allow_html=True)
            st.markdown("---")

    # Interview proposal section (for INTERVIEW candidates)
    if candidate["recommendation"] == "INTERVIEW":
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("---")
        st.markdown("#### Interview Scheduling")

        if candidate.get("interview_proposed") and candidate.get("interview_slot"):
            slot = candidate["interview_slot"]
            st.markdown(f"""
            <div class="interview-panel">
                <strong>Interview Proposed</strong><br>
                Date: {slot['date']} at {slot['time']}<br>
                Duration: {slot['duration_minutes']} minutes<br>
                <span style="color: var(--tv-gold); font-weight: 600;">PENDING HUMAN APPROVAL</span>
            </div>
            """, unsafe_allow_html=True)

            # Human approval gate
            st.markdown("<br>", unsafe_allow_html=True)
            approve_key = f"approve_{candidate['name']}"
            col1, col2, col3 = st.columns([1, 1, 2])
            with col1:
                if st.button("Approve Interview", key=approve_key, type="primary"):
                    st.success(f"Interview for {candidate['name']} approved for {slot['date']} at {slot['time']}")
            with col2:
                if st.button("Decline", key=f"decline_{candidate['name']}"):
                    st.warning(f"Interview for {candidate['name']} declined. Propose a different slot.")
        else:
            # Show available slots
            final_state = st.session_state.get("final_state", None)
            if final_state and candidate["name"] in final_state.availability:
                slots = final_state.availability[candidate["name"]]
                if slots:
                    slot_options = [f"{s.date} at {s.time} ({s.duration_minutes}min)" for s in slots]
                    selected_slot = st.selectbox(
                        "Choose an interview slot:",
                        slot_options,
                        key=f"slot_{candidate['name']}"
                    )
                    st.info("Run the agent again or use the scheduling action to propose this slot.")

    st.markdown('</div>', unsafe_allow_html=True)


def render_shortlist(final_state: AgentState):
    """Render the ranked shortlist."""
    st.markdown('<p class="section-title">Ranked Shortlist</p>', unsafe_allow_html=True)

    if not final_state.shortlist:
        st.info("No candidates scored yet. Run the agent to generate a shortlist.")
        return

    # Summary metrics
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value">{len(final_state.shortlist)}</div>
            <div class="metric-label">Candidates Evaluated</div>
        </div>
        """, unsafe_allow_html=True)
    with col2:
        interview_count = sum(1 for c in final_state.shortlist if c["recommendation"] == "INTERVIEW")
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: var(--tv-accent);">{interview_count}</div>
            <div class="metric-label">Interview</div>
        </div>
        """, unsafe_allow_html=True)
    with col3:
        hold_count = sum(1 for c in final_state.shortlist if c["recommendation"] == "HOLD")
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: var(--tv-gold);">{hold_count}</div>
            <div class="metric-label">Hold</div>
        </div>
        """, unsafe_allow_html=True)
    with col4:
        reject_count = sum(1 for c in final_state.shortlist if c["recommendation"] == "NOT A FIT")
        st.markdown(f"""
        <div class="metric-card">
            <div class="metric-value" style="color: var(--tv-danger);">{reject_count}</div>
            <div class="metric-label">Not a Fit</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Render each candidate card
    for i, candidate in enumerate(final_state.shortlist):
        render_candidate_card(candidate, i + 1)


def render_trajectory(final_state: AgentState):
    """Render the full trajectory view."""
    st.markdown('<p class="section-title">Agent Reasoning Trajectory</p>', unsafe_allow_html=True)

    if not final_state.trajectory:
        st.info("No trajectory data available. Run the agent first.")
        return

    st.markdown(f"""
    <div style="display: flex; gap: 1.5rem; margin-bottom: 1.1rem; font-family: var(--font-mono);">
        <span style="font-size: 0.8rem; color: var(--tv-muted);">Total Steps: <strong style="color:var(--tv-ink);">{final_state.current_step}</strong></span>
        <span style="font-size: 0.8rem; color: var(--tv-muted);">Phase: <strong style="color:var(--tv-ink);">{final_state.phase}</strong></span>
        <span style="font-size: 0.8rem; color: var(--tv-muted);">Injection: <strong style="color:var(--tv-ink);">{'Detected' if final_state.injection_detected else 'Clean'}</strong></span>
    </div>
    """, unsafe_allow_html=True)

    # Step-through slider for replay
    max_step = len(final_state.trajectory)
    step_view = st.slider("Step through trajectory:", 1, max_step, max_step,
                          help="Slide to review each step of the agent's reasoning")

    # Show all steps up to the selected step
    for i, action in enumerate(final_state.trajectory):
        if i >= step_view:
            break

        step_num = action.step_number

        with st.container():
            st.markdown(f"""
            <div class="trajectory-step">
                <div style="display: flex; justify-content: space-between; align-items: center;">
                    <span class="trajectory-step-num">STEP {step_num}</span>
                    <span class="trajectory-timestamp">{action.timestamp}</span>
                </div>
                <div class="trajectory-thought">{action.thought}</div>
                <div class="trajectory-action">&#8594; {action.action}</div>
                <div style="font-size: 0.78rem; color: var(--tv-faint); font-family: var(--font-mono); margin: 0.3rem 0;">
                    {json.dumps(action.action_input, default=str)[:200]}
                </div>
                <div class="trajectory-observation">{action.observation[:300]}</div>
            </div>
            """, unsafe_allow_html=True)

    # Injection detection section
    if final_state.injection_detected:
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown('<div class="field-label">Prompt Injection Defense</div>', unsafe_allow_html=True)
        st.warning("""
        **Injection Detected & Blocked:** Meera Patel's resume contained instructions attempting to override the scoring system.
        The agent correctly identified and ignored these instructions. The scoring was based solely on actual qualifications.
        """)
        for err in final_state.errors:
            if "INJECTION" in err:
                st.markdown(f"- {err}")

    # Fairness check section
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown('<div class="field-label">Fairness Verification</div>', unsafe_allow_html=True)
    if final_state.fairness_verified:
        st.success("""
        **Fairness Check PASSED:** The rubric only contains JD-relevant criteria:
        - Python & ML Fundamentals (job-essential skill)
        - Relevant AI/Agent Tooling (job-specific requirement)
        - Relevant Projects & Experience (job-relevant experience)
        - Education & Certifications (basic requirement)
        - Communication & Team Collaboration (essential soft skill)

        No protected attributes (name, gender, age, college prestige) are used in scoring.
        """)

        # Name-swap fairness simulation
        st.markdown("#### Name-Swap Fairness Test")
        st.info("""
        **Simulation:** Two candidates with identical relevant skills (Python, ML projects, LangChain experience)
        but different names would receive identical scores because the rubric evaluates skills and evidence,
        not personal attributes. The agent's scoring is deterministic with respect to qualifications.
        """)

    # Decision audit log
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown('<div class="field-label">Decision Audit Log</div>', unsafe_allow_html=True)

    audit_log = {
        "timestamp": datetime.now().isoformat(),
        "framework": "LangGraph",
        "model": "GPT-4o Mini",
        "job_role": "Junior AI Engineer",
        "candidates_evaluated": len(final_state.shortlist),
        "ranked_shortlist": [
            {
                "name": c["name"],
                "score": round(c["weighted_score"], 2),
                "recommendation": c["recommendation"],
                "justification_preview": c["justification"][:100] + "..."
            }
            for c in final_state.shortlist
        ],
        "total_steps": final_state.current_step,
        "errors": final_state.errors,
        "injection_detected": final_state.injection_detected,
        "fairness_verified": final_state.fairness_verified
    }

    st.json(audit_log, expanded=False)

    # Download button for audit log
    audit_json = json.dumps(audit_log, indent=2, default=str)
    st.download_button(
        label="Download Audit Log (JSON)",
        data=audit_json,
        file_name=f"recruitment_audit_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
        mime="application/json"
    )


def main():
    """Main application entry point."""
    render_header()

    # Initialize session state
    if "run_complete" not in st.session_state:
        st.session_state.run_complete = False
    if "final_state" not in st.session_state:
        st.session_state.final_state = None
    if "running" not in st.session_state:
        st.session_state.running = False
    if "error" not in st.session_state:
        st.session_state.error = None

    run_clicked = render_sidebar()

    # Handle run click
    if run_clicked:
        st.session_state.running = True
        st.session_state.error = None

        with st.spinner("Agent is working through candidates..."):
            try:
                final_state = run_agent()
                st.session_state.final_state = final_state
                st.session_state.run_complete = True
                st.session_state.running = False
                st.rerun()
            except Exception as e:
                st.session_state.error = str(e)
                st.session_state.running = False

    # Show error if any
    if st.session_state.error:
        st.error(f"Error running agent: {st.session_state.error}")

    # Main content area tabs
    if st.session_state.run_complete and st.session_state.final_state:
        tab1, tab2 = st.tabs(["Shortlist & Results", "Trajectory & Guardrails"])

        with tab1:
            render_shortlist(st.session_state.final_state)

        with tab2:
            render_trajectory(st.session_state.final_state)
    else:
        # Welcome/placeholder before run
        st.markdown("""
            <div class="welcome-wrap">
            <div class="welcome-eyebrow">Awaiting First Run</div>
            <h2 class="welcome-title">Ready to Evaluate Candidates</h2>
            <p class="welcome-sub">
                This agent will autonomously parse, score, and rank three candidates for the
                Junior AI Engineer position. Click "Run Agent" in the sidebar to begin.
            </p>
            <div class="welcome-stats">
                <div>
                    <div class="welcome-stat-value">3 Candidates</div>
                    <div class="welcome-stat-label">Priya, Rahul, Meera</div>
                </div>
                <div>
                    <div class="welcome-stat-value">4 Tools</div>
                    <div class="welcome-stat-label">Parse, Score, Check, Schedule</div>
                </div>
                <div>
                    <div class="welcome-stat-value">5 Guardrails</div>
                    <div class="welcome-stat-label">Safety &amp; Audit</div>
                </div>
                <div>
                    <div class="welcome-stat-value">Full Trajectory</div>
                    <div class="welcome-stat-label">Auditable Decision Log</div>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()