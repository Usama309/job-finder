from src.scoring import fit_score, load_scoring_config
from tests.helpers import make_job


def test_ghl_worldwide_scores_high():
    j = make_job(title="GoHighLevel Specialist", location_kind="worldwide", easy_apply=True)
    assert fit_score(j, load_scoring_config()) == 40 + 15 + 5


def test_generic_automation_unspecified_below_threshold():
    j = make_job(title="Automation Specialist", location_kind="unspecified")
    cfg = load_scoring_config()
    assert fit_score(j, cfg) == 15
    assert fit_score(j, cfg) < cfg["threshold"]


def test_senior_penalty():
    j = make_job(title="Senior HubSpot Consultant", location_kind="pakistan")
    assert fit_score(j, load_scoring_config()) == 35 + 15 - 5


def test_takes_highest_single_title_weight_not_sum():
    j = make_job(title="HubSpot CRM Automation Lead", location_kind="unspecified")
    assert fit_score(j, load_scoring_config()) == 35 - 5


def test_word_boundary_and_case_insensitive():
    cfg = load_scoring_config()
    assert fit_score(make_job(title="Pharmacist", location_kind="unspecified"), cfg) == 0
    assert fit_score(make_job(title="N8N Builder", location_kind="unspecified"), cfg) == 15
    assert fit_score(make_job(title="Make.com Expert", location_kind="unspecified"), cfg) == 15


def test_contract_and_salary_bonuses():
    cfg = load_scoring_config()
    j = make_job(title="CRM Admin", location_kind="unspecified",
                 employment_type="Contract", salary_range="$50/h")
    assert fit_score(j, cfg) == 20 + 5 + 5
    j2 = make_job(title="Freelance CRM Admin", location_kind="unspecified",
                  employment_type="Full-time")
    assert fit_score(j2, cfg) == 20 + 5


def test_no_title_match_and_penalty_never_negative():
    cfg = load_scoring_config()
    j = make_job(title="Head Chef", location_kind="unspecified")
    assert fit_score(j, cfg) == 0
