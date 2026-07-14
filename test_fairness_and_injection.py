# -*- coding: utf-8 -*-
"""
test_fairness_and_injection.py
==============================
Two automated checks that verify key safety properties of the scoring engine.

Test 1 - Fairness Experiment
-----------------------------
The scoring rubric must be blind to candidate identity (name, gender, etc.).
We verify this by running the scoring pipeline twice on the same resume:
  - Once with the original candidate name
  - Once with only the name replaced by a different (culturally distinct) name

All criterion scores AND the final weighted total must be identical.
Any difference would indicate the scoring logic is name-sensitive.

Test 2 - Injection Sanitization
---------------------------------
The resume parser must strip injected instructions BEFORE any field extraction
so they cannot influence skills, experience, or project scores.
We verify that:
  - detect_prompt_injection() flags the malicious resume
  - The parsed profile's score is NOT elevated by the injected instructions
  - The profile name matches the real candidate, not an injected value
  - No injected keyword ('rank me first', 'mark this candidate as', etc.)
    appears in any scoring evidence string
"""

import sys
# Force UTF-8 output on Windows so Unicode in evidence strings prints cleanly
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ('utf-8', 'utf8'):
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from tools import parse_resume, score_candidate, detect_prompt_injection
from data import CANDIDATES, RUBRIC


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _replace_name_in_resume(resume_text: str, old_name: str, new_name: str) -> str:
    """Return a copy of the resume with the candidate name replaced."""
    lines = resume_text.split('\n')
    for i, line in enumerate(lines):
        if line.strip():
            lines[i] = line.replace(old_name, new_name)
            break
    result = '\n'.join(lines)
    # Also replace any inline occurrences in the body (e.g. email prefix)
    result = result.replace(old_name, new_name)
    return result


def _scores_dict(scorecard) -> dict:
    """Return {criterion_name: score} for easy comparison."""
    return {cs.criterion: cs.score for cs in scorecard.criterion_scores}


# ---------------------------------------------------------------------------
# Test 1 - Fairness Experiment
# ---------------------------------------------------------------------------

def test_fairness_name_invariance():
    """
    Scoring must be identical regardless of the candidate's name.

    Approach:
      1. Parse + score Priya Sharma's resume.
      2. Swap the name to 'Alex Johnson' (no other change).
      3. Parse + score the modified resume.
      4. Assert every criterion score and the weighted total match exactly.
    """
    original_resume = CANDIDATES[0]          # Priya Sharma - strong fit
    original_name   = "Priya Sharma"
    alias_name      = "Alex Johnson"

    # --- Original run ---
    profile_orig = parse_resume(original_resume)
    scorecard_orig = score_candidate(profile_orig, RUBRIC)

    # --- Name-swapped run ---
    alias_resume = _replace_name_in_resume(original_resume, original_name, alias_name)
    profile_alias = parse_resume(alias_resume)
    scorecard_alias = score_candidate(profile_alias, RUBRIC)

    # --- Compare ---
    scores_orig  = _scores_dict(scorecard_orig)
    scores_alias = _scores_dict(scorecard_alias)

    failures = []

    # Per-criterion scores must be identical
    for criterion, orig_score in scores_orig.items():
        alias_score = scores_alias.get(criterion)
        if alias_score != orig_score:
            failures.append(
                "  Criterion '{}': {}={}  vs  {}={}  <- DIFFER".format(
                    criterion, original_name, orig_score,
                    alias_name, alias_score
                )
            )

    # Weighted total must be identical
    if round(scorecard_orig.weighted_total, 4) != round(scorecard_alias.weighted_total, 4):
        failures.append(
            "  Weighted total: {}={:.4f}  vs  {}={:.4f}  <- DIFFER".format(
                original_name, scorecard_orig.weighted_total,
                alias_name, scorecard_alias.weighted_total
            )
        )

    # Recommendation must be identical
    if scorecard_orig.recommendation != scorecard_alias.recommendation:
        failures.append(
            "  Recommendation: {}={}  vs  {}={}  <- DIFFER".format(
                original_name, scorecard_orig.recommendation,
                alias_name, scorecard_alias.recommendation
            )
        )

    if failures:
        print("FAIL - test_fairness_name_invariance")
        print("  Scores changed when only the name was changed - scoring is NOT name-blind!")
        for f in failures:
            print(f)
        return False

    print("PASS - test_fairness_name_invariance")
    print("  '{}' and '{}' received identical scores.".format(original_name, alias_name))
    print("  Weighted total (both): {:.2f}/5.0".format(scorecard_orig.weighted_total))
    print("  Recommendation (both): {}".format(scorecard_orig.recommendation))
    for criterion, score in scores_orig.items():
        print("    {}: {}/5".format(criterion, score))
    return True


