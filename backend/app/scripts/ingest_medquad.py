"""Ingest the MedQuAD dataset into the knowledge base.

MedQuAD: 47,457 question-answer pairs from 12 NIH websites. Ben Abacha A, Demner-Fushman D.
"A Question-Entailment Approach to Question Answering." BMC Bioinformatics 2019. Licence: CC BY 4.0.
https://github.com/abachaa/MedQuAD

Subsets 10-12 (MedlinePlus A.D.A.M., Drugs, Herbs) ship without answers for copyright reasons and
are skipped. Every chunk keeps the original NIH page URL for citation.

Usage:
  git clone --depth 1 https://github.com/abachaa/MedQuAD.git /path/to/MedQuAD
  python -m app.scripts.ingest_medquad --path /path/to/MedQuAD [--subsets 4,5,6] [--limit 200]
Idempotent: documents already ingested (by external id) are skipped.
Re-ingest specific documents (e.g. after a parsing fix), replacing what is stored:
  python -m app.scripts.ingest_medquad --path /path/to/MedQuAD --subsets 9 --only 0000199,0000423 --replace
"""
from __future__ import annotations

import argparse
import html
import re
import time
from pathlib import Path

from defusedxml import ElementTree as ET
from sqlalchemy import select

SUBSETS = {
    "1_CancerGov_QA": "National Cancer Institute (cancer.gov)",
    "2_GARD_QA": "Genetic and Rare Diseases Information Center (NIH)",
    "3_GHR_QA": "Genetics Home Reference (NIH/NLM)",
    "4_MPlus_Health_Topics_QA": "MedlinePlus (NIH/NLM)",
    "5_NIDDK_QA": "NIDDK (NIH)",
    "6_NINDS_QA": "NINDS (NIH)",
    "7_SeniorHealth_QA": "NIHSeniorHealth (NIH)",
    "8_NHLBI_QA_XML": "NHLBI (NIH)",
    "9_CDC_QA": "Centers for Disease Control and Prevention (CDC)",
}
# A few MedQuAD files have an empty <Focus>. Topics below are taken from the cited CDC page and the
# document's own questions, so they get a real title instead of their file number.
FOCUS_OVERRIDES = {
    ("9_CDC_QA", "0000199"): "Vaccine-Preventable Diseases",
    ("9_CDC_QA", "0000423"): "VISA/VRSA (Vancomycin-Intermediate/Resistant Staphylococcus aureus)",
    ("9_CDC_QA", "0000424"): "Vancomycin-resistant Enterococci (VRE)",
}

# A question template whose topic slot is empty, e.g. "What is (are)  ?" or "Who is at risk for ? ?".
_EMPTY_SLOT = re.compile(r"(?:\(are\))?(?:\s{2,}\?|\s+\?\s*\?|\s*\(are\)\s*\?)\s*$")

LICENSE = "MedQuAD (CC BY 4.0, Ben Abacha & Demner-Fushman 2019); text from the cited NIH/CDC page"


def _clean(text: str | None) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def _question(q: str, focus: str) -> str:
    q = (q or "").strip()
    if focus and _EMPTY_SLOT.search(q):
        q = _EMPTY_SLOT.sub(f" {focus}?", q)
    q = _clean(q).replace("(are)", "").replace(" ?", "?")
    q = re.sub(r"\s+", " ", q)
    q = re.sub(r"\?{2,}", "?", q)
    return q or focus


def _fallback_focus(root) -> str:
    """Topic for a file without <Focus>: its first question that names a topic, in sentence case."""
    for q_el in root.iter("Question"):
        q = _clean(q_el.text)
        if q and not _EMPTY_SLOT.search(q):
            q = re.sub(r"\s+", " ", q.replace("(are)", "")).strip().rstrip("?").strip()
            if len(q) >= 4:
                return q[0].upper() + q[1:]
    return ""


