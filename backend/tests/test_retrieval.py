"""Retrieval ranking: real DB, real embeddings. Conditions whose names overlap must not crowd each other out."""
from app.db.session import SessionLocal
from app.services.ingestion import ChunkInput, store_source
from app.services.retrieval import retrieve

DOCS = [
    ("Turner syndrome", [
        ("What is Turner syndrome?", "Turner syndrome is a chromosomal condition that affects development in "
         "females. The most common feature of Turner syndrome is short stature."),
        ("What causes Turner syndrome?", "Turner syndrome is caused by partial or complete loss of one of the X "
         "chromosomes in cells of females. Turner syndrome is not usually inherited."),
        ("How is Turner syndrome treated?", "Growth hormone therapy and estrogen replacement are common treatments "
         "for girls with Turner syndrome."),
    ]),
    ("Parsonage Turner syndrome", [
        ("What is Parsonage Turner syndrome?", "Parsonage Turner syndrome is a rare disorder of the brachial "
         "plexus that causes sudden severe pain in the shoulder followed by weakness of the arm muscles."),
        ("How is Parsonage Turner syndrome diagnosed?", "A diagnosis of Parsonage Turner syndrome is suspected from "
         "the shoulder pain and muscle weakness; nerve conduction studies and MRI support it."),
    ]),
    ("Asthma", [
        ("What is asthma?", "Asthma is a chronic disease that inflames and narrows the airways of the lungs, causing "
         "wheezing, chest tightness, shortness of breath and coughing."),
    ]),
]


def _seed():
    with SessionLocal() as db:
        for i, (title, chunks) in enumerate(DOCS):
            store_source(db, title=title, source_name="Genetic and Rare Diseases Information Center (NIH)",
                         kind="medquad", url=f"https://example.org/{i}", external_id=f"test-retrieval:{i}",
                         chunks=[ChunkInput(heading=h, content=c) for h, c in chunks])
        db.commit()


def _titles(query: str) -> list[str]:
    with SessionLocal() as db:
        return [c.title for c in retrieve(db, query).chunks]


def test_named_condition_is_not_crowded_out_by_one_with_a_shared_word():
    _seed()
    titles = _titles("What is Parsonage-Turner syndrome?")
    assert titles, "the named condition must be found"
    assert set(titles) == {"Parsonage Turner syndrome"}, titles


def test_shorter_name_still_finds_its_own_condition_first():
    _seed()
    titles = _titles("What is Turner syndrome?")
    assert titles[0] == "Turner syndrome", titles
    assert titles.count("Turner syndrome") >= 2, titles


def test_question_naming_both_conditions_keeps_evidence_for_both():
    _seed()
    titles = _titles("Is Parsonage-Turner syndrome related to Turner syndrome?")
    assert {"Parsonage Turner syndrome", "Turner syndrome"} <= set(titles), titles


def test_unrelated_question_still_returns_no_evidence():
    _seed()
    assert _titles("How do I repair a punctured bicycle tyre?") == []
