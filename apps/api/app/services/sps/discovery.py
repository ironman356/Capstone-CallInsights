"""Discover call issues from the data instead of a hand-written taxonomy (multi-issue per call).

Source text: SPS's own call summary, "Reason for the call" (written from the whole call; often
names several issues, e.g. escrow + insurance). No keyword lists: the issue types are whatever
groups the data forms. Five discovery approaches are compared at several sizes K:

  nmf            TF-IDF + non-negative matrix factorisation (topic mixture per call)
  lda            word counts + latent Dirichlet allocation (topic mixture per call)
  tfidf_kmeans   reason split into clauses, TF-IDF, k-means on clauses
  lsa_kmeans     clauses, TF-IDF -> truncated SVD (LSA), k-means
  minilm_kmeans  clauses, MiniLM sentence embeddings, k-means

A call's issues = the topics carrying >= MIX_SHARE of its topic weight (mixture models), or the
clusters of its clauses (clause models). Each (approach, K) is scored on:
  coherence     mean NPMI of each issue's top-10 terms over the reason texts (higher = the
                issue's words really occur together)
  stability     refit on 3 random 80% subsamples; mean matched Jaccard of issue memberships
                (higher = the same issues come back, not noise)
  learnability  macro-F1 of a TF-IDF classifier that predicts the issues from the customer's
                own early words, trained Jan-Feb and tested on March (the live voice agent
                only hears the customer, never the summary)
Fitting uses Jan-Feb calls only; March is held out.
"""
from __future__ import annotations

import math
import re
import time

import numpy as np
from scipy.optimize import linear_sum_assignment
from sklearn.cluster import KMeans
from sklearn.decomposition import NMF, LatentDirichletAllocation, TruncatedSVD
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.multiclass import OneVsRestClassifier
from sklearn.preprocessing import Normalizer

APPROACHES = ("nmf", "lda", "tfidf_kmeans", "lsa_kmeans", "minilm_kmeans")
K_GRID = (12, 16, 20, 25, 30)
MIX_SHARE = 0.25
MAX_ISSUES = 3
TOKEN = r"(?u)\b[a-zA-Z][a-zA-Z]+\b"

_SPLIT = re.compile(r"[.;]\s+|,\s+|\s+(?:and|as well as|also|but|then|additionally)\s+", re.I)
_PLACEHOLDER = re.compile(r"\[[a-z_ ]+\]", re.I)
# Date normalisation only (dates are not issues): month and weekday names are removed.
_CALENDAR = set("january february march april may june july august september october november december "
                "jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday sunday".split())


def _vectorizer(kind=TfidfVectorizer, **kw):
    return kind(token_pattern=TOKEN, stop_words="english", min_df=5, max_df=0.3, ngram_range=(1, 2), **kw)


class Cleaner:
    """Learn from the data which summary words are the summariser's phrasing, not the customer's issue.

    A word in the reason text is kept only if, in the calls whose reason uses it, the customer also
    says it in at least `min_said` (10%) of them ("escrow" 84%, "insurance" 85% are kept; "inquire" 0%,
    "regarding" 5%, "informed" 1% are summary phrasing and dropped). Rare words (< min_df calls)
    are kept and left to the vectorisers.
    """

    def __init__(self, min_said: float = 0.1, min_df: int = 20, common_df: float = 0.3, common_said: float = 0.3) -> None:
        self.min_said, self.min_df = min_said, min_df
        # Words in most summaries ("called", "customer") are dropped unless customers commonly say them too.
        self.common_df, self.common_said = common_df, common_said
        self.dropped: dict[str, float] = {}

    def fit(self, reasons: list[str], customer_full: list[str]) -> "Cleaner":
        used: dict[str, int] = {}
        said: dict[str, int] = {}
        for reason, cust in zip(reasons, customer_full):
            spoken = set(re.findall(TOKEN, (cust or "").lower()))
            for w in set(re.findall(TOKEN, _PLACEHOLDER.sub(" ", reason or "").lower())):
                used[w] = used.get(w, 0) + 1
                said[w] = said.get(w, 0) + (w in spoken)
        total = max(len(reasons), 1)
        self.dropped = {
            w: round(said[w] / n, 3) for w, n in used.items()
            if n >= self.min_df and w not in ENGLISH_STOP_WORDS
            and (said[w] / n < self.min_said or (n / total > self.common_df and said[w] / n < self.common_said))
        }
        return self

    def clean(self, text: str) -> str:
        words = re.findall(TOKEN, _PLACEHOLDER.sub(" ", text or "").lower())
        return " ".join(w for w in words if w not in self.dropped and w not in _CALENDAR)


