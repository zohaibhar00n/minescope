from datetime import date

from minescope.facts import extract_opportunity, parse_dates
from minescope.extract import parse_html, Document
from minescope.quality import unsupported_numbers
from minescope.util import normalize_url, numbers_in, slugify, stable_id
from conftest import FIX


def test_normalize_url_strips_tracking():
    a = normalize_url("https://Example.gov/news/x/?utm_source=rss&id=3#top")
    assert a == "https://example.gov/news/x?id=3"
    assert stable_id(a) == stable_id(normalize_url("https://example.gov/news/x?id=3&utm_medium=feed"))


def test_numbers_and_slug():
    assert numbers_in("2,140 records and 3.50 years, 18%") == ["2140", "3.5", "18"]
    assert slugify("Lithium: 4.2 Mt in Brine!") == "lithium-4-2-mt-in-brine"


def test_parse_dates_formats():
    ds = parse_dates("Closes 31 January 2027, or January 15, 2027, or 2027-02-01.")
    assert [d.isoformat() for d in ds] == ["2027-01-31", "2027-01-15", "2027-02-01"]


def test_opportunity_open_with_timezone():
    doc = parse_html((FIX / "phd.html").read_text(), "https://www.test-university.ac.uk/phd/ree-flotation")
    o = extract_opportunity(doc, "Test University", date(2026, 12, 20))
    assert o.deadline == "2027-01-31" and o.status == "open" and o.deadline_timezone == "GMT"
    assert o.level == "PhD"
    assert o.apply_url.endswith("/apply/phd-ree-flotation")
    assert "CV" in o.documents


def test_opportunity_closed_after_deadline():
    doc = parse_html((FIX / "phd.html").read_text(), "https://x.ac.uk/p")
    o = extract_opportunity(doc, "Test University", date(2027, 2, 2))
    assert o.status == "closed"


def test_conflicting_deadlines_not_chosen():
    doc = Document(url="https://x.ac.uk", title="PhD", text="The deadline is 10 March 2027. Applications close on 20 April 2027.")
    o = extract_opportunity(doc, "X", date(2027, 1, 1))
    assert o.deadline is None and o.status == "unverified"
    assert o.deadline_candidates == ["2027-03-10", "2027-04-20"]


def test_unsupported_numbers_detected():
    corpus = "The mine produced 4.2 million tonnes in 2025 at 1.3% copper."
    assert unsupported_numbers("Output was 4.2 million tonnes [F1] in 2025.", corpus, set()) == []
    assert unsupported_numbers("Output was 5.1 million tonnes, 30% more.", corpus, set()) == ["30%", "5.1"]
    assert unsupported_numbers("There are 3 sections.", corpus, set()) == []
