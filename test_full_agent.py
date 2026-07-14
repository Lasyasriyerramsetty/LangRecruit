"""Test the full recruitment agent pipeline."""
from agent import run_agent

result = run_agent()
print("=== FINAL SHORTLIST ===")
for entry in result.shortlist:
    print(f"  {entry['name']}: {entry['recommendation']} ({entry['weighted_score']}/5.0)")
    if entry.get('interview_slot'):
        print(f"    Interview proposed: {entry['interview_slot']['date']} at {entry['interview_slot']['time']}")

print()
print("=== ALL SCORES ===")
for name in result.candidate_names:
    if name in result.scorecards:
        sc = result.scorecards[name]
        print(f"{name}: {sc.weighted_total}/5.0 -> {sc.recommendation}")
        for cs in sc.criterion_scores:
            print(f"  {cs.criterion}: {cs.score}/5 -> {cs.score * cs.weight:.2f}")

print()
print("=== ERRORS ===")
for e in result.errors:
    print(f"  {e}")

print()
print("=== INTERVIEWS ===")
for name, conf in result.interview_proposals.items():
    print(f"  {name}: {conf.confirmation_id} ({conf.status})")

print()
print("=== TRAJECTORY STEPS ===")
for t in result.trajectory:
    print(f"  Step {t.step_number}: {t.action}({t.action_input})")