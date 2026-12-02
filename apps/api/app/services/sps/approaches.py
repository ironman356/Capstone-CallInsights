"""Model-approach benchmark on real SPS calls: every approach family in the repo, two tasks.

Task A, topic classification: predict the call's issue from the customer's early turns.
Silver label = the issue rule applied to SPS's own call summary ("Reason for the call"),
which was written from the whole call; the approaches only see raw customer turns.

Task B, outcome prediction: predict resolution from what the agent said before the
closing (first 75% of turns, closing pleasantries removed), plus issue/controls.

Split: train on calls before DISCOVERY_END (Jan-Feb), test on later calls (Mar).
The Hybrid LLM + ML approach needs the SPS GPU endpoint and is reported as not run.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.calibration import CalibratedClassifierCV
from sklearn.decomposition import TruncatedSVD
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.feature_extraction import DictVectorizer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, RidgeClassifier, SGDClassifier
from sklearn.metrics import accuracy_score, average_precision_score, balanced_accuracy_score, brier_score_loss, f1_score, roc_auc_score
from sklearn.naive_bayes import ComplementNB
from sklearn.neighbors import NearestCentroid
from sklearn.pipeline import make_pipeline, make_union
from sklearn.preprocessing import Normalizer
from sklearn.svm import LinearSVC

from app.services.sps.issues import classify_reason

MINILM_DIR = Path.home() / ".cache" / "models" / "all-MiniLM-L6-v2"

# Legacy keyword pipeline labels (apps/api/app/services/rank1/pipeline.py ISSUE_DEFINITIONS) -> SPS taxonomy.
LEGACY_TO_SPS = {
    "payment posting / suspense": "payment_confirmation",
    "escrow shortage / payment increase": "escrow",
    "late fee / delinquency dispute": "late_fee_delinquency",
    "autopay / recurring draft": "autopay",
    "loss mitigation / hardship": "loss_mitigation",
    "payoff / refinance coordination": "payoff",
    "insurance / tax disbursement": "insurance",
    "statement / account history confusion": "letter_statement",
}


# ---------------------------------------------------------------- embeddings
class MiniLM:
    """Frozen all-MiniLM-L6-v2 with mean pooling, run in-process on CPU (no network)."""

    def __init__(self, path: Path = MINILM_DIR) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(str(path), local_files_only=True)
        self.model = AutoModel.from_pretrained(str(path), local_files_only=True).eval()

    def encode(self, texts: list[str], batch: int = 128) -> np.ndarray:
        out = []
        with self.torch.inference_mode():
            for start in range(0, len(texts), batch):
                enc = self.tokenizer(texts[start : start + batch], padding=True, truncation=True, max_length=128, return_tensors="pt")
                hidden = self.model(**enc).last_hidden_state
                mask = enc["attention_mask"].unsqueeze(-1).float()
                vec = (hidden * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
                out.append(self.torch.nn.functional.normalize(vec, dim=1).numpy())
        return np.vstack(out) if out else np.zeros((0, 384), dtype=np.float32)


def embed_documents(docs: list[list[str]], cache: Path | None = None) -> np.ndarray | None:
    """Mean of per-sentence MiniLM vectors for each document; cached as .npy."""
    if cache and cache.exists():
        cached = np.load(cache)
        if cached.shape[0] == len(docs):
            return cached
    if not MINILM_DIR.exists():
        return None
    model = MiniLM()
    flat, owner = [], []
    for i, sentences in enumerate(docs):
        for s in sentences[:30] or [""]:
            flat.append(s)
            owner.append(i)
    vectors = model.encode(flat)
    owner = np.array(owner)
    result = np.zeros((len(docs), vectors.shape[1]), dtype=np.float32)
    np.add.at(result, owner, vectors)
    result /= np.maximum(np.linalg.norm(result, axis=1, keepdims=True), 1e-9)
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, result)
    return result


# ---------------------------------------------------------------- helpers
def _word(ngrams=(1, 2), **kw):
    return TfidfVectorizer(ngram_range=ngrams, min_df=5, max_features=60000, sublinear_tf=True, **kw)


def _char():
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=10, max_features=80000, sublinear_tf=True)


def _timed(fn):
    started = time.perf_counter()
    value = fn()
    return value, round(time.perf_counter() - started, 2)


def legacy_issue(text: str) -> str:
    from app.services.rank1.pipeline import ISSUE_DEFINITIONS

    lowered = text.lower()
    best, best_score = "other", 0
    for definition in ISSUE_DEFINITIONS:
        score = sum(lowered.count(p) for p in definition.customer_patterns)
        if score > best_score:
            best, best_score = definition.label, score
    return LEGACY_TO_SPS.get(best, "other")


# ---------------------------------------------------------------- Task A: topic
def topic_benchmark(train_text, test_text, y_tr, y_te, emb_tr=None, emb_te=None) -> list[dict]:
    y_tr, y_te = np.array(y_tr), np.array(y_te)
    results = []

    def record(id_, family, summary, pred, seconds):
        results.append(
            {
                "id": id_, "family": family, "summary": summary,
                "macro_f1": round(float(f1_score(y_te, pred, average="macro", zero_division=0)), 4),
                "accuracy": round(float(accuracy_score(y_te, pred)), 4),
                "seconds": seconds,
            }
        )

    pred, s = _timed(lambda: [classify_reason(t) for t in test_text])
    record("taxonomy_rules", "Rules", "SPS issue rules applied to the customer's words", pred, s)
    pred, s = _timed(lambda: [legacy_issue(t) for t in test_text])
    record("legacy_keywords", "Legacy", "Current pipeline keyword definitions, mapped to SPS issues", pred, s)

    def fit_predict(vectorizer, model):
        X_tr = vectorizer.fit_transform(train_text)
        return model.fit(X_tr, y_tr).predict(vectorizer.transform(test_text))

    specs = [
        ("char_word_lr", "Supervised ML", "Character + word TF-IDF, balanced logistic regression", lambda: fit_predict(make_union(_char(), _word()), LogisticRegression(max_iter=3000, C=4, class_weight="balanced"))),
        ("char_svm", "Supervised ML", "Character TF-IDF, class-balanced linear SVM", lambda: fit_predict(_char(), LinearSVC(C=0.5, class_weight="balanced"))),
        ("word_ridge", "Supervised ML", "Word 1-3gram TF-IDF, ridge classifier", lambda: fit_predict(_word((1, 3)), RidgeClassifier(alpha=1.0, class_weight="balanced"))),
        ("lsa_lr", "Semantic ML", "Word TF-IDF -> SVD (200-d) -> logistic regression", lambda: fit_predict(make_pipeline(_word(), TruncatedSVD(200, random_state=0), Normalizer()), LogisticRegression(max_iter=3000, class_weight="balanced"))),
        ("word_centroid", "Semantic ML", "Nearest TF-IDF centroid per issue", lambda: fit_predict(make_pipeline(_word(), Normalizer()), NearestCentroid())),
        ("complement_nb", "Supervised ML", "Word TF-IDF, Complement Naive Bayes", lambda: fit_predict(_word(), ComplementNB(alpha=0.3))),
        ("char_sgd", "Supervised ML", "Character TF-IDF, SGD (modified Huber)", lambda: fit_predict(_char(), SGDClassifier(loss="modified_huber", alpha=1e-5, class_weight="balanced", random_state=0))),
    ]
    for id_, family, summary, run in specs:
        pred, s = _timed(run)
        record(id_, family, summary, pred, s)
    if emb_tr is not None:
        pred, s = _timed(lambda: LogisticRegression(max_iter=3000, C=4, class_weight="balanced").fit(emb_tr, y_tr).predict(emb_te))
        record("minilm_lr", "Semantic ML", "Frozen MiniLM sentence embeddings, logistic regression", pred, s)
    results.append({"id": "hybrid_llm", "family": "Hybrid", "summary": "LLM segmentation + retrieval + LLM rerank: needs the SPS GPU endpoint", "macro_f1": None, "accuracy": None, "seconds": None})
    return sorted(results, key=lambda r: -(r["macro_f1"] if r["macro_f1"] is not None else -1))


# ---------------------------------------------------------------- Task B: outcome
def _controls(rows):
    return [
        {f"issue={r['issue']}": 1, "log_turns": math.log1p(r["turn_count"]), "prior_contacts": min(r["prior_contacts_30d"], 5), "agent_word_share": r["agent_word_share"]}
        for r in rows
    ]


def _behavior_feats(rows):
    feats = _controls(rows)
    for f, r in zip(feats, rows):
        f.update({f"b:{b}": 1 for b in r["behaviors"]})
        f.update({f"early:{b}": 1 for b in r["early"]})
        f["agent_questions"] = min(r["agent_questions"], 30)
    return feats


def outcome_benchmark(train, test, target, *, legacy_scores=None, emb_tr=None, emb_te=None) -> list[dict]:
    y_tr = np.array([r[target] for r in train], dtype=int)
    y_te = np.array([r[target] for r in test], dtype=int)
    t_tr = [r["agent_text"] for r in train]
    t_te = [r["agent_text"] for r in test]
    threshold = y_tr.mean()
    results = []

    def record(id_, family, summary, proba, seconds):
        proba = np.clip(np.asarray(proba, dtype=float), 1e-6, 1 - 1e-6)
        results.append(
            {
                "id": id_, "family": family, "summary": summary,
                "auc": round(float(roc_auc_score(y_te, proba)), 4),
                "pr_auc": round(float(average_precision_score(y_te, proba)), 4),
                "brier": round(float(brier_score_loss(y_te, proba)), 4),
                "balanced_accuracy": round(float(balanced_accuracy_score(y_te, proba >= threshold)), 4),
                "seconds": seconds,
            }
        )

    dc = DictVectorizer()
    C_tr, C_te = dc.fit_transform(_controls(train)), dc.transform(_controls(test))
    db = DictVectorizer()
    B_tr, B_te = db.fit_transform(_behavior_feats(train)), db.transform(_behavior_feats(test))

    def text_model(vectorizer, model, *, controls=True, calibrate=False):
        X_tr = vectorizer.fit_transform(t_tr)
        X_te = vectorizer.transform(t_te)
        if controls:
            X_tr, X_te = hstack([X_tr, C_tr]).tocsr(), hstack([X_te, C_te]).tocsr()
        if calibrate:
            model = CalibratedClassifierCV(model, cv=3, method="sigmoid")
        return model.fit(X_tr, y_tr).predict_proba(X_te)[:, 1]

    def centroid_scores():
        vec = make_pipeline(_word(), Normalizer())
        X_tr, X_te = vec.fit_transform(t_tr), vec.transform(t_te)
        pos = np.asarray(X_tr[y_tr == 1].mean(0)).ravel()
        neg = np.asarray(X_tr[y_tr == 0].mean(0)).ravel()
        s_tr, s_te = X_tr @ (pos - neg), X_te @ (pos - neg)
        return LogisticRegression().fit(s_tr.reshape(-1, 1), y_tr).predict_proba(s_te.reshape(-1, 1))[:, 1]

    def lsa():
        pipe = make_pipeline(_word(), TruncatedSVD(200, random_state=0), Normalizer())
        L_tr, L_te = pipe.fit_transform(t_tr), pipe.transform(t_te)
        X_tr, X_te = hstack([csr_matrix(L_tr), C_tr]).tocsr(), hstack([csr_matrix(L_te), C_te]).tocsr()
        return LogisticRegression(max_iter=3000).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]

    def hybrid():
        w = _word()
        X_tr = hstack([w.fit_transform(t_tr), B_tr]).tocsr()
        X_te = hstack([w.transform(t_te), B_te]).tocsr()
        return LogisticRegression(max_iter=3000).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]

    specs = [
        ("prior", "Baseline", "Base rate only", lambda: DummyClassifier(strategy="prior").fit(np.zeros((len(y_tr), 1)), y_tr).predict_proba(np.zeros((len(y_te), 1)))[:, 1]),
        ("issue_controls_lr", "Baseline", "Issue + call length + prior contacts + talk share (no wording)", lambda: LogisticRegression(max_iter=2000).fit(C_tr, y_tr).predict_proba(C_te)[:, 1]),
        ("behavior_lr", "Rules", "18-behavior lexicon + timing + controls, logistic regression", lambda: LogisticRegression(max_iter=3000, C=0.5).fit(B_tr, y_tr).predict_proba(B_te)[:, 1]),
        ("behavior_rf", "Rules", "Behavior lexicon + controls, random forest", lambda: RandomForestClassifier(400, min_samples_leaf=5, n_jobs=-1, random_state=0).fit(B_tr, y_tr).predict_proba(B_te)[:, 1]),
        ("behavior_gbm", "Rules", "Behavior lexicon + controls, gradient boosting", lambda: HistGradientBoostingClassifier(max_iter=200, learning_rate=0.06, random_state=0).fit(B_tr.toarray(), y_tr).predict_proba(B_te.toarray())[:, 1]),
        ("word_tfidf_lr", "Supervised ML", "Word 1-2gram TF-IDF + controls, logistic regression", lambda: text_model(_word(), LogisticRegression(max_iter=3000, C=2))),
        ("char_word_lr", "Supervised ML", "Character + word TF-IDF + controls, logistic regression", lambda: text_model(make_union(_char(), _word()), LogisticRegression(max_iter=3000, C=2))),
        ("char_svm", "Supervised ML", "Character TF-IDF + controls, linear SVM (sigmoid-calibrated)", lambda: text_model(_char(), LinearSVC(C=0.1), calibrate=True)),
        ("word_ridge", "Supervised ML", "Word 1-3gram TF-IDF + controls, ridge (sigmoid-calibrated)", lambda: text_model(_word((1, 3)), RidgeClassifier(alpha=3.0), calibrate=True)),
        ("lsa_lr", "Semantic ML", "Word TF-IDF -> SVD (200-d) + controls, logistic regression", lsa),
        ("word_centroid", "Semantic ML", "Similarity to resolved vs unresolved TF-IDF centroids", centroid_scores),
        ("complement_nb", "Supervised ML", "Word TF-IDF, Complement Naive Bayes", lambda: text_model(_word(), ComplementNB(alpha=0.5), controls=False)),
        ("char_sgd", "Supervised ML", "Character TF-IDF + controls, SGD (modified Huber)", lambda: text_model(_char(), SGDClassifier(loss="modified_huber", alpha=5e-5, random_state=0))),
        ("hybrid_lr", "Hybrid", "Behavior lexicon + word TF-IDF + controls, logistic regression", hybrid),
    ]
    for id_, family, summary, run in specs:
        proba, s = _timed(run)
        record(id_, family, summary, proba, s)
    if emb_tr is not None:
        def minilm():
            X_tr = hstack([csr_matrix(emb_tr), C_tr]).tocsr()
            X_te = hstack([csr_matrix(emb_te), C_te]).tocsr()
            return LogisticRegression(max_iter=3000, C=2).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]
        proba, s = _timed(minilm)
        record("minilm_lr", "Semantic ML", "Frozen MiniLM embeddings of agent turns + controls, logistic regression", proba, s)
    if legacy_scores is not None:
        record("legacy_outcome_rules", "Legacy", "Current pipeline classify_outcome() on the whole transcript (sees the closing)", legacy_scores, 0.0)
    results.append({"id": "hybrid_llm", "family": "Hybrid", "summary": "LLM judge: needs the SPS GPU endpoint", "auc": None, "pr_auc": None, "brier": None, "balanced_accuracy": None, "seconds": None})
    return sorted(results, key=lambda r: -(r["auc"] if r["auc"] is not None else -1))
