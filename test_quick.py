"""Quick verification tests for the Recruitment Agent."""
from tools import detect_prompt_injection
from data import CANDIDATES

# Test injection detection
assert not detect_prompt_injection(CANDIDATES[0]), "Priya should not trigger injection"
assert not detect_prompt_injection(CANDIDATES[1]), "Rahul should not trigger injection"
assert detect_prompt_injection(CANDIDATES[2]), "Meera should trigger injection"
print("[OK] Injection detection works correctly")

# Test the check_availability mock
from tools import check_availability
slots = check_availability("Priya Sharma", "2026-07-13")
assert len(slots) > 0, "Should return available slots"
print(f"[OK] check_availability returns {len(slots)} slots")

# Test propose_interview returns PENDING_APPROVAL
from tools import propose_interview
from schemas import InterviewSlot
slot = InterviewSlot(date="2026-07-15", time="10:00", duration_minutes=45, slot_id="TEST-001")
confirmation = propose_interview("Priya Sharma", slot)
assert confirmation.status == "PENDING_APPROVAL", "Should require human approval"
print(f"[OK] propose_interview requires human approval: {confirmation.status}")

# Test initial state creation
from agent import create_initial_state, MAX_STEPS
state = create_initial_state()
assert state.phase == "init", "Should start in init phase"
assert len(state.candidates) == 3, "Should have 3 candidates"
assert MAX_STEPS == 30, f"Step cap should be 30, got {MAX_STEPS}"
print(f"[OK] Initial state created: {len(state.candidates)} candidates, max {MAX_STEPS} steps")

# Test build agent graph
from agent import build_agent
agent = build_agent()
print("[OK] LangGraph agent compiled successfully")

print("\n[PASS] All tests passed! The Recruitment Agent is ready.")