"""MedQuAD parsing: titles and question headings, including files with an empty <Focus>."""
from pathlib import Path

from app.scripts.ingest_medquad import _question, parse_document

_EMPTY_FOCUS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<Document id="{id}" source="CDC" url="http://www.cdc.gov/HAI/organisms/vre/vre.html">
<Focus></Focus>
<FocusAnnotations><UMLS><CUIs><CUI></CUI></CUIs><SemanticGroup></SemanticGroup></UMLS></FocusAnnotations>
<QAPairs>
<QAPair pid="1"><Question qid="1" qtype="information">What is (are)  ?</Question>
<Answer>Enterococci are bacteria that are normally present in the human intestines and in the female genital tract.</Answer></QAPair>
<QAPair pid="2"><Question qid="2" qtype="susceptibility">Who is at risk for ? ?</Question>
<Answer>People who have been previously treated with vancomycin or other antibiotics for long periods of time.</Answer></QAPair>
<QAPair pid="3"><Question qid="3" qtype="information">what is vancomycin-resistant enterococci?</Question>
<Answer>Some enterococci have become resistant to vancomycin; these are called vancomycin-resistant enterococci.</Answer></QAPair>
</QAPairs>
</Document>
"""


def _write(tmp_path: Path, doc_id: str) -> Path:
    path = tmp_path / f"{doc_id}.xml"
    path.write_text(_EMPTY_FOCUS_XML.format(id=doc_id), encoding="utf-8")
    return path


def test_known_empty_focus_file_gets_curated_title_and_filled_questions(tmp_path):
    doc = parse_document(_write(tmp_path, "0000424"), "9_CDC_QA")
    assert doc["focus"] == "Vancomycin-resistant Enterococci (VRE)"
    assert doc["external_id"] == "medquad:9_CDC_QA:0000424"
    questions = [q for q, _, _ in doc["pairs"]]
    assert questions == [
        "What is Vancomycin-resistant Enterococci (VRE)?",
        "Who is at risk for Vancomycin-resistant Enterococci (VRE)?",
        "what is vancomycin-resistant enterococci?",
    ]


def test_unknown_empty_focus_file_never_uses_its_file_number(tmp_path):
    doc = parse_document(_write(tmp_path, "0099999"), "9_CDC_QA")
    assert doc["focus"] == "What is vancomycin-resistant enterococci"
    assert not doc["focus"].isdigit()
    assert all("?" not in q[:-1] and not q.endswith("??") for q, _, _ in doc["pairs"])


def test_normal_questions_are_unchanged_apart_from_tidying():
    assert _question("What is (are) Asthma ?", "Asthma") == "What is Asthma?"
    assert _question("Who is at risk for Anal Cancer? ?", "Anal Cancer") == "Who is at risk for Anal Cancer?"
    assert _question("How to prevent Asthma ?", "Asthma") == "How to prevent Asthma?"
    assert _question("", "Asthma") == "Asthma"
