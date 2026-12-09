import pytest

from src.relevance import is_relevant, load_relevance_terms, load_exclude_terms

TERMS = load_relevance_terms()
EXCLUDE = load_exclude_terms()


@pytest.mark.parametrize("title,expected", [
    ("GoHighLevel Automation Specialist", True),
    ("HubSpot Onboarding Specialist", True),
    ("AI Implementation Specialist", True),
    ("Voice AI Engineer (Vapi)", True),
    ("Business Development Representative", False),
    ("Sales Engineer - CRM", False),
    ("QA Test Automation Engineer", False),
    ("Senior .NET Developer", False),
    ("Director of Revenue Operations", False),
])
def test_retargeted_relevance(title, expected):
    assert is_relevant(title, load_relevance_terms(), load_exclude_terms()) is expected


def test_loads_terms_from_config():
    assert "crm" in TERMS
    assert "gohighlevel" in TERMS
    assert "ai implementation" in TERMS
    assert "sales" not in TERMS


def test_on_niche_titles_are_relevant():
    on_niche = [
        "GoHighLevel Automation Specialist",
        "AI/ML Engineer - Automotive CRM",
        "OpenClaw Automation Engineer (Remote)",
        "HubSpot Administrator",
        "Salesforce (Service/Sales Cloud) Consultant",
        "Workflow Automation Specialist",
        "Zapier Developer",
    ]
    for title in on_niche:
        assert is_relevant(title, TERMS), f"should be relevant: {title}"


def test_off_niche_titles_are_filtered():
    off_niche = [
        "DevOps Engineer",
        "EDI Tester - 12+ Years of experience Required",
        "Office Engineer - Transportation Projects",
        "eLearning Designer",
        "Third Party Risk Analyst",
        "Java Full Stack Technical Architect",
        "Mid/Senior AI Cinematic Video Editor (Full Remote - Worldwide)",
        "Registered Nurse",
        "Web Project Manager",
    ]
    for title in off_niche:
        assert not is_relevant(title, TERMS), f"should be filtered: {title}"


def test_word_boundary_avoids_partial_matches():
    # "sales" must not match inside "wholesales"; bare unrelated words stay out.
    assert not is_relevant("Wholesales Coordinator", TERMS)


def test_empty_or_none_title_is_not_relevant():
    assert not is_relevant("", TERMS)
    assert not is_relevant(None, TERMS)


def test_qa_test_automation_is_excluded_despite_automation_match():
    # These contain "automation" but are software QA roles, not business automation.
    qa_titles = [
        "QA Automation Engineer @ W2",
        "QA Tester / Automation Engineer",
        "EDI Test Automation Engineer",
    ]
    for title in qa_titles:
        assert is_relevant(title, TERMS), f"matches a niche term: {title}"
        assert not is_relevant(title, TERMS, EXCLUDE), f"should be excluded: {title}"


def test_business_automation_still_passes_with_exclude():
    assert is_relevant("Process Automation Engineer", TERMS, EXCLUDE)
    assert is_relevant("Workflow Automation Specialist", TERMS, EXCLUDE)
