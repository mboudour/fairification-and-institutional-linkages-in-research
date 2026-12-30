"""Step 12 - H6 (EXPLORATORY): can library status be predicted from network position alone?

Memo s3 (H6): features = degree, P, c, b, Dref, Dcit, community membership (comm_g1);
gradient boosting, 5-fold stratified CV (repeated 5x); AUC vs a label-permutation baseline
(200 permutations); feature attribution (SHAP if installed, else permutation importance).
Negatives = control pool (papers in neither T1 nor T2), as in the matching design.
A logistic regression on the same features is reported as a simple reference model.

Run from the project root:
    PYTHONHASHSEED=0 python scripts/s12_ml.py
Outputs
    outputs/tables/s12_ml.csv, s12_importance.csv
    outputs/logs/s12_summary.txt   (UPLOAD THIS)
"""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.metrics import roc_auc_score
from sklearn.inspection import permutation_importance

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data/02_processed"
TAB = ROOT / "outputs/tables"
LOG = ROOT / "outputs/logs"
SEED, REPEATS, NPERM = 20261030, 5, 200

N = (pd.read_csv(PROC / "nodes_corpus.csv")[["dim_id", "lib_topic", "lib_author"]]
       .merge(pd.read_csv(PROC / "communities.csv")[["dim_id", "comm_g1"]], on="dim_id")
       .merge(pd.read_csv(PROC / "measures.csv"), on="dim_id"))
N["log_degree"] = np.log1p(N.degree)
comm_d = pd.get_dummies(N.comm_g1, prefix="comm").astype(int)
FEATS = ["log_degree", "P", "c", "b", "Dref", "Dcit"] + list(comm_d.columns)
X_all = pd.concat([N[FEATS[:6]], comm_d], axis=1)
pool = (N.lib_topic == 0) & (N.lib_author == 0)

def gbm():
    return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=3,
                                          class_weight="balanced", random_state=SEED)
def logit():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                         LogisticRegression(max_iter=2000, class_weight="balanced"))

def cv_auc(model_fn, X, y, seed):
    skf = StratifiedKFold(5, shuffle=True, random_state=seed)
    p = cross_val_predict(model_fn(), X, y, cv=skf, method="predict_proba")[:, 1]
    return roc_auc_score(y, p)

rows, imp_rows = [], []
rng = np.random.default_rng(SEED)
for tr, col in (("T1", "lib_topic"), ("T2", "lib_author")):
    m = (N[col] == 1) | pool
    X, y = X_all[m].values, N.loc[m, col].values
    for name, fn in (("gradient boosting", gbm), ("logistic", logit)):
        aucs = [cv_auc(fn, X, y, SEED + r) for r in range(REPEATS)]
        obs = float(np.mean(aucs))
        null = [cv_auc(fn, X, rng.permutation(y), SEED + 1000 + k) for k in range(NPERM if name == "gradient boosting" else 100)]
        rows.append(dict(treatment=tr, model=name, n_pos=int(y.sum()), n_neg=int((1 - y).sum()),
                         auc_mean=obs, auc_sd=float(np.std(aucs)), null_mean=float(np.mean(null)),
                         null_95=float(np.quantile(null, .95)), p_perm=(1 + np.sum(np.array(null) >= obs)) / (1 + len(null))))
        print(f"{tr} {name}: AUC {obs:.3f} | null {np.mean(null):.3f}")
    # attribution on the full-data GBM
    model = gbm().fit(X, y)
    try:
        import shap
        sv = shap.TreeExplainer(model).shap_values(X)
        sv = sv[1] if isinstance(sv, list) else sv
        vals, method = np.abs(sv).mean(axis=0), "mean |SHAP|"
    except Exception:
        pi = permutation_importance(model, X, y, scoring="roc_auc", n_repeats=20, random_state=SEED)
        vals, method = pi.importances_mean, "permutation importance (AUC drop)"
    for f, v in zip(X_all.columns, vals):
        imp_rows.append(dict(treatment=tr, feature=f, importance=float(v), method=method))

R = pd.DataFrame(rows); R.to_csv(TAB / "s12_ml.csv", index=False)
I = pd.DataFrame(imp_rows).sort_values(["treatment", "importance"], ascending=[True, False])
I.to_csv(TAB / "s12_importance.csv", index=False)
lines = ["H6: PREDICTING LIBRARY STATUS FROM NETWORK POSITION (5-fold CV x 5; permutation null)",
         R.round(4).to_string(index=False), "", "top features:"]
for tr in ("T1", "T2"):
    lines.append(f"{tr} ({I[I.treatment == tr].method.iloc[0]}): " +
                 "; ".join(f"{r.feature} {r.importance:.4f}" for r in I[I.treatment == tr].head(6).itertuples()))
(LOG / "s12_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))
