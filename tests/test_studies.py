from src.studies import Study, filter_studies, load_studies_config, parse_userinterviews


def test_parse_userinterviews_fixture(load_fixture):
    studies = parse_userinterviews(load_fixture("userinterviews_studies.html"))
    assert len(studies) > 0 and all(s.url.startswith("https://") and s.title for s in studies)
    assert all(s.id.startswith("ui:") and s.pay.startswith("$") for s in studies)


def test_parse_userinterviews_reads_card_fields(load_fixture):
    first = parse_userinterviews(load_fixture("userinterviews_studies.html"))[0]
    assert first.id == "ui:6JNoPgykTw"
    assert first.url == "https://www.userinterviews.com/projects/6JNoPgykTw/apply"
    assert first.title == "Calling finance professionals with international banking experience!"
    assert first.pay == "$25"
    assert first.length == "10 MINUTES"
    assert first.format == "Unmoderated Task, Online"
    assert "payment terminology" in first.description


def test_parse_userinterviews_empty_page():
    assert parse_userinterviews("<html><body>nothing</body></html>") == []


def test_filter_keeps_small_paid_tool_study():
    s = Study("a", "Tell us how you use HubSpot", "", "$5", "10 min", "Survey", "Worldwide", "https://x/a")
    assert filter_studies([s], load_studies_config()) == [s]


def test_filter_drops_raffle_and_us_only_and_off_topic():
    cfg = load_studies_config()
    raffle = Study("b", "Zapier survey", "chance to win a $100 gift card", "$0", "", "", "", "https://x/b")
    us = Study("c", "HubSpot admins", "US residents only", "$100", "", "", "United States", "https://x/c")
    off = Study("d", "Pet food habits", "", "$50", "", "", "Worldwide", "https://x/d")
    assert filter_studies([raffle, us, off], load_studies_config()) == []


def test_filter_pay_number_variants():
    cfg = load_studies_config()
    mk = lambda pay: Study("p", "HubSpot study", "", pay, "", "", "", "https://x/p")
    assert filter_studies([mk("Up to $150")], cfg)
    assert filter_studies([mk("$100 Gift card")], cfg)
    assert not filter_studies([mk("$0")], cfg)
    assert not filter_studies([mk("Unpaid")], cfg)


def test_filter_raffle_term_in_pay_or_title_drops():
    cfg = load_studies_config()
    in_pay = Study("p", "HubSpot study", "", "Raffle $100", "", "", "", "https://x/p")
    in_title = Study("q", "Enter the sweepstakes for HubSpot users", "", "$20", "", "", "", "https://x/q")
    assert filter_studies([in_pay, in_title], cfg) == []


def test_filter_tool_term_is_whole_word():
    cfg = load_studies_config()
    s = Study("m", "Study of crmx habits and slacker lifestyles", "", "$20", "", "", "", "https://x/m")
    assert filter_studies([s], cfg) == []


def test_filter_drops_hyphenated_us_only():
    s = Study("h", "HubSpot study", "This is a US-only panel", "$30", "", "", "", "https://x/h")
    assert filter_studies([s], load_studies_config()) == []
