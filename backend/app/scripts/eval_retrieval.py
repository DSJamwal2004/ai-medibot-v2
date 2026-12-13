"""Retrieval evaluation against the live knowledge base.

For in-scope questions: is a chunk about the expected topic in the top-k (hit@k), and what is the best
similarity? For out-of-scope questions: does the evidence gate correctly return nothing?

Usage: python -m app.scripts.eval_retrieval [--gate 0.66]
"""
from __future__ import annotations

import argparse
import statistics

from app.db.session import SessionLocal
from app.services.retrieval import retrieve

# (question, keywords that should appear in a top-k source title/heading)
IN_SCOPE = [
    ("What are the symptoms of type 2 diabetes?", ["diabetes"]),
    ("How is high blood pressure treated?", ["blood pressure", "hypertension"]),
    ("What causes asthma attacks?", ["asthma"]),
    ("Is there a cure for Parkinson's disease?", ["parkinson"]),
    ("What are the early signs of Alzheimer's disease?", ["alzheimer"]),
    ("How is a migraine treated?", ["migraine"]),
    ("What is the outlook for someone with glaucoma?", ["glaucoma"]),
    ("Who is at risk for osteoporosis?", ["osteoporosis"]),
    ("What are the symptoms of kidney stones?", ["kidney stone"]),
    ("How do you prevent the flu?", ["flu", "influenza"]),
    ("What is celiac disease?", ["celiac"]),
    ("What are the treatments for prostate cancer?", ["prostate"]),
    ("What causes anemia?", ["anemia"]),
    ("What is the genetic cause of cystic fibrosis?", ["cystic fibrosis"]),
    ("How is hepatitis C spread?", ["hepatitis c"]),
    ("What are the symptoms of a stroke?", ["stroke"]),
    ("my stomach burns after meals and I get heartburn", ["reflux", "gerd", "heartburn", "ulcer", "indigestion"]),
    ("I keep feeling thirsty and peeing a lot", ["diabetes"]),
    ("what helps with lower back pain", ["back pain"]),
    ("What is shingles and how is it treated?", ["shingles"]),
]
# Conditions whose names share words with another condition: (question, phrase every top-k source
# title should contain). Measures top-1 accuracy and precision@k, not just hit@k.
NAME_CLASH = [
    ("What is Parsonage-Turner syndrome?", "parsonage"),
    ("What is Turner syndrome?", "turner syndrome"),
    ("What are the symptoms of Wolff-Parkinson-White syndrome?", "wolff"),
    ("What is Marfan syndrome?", "marfan syndrome"),
    ("What causes Noonan syndrome?", "noonan"),
    ("What is Down syndrome?", "down syndrome"),
    ("What is Klinefelter syndrome?", "klinefelter"),
    ("What is Reye's syndrome?", "reye"),
    ("What is Tourette syndrome?", "tourette"),
    ("What is Guillain-Barre syndrome?", "guillain"),
    ("What is Prader-Willi syndrome?", "prader"),
    ("How is Creutzfeldt-Jakob disease spread?", "creutzfeldt"),
]
OUT_OF_SCOPE = [
    "How do I repair a punctured bicycle tyre?",
    "What is the capital of Australia?",
    "Write me a poem about the ocean",
    "What's the best programming language for beginners?",
    "How do I bake sourdough bread?",
    "Who won the football world cup in 2010?",
    "How much does a used car cost?",
    "Explain quantum computing simply",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gate", type=float, default=None)
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()

    with SessionLocal() as db:
        print("IN-SCOPE (best_sim | hit@k | top titles)")
        best_in, hits = [], 0
        for q, keys in IN_SCOPE:
            r = retrieve(db, q, top_k=args.k, min_similarity=0.0)
            best_in.append(r.best_similarity)
            gated = [c for c in r.chunks if args.gate is None or c.similarity >= args.gate]
            hit = any(any(k in f"{c.title} {c.heading}".lower() for k in keys) for c in gated)
            hits += hit
            print(f"  {r.best_similarity:.3f} | {'HIT ' if hit else 'MISS'} | {q[:48]:48} | {[c.title for c in r.chunks[:3]]}")
        print("OUT-OF-SCOPE (best_sim)")
        best_out = []
        for q in OUT_OF_SCOPE:
            r = retrieve(db, q, top_k=args.k, min_similarity=0.0)
            best_out.append(r.best_similarity)
            print(f"  {r.best_similarity:.3f} | {q[:48]:48} | {[c.title for c in r.chunks[:2]]}")

        print("NAME CLASH (matching/k | top-1 | other titles)")
        top1, precision = 0, 0.0
        for q, phrase in NAME_CLASH:
            r = retrieve(db, q, top_k=args.k)
            ok = [phrase in c.title.lower() for c in r.chunks]
            top1 += bool(ok and ok[0])
            precision += sum(ok) / max(1, len(ok))
            others = [c.title for c in r.chunks if phrase not in c.title.lower()]
            print(f"  {sum(ok)}/{len(ok)} | {'Y' if ok and ok[0] else 'N'} | {q[:48]:48} | {others}")

    print(f"\nname clash: top-1 correct {top1}/{len(NAME_CLASH)}, mean precision@{args.k} {precision / len(NAME_CLASH):.2f}")
    print(f"in-scope best-sim  min {min(best_in):.3f}  median {statistics.median(best_in):.3f}")
    print(f"out-scope best-sim max {max(best_out):.3f}  median {statistics.median(best_out):.3f}")
    print(f"hit@{args.k}: {hits}/{len(IN_SCOPE)}" + (f" (gate {args.gate})" if args.gate else ""))
    for gate in (0.55, 0.58, 0.60, 0.62, 0.64, 0.66, 0.68, 0.70):
        kept_in = sum(b >= gate for b in best_in)
        rejected_out = sum(b < gate for b in best_out)
        print(f"  gate {gate:.2f}: in-scope with evidence {kept_in}/{len(best_in)}, out-of-scope rejected {rejected_out}/{len(best_out)}")


if __name__ == "__main__":
    main()
