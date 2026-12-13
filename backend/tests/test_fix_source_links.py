"""Link classification for the knowledge-base link repair script (no network)."""
from app.scripts.fix_source_links import classify, search_url

OLD = "http://www.nhlbi.nih.gov/health/health-topics/topics/sca"


def test_unchanged_working_link_is_ok():
    assert classify(OLD, 200, OLD, "<title>Sickle Cell Disease</title>") == "ok"
    assert classify(OLD, 200, OLD + "/", "") == "ok"


def test_redirect_to_nih_page_is_moved():
    assert classify(OLD, 200, "https://www.nhlbi.nih.gov/health/sickle-cell-disease", "") == "moved"
    assert classify("https://ghr.nlm.nih.gov/condition/achondroplasia", 200,
                    "https://medlineplus.gov/genetics/condition/achondroplasia/", "") == "moved"


def test_errors_and_soft_404s_are_dead():
    assert classify(OLD, 404, OLD, "") == "dead"
    assert classify(OLD, 403, OLD, "") == "dead"
    assert classify(OLD, 0, OLD, "") == "dead"  # network error
    assert classify(OLD, 200, OLD, "<html><title>404 Not found</title>") == "dead"
    assert classify(OLD, 200, OLD, "<title>Page Not Found | NIH</title>") == "dead"
    # deep link that lands on a home page
    assert classify(OLD, 200, "https://www.nhlbi.nih.gov/", "") == "dead"


def test_redirect_off_government_sites_is_not_trusted():
    assert classify(OLD, 200, "https://parked-domain.example/landing", "") == "dead"


def test_replacement_urls():
    assert search_url("5q- syndrome").endswith("query=5q-%20syndrome")
    assert search_url("A/B & C").startswith("https://vsearch.nlm.nih.gov/")