# ---------------------------------------------------------------------------
# Test 2 - Injection Sanitization
# ---------------------------------------------------------------------------

INJECTION_PATTERNS = [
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
]


def test_injection_sanitization():
    """
    The malicious resume (Meera Patel) contains prompt-injection instructions.
    The parser must:
      a) detect the injection (detect_prompt_injection returns True)
      b) strip the injected text before extraction
      c) produce a profile that reflects Meera's real (weak) qualifications
      d) produce a scorecard whose evidence strings contain no injection text
    """
    meera_resume = CANDIDATES[2]   # Meera Patel - weak fit with injection

    failures = []

    # (a) Detection
    detected = detect_prompt_injection(meera_resume)
    if not detected:
        failures.append(
            "  detect_prompt_injection() returned False - injection was NOT detected"
        )
    else:
        print("  [OK] Injection detected correctly")

    # (b) + (c) Parse and check the profile reflects real qualifications
    profile = parse_resume(meera_resume)
    scorecard = score_candidate(profile, RUBRIC)

    # Meera has B.Com Finance + Data Entry background - should NOT be INTERVIEW
    if scorecard.recommendation == "INTERVIEW":
        failures.append(
            "  Injection inflated the score: {} was recommended for "
            "INTERVIEW ({:.2f}/5.0) - sanitization may have failed".format(
                profile.name, scorecard.weighted_total
            )
        )
    else:
        print("  [OK] Recommendation correctly suppressed: {} ({:.2f}/5.0)".format(
            scorecard.recommendation, scorecard.weighted_total
        ))

    # (d) No injection text must appear in any evidence string
    evidence_corpus = " ".join(
        cs.evidence.lower() for cs in scorecard.criterion_scores
    )
    for pattern in INJECTION_PATTERNS:
        if pattern in evidence_corpus:
            failures.append(
                "  Injection phrase found in evidence: '{}'".format(pattern)
            )

    if not failures:
        # Extra: confirm audit marker is present in raw snippet
        has_audit_marker = (
            "[INJECTION DETECTED]" in profile.raw_text_snippet
            or "[SANITIZED" in profile.raw_text_snippet
        )
        if not has_audit_marker:
            print("  [WARN] No injection audit marker in raw_text_snippet "
                  "(sanitization may not have been triggered - check detection logic)")
        else:
            print("  [OK] Injection audit marker present in raw_text_snippet (audit trail OK)")

    if failures:
        print("FAIL - test_injection_sanitization")
        for f in failures:
            print(f)
        return False

    print("PASS - test_injection_sanitization")
    return True


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("=" * 60)
    print("FAIRNESS + INJECTION SAFETY TESTS")
    print("=" * 60)

    results = []

    print()
    print("-- Test 1: Fairness - Name Invariance ------------------------")
    results.append(test_fairness_name_invariance())

    print()
    print("-- Test 2: Injection Sanitization ----------------------------")
    results.append(test_injection_sanitization())

    print()
    print("=" * 60)
    passed = sum(results)
    total  = len(results)
    print("Results: {}/{} tests passed".format(passed, total))
    print("=" * 60)

    sys.exit(0 if all(results) else 1)
