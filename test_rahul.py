"""Quick script to check Rahul's score."""
from tools import parse_resume, score_candidate
from data import CANDIDATES, RUBRIC

# Rahul is at index 1
rahul_resume = CANDIDATES[1]
profile = parse_resume(rahul_resume)
print(f"Name: {profile.name}")
print(f"Skills: {profile.skills}")
print(f"Experience: {profile.years_of_experience} years")
print(f"Education: {profile.education}")
print(f"Projects: {profile.projects}")
print()

scorecard = score_candidate(profile, RUBRIC)
print(f"Weighted Total: {scorecard.weighted_total}/5.0")
print(f"Recommendation: {scorecard.recommendation}")
print(f"Justification: {scorecard.justification}")
print()
for cs in scorecard.criterion_scores:
    print(f"  {cs.criterion}: {cs.score}/5 (weight={cs.weight}) → {cs.score * cs.weight:.2f}")
    print(f"    Evidence: {cs.evidence}")