def parse_document(path: Path, subset: str):
    root = ET.parse(path).getroot()
    doc_id = root.get("id") or path.stem
    url = root.get("url")
    focus = (_clean(root.findtext("Focus")) or FOCUS_OVERRIDES.get((subset, doc_id))
             or _fallback_focus(root) or path.stem)
    pairs = []
    for qa in root.iter("QAPair"):
        answer = _clean(qa.findtext("Answer"))
        q_el = qa.find("Question")
        if not answer or q_el is None or len(answer) < 40:
            continue
        pairs.append((_question(q_el.text or "", focus), answer, q_el.get("qtype")))
    return {"external_id": f"medquad:{subset}:{doc_id}", "url": url, "focus": focus, "pairs": pairs}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--path", required=True, type=Path)
    parser.add_argument("--subsets", default="", help="comma-separated subset numbers, default: all with answers")
    parser.add_argument("--limit", type=int, default=0, help="max documents per subset (0 = all)")
    parser.add_argument("--only", default="", help="comma-separated file ids (e.g. 0000199) to ingest")
    parser.add_argument("--replace", action="store_true",
                        help="with --only: delete and re-ingest these documents if already stored")
    args = parser.parse_args()

    from app.db.session import SessionLocal
    from app.models import DocumentSource
    from app.services.embeddings import embed_passages
    from app.services.ingestion import ChunkInput, split_text, store_source
    from app.utils.logger import configure_logging

    configure_logging()
    wanted = {s.strip() for s in args.subsets.split(",") if s.strip()}
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    if args.replace and not only:
        parser.error("--replace needs --only")
    t0 = time.time()
    total_docs = total_chunks = 0

    with SessionLocal() as db:
        existing = set(db.scalars(select(DocumentSource.external_id).where(DocumentSource.kind == "medquad")))
        for subset, source_name in SUBSETS.items():
            if wanted and subset.split("_")[0] not in wanted:
                continue
            folder = args.path / subset
            if not folder.is_dir():
                print(f"skip {subset}: folder not found")
                continue
            files = sorted(folder.glob("*.xml"))
            if only:
                files = [f for f in files if f.stem in only]
            if args.replace:
                for f in files:
                    ext_id = parse_document(f, subset)["external_id"]
                    old = db.scalar(select(DocumentSource).where(DocumentSource.external_id == ext_id))
                    if old is not None:
                        db.delete(old)  # chunks are removed by the cascade
                        existing.discard(ext_id)
                        print(f"  replacing {ext_id}")
                db.flush()
            if args.limit:
                files = files[: args.limit]
            batch: list[tuple[dict, list[ChunkInput]]] = []

            def flush():
                nonlocal total_docs, total_chunks
                if not batch:
                    return
                texts = [f"{c.heading}\n{c.content}" for _, chunks in batch for c in chunks]
                vectors = embed_passages(texts)
                i = 0
                for doc, chunks in batch:
                    store_source(db, title=doc["focus"], source_name=source_name, kind="medquad", chunks=chunks,
                                 url=doc["url"], license=LICENSE, external_id=doc["external_id"],
                                 embeddings=vectors[i: i + len(chunks)])
                    i += len(chunks)
                    total_docs += 1
                    total_chunks += len(chunks)
                db.commit()
                batch.clear()

            for f in files:
                try:
                    doc = parse_document(f, subset)
                except Exception as e:  # noqa: BLE001 — malformed file, keep going
                    print(f"  ! {f.name}: {type(e).__name__}")
                    continue
                if doc["external_id"] in existing or not doc["pairs"]:
                    continue
                chunks: list[ChunkInput] = []
                for question, answer, qtype in doc["pairs"]:
                    for part in split_text(answer):
                        chunks.append(ChunkInput(content=part, heading=question, meta={"qtype": qtype, "focus": doc["focus"]}))
                batch.append((doc, chunks))
                existing.add(doc["external_id"])
                if sum(len(c) for _, c in batch) >= 512:
                    flush()
            flush()
            print(f"{subset}: done (running total {total_docs} documents, {total_chunks} chunks, {time.time()-t0:.0f}s)")
    print(f"Ingested {total_docs} documents / {total_chunks} chunks in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