def clauses(reason: str, cleaner: Cleaner) -> list[str]:
    """Split a reason into clauses (one call can raise several issues) and clean each."""
    out: list[str] = []
    for part in _SPLIT.split(reason or ""):
        words = cleaner.clean(part).split()
        content = [w for w in words if w not in ENGLISH_STOP_WORDS]
        if not content:
            continue
        if len(content) < 2 and out:
            out[-1] = f"{out[-1]} {' '.join(words)}"
        else:
            out.append(" ".join(words))
    return out


# ---------------------------------------------------------------- fitted issue models
class IssueModel:
    """One fitted discovery approach. assign(reasons) -> list of issue-id sets with weights."""

    def __init__(self, approach: str, k: int, cleaner: Cleaner, seed: int = 0, embed=None) -> None:
        self.approach, self.k, self.cleaner, self.seed, self.embed = approach, k, cleaner, seed, embed

    # -- fit
    def fit(self, reasons: list[str]) -> "IssueModel":
        if self.approach in ("nmf", "lda"):
            kind = TfidfVectorizer if self.approach == "nmf" else CountVectorizer
            self.vec = _vectorizer(kind, **({"sublinear_tf": True} if kind is TfidfVectorizer else {}))
            X = self.vec.fit_transform([self.cleaner.clean(r) for r in reasons])
            if self.approach == "nmf":
                self.model = NMF(self.k, init="nndsvda", random_state=self.seed, max_iter=400)
            else:
                self.model = LatentDirichletAllocation(self.k, learning_method="batch", random_state=self.seed, max_iter=30)
            W = self.model.fit_transform(X)
            self.components = self.model.components_
            # Topic scale: a topic's typical weight when it is present. Shares are computed on
            # scaled weights so topics with common words are not drowned out by rarer ones.
            self.scale = np.array([max(np.percentile(col[col > 1e-6], 90), 1e-9) if (col > 1e-6).any() else 1.0 for col in W.T])
            return self
        units, _ = self._units(reasons)
        Z = self._embed_fit(units)
        self.model = KMeans(self.k, n_init=4, random_state=self.seed).fit(Z)
        return self

    def _units(self, reasons):
        units, owner = [], []
        for i, reason in enumerate(reasons):
            for c in clauses(reason, self.cleaner):
                units.append(c)
                owner.append(i)
        return units, np.array(owner)

    def _embed_fit(self, units):
        if self.approach == "minilm_kmeans":
            return self.embed(units)
        self.vec = TfidfVectorizer(token_pattern=TOKEN, stop_words="english", min_df=5, ngram_range=(1, 2), sublinear_tf=True)
        X = self.vec.fit_transform(units)
        if self.approach == "lsa_kmeans":
            self.svd = TruncatedSVD(min(100, X.shape[1] - 1), random_state=self.seed)
            return Normalizer().fit_transform(self.svd.fit_transform(X))
        return X

    def _embed(self, units):
        if self.approach == "minilm_kmeans":
            return self.embed(units)
        X = self.vec.transform(units)
        if self.approach == "lsa_kmeans":
            return Normalizer().transform(self.svd.transform(X))
        return X

    # -- assign
    def assign(self, reasons: list[str]) -> list[dict[int, float]]:
        """Issues per reason text as {issue_id: share}; empty reason -> {}."""
        if self.approach in ("nmf", "lda"):
            W = self.model.transform(self.vec.transform([self.cleaner.clean(r) for r in reasons])) / self.scale
            out = []
            for reason, row in zip(reasons, W):
                total = row.sum()
                if not reason or total <= 0:
                    out.append({})
                    continue
                share = row / total
                keep = [j for j in np.argsort(-share)[:MAX_ISSUES] if share[j] >= MIX_SHARE] or [int(np.argmax(share))]
                out.append({int(j): round(float(share[j]), 3) for j in keep})
            return out
        units, owner = self._units(reasons)
        labels = self.model.predict(self._embed(units)) if units else np.array([], dtype=int)
        out: list[dict[int, float]] = [{} for _ in reasons]
        for i, lab in zip(owner, labels):
            if reasons[i]:
                out[i][int(lab)] = out[i].get(int(lab), 0) + 1
        for d in out:
            n = sum(d.values())
            for key in list(d):
                d[key] = round(d[key] / n, 3)
            if len(d) > MAX_ISSUES:
                for key in sorted(d, key=d.get)[: len(d) - MAX_ISSUES]:
                    del d[key]
        return out

    # -- describe
    def top_terms(self, reasons: list[str], assignments: list[dict[int, float]], counter: CountVectorizer, n: int = 10) -> list[list[str]]:
        """Top terms per issue by class-based TF-IDF over the reasons assigned to it (same for all approaches)."""
        X = counter.transform([self.cleaner.clean(r) for r in reasons])
        vocab = counter.get_feature_names_out()
        A = np.zeros((len(assignments), self.k))
        for i, a in enumerate(assignments):
            for j, w in a.items():
                A[i, j] = w
        M = np.asarray((X.T @ A).T)
        tf = M / np.maximum(M.sum(1, keepdims=True), 1e-9)
        idf = np.log(1 + M.sum(1).mean() / np.maximum(M.sum(0), 1e-9))
        score = tf * idf
        return [[vocab[t] for t in np.argsort(-score[j])[:n] if score[j, t] > 0] for j in range(self.k)]


# ---------------------------------------------------------------- metrics
def npmi_coherence(top_terms: list[list[str]], binary_docs, vocab_index: dict[str, int]) -> float:
    n_docs = binary_docs.shape[0]
    df = np.asarray(binary_docs.sum(0)).ravel()
    scores = []
    for terms in top_terms:
        idx = [vocab_index[t] for t in terms if t in vocab_index]
        pair = []
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                co = binary_docs[:, idx[a]].multiply(binary_docs[:, idx[b]]).sum()
                if co == 0:
                    pair.append(-1.0)
                    continue
                p_ab = co / n_docs
                p_a, p_b = df[idx[a]] / n_docs, df[idx[b]] / n_docs
                pair.append(math.log(p_ab / (p_a * p_b)) / -math.log(p_ab) if p_ab < 1 else 1.0)
        if pair:
            scores.append(float(np.mean(pair)))
    return round(float(np.mean(scores)), 4) if scores else float("nan")


def _indicator(assignments: list[dict[int, float]], k: int) -> np.ndarray:
    Y = np.zeros((len(assignments), k), dtype=int)
    for i, a in enumerate(assignments):
        for j in a:
            Y[i, j] = 1
    return Y


def matched_jaccard(A: np.ndarray, B: np.ndarray) -> float:
    inter = A.T @ B
    union = A.sum(0)[:, None] + B.sum(0)[None, :] - inter
    J = np.where(union > 0, inter / np.maximum(union, 1), 0.0)
    rows, cols = linear_sum_assignment(-J)
    return float(J[rows, cols].mean())


def learnability(Y_tr: np.ndarray, Y_te: np.ndarray, text_tr: list[str], text_te: list[str]) -> dict:
    keep = (Y_tr.sum(0) >= 5) & (Y_tr.sum(0) < len(Y_tr))
    vec = TfidfVectorizer(token_pattern=TOKEN, ngram_range=(1, 2), min_df=5, max_features=60000, sublinear_tf=True)
    X_tr, X_te = vec.fit_transform(text_tr), vec.transform(text_te)
    clf = OneVsRestClassifier(LogisticRegression(C=4.0, max_iter=2000), n_jobs=-1).fit(X_tr, Y_tr[:, keep])
    pred = at_least_one(clf.predict_proba(X_te))
    return {
        "macro_f1": round(float(f1_score(Y_te[:, keep], pred, average="macro", zero_division=0)), 4),
        "micro_f1": round(float(f1_score(Y_te[:, keep], pred, average="micro", zero_division=0)), 4),
    }


def at_least_one(proba: np.ndarray, threshold: float = 0.5) -> np.ndarray:
    pred = (proba >= threshold).astype(int)
    empty = pred.sum(1) == 0
    pred[empty, proba[empty].argmax(1)] = 1
    return pred


# ---------------------------------------------------------------- benchmark
def term_counter(cleaner: Cleaner, reasons: list[str]) -> CountVectorizer:
    return CountVectorizer(token_pattern=TOKEN, stop_words="english", min_df=5, max_df=0.3, ngram_range=(1, 2), binary=True).fit(
        [cleaner.clean(r) for r in reasons]
    )


def benchmark(reasons_tr, reasons_te, cust_tr, cust_te, embed, cleaner: Cleaner, *, approaches=APPROACHES, k_grid=K_GRID, log=print) -> tuple[list[dict], dict]:
    counter = term_counter(cleaner, reasons_tr)
    binary = counter.transform([cleaner.clean(r) for r in reasons_tr]).tocsc()
    vocab_index = {t: i for i, t in enumerate(counter.get_feature_names_out())}
    rng = np.random.default_rng(0)
    subsamples = [rng.choice(len(reasons_tr), size=int(0.8 * len(reasons_tr)), replace=False) for _ in range(3)]
    results, fitted = [], {}
    for approach in approaches:
        for k in k_grid:
            started = time.perf_counter()
            model = IssueModel(approach, k, cleaner, embed=embed).fit(reasons_tr)
            a_tr, a_te = model.assign(reasons_tr), model.assign(reasons_te)
            Y_tr, Y_te = _indicator(a_tr, k), _indicator(a_te, k)
            terms = model.top_terms(reasons_tr, a_tr, counter)
            stab = []
            for s, idx in enumerate(subsamples):
                sub = IssueModel(approach, k, cleaner, seed=s + 1, embed=embed).fit([reasons_tr[i] for i in idx])
                stab.append(matched_jaccard(Y_tr, _indicator(sub.assign(reasons_tr), k)))
            learn = learnability(Y_tr, Y_te, cust_tr, cust_te)
            sizes = Y_tr.sum(0)
            row = {
                "approach": approach,
                "k": k,
                "coherence_npmi": npmi_coherence(terms, binary, vocab_index),
                "stability": round(float(np.mean(stab)), 4),
                "learnability_macro_f1": learn["macro_f1"],
                "learnability_micro_f1": learn["micro_f1"],
                "issues_per_call": round(float(Y_tr.sum(1).mean()), 3),
                "multi_issue_share": round(float((Y_tr.sum(1) > 1).mean()), 4),
                "smallest_issue_share": round(float(sizes.min() / len(Y_tr)), 4),
                "seconds": round(time.perf_counter() - started, 1),
            }
            results.append(row)
            fitted[(approach, k)] = model
            log(f"  {approach:14s} K={k:2d}  coherence={row['coherence_npmi']:.3f}  stability={row['stability']:.3f}  "
                f"learn macroF1={row['learnability_macro_f1']:.3f}  issues/call={row['issues_per_call']:.2f}  {row['seconds']}s")
    # Selection: mean rank over the three criteria (all "higher is better").
    for key in ("coherence_npmi", "stability", "learnability_macro_f1"):
        order = sorted(results, key=lambda r: -r[key])
        for rank, r in enumerate(order, 1):
            r[f"rank_{key}"] = rank
    for r in results:
        r["mean_rank"] = round((r["rank_coherence_npmi"] + r["rank_stability"] + r["rank_learnability_macro_f1"]) / 3, 2)
    # Ties go to the issue set the voice agent can detect best from the customer's words.
    results.sort(key=lambda r: (r["mean_rank"], -r["learnability_macro_f1"], r["k"]))
    return results, fitted


# ---------------------------------------------------------------- live detectors (customer words -> issues)
def detector_benchmark(cust_tr, cust_te, Y_tr, Y_te, emb_tr=None, emb_te=None) -> list[dict]:
    """Every approach family predicting the discovered issues from the customer's words alone."""
    from sklearn.linear_model import RidgeClassifier, SGDClassifier
    from sklearn.naive_bayes import ComplementNB
    from sklearn.svm import LinearSVC

    keep = (Y_tr.sum(0) >= 5) & (Y_tr.sum(0) < len(Y_tr))
    Y_tr, Y_te = Y_tr[:, keep], Y_te[:, keep]
    word = lambda: TfidfVectorizer(token_pattern=TOKEN, ngram_range=(1, 2), min_df=5, max_features=60000, sublinear_tf=True)  # noqa: E731
    char = lambda: TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=10, max_features=80000, sublinear_tf=True)  # noqa: E731
    out = []

    def run(id_, family, summary, fn):
        started = time.perf_counter()
        pred = fn()
        out.append(
            {
                "id": id_,
                "family": family,
                "summary": summary,
                "macro_f1": round(float(f1_score(Y_te, pred, average="macro", zero_division=0)), 4),
                "micro_f1": round(float(f1_score(Y_te, pred, average="micro", zero_division=0)), 4),
                "samples_f1": round(float(f1_score(Y_te, pred, average="samples", zero_division=0)), 4),
                "seconds": round(time.perf_counter() - started, 1),
            }
        )

    def proba_model(vec, base):
        X_tr = vec.fit_transform(cust_tr)
        return at_least_one(OneVsRestClassifier(base, n_jobs=-1).fit(X_tr, Y_tr).predict_proba(vec.transform(cust_te)))

    def decision_model(vec, base):
        X_tr = vec.fit_transform(cust_tr)
        score = OneVsRestClassifier(base, n_jobs=-1).fit(X_tr, Y_tr).decision_function(vec.transform(cust_te))
        pred = (score > 0).astype(int)
        empty = pred.sum(1) == 0
        pred[empty, score[empty].argmax(1)] = 1
        return pred

    def lsa():
        vec = word()
        svd = TruncatedSVD(200, random_state=0)
        norm = Normalizer()
        Z_tr = norm.fit_transform(svd.fit_transform(vec.fit_transform(cust_tr)))
        Z_te = norm.transform(svd.transform(vec.transform(cust_te)))
        return at_least_one(OneVsRestClassifier(LogisticRegression(C=4.0, max_iter=3000), n_jobs=-1).fit(Z_tr, Y_tr).predict_proba(Z_te))

    def union():
        from sklearn.pipeline import make_union

        return proba_model(make_union(word(), char()), LogisticRegression(C=4.0, max_iter=3000))

    run("word_tfidf_lr", "Supervised ML", "Word TF-IDF + logistic regression, one model per issue", lambda: proba_model(word(), LogisticRegression(C=4.0, max_iter=3000)))
    run("char_word_lr", "Supervised ML", "Character + word TF-IDF + logistic regression", union)
    run("char_svm", "Supervised ML", "Character TF-IDF + linear SVM", lambda: decision_model(char(), LinearSVC(C=0.5)))
    run("word_ridge", "Supervised ML", "Word TF-IDF + ridge classifier", lambda: decision_model(word(), RidgeClassifier(alpha=1.0)))
    run("lsa_lr", "Semantic ML", "LSA (TF-IDF -> SVD 200) + logistic regression", lsa)
    run("char_sgd", "Supervised ML", "Character TF-IDF + SGD (modified Huber)", lambda: decision_model(char(), SGDClassifier(loss="modified_huber", alpha=1e-5, random_state=0)))
    run("complement_nb", "Supervised ML", "Word TF-IDF + complement naive Bayes", lambda: proba_model(word(), ComplementNB(alpha=0.3)))
    if emb_tr is not None:
        run("minilm_lr", "Semantic ML", "Frozen MiniLM sentence embeddings + logistic regression", lambda: at_least_one(OneVsRestClassifier(LogisticRegression(C=4.0, max_iter=3000), n_jobs=-1).fit(emb_tr, Y_tr).predict_proba(emb_te)))
    out.append({"id": "svm_topk_llm_rerank", "family": "Hybrid", "summary": "SVM top-k + LLM reranking (team beta's best); needs the SPS GPU LLM", "macro_f1": None, "micro_f1": None, "samples_f1": None, "seconds": None})
    return sorted(out, key=lambda r: -(r["macro_f1"] if r["macro_f1"] is not None else -1))
