"""Discover agent behaviors from the data and learn which ones go with resolution, per issue mix.

No behavior keyword lists. Two complementary versions:

A. Behavior types (unsupervised, then adjusted effects)
   Units: agent sentences from the first 75% of each call's turns (the closing happens *because*
   a call went well, so it must not count as a cause). Sentences are grouped into behavior types:
     tfidf_kmeans   word 1-2gram TF-IDF, k-means
     lsa_kmeans     TF-IDF -> truncated SVD (LSA), k-means
     minilm_kmeans  MiniLM sentence embeddings, k-means
     nmf            TF-IDF + non-negative matrix factorisation (sentence -> strongest component)
   at several K. Each (approach, K) is scored on
     coherence       NPMI of each type's top terms over the sentences
     stability       refit on 3 random 80% subsamples; matched Jaccard of type memberships
     outcome_signal  AUC on March of logistic regression: call's behavior types + issue mix -> resolved
   and the lowest mean rank wins (ties -> higher outcome signal).
   Effects: logistic regression of resolved on behavior types + issue mix + controls (log turns,
   prior contacts, agent talk share, month) + agent fixed effects. A second model adds
   behavior x issue interactions (L2-shrunk toward the overall effect), so the effect for a call
   about escrow + insurance = main effect + escrow interaction + insurance interaction.
   95% CIs from an agent-clustered bootstrap. Fitted separately on Jan-Feb (discovery) and March
   (replication): "supported" needs both CIs to exclude 1 in the same direction.

B. Outcome text models (supervised)
   Agent text (same sentences) -> resolved with every model family (TF-IDF LR, SVM, ridge, LSA,
   naive Bayes, MiniLM, behavior-type LR, hybrid), train Jan-Feb, test March. The best linear text
   model then scores each agent sentence by its contribution, giving the lines that go with
   resolution (and with non-resolution) per issue mix, and a cross-check against version A.

Observational data: these are associations adjusted for issue, call length and agent, not proven causes.
"""
from __future__ import annotations

import math
import re
import time
from collections import Counter, defaultdict

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.cluster import KMeans
from sklearn.decomposition import NMF, TruncatedSVD
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import normalize as l2

from app.services.sps.discovery import _PLACEHOLDER, matched_jaccard, npmi_coherence

APPROACHES = ("tfidf_kmeans", "lsa_kmeans", "minilm_kmeans", "nmf")
K_GRID = (20, 30, 40, 60)
WORD = r"(?u)\b[a-zA-Z][a-zA-Z']*\b"
ELIGIBLE_FRACTION = 0.75
FIT_SAMPLE = 50000
MIN_ARM = 30
_SENT = re.compile(r"(?<=[.!?])\s+")


# ---------------------------------------------------------------- units
def normalize(text: str) -> str:
    return " ".join(re.findall(WORD, _PLACEHOLDER.sub(" ", text or "").lower()))


def agent_units(turns: list[dict], fraction: float = ELIGIBLE_FRACTION, max_words: int = 30) -> list[tuple[int, float, str]]:
    """(turn number, relative position 0-1, sentence) for agent sentences in the first `fraction` of turns."""
    cut = max(1, int(len(turns) * fraction))
    last = max(len(turns) - 1, 1)
    out = []
    for i, turn in enumerate(turns[:cut]):
        if turn["speaker"] != "Agent":
            continue
        for sentence in _SENT.split(turn["text"]):
            words = sentence.split()
            for start in range(0, len(words), max_words):
                chunk = " ".join(words[start : start + max_words])
                if len(normalize(chunk).split()) >= 3:
                    out.append((i + 1, round(i / last, 3), chunk))
    return out


# Terms in more than MAX_DF of agent sentences ("the", "you", "is") are filler, not behavior; the cut-off
# is a frequency learned from the data, not a stop-word list, so phrases like "let me" and "business days" stay.
MAX_DF = 0.1


def sentence_vectorizer() -> TfidfVectorizer:
    return TfidfVectorizer(token_pattern=WORD, ngram_range=(1, 2), min_df=10, max_df=MAX_DF, sublinear_tf=True, max_features=50000)


def sentence_counter() -> CountVectorizer:
    return CountVectorizer(token_pattern=WORD, ngram_range=(1, 2), min_df=10, max_df=MAX_DF, binary=True, max_features=50000)


# ---------------------------------------------------------------- behavior type models
class BehaviorModel:
    """One fitted grouping of agent sentences. Labels -1 = no type (empty NMF row)."""

    def __init__(self, approach: str, k: int, vec: TfidfVectorizer, seed: int = 0, n_init: int = 3) -> None:
        self.approach, self.k, self.vec, self.seed, self.n_init = approach, k, vec, seed, n_init
        self.encoder = None  # set for live use of minilm_kmeans

    def fit_matrix(self, X, E=None) -> "BehaviorModel":
        if self.approach == "nmf":
            self.model = NMF(self.k, init="nndsvda", random_state=self.seed, max_iter=300).fit(X)
            return self
        # Full k-means: mini-batch k-means collapsed into one cluster for some seeds on sparse TF-IDF.
        self.model = KMeans(self.k, n_init=self.n_init, random_state=self.seed).fit(self._space(X, E, fit=True))
        return self

    def _space(self, X, E, fit=False):
        if self.approach == "minilm_kmeans":
            return E
        if self.approach == "lsa_kmeans":
            if fit:
                self.svd = TruncatedSVD(100, random_state=self.seed).fit(X)
            return l2(self.svd.transform(X))
        return X

    def predict_matrix(self, X, E=None, batch: int = 50000) -> tuple[np.ndarray, np.ndarray]:
        """(labels, typicality) where typicality is higher for sentences closer to their type's centre."""
        labels, typ = [], []
        for start in range(0, X.shape[0], batch):
            Xb = X[start : start + batch]
            Eb = None if E is None else E[start : start + batch]
            if self.approach == "nmf":
                W = self.model.transform(Xb)
                lab = W.argmax(1)
                score = W.max(1)
                lab[score <= 1e-9] = -1
            else:
                D = self.model.transform(self._space(Xb, Eb))
                lab = D.argmin(1)
                score = -D.min(1)
            labels.append(lab)
            typ.append(score)
        return np.concatenate(labels).astype(int), np.concatenate(typ)

    def predict(self, sentences: list[str]) -> np.ndarray:
        texts = [normalize(s) for s in sentences]
        E = None
        if self.approach == "minilm_kmeans":
            if self.encoder is None:
                raise RuntimeError("set model.encoder (MiniLM.encode) for live use")
            E = self.encoder(texts)
        return self.predict_matrix(self.vec.transform(texts), E)[0]


def top_terms(binary_counts, labels: np.ndarray, k: int, vocab: np.ndarray, n: int = 10) -> list[list[str]]:
    """Class-based TF-IDF: terms frequent in a type and rare in the others."""
    valid = labels >= 0
    A = csr_matrix((np.ones(valid.sum()), (np.flatnonzero(valid), labels[valid])), shape=(len(labels), k))
    M = np.asarray((binary_counts.T @ A).T.todense())
    tf = M / np.maximum(M.sum(1, keepdims=True), 1e-9)
    idf = np.log(1 + M.sum(1).mean() / np.maximum(M.sum(0), 1e-9))
    score = tf * idf
    return [[vocab[t] for t in np.argsort(-score[j])[:n] if score[j, t] > 0] for j in range(k)]


def call_matrix(labels: np.ndarray, owner: np.ndarray, n_calls: int, k: int) -> csr_matrix:
    """Calls x behavior types, 1 if the agent used the type in the call."""
    valid = labels >= 0
    M = csr_matrix((np.ones(valid.sum()), (owner[valid], labels[valid])), shape=(n_calls, k))
    M.data[:] = 1
    return M.tocsr()


def one_hot(labels: np.ndarray, k: int) -> np.ndarray:
    Y = np.zeros((len(labels), k), dtype=int)
    ok = labels >= 0
    Y[np.flatnonzero(ok), labels[ok]] = 1
    return Y


def _auc(y, p) -> float:
    return round(float(roc_auc_score(y, p)), 4) if len(set(y)) == 2 else float("nan")


def outcome_signal(B: csr_matrix, I: np.ndarray, y: np.ndarray, tr: np.ndarray, te: np.ndarray) -> float:
    X = hstack([B, csr_matrix(I)]).tocsr()
    model = LogisticRegression(C=1.0, max_iter=3000).fit(X[tr], y[tr])
    return _auc(y[te], model.predict_proba(X[te])[:, 1])


def benchmark(X_all, E_all, owner: np.ndarray, sent_is_train: np.ndarray, fit_idx: np.ndarray, counts_fit, vocab,
              I: np.ndarray, y: np.ndarray, tr: np.ndarray, te: np.ndarray, *,
              approaches=APPROACHES, k_grid=K_GRID, vec=None, log=print) -> tuple[list[dict], dict]:
    """Score every (approach, K). Fitting uses only `fit_idx` (Jan-Feb sentences)."""
    n_calls = len(y)
    X_fit = X_all[fit_idx]
    E_fit = None if E_all is None else E_all[fit_idx]
    binary = counts_fit.tocsc()
    vocab_index = {t: i for i, t in enumerate(vocab)}
    rng = np.random.default_rng(0)
    subs = [rng.choice(len(fit_idx), size=int(0.8 * len(fit_idx)), replace=False) for _ in range(3)]
    results, fitted = [], {}
    for approach in approaches:
        if approach == "minilm_kmeans" and E_all is None:
            log("  minilm_kmeans skipped (no embeddings)")
            continue
        for k in k_grid:
            started = time.perf_counter()
            model = BehaviorModel(approach, k, vec).fit_matrix(X_fit, E_fit)
            lab_fit, _ = model.predict_matrix(X_fit, E_fit)
            terms = top_terms(counts_fit, lab_fit, k, vocab)
            stab = []
            for s, idx in enumerate(subs):
                sub = BehaviorModel(approach, k, vec, seed=s + 1).fit_matrix(X_fit[idx], None if E_fit is None else E_fit[idx])
                stab.append(matched_jaccard(one_hot(lab_fit, k), one_hot(sub.predict_matrix(X_fit, E_fit)[0], k)))
            labels, _ = model.predict_matrix(X_all, E_all)
            B = call_matrix(labels, owner, n_calls, k)
            sizes = np.bincount(lab_fit[lab_fit >= 0], minlength=k)
            row = {
                "approach": approach,
                "k": k,
                "coherence_npmi": npmi_coherence(terms, binary, vocab_index),
                "stability": round(float(np.mean(stab)), 4),
                "outcome_signal_auc": outcome_signal(B, I, y, tr, te),
                "types_per_call": round(float(B[tr].sum(1).mean()), 2),
                "smallest_type_share": round(float(sizes.min() / max(sizes.sum(), 1)), 4),
                "largest_type_share": round(float(sizes.max() / max(sizes.sum(), 1)), 4),
                "seconds": round(time.perf_counter() - started, 1),
            }
            results.append(row)
            fitted[(approach, k)] = model
            log(f"  {approach:14s} K={k:2d}  coherence={row['coherence_npmi']:.3f}  stability={row['stability']:.3f}  "
                f"outcome AUC={row['outcome_signal_auc']:.3f}  types/call={row['types_per_call']:.1f}  {row['seconds']}s")
    for key in ("coherence_npmi", "stability", "outcome_signal_auc"):
        for rank, r in enumerate(sorted(results, key=lambda r: -r[key]), 1):
            r[f"rank_{key}"] = rank
    for r in results:
        r["mean_rank"] = round((r["rank_coherence_npmi"] + r["rank_stability"] + r["rank_outcome_signal_auc"]) / 3, 2)
    results.sort(key=lambda r: (r["mean_rank"], -r["outcome_signal_auc"], r["k"]))
    return results, fitted


# ---------------------------------------------------------------- adjusted effects
def design(B: csr_matrix, I: np.ndarray, C: np.ndarray, A: csr_matrix, interactions: bool) -> csr_matrix:
    """Columns: [behaviors (K) | behavior x issue (K per issue, issue-major) | issues | controls | agents]."""
    blocks = [B]
    if interactions:
        blocks += [B.multiply(csr_matrix(I[:, [j]])) for j in range(I.shape[1])]
    blocks += [csr_matrix(I), csr_matrix(C), A]
    return hstack(blocks).tocsr()


def _coefs(X, y, n_keep: int) -> np.ndarray:
    if len(set(y)) < 2:
        return np.full(n_keep, np.nan)
    return LogisticRegression(C=1.0, max_iter=3000).fit(X, y).coef_[0][:n_keep]


def fit_effects(B, I, C, A, y, agents: np.ndarray, *, interactions: bool, boot: int = 100, seed: int = 0, n_jobs: int = -1) -> dict:
    """Point coefficients and agent-clustered bootstrap draws for the behavior (and interaction) columns."""
    from joblib import Parallel, delayed

    k, m = B.shape[1], I.shape[1]
    n_keep = k * (1 + m) if interactions else k
    X = design(B, I, C, A, interactions)
    point = _coefs(X, y, n_keep)
    groups = defaultdict(list)
    for i, a in enumerate(agents):
        groups[a].append(i)
    keys = list(groups)
    rng = np.random.default_rng(seed)
    samples = [np.concatenate([groups[keys[j]] for j in rng.integers(0, len(keys), len(keys))]) for _ in range(boot)]
    draws = Parallel(n_jobs=n_jobs)(delayed(_coefs)(X[idx], y[idx], n_keep) for idx in samples)
    return {"point": point, "draws": np.vstack(draws) if draws else np.zeros((0, n_keep)), "k": k, "m": m, "interactions": interactions}


def mix_effect(fit: dict, behavior: int, mix: tuple[int, ...] | None) -> dict:
    """Odds ratio + 95% CI for a behavior; with a mix, add that mix's interaction terms."""
    k = fit["k"]
    cols = [behavior]
    if mix and fit["interactions"]:
        cols += [k * (1 + j) + behavior for j in mix]
    est = float(fit["point"][cols].sum())
    d = fit["draws"][:, cols].sum(1) if len(fit["draws"]) else np.array([])
    d = d[~np.isnan(d)]
    lo, hi = (np.percentile(d, [2.5, 97.5]) if len(d) >= 20 else (float("nan"), float("nan")))
    return {"odds_ratio": round(math.exp(est), 3), "or_ci": [round(math.exp(lo), 3), round(math.exp(hi), 3)]}


def verdict(d: dict, r: dict) -> str:
    d_lo, d_hi = d["or_ci"]
    r_lo, r_hi = r["or_ci"]
    if d_lo > 1 and r_lo > 1:
        return "supported_positive"
    if d_hi < 1 and r_hi < 1:
        return "supported_negative"
    if d_lo > 1 and r["odds_ratio"] > 1:
        return "suggestive_positive"
    if d_hi < 1 and r["odds_ratio"] < 1:
        return "suggestive_negative"
    return "no_reliable_effect"


def frequent_mixes(issue_sets: list[frozenset], min_calls: int = 100, max_size: int = 2) -> list[tuple[int, ...]]:
    """Single issues and issue pairs that occur together in at least `min_calls` calls."""
    count: Counter = Counter()
    for s in issue_sets:
        items = sorted(s)
        for a in items:
            count[(a,)] += 1
        if max_size >= 2:
            for x in range(len(items)):
                for y in range(x + 1, len(items)):
                    count[(items[x], items[y])] += 1
    return [mix for mix, n in sorted(count.items(), key=lambda kv: (len(kv[0]), -kv[1])) if n >= min_calls]


