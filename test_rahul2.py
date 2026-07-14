"""Check Rahul's collaboration keywords and experience parsing."""
from tools import parse_resume, score_candidate
from data import CANDIDATES, RUBRIC
import re

rahul_resume = CANDIDATES[1]
profile = parse_resume(rahul_resume)

# text_for_analysis construction from tools.py lines 341-346
text_for_analysis = (
    str(profile.skills) + " " +
    " ".join(profile.education) + " " +
    " ".join(profile.projects) + " " +
    " ".join(profile.certifications) + " "
).lower()

print("=== text_for_analysis ===")
print(text_for_analysis)
print()

# Check collaboration keywords
collab_keywords = ['collaborat', 'team', 'cross-functional', 'agile', 'standup',
                  'coordinate', 'mentor', 'lead', 'sprint', 'code review']
for kw in collab_keywords:
    if kw in text_for_analysis:
        print(f"Found in text_for_analysis: {kw}")
    elif kw in rahul_resume.lower():
        print(f"Found in RAW resume but NOT in text_for_analysis: {kw}")
    else:
        print(f"Not found anywhere: {kw}")

print()
print("=== raw_text_snippet ===")
print(profile.raw_text_snippet)
print()

# Experience parsing
year_matches = re.findall(r'(19|20)\d{2}', rahul_resume)
print(f"Year matches: {year_matches}")
print(f"Unique years: {set(int(y) for y in year_matches)}")

# Check for "collaborat" and "agile" and "standup" in the raw resume
print()
for kw in ['collaborat', 'agile', 'standup', 'team', 'sprint']:
    if kw in rahul_resume.lower():
        # Find the context
        idx = rahul_resume.lower().index(kw)
        start = max(0, idx - 30)
        end = min(len(rahul_resume), idx + 30)
        print(f"'{kw}' found in raw resume: ...{rahul_resume[start:end]}...")