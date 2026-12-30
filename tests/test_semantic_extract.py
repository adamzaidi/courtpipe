"""Passage extraction and outcome tag on made-up opinions. No network."""

from __future__ import annotations

from analysis.semantic.extract import (
    cites_plausibility,
    extract_standard_passage,
    normalize_passage,
    quote_share,
    rules_on_12b6,
)
from analysis.semantic.outcome import tag_outcome

FACTS = (
    "Plaintiff Example Widgets LLC alleges that Defendant Sample Corp. breached a supply "
    "agreement. The agreement was signed in 2015."
)
STANDARD = (
    "To survive a motion to dismiss under Rule 12(b)(6), a complaint must plead enough facts "
    "to make a claim plausible on its face. Bell Atl. Corp. v. Twombly, 550 U.S. 544, 570 (2007). "
    "The court accepts well-pleaded facts as true but does not credit threadbare recitals of the "
    "elements. Ashcroft v. Iqbal, 556 U.S. 662, 678 (2009)."
)
CITE_ONLY = "The parties dispute the meaning of Twombly in their briefs, which run long."
CONCLUSION_GRANT = "For these reasons, Defendant's motion to dismiss is GRANTED."


def _opinion(*paras: str) -> str:
    return "\n\n".join(paras)


def test_finds_standard_paragraph():
    p = extract_standard_passage(_opinion(FACTS, CITE_ONLY, STANDARD, CONCLUSION_GRANT))
    assert p.found and p.reason == "ok"
    assert p.text == STANDARD
    assert p.cites_twombly and p.cites_iqbal
    assert p.standard_hits >= 2


def test_cite_without_standard_language_is_not_a_passage():
    p = extract_standard_passage(_opinion(FACTS, CITE_ONLY))
    assert not p.found and p.reason == "no_standard_paragraph"


def test_no_cite():
    p = extract_standard_passage(_opinion(FACTS, "The claim is plausible on its face and accepted as true."))
    assert not p.found and p.reason == "no_cite"


def test_empty_text():
    assert extract_standard_passage("").reason == "no_text"


def test_block_quote_lead_in_is_joined():
    lead = "The Supreme Court in Iqbal explained the standard as follows:"
    quote = '"A claim has facial plausibility when the pleaded factual content allows a reasonable inference."'
    p = extract_standard_passage(_opinion(FACTS, lead + " It is plausible on its face when accepted as true:", quote))
    assert p.found
    assert quote in p.text


def test_quote_heavy_flag():
    quoted = (
        'Under Iqbal, "[t]o survive a motion to dismiss, a complaint must contain sufficient factual '
        'matter, accepted as true, to state a claim to relief that is plausible on its face." Id.'
    )
    p = extract_standard_passage(_opinion(FACTS, quoted))
    assert p.found and p.quote_heavy
    assert quote_share(STANDARD) < 0.5


def test_normalize_replaces_cites():
    out = normalize_passage(STANDARD)
    assert "550 U.S. 544" not in out and "556 U.S. 662" not in out
    assert out.count("[CITE]") == 2
    assert "  " not in out


def test_cohort_screens():
    assert cites_plausibility("see 556 U.S. 662")
    assert not cites_plausibility("see 123 F.3d 456")
    assert rules_on_12b6("The motion to dismiss for failure to state a claim is denied.")
    assert not rules_on_12b6("The motion for summary judgment is denied.")


def test_outcome_tags():
    assert tag_outcome(_opinion(FACTS, STANDARD, CONCLUSION_GRANT)) == "granted"
    assert tag_outcome(_opinion(FACTS, "The motion to dismiss is DENIED.")) == "denied"
    assert (
        tag_outcome(_opinion(FACTS, "Defendant's motion to dismiss is GRANTED IN PART and DENIED IN PART."))
        == "granted_in_part"
    )
    assert tag_outcome(_opinion(FACTS, "The motion to dismiss is DENIED as moot.")) == "not_merits"
    assert (
        tag_outcome(_opinion(FACTS, "The motion to dismiss is GRANTED. The motion to strike is DENIED as moot."))
        == "granted"
    )
    assert tag_outcome(_opinion(FACTS, "The amended complaint mooted the motion to dismiss.")) == "not_merits"
    assert tag_outcome(_opinion(FACTS, "The court will hold a conference.")) == "unclear"


def test_outcome_reads_only_the_tail():
    long_body = " ".join(["Background sentence."] * 2000)
    text = _opinion("An earlier motion to dismiss is denied in a prior order.", long_body, CONCLUSION_GRANT)
    assert tag_outcome(text) == "granted"