# ---------------------------------------------------------------- version B: outcome text models
def outcome_text_benchmark(docs: list[str], B, I, C, A, emb, y, tr, te) -> tuple[list[dict], dict]:
    """Every model family: agent text (+ issue mix + controls) -> resolved. Returns (results, fitted word LR)."""
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.dummy import DummyClassifier
    from sklearn.linear_model import RidgeClassifier, SGDClassifier
    from sklearn.naive_bayes import ComplementNB
    from sklearn.pipeline import make_union
    from sklearn.svm import LinearSVC

    y_tr, y_te = y[tr], y[te]
    d_tr, d_te = [docs[i] for i in tr], [docs[i] for i in te]
    IC = csr_matrix(np.hstack([I, C]))
    IC_tr, IC_te = IC[tr], IC[te]
    results = []
    keep = {}

    def record(id_, family, summary, fn):
        started = time.perf_counter()
        p = np.clip(np.asarray(fn(), dtype=float), 1e-6, 1 - 1e-6)
        results.append({
            "id": id_, "family": family, "summary": summary,
            "auc": _auc(y_te, p),
            "pr_auc": round(float(average_precision_score(y_te, p)), 4),
            "brier": round(float(brier_score_loss(y_te, p)), 4),
            "seconds": round(time.perf_counter() - started, 1),
        })

    def word():
        return TfidfVectorizer(token_pattern=WORD, ngram_range=(1, 2), min_df=5, max_df=0.9, sublinear_tf=True, max_features=60000)

    def char():
        return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=10, max_features=80000, sublinear_tf=True)

    def text(vec, model, *, controls=True, calibrate=False, name=None):
        T_tr, T_te = vec.fit_transform(d_tr), vec.transform(d_te)
        if controls:
            T_tr, T_te = hstack([T_tr, IC_tr]).tocsr(), hstack([T_te, IC_te]).tocsr()
        if calibrate:
            model = CalibratedClassifierCV(model, cv=3, method="sigmoid")
        model.fit(T_tr, y_tr)
        if name:
            keep[name] = (vec, model)
        return model.predict_proba(T_te)[:, 1]

    def dense(Z):
        return LogisticRegression(C=1.0, max_iter=3000).fit(Z[tr], y_tr).predict_proba(Z[te])[:, 1]

    def lsa():
        vec = word()
        svd = TruncatedSVD(200, random_state=0)
        L_tr = l2(svd.fit_transform(vec.fit_transform(d_tr)))
        L_te = l2(svd.transform(vec.transform(d_te)))
        X_tr, X_te = hstack([csr_matrix(L_tr), IC_tr]).tocsr(), hstack([csr_matrix(L_te), IC_te]).tocsr()
        return LogisticRegression(max_iter=3000).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]

    def hybrid():
        vec = word()
        X_tr = hstack([vec.fit_transform(d_tr), B[tr], IC_tr]).tocsr()
        X_te = hstack([vec.transform(d_te), B[te], IC_te]).tocsr()
        return LogisticRegression(C=2.0, max_iter=3000).fit(X_tr, y_tr).predict_proba(X_te)[:, 1]

    record("prior", "Baseline", "Base rate only", lambda: DummyClassifier(strategy="prior").fit(np.zeros((len(y_tr), 1)), y_tr).predict_proba(np.zeros((len(y_te), 1)))[:, 1])
    record("issue_controls_lr", "Baseline", "Issue mix + call length + prior contacts + talk share (no wording)", lambda: dense(IC))
    record("agent_fe_lr", "Baseline", "Issue mix + controls + which agent took the call (no wording)", lambda: dense(hstack([IC, A]).tocsr()))
    record("behavior_types_lr", "Discovered behaviors", "Discovered behavior types (version A) + issue mix + controls", lambda: dense(hstack([B, IC]).tocsr()))
    record("word_tfidf_lr", "Supervised ML", "Word 1-2gram TF-IDF + issue mix + controls, logistic regression", lambda: text(word(), LogisticRegression(C=2.0, max_iter=3000), name="word_tfidf_lr"))
    record("char_word_lr", "Supervised ML", "Character + word TF-IDF + issue mix + controls, logistic regression", lambda: text(make_union(char(), word()), LogisticRegression(C=2.0, max_iter=3000)))
    record("char_svm", "Supervised ML", "Character TF-IDF + issue mix + controls, linear SVM (calibrated)", lambda: text(char(), LinearSVC(C=0.1), calibrate=True))
    record("word_ridge", "Supervised ML", "Word TF-IDF + issue mix + controls, ridge (calibrated)", lambda: text(word(), RidgeClassifier(alpha=3.0), calibrate=True))
    record("char_sgd", "Supervised ML", "Character TF-IDF + issue mix + controls, SGD (modified Huber)", lambda: text(char(), SGDClassifier(loss="modified_huber", alpha=5e-5, random_state=0)))
    record("complement_nb", "Supervised ML", "Word TF-IDF, complement naive Bayes (text only)", lambda: text(word(), ComplementNB(alpha=0.5), controls=False))
    record("lsa_lr", "Semantic ML", "LSA (TF-IDF -> SVD 200) + issue mix + controls, logistic regression", lsa)
    if emb is not None:
        record("minilm_lr", "Semantic ML", "Mean MiniLM embedding of agent sentences + issue mix + controls, logistic regression", lambda: dense(hstack([csr_matrix(emb), IC]).tocsr()))
    record("hybrid_types_tfidf_lr", "Hybrid", "Discovered behavior types + word TF-IDF + issue mix + controls", hybrid)
    results.append({"id": "llm_judge", "family": "Hybrid", "summary": "LLM reads the transcript and judges resolution: needs the SPS GPU model", "auc": None, "pr_auc": None, "brier": None, "seconds": None})
    results.sort(key=lambda r: -(r["auc"] if r["auc"] is not None and not math.isnan(r["auc"]) else -1))
    return results, keep


def sentence_contributions(vec, model, sentences: list[str], n_text: int) -> np.ndarray:
    """Contribution of each sentence to the text model's resolved score (dot product with text weights)."""
    coef = model.coef_[0][:n_text]
    out = []
    for start in range(0, len(sentences), 50000):
        out.append(vec.transform(sentences[start : start + 50000]) @ coef)
    return np.concatenate(out) if out else np.zeros(0)


def spearman(a, b) -> float:
    from scipy.stats import spearmanr

    ok = ~(np.isnan(a) | np.isnan(b))
    return round(float(spearmanr(np.asarray(a)[ok], np.asarray(b)[ok])[0]), 3) if ok.sum() >= 5 else float("nan")
