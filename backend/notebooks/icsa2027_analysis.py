# %% [markdown]
# # ICSA 2027 analysis
#
# Numbers, tables and figures for the ICSA 2027 version of the paper, computed from the consolidated
# results of 2026-10-06 (`results/generation`, `results/evaluation`) plus the heuristic metrics
# (`eval_heuristics*.csv`) and the text-complexity measures (`results/data_analysis`).
# Outputs go to `results/icsa2027/`.
#
# Differences w.r.t. `visualizations.ipynb` (the ESEM/PROFES analysis):
#
# * **No structural (graph) similarity** — dropped from the paper.
# * **Metric selection by calibration quality**, the same rule used by `human_evaluation.ipynb`:
#   a metric variant enters the estimate only if its out-of-fold F1 (positive class, all datasets)
#   is ≥ 0.7. This keeps intrinsic embedding (Qwen3-Embedding-4B / 8B), extrinsic embedding
#   (Qwen3-Embedding-4B) and the Gemini judge; it drops CodeBLEU, Qwen3-Embedding-8B extrinsic and GPT-5.2.
# * **One uniform LLM judge** (Gemini 3.1 Flash-Lite, intrinsic + extrinsic). It is the only eligible
#   judge that rated every generated diagram; the other eligible judges rated only their own or their
#   family's diagrams (Mistral accepts 100% of its own), so averaging them would give each generator a
#   different, partly self-assessing jury. The local family judges are used as a robustness check.
# * **π is computed on pooled diagrams** (Rogan–Gladen on the acceptance rate of all diagrams in a
#   group), per variant, then averaged within metric group (embedding, LLM judge).
# * **Headline measure π_valid** = parse rate × π_LLM on the parseable diagrams, i.e. the estimated share
#   of diagrams that are both syntactically valid and semantically correct. Rationale (see the
#   diagnostics cell): the LLM judges assess content and accept ~37% of diagrams that do not even parse,
#   while embedding similarity saturates (it measures topical alignment, every model is ≥ 0.8), so
#   neither alone measures "usable and correct". π_embedding and π_LLM over all diagrams are kept as
#   secondary measures.
# * **Strict-judge check**: GPT-5.2 (excluded by F1: it rejects most valid diagrams) is used only to
#   check that model *rankings* do not depend on the leniency of the uniform judge.
# * **Uncertainty**: 95% percentile intervals from a cluster bootstrap over the 17 specifications
#   (the independent units), not over individual diagrams.
# * **Generation speed** (characters/s) from the raw model output in `results/data`.

# %%
import json
import re
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd

warnings.filterwarnings('ignore')
pd.set_option('display.width', 200)
pd.set_option('display.max_columns', 40)

GEN_DIR = Path('../results/generation')
EVAL_DIR = Path('../results/evaluation')
DATA_DIR = Path('../results/data')
TEXT_DIR = Path('../results/data_analysis')
OUT_DIR = Path('../results/icsa2027')
OUT_DIR.mkdir(parents=True, exist_ok=True)

MIN_F1 = 0.7
N_BOOT = 2000
RNG = np.random.default_rng(42)

KEY = ['model', 'fs', 'gp', 'gcd', 'seed', 'dataset', 'item']

# %% [markdown]
# ## Helpers: normalized configuration key
#
# The result files encode a configuration differently (host prefix, `-q4_0` suffix, floats, strings),
# so everything is joined on a normalized key.

# %%
MODELS = [  # (key, label, family, size in B or None)
    ('gemini-3.1-flash-lite', 'Gemini\n3.1 FL', 'Cloud', None),
    ('gpt-5.2-2025-12-11', 'GPT\n5.2', 'Cloud', None),
    ('mistral-large-2512', 'Mistral\nLarge 3', 'Cloud', None),
    ('Qwen3-4B', '4B', 'Qwen3', 4),
    ('Qwen3-8B', '8B', 'Qwen3', 8),
    ('Qwen3-14B', '14B', 'Qwen3', 14),
    ('Qwen3-32B', '32B', 'Qwen3', 32),
    ('gemma-3-4b-it', '4B', 'Gemma3-IT', 4),
    ('gemma-3-12b-it', '12B', 'Gemma3-IT', 12),
    ('gemma-3-27b-it', '27B', 'Gemma3-IT', 27),
    ('gemma-3-4b-pt', '4B', 'Gemma3-PT', 4),
    ('gemma-3-12b-pt', '12B', 'Gemma3-PT', 12),
    ('gemma-3-27b-pt', '27B', 'Gemma3-PT', 27),
]
MODEL_ORDER = [m[0] for m in MODELS]
MODEL_LABEL = {m[0]: m[1] for m in MODELS}
MODEL_FAMILY = {m[0]: m[2] for m in MODELS}
MODEL_SIZE = {m[0]: m[3] for m in MODELS}
FAMILIES = ['Cloud', 'Qwen3', 'Gemma3-IT', 'Gemma3-PT']


def norm_model(name):
    s = re.sub(r'^[a-z]+__', '', str(name))
    return re.sub(r'[-_][Qq]\d\w*$', '', s)


def to_bool(x):
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return None
    s = str(x).strip().lower()
    if s in ('true', '1', '1.0'):
        return True
    if s in ('false', '0', '0.0'):
        return False
    return None


def add_key(df, model_col='generator model name'):
    out = df.copy()
    out['model'] = out[model_col].map(norm_model)
    out['fs'] = out['few shot numbers'].astype(float).astype(int)
    out['gp'] = out['grammar prompting'].map(to_bool)
    # string encoding: cloud models have no GCD, and None/NaN keys do not merge reliably across files
    out['gcd'] = out['grammar constrained decoding'].map(to_bool).map({True: 'yes', False: 'no'}).fillna('na')
    out['seed'] = out['seed'].astype(float).astype(int)
    out['dataset'] = out['dataset name']
    out['item'] = out['item name'].astype(str)
    return out


# %% [markdown]
# ## Calibration: selected metric variants

# %%
calib = pd.read_csv(EVAL_DIR / 'calibration_results.csv')
calib = calib[calib['dataset'] == 'all'].copy()
calib['variant'] = calib['model'].map(lambda m: None if pd.isna(m) else norm_model(str(m).split('/')[-1]))
calib['f1'] = calib['1__f1-score']
calib_table = calib[['metric', 'mode', 'variant', 'threshold', 'tpr', 'fpr', 'f1']].reset_index(drop=True)
calib_table['selected'] = calib_table['f1'] >= MIN_F1
calib_table.to_csv(OUT_DIR / 'calibration_selection.csv', index=False)
print(calib_table.round(3).to_string())

# Variants used in the main estimate. The LLM group uses the uniform judge only (see header).
UNIFORM_JUDGE = 'gemini-3.1-flash-lite'


def cal(metric, mode, variant=None):
    sel = calib_table[(calib_table.metric == metric) & (calib_table['mode'] == mode)]
    if variant is not None:
        sel = sel[sel.variant == variant]
    r = sel.iloc[0]
    return dict(threshold=r.threshold, tpr=r.tpr, fpr=r.fpr, f1=r.f1)


VARIANTS = {  # variant id -> (group, calibration)
    'emb_intr_4B': ('embedding', cal('embedding', 'intrinsic', 'Qwen3-Embedding-4B')),
    'emb_intr_8B': ('embedding', cal('embedding', 'intrinsic', 'Qwen3-Embedding-8B')),
    'emb_extr_4B': ('embedding', cal('embedding', 'extrinsic', 'Qwen3-Embedding-4B')),
    'llm_intr_gemini': ('llm', cal('llm', 'intrinsic', UNIFORM_JUDGE)),
    'llm_extr_gemini': ('llm', cal('llm', 'extrinsic', UNIFORM_JUDGE)),
}
for v, (g, c) in VARIANTS.items():
    assert c['f1'] >= MIN_F1, v
    print(f'{v:18s} {g:10s} thr={c["threshold"]:.3f} TPR={c["tpr"]:.3f} FPR={c["fpr"]:.3f} F1={c["f1"]:.3f}')

# %% [markdown]
# ## Per-diagram binary decisions
#
# One row per generated diagram (configuration × item), one column per selected variant.
# Extrinsic decisions are taken against the item's `base` ground truth, max over expert versions
# (a diagram matching either expert diagram is accepted). Missing scores count as rejections.

# %%
syntax = add_key(pd.read_csv(GEN_DIR / 'eval_syntax_correctness.csv'))
diagrams = syntax[KEY + ['is syntactically correct']].rename(columns={'is syntactically correct': 'parse'})
diagrams['parse'] = diagrams['parse'].map(to_bool).astype(float)
assert not diagrams.duplicated(KEY).any()
print(len(diagrams), 'diagrams')

emb = pd.read_csv(GEN_DIR / 'eval_embedding_matrix_flat.csv', low_memory=False)
emb = emb[(emb['dataset name'] == emb['comparison dataset name']) &
          (emb['item name'].astype(str) == emb['comparison item name'].astype(str))]
emb = add_key(emb)
emb['emb'] = emb['embedding model name'].str.split('/').str[-1]
for vid, emb_model, mode in [('emb_intr_4B', 'Qwen3-Embedding-4B', 'intrinsic'),
                             ('emb_intr_8B', 'Qwen3-Embedding-8B', 'intrinsic'),
                             ('emb_extr_4B', 'Qwen3-Embedding-4B', 'extrinsic')]:
    sub = emb[(emb['emb'] == emb_model) & (emb['compared with'] == mode)]
    if mode == 'extrinsic':
        sub = sub[sub['comparison diagram tag'] == 'base']
    s = sub.groupby(KEY, dropna=False)['cosine similarity value'].max()
    dec = (s >= VARIANTS[vid][1]['threshold']).astype(float).rename(vid)
    diagrams = diagrams.merge(dec.reset_index(), on=KEY, how='left')
    print(vid, 'coverage', diagrams[vid].notna().mean().round(4))
del emb

llm = pd.read_csv(GEN_DIR / 'eval_llm_binary.csv', low_memory=False)
llm = add_key(llm[llm['generator model name'] != 'identity'])  # drop judgements of the expert diagrams
llm['judge'] = llm['judge model name'].map(norm_model)
llm['dec'] = llm['decision'].map(to_bool)
llm['mode'] = llm['mode'].replace({'extrinsinc': 'extrinsic'})
llm = llm[(llm['mode'] == 'intrinsic') | (llm['comparison diagram tag'] == 'base')]
print('failed judge calls (no decision):', llm['dec'].isna().mean().round(4))
llm['dec'] = llm['dec'].fillna(False).astype(float)


def judge_decisions(judge, mode):
    sub = llm[(llm.judge == judge) & (llm['mode'] == mode)]
    return sub.groupby(KEY, dropna=False)['dec'].max()


for vid, mode in [('llm_intr_gemini', 'intrinsic'), ('llm_extr_gemini', 'extrinsic')]:
    diagrams = diagrams.merge(judge_decisions(UNIFORM_JUDGE, mode).rename(vid).reset_index(), on=KEY, how='left')
    print(vid, 'coverage', diagrams[vid].notna().mean().round(4))

VAR_COLS = list(VARIANTS)
diagrams[VAR_COLS] = diagrams[VAR_COLS].fillna(0.0)
diagrams['family'] = diagrams['model'].map(MODEL_FAMILY)
diagrams['size'] = diagrams['model'].map(MODEL_SIZE)
assert diagrams['family'].notna().all()

# %% [markdown]
# ## π estimator and specification-level cluster bootstrap

# %%
def rogan_gladen(rate, c):
    return np.clip((rate - c['fpr']) / (c['tpr'] - c['fpr']), 0.0, 1.0)


LLM_VARS = [v for v in VAR_COLS if VARIANTS[v][0] == 'llm']
EMB_VARS = [v for v in VAR_COLS if VARIANTS[v][0] == 'embedding']
for v in LLM_VARS:  # acceptance restricted to parseable diagrams
    diagrams[v + '_p'] = diagrams[v] * diagrams['parse']
SUM_COLS = VAR_COLS + [v + '_p' for v in LLM_VARS] + ['parse']


def estimate(sums: dict, n) -> dict:
    """sums: column -> number of accepted diagrams (scalar or bootstrap array); n: number of diagrams."""
    rg = lambda v, rate: rogan_gladen(rate, VARIANTS[v][1])
    with np.errstate(invalid='ignore', divide='ignore'):
        parse = sums['parse'] / n
        out = {
            'parse': parse,
            'pi_embedding': np.mean([rg(v, sums[v] / n) for v in EMB_VARS], axis=0),
            'pi_llm': np.mean([rg(v, sums[v] / n) for v in LLM_VARS], axis=0),
            'pi_llm_parseable': np.mean([rg(v, sums[v + '_p'] / sums['parse']) for v in LLM_VARS], axis=0),
        }
    out['pi_valid'] = parse * out['pi_llm_parseable']
    return out


ITEMS = diagrams[['dataset', 'item']].drop_duplicates().reset_index(drop=True)
ITEMS['item_idx'] = np.arange(len(ITEMS))
diagrams = diagrams.merge(ITEMS, on=['dataset', 'item'])
BOOT_W = RNG.multinomial(len(ITEMS), np.ones(len(ITEMS)) / len(ITEMS), size=N_BOOT)  # (B, n_items)
print(len(ITEMS), 'specifications')


def summarize(df, by):
    """π per group of `by`, with 95% cluster-bootstrap intervals over specifications."""
    cols = SUM_COLS
    rows = []
    for key, g in df.groupby(by, dropna=False):
        s = g.groupby('item_idx')[cols].sum()
        n = g.groupby('item_idx').size()
        point = estimate({c: s[c].sum() for c in cols}, n.sum())
        # resample only the specifications present in the group (all 17 except for per-dataset groups)
        w = BOOT_W if len(s) == len(ITEMS) else np.random.default_rng(len(s)).multinomial(
            len(s), np.ones(len(s)) / len(s), size=N_BOOT)
        bs = w @ s.values
        boot = estimate({c: bs[:, i] for i, c in enumerate(cols)}, w @ n.values)
        row = dict(zip(by, key if isinstance(key, tuple) else (key,)))
        row['n'] = len(g)
        for k, v in point.items():
            row[k] = float(v)
            row[k + '_lo'], row[k + '_hi'] = np.nanpercentile(boot[k], [2.5, 97.5])
        rows.append(row)
    return pd.DataFrame(rows)


# %% [markdown]
# ## RQ1 — Effectiveness per model

# %%
rq1 = summarize(diagrams, ['model'])
rq1['family'] = rq1['model'].map(MODEL_FAMILY)
rq1 = rq1.set_index('model').loc[MODEL_ORDER].reset_index()
rq1.to_csv(OUT_DIR / 'rq1_effectiveness.csv', index=False)
print(rq1[['model', 'n', 'pi_valid', 'pi_valid_lo', 'pi_valid_hi', 'pi_llm', 'pi_llm_parseable', 'pi_embedding', 'parse']].round(3).to_string())

fam = summarize(diagrams, ['family']).round(3)
fam.to_csv(OUT_DIR / 'rq1_effectiveness_family.csv', index=False)
print(fam[['family', 'pi_valid', 'pi_valid_lo', 'pi_valid_hi', 'pi_llm', 'parse']])

# %% [markdown]
# ### Effectiveness by dataset
#
# LiSSA specifications are longer, harder to read and describe larger architectures (see the data cell
# below); this checks whether effectiveness drops on them. Only 4 LiSSA specifications: wide intervals.

# %%
by_ds = summarize(diagrams, ['family', 'dataset'])
by_ds.to_csv(OUT_DIR / 'rq1_effectiveness_dataset.csv', index=False)
print(by_ds[['family', 'dataset', 'n', 'pi_valid', 'pi_valid_lo', 'pi_valid_hi', 'pi_llm', 'parse']].round(3).to_string())

# %% [markdown]
# ### Robustness: local family judges
#
# π_LLM from the largest local model of each family (Qwen3-32B for Qwen3, Gemma3-27B-IT for both Gemma
# families; F1 ≥ 0.7 in both modes) on the diagrams of the *other* models of the family, compared with
# π_LLM from the uniform judge on the same diagrams.

# %%
rob_rows = []
for judge, gens in [('Qwen3-32B', ['Qwen3-4B', 'Qwen3-8B', 'Qwen3-14B']),
                    ('gemma-3-27b-it', ['gemma-3-4b-it', 'gemma-3-12b-it', 'gemma-3-4b-pt', 'gemma-3-12b-pt', 'gemma-3-27b-pt'])]:
    ci, ce = cal('llm', 'intrinsic', judge), cal('llm', 'extrinsic', judge)
    assert min(ci['f1'], ce['f1']) >= MIN_F1
    di = judge_decisions(judge, 'intrinsic').rename('ji').reset_index()
    de = judge_decisions(judge, 'extrinsic').rename('je').reset_index()
    sub = diagrams[diagrams.model.isin(gens)].merge(di, on=KEY, how='left').merge(de, on=KEY, how='left')
    for m, g in sub.groupby('model'):
        fam_pi = (rogan_gladen(g['ji'].fillna(0).mean(), ci) + rogan_gladen(g['je'].fillna(0).mean(), ce)) / 2
        uni_pi = (rogan_gladen(g['llm_intr_gemini'].mean(), VARIANTS['llm_intr_gemini'][1]) +
                  rogan_gladen(g['llm_extr_gemini'].mean(), VARIANTS['llm_extr_gemini'][1])) / 2
        rob_rows.append(dict(judge=judge, model=m, pi_llm_family_judge=fam_pi, pi_llm_uniform_judge=uni_pi,
                             coverage=g['ji'].notna().mean()))
rob = pd.DataFrame(rob_rows)
rob = rob[rob['coverage'] > 0]  # Gemma3-27B-IT judged only the instruction-tuned Gemma models
rob.to_csv(OUT_DIR / 'robustness_family_judges.csv', index=False)
print(rob.round(3))
print('Spearman (family vs uniform judge):', rob[['pi_llm_family_judge', 'pi_llm_uniform_judge']].corr('spearman').iloc[0, 1].round(3))

# Strict judge: GPT-5.2 rated every diagram but rejects most valid ones (calibrated F1 < 0.7), so its
# levels are not interpretable; we only check that it ranks the generators like the uniform judge.
from scipy.stats import spearmanr

strict = diagrams[KEY + ['parse']].copy()
for mode in ('intrinsic', 'extrinsic'):
    strict = strict.merge(judge_decisions('gpt-5.2-2025-12-11', mode).rename('gpt_' + mode).reset_index(), on=KEY, how='left')
strict_tab = strict.groupby('model')[['gpt_intrinsic', 'gpt_extrinsic']].mean().join(rq1.set_index('model')[['pi_llm', 'pi_valid']])
strict_tab.to_csv(OUT_DIR / 'robustness_strict_judge.csv')
print(strict_tab.round(3))
rho_strict = {m: spearmanr(strict_tab['pi_llm'], strict_tab['gpt_' + m]).statistic for m in ('intrinsic', 'extrinsic')}
print('Spearman uniform π_LLM vs GPT-5.2 acceptance:', {k: round(v, 3) for k, v in rho_strict.items()})
print('GPT-5.2 accepts its own diagrams (intrinsic) at', strict_tab.loc['gpt-5.2-2025-12-11', 'gpt_intrinsic'].round(3),
      'vs other cloud', strict_tab.loc[['gemini-3.1-flash-lite', 'mistral-large-2512'], 'gpt_intrinsic'].round(3).tolist())

# Semantic judges largely ignore syntax: acceptance on non-parseable vs parseable diagrams
print(diagrams.groupby('parse')[LLM_VARS + EMB_VARS].mean().round(3))

# Agreement between uniform judge and the other eligible judges, per diagram (raw and Cohen's kappa)
from sklearn.metrics import cohen_kappa_score

agree_rows = []
for judge in ['mistral-large-2512', 'Qwen3-32B', 'gemma-3-27b-it', 'Qwen3-14B', 'Qwen3-8B', 'gpt-5.2-2025-12-11']:
    for mode, vid in [('intrinsic', 'llm_intr_gemini'), ('extrinsic', 'llm_extr_gemini')]:
        d = judge_decisions(judge, mode).rename('j').reset_index().merge(diagrams[KEY + [vid]], on=KEY)
        agree_rows.append(dict(judge=judge, mode=mode, n=len(d), agreement=(d['j'] == d[vid]).mean(),
                               cohen_kappa=cohen_kappa_score(d['j'].astype(int), d[vid].astype(int)),
                               judge_accept=d['j'].mean(), gemini_accept=d[vid].mean()))
agree = pd.DataFrame(agree_rows)
agree.to_csv(OUT_DIR / 'judge_agreement.csv', index=False)
print(agree.round(3))

# %% [markdown]
# ## RQ2 — Configuration effects

# %%
local = diagrams[diagrams.family != 'Cloud']
conf_parts = []
for dim, data, label in [
    ('fs', diagrams, 'Few-shot examples'),
    ('gp', diagrams, 'Grammar prompting'),
    ('gcd', local, 'Grammar-constrained decoding (local)'),
]:
    s = summarize(data, [dim]).rename(columns={dim: 'value'})
    s['dimension'] = label
    conf_parts.append(s)
s = summarize(diagrams[diagrams.family.isin(['Gemma3-IT', 'Gemma3-PT'])], ['family']).rename(columns={'family': 'value'})
s['dimension'] = 'Training (Gemma3)'
conf_parts.append(s)
conf = pd.concat(conf_parts, ignore_index=True)
conf.to_csv(OUT_DIR / 'rq2_configuration.csv', index=False)
print(conf[['dimension', 'value', 'n', 'pi_valid', 'pi_valid_lo', 'pi_valid_hi', 'pi_llm', 'pi_llm_parseable', 'parse']].round(3).to_string())

# Few-shot × family (to see who benefits from examples)
fs_fam = summarize(diagrams, ['family', 'fs'])
fs_fam.to_csv(OUT_DIR / 'rq2_fewshot_family.csv', index=False)
print(fs_fam[['family', 'fs', 'pi_valid', 'pi_llm', 'parse']].round(3).pivot(index='family', columns='fs'))

gcd_fam = summarize(local, ['family', 'gcd'])
gcd_fam.to_csv(OUT_DIR / 'rq2_gcd_family.csv', index=False)
print(gcd_fam[['family', 'gcd', 'pi_valid', 'pi_llm', 'parse']].round(3).pivot(index='family', columns='gcd'))

# %% [markdown]
# ## RQ3 — Generation time and speed
#
# Generation time: gap between consecutive completions on the same host (`gen_timing.csv`; gaps over
# 5 minutes dropped as pauses). Output size: characters of the full raw model output (`generated_diagram`
# in each run's `experiment.json`, including any text after the diagram). When a run exists twice the
# most recent one is kept, as in `human_evaluation.ipynb`.

# %%
rows = []
for exp in DATA_DIR.glob('*/runs/*/*/*/experiment.json'):
    group = exp.parts[-6]
    if group.startswith('groundtruth'):
        continue
    d = json.loads(exp.read_text())
    mc = d['model_config']
    item, seed = re.match(r'(.+)__seed-(\d+)$', exp.parts[-3]).groups()
    gcd = (mc.get('llamacpp') or {}).get('grammar') if mc.get('llamacpp') else None
    rows.append(dict(group=group, model=norm_model(mc['model']), fs=int(mc['few_shot_k']), gp=bool(mc['grammar_prompting']),
                     seed=int(seed), dataset=exp.parts[-4], item=item, date=d['date'],
                     out_chars=len(d.get('generated_diagram') or ''), run_dir=exp.parent))
outs = pd.DataFrame(rows)
outs['gcd'] = outs['group'].str.extract(r'__gcd-(\d)$')[0].map({'0': 'no', '1': 'yes'}).fillna('na')
outs = outs.sort_values('date').drop_duplicates(KEY, keep='last')
print(len(outs), 'runs with raw output')

timing = add_key(pd.read_csv(GEN_DIR / 'gen_timing.csv'))[KEY + ['generation_duration_s']]
diagrams = diagrams.merge(timing, on=KEY, how='left').merge(outs[KEY + ['out_chars']], on=KEY, how='left')
print('timed:', diagrams['generation_duration_s'].notna().sum(), ' with output length:', diagrams['out_chars'].notna().sum())
diagrams['speed'] = diagrams['out_chars'] / diagrams['generation_duration_s']


def time_summary(df, by):
    g = df.dropna(subset=['generation_duration_s']).groupby(by, dropna=False)
    return pd.DataFrame({
        'time_median': g['generation_duration_s'].median(),
        'time_q1': g['generation_duration_s'].quantile(0.25),
        'time_q3': g['generation_duration_s'].quantile(0.75),
        'chars_median': g['out_chars'].median(),
        'speed_median': g['speed'].median(),
    }).reset_index()


rq3 = time_summary(diagrams, ['model']).set_index('model').loc[MODEL_ORDER].reset_index()
rq3['family'] = rq3['model'].map(MODEL_FAMILY)
rq3.to_csv(OUT_DIR / 'rq3_time.csv', index=False)
print(rq3.round(2).to_string())

local = diagrams[diagrams.family != 'Cloud']  # re-slice: timing columns were merged in above
conf_time = pd.concat([
    time_summary(diagrams, ['fs']).rename(columns={'fs': 'value'}).assign(dimension='Few-shot examples'),
    time_summary(diagrams, ['gp']).rename(columns={'gp': 'value'}).assign(dimension='Grammar prompting'),
    time_summary(local, ['gcd']).rename(columns={'gcd': 'value'}).assign(dimension='GCD (local)'),
])
conf_time.to_csv(OUT_DIR / 'rq3_time_configuration.csv', index=False)
print(conf_time.round(2).to_string())

# %% [markdown]
# ### Why is zero-shot generation slower?
#
# Fig. RQ2 shows the median time dropping from 0 to 1 few-shot example. Breakdown by family and GCD:
# output length, share of outputs truncated before `@enduml` (512-token cap), and time on complete
# outputs only. Prompt length grows with the number of examples (prompt.txt size).

# %%
syntax_err = add_key(pd.read_csv(GEN_DIR / 'eval_syntax_correctness.csv'))[KEY + ['syntax errors']]
fs_time = diagrams.merge(syntax_err, on=KEY, how='left')
fs_time['truncated'] = fs_time['syntax errors'].astype(str).str.contains('enduml')
fs_time['prompt_chars'] = [
    (p / 'prompt.txt').stat().st_size if p is not None and (p / 'prompt.txt').exists() else np.nan
    for p in fs_time.merge(outs[KEY + ['run_dir']], on=KEY, how='left')['run_dir']
]
fs_breakdown = (fs_time.groupby(['family', 'gcd', 'fs'])
                .agg(time_median=('generation_duration_s', 'median'),
                     time_median_complete=('generation_duration_s', lambda x: x[~fs_time.loc[x.index, 'truncated']].median()),
                     chars_median=('out_chars', 'median'),
                     truncated=('truncated', 'mean'),
                     prompt_chars_median=('prompt_chars', 'median'))
                .reset_index())
fs_breakdown.to_csv(OUT_DIR / 'rq3_time_fewshot_breakdown.csv', index=False)
for col in ['time_median', 'time_median_complete', 'chars_median', 'truncated', 'prompt_chars_median']:
    print(col)
    print(fs_breakdown.pivot_table(index=['family', 'gcd'], columns='fs', values=col).round(2))
print('Local, truncated share by GCD and few-shot:')
print(fs_time[fs_time.family != 'Cloud'].groupby(['gcd', 'fs'])['truncated'].mean().round(3).unstack('fs'))

# %% [markdown]
# ## RQ4 — Architectural heuristics
#
# Structural heuristics of the parseable generated diagrams vs. the expert (`base`) diagrams of the same
# specification. Selected metrics: size, coupling, modularity and the two guidelines that the generation
# prompt makes explicit (every required interface must be provided; no disconnected components).

# %%
HEUR = {
    'num_components': 'Components',
    'num_interfaces': 'Interfaces',
    'num_connectors': 'Dependencies',
    'fan_out_mean': 'Fan-out (mean)',
    'density': 'Density',
    'modularity': 'Modularity (Q)',
    'cyclic_component_ratio': 'Cyclic comp. ratio',
    'unresolved_dependency_ratio': 'Unresolved req. ratio',
    'unused_interface_ratio': 'Unused prov. ratio',
    'orphan_components': 'Orphan components',
    'propagation_cost': 'Propagation cost',
}
heur = add_key(pd.read_csv(GEN_DIR / 'eval_heuristics.csv'))
heur = heur[heur['is syntactically correct'].map(to_bool) == True]
heur = heur.merge(diagrams[KEY + ['family', 'llm_intr_gemini', 'llm_extr_gemini']], on=KEY, how='left')
gt = pd.read_csv(GEN_DIR / 'eval_heuristics_groundtruth.csv')
gt = gt[gt['tag'] == 'base'].copy()
gt['item'] = gt['item name'].astype(str)
gt['dataset'] = gt['dataset name']
print(len(heur), 'parseable generated diagrams;', len(gt), 'expert diagrams')

rows = []
for col, label in HEUR.items():
    r = {'metric': label, 'Expert': gt[col].median(), 'Expert_mean': gt[col].mean()}
    for f in FAMILIES:
        r[f] = heur.loc[heur.family == f, col].median()
        r[f + '_mean'] = heur.loc[heur.family == f, col].mean()
    rows.append(r)
heur_tab = pd.DataFrame(rows)
heur_tab.to_csv(OUT_DIR / 'rq4_heuristics.csv', index=False)
print(heur_tab.round(3).to_string())

# Size relative to the expert diagram of the same specification (mean over the expert versions)
gt_item = gt.groupby(['dataset', 'item'])[list(HEUR)].mean()
rel = heur.join(gt_item, on=['dataset', 'item'], rsuffix='_gt')
for col in ['num_components', 'num_interfaces', 'num_connectors']:
    rel[col + '_ratio'] = rel[col] / rel[col + '_gt']
rel_tab = rel.groupby('family')[[c + '_ratio' for c in ['num_components', 'num_interfaces', 'num_connectors']]].median()
rel_tab.to_csv(OUT_DIR / 'rq4_size_ratio.csv')
print(rel_tab.round(2))

# Share of diagrams violating the two explicit prompt guidelines
viol = heur.assign(unresolved=heur['unresolved_dependencies'] > 0, orphan=heur['orphan_components'] > 0,
                   cyclic=heur['dependency_cycles'] > 0)
viol_tab = viol.groupby('family')[['unresolved', 'orphan', 'cyclic']].mean()
viol_tab.loc['Expert'] = [(gt['unresolved_dependencies'] > 0).mean(), (gt['orphan_components'] > 0).mean(),
                          (gt['dependency_cycles'] > 0).mean()]
viol_tab.to_csv(OUT_DIR / 'rq4_guideline_violations.csv')
print(viol_tab.round(3))

# Do heuristics separate accepted from rejected diagrams? (uniform judge, extrinsic)
acc = heur.groupby('llm_extr_gemini')[list(HEUR)].median().T
acc.columns = ['rejected', 'accepted']
acc.to_csv(OUT_DIR / 'rq4_heuristics_by_acceptance.csv')
print(acc.round(3))

# %% [markdown]
# ### Elements vs. connections
#
# Do generators recover the architectural elements more reliably than their connections? Share of parseable
# diagrams whose number of components / interfaces / dependencies is within ±25% of the expert diagram of the
# same specification (mean over expert versions). Then: acceptance of diagrams with and without orphan
# components by the uniform judge and by the embedding variants (do similarity metrics notice missing wiring?).

# %%
TOL = 0.25
close = pd.DataFrame({c: (rel[c + '_ratio'] - 1).abs() <= TOL
                      for c in ['num_components', 'num_interfaces', 'num_connectors']})
close['family'] = rel['family']
close_tab = close.groupby('family').mean()
close_tab.loc['All'] = close.drop(columns='family').mean()
close_tab.to_csv(OUT_DIR / 'rq4_elements_vs_connections.csv')
print(close_tab.round(3))

heur = heur.merge(diagrams[KEY + ['emb_intr_4B', 'emb_intr_8B', 'emb_extr_4B']], on=KEY, how='left')
heur['has_orphans'] = heur['orphan_components'] > 0
ACC_COLS = ['llm_intr_gemini', 'llm_extr_gemini', 'emb_intr_4B', 'emb_intr_8B', 'emb_extr_4B']
orph_tab = heur.groupby('has_orphans')[ACC_COLS].mean()
orph_tab['n'] = heur.groupby('has_orphans').size()
orph_tab.to_csv(OUT_DIR / 'rq4_acceptance_by_orphans.csv')
print(orph_tab.round(3))
orph_fam = heur.groupby(['family', 'has_orphans'])[ACC_COLS].mean()
orph_fam.to_csv(OUT_DIR / 'rq4_acceptance_by_orphans_family.csv')
print(orph_fam.round(3))

# %% [markdown]
# ## Data: text and diagram complexity

# %%
text = pd.read_csv(TEXT_DIR / 'text_complexity.csv')
print(text.round(2).T)
gt_all = pd.read_csv(GEN_DIR / 'eval_heuristics_groundtruth.csv')
gt_all = gt_all[gt_all['tag'] == 'base']
data_tab = gt_all.groupby('dataset name')[['num_components', 'num_interfaces', 'num_connectors', 'density', 'modularity']].agg(['mean', 'std'])
data_tab.to_csv(OUT_DIR / 'data_diagram_complexity.csv')
print(data_tab.round(2).T)

# %% [markdown]
# ## Figures
#
# Sized for the IEEE two-column layout (full width 7.16 in), fonts ≥ 8 pt.
# Family colours follow a CVD-validated categorical order; family names are printed above the bars.

# %%
plt.rcParams.update({
    'font.size': 8, 'axes.titlesize': 8, 'axes.labelsize': 8, 'xtick.labelsize': 7.5, 'ytick.labelsize': 7.5,
    'legend.fontsize': 7.5, 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.edgecolor': '#52514e', 'axes.labelcolor': '#0b0b0b', 'xtick.color': '#52514e', 'ytick.color': '#52514e',
    'pdf.fonttype': 42, 'font.family': 'sans-serif',
})
FAM_COLOR = {'Cloud': '#2a78d6', 'Qwen3': '#eb6834', 'Gemma3-IT': '#1baf7a', 'Gemma3-PT': '#eda100'}
FAM_HATCH = {f: '' for f in FAMILIES}  # colour only (no hatching), as requested for the paper
FAM_LABEL = {'Cloud': 'Commercial'}  # display names in the figures (internal family keys unchanged)
INK, MUTED, GRID = '#0b0b0b', '#52514e', '#e4e3df'


def model_positions(gap=0.6):
    pos, x, prev = [], 0.0, None
    for m in MODEL_ORDER:
        f = MODEL_FAMILY[m]
        if prev is not None and f != prev:
            x += gap
        pos.append(x)
        x += 1
        prev = f
    return np.array(pos)


def family_axis(ax, pos, top):
    ax.set_xticks(pos)
    ax.set_xticklabels([MODEL_LABEL[m] for m in MODEL_ORDER])
    for f in FAMILIES:
        xs = pos[[MODEL_FAMILY[m] == f for m in MODEL_ORDER]]
        ax.text(xs.mean(), top, FAM_LABEL.get(f, f), ha='center', va='bottom', color=MUTED, fontsize=7.5, fontweight='bold')
    seps = [(pos[i] + pos[i + 1]) / 2 for i in range(len(pos) - 1)
            if MODEL_FAMILY[MODEL_ORDER[i]] != MODEL_FAMILY[MODEL_ORDER[i + 1]]]
    for s in seps:
        ax.axvline(s, color=GRID, linewidth=0.8, linestyle='--', zorder=0)


def bars(ax, pos, vals, lo=None, hi=None, width=0.62):
    for i, m in enumerate(MODEL_ORDER):
        f = MODEL_FAMILY[m]
        ax.bar(pos[i], vals[i], width=width, color=FAM_COLOR[f], hatch=FAM_HATCH[f], edgecolor='white',
               linewidth=0.5, zorder=2)
        if lo is not None:
            ax.errorbar(pos[i], vals[i], yerr=[[vals[i] - lo[i]], [hi[i] - vals[i]]], fmt='none', ecolor=INK,
                        elinewidth=0.8, capsize=2, zorder=3)


# Fig. RQ1: π per model with group markers and parse rate
pos = model_positions()
fig, ax = plt.subplots(figsize=(7.16, 2.3))
bars(ax, pos, rq1['pi_valid'].values, rq1['pi_valid_lo'].values, rq1['pi_valid_hi'].values)
ax.bar([], [], color='#8a8984', label='π$_{valid}$: valid and correct (bars, 95% CI)')
ax.scatter(pos, rq1['pi_llm'], marker='D', s=13, facecolor='white', edgecolor=INK, linewidth=0.8, zorder=4, label='π$_{LLM}$: correct, any syntax')
ax.scatter(pos, rq1['parse'], marker='_', s=110, color=INK, linewidth=1.8, zorder=4, label='Parse rate')
ax.set_ylim(0, 1.04)
ax.set_yticks([0, .2, .4, .6, .8, 1])
ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0, decimals=0))
ax.set_ylabel('Share of diagrams')
ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
family_axis(ax, pos, 1.05)
ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.2), ncol=3, frameon=False)
fig.tight_layout()
fig.savefig(OUT_DIR / 'rq1_effectiveness.pdf', bbox_inches='tight')
plt.show()

# Fig. RQ3: time (top) and speed (bottom), shared model axis
fig, axes = plt.subplots(2, 1, figsize=(7.16, 2.2), sharex=True)
ax = axes[0]
bars(ax, pos, rq3['time_median'].values, rq3['time_q1'].values, rq3['time_q3'].values)
ax.set_ylabel('Time per\ndiagram (s)')
ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
top = rq3['time_q3'].max() * 1.02
ax.set_ylim(0, top)
family_axis(ax, pos, top)
ax = axes[1]
bars(ax, pos, rq3['speed_median'].values)
ax.set_ylabel('Output speed\n(chars/s)')
ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
ax.set_xticks(pos)
ax.set_xticklabels([MODEL_LABEL[m] for m in MODEL_ORDER])
fig.tight_layout()
fig.savefig(OUT_DIR / 'rq3_time_speed.pdf', bbox_inches='tight')
plt.show()

# Fig. RQ3 (paper version): time per diagram only, full width (two columns)
fig, ax = plt.subplots(figsize=(7.16, 1.6))
bars(ax, pos, rq3['time_median'].values, rq3['time_q1'].values, rq3['time_q3'].values)
ax.set_ylabel('Time per\ndiagram (s)')
ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
top = rq3['time_q3'].max() * 1.02
ax.set_ylim(0, top)
family_axis(ax, pos, top)
fig.tight_layout()
fig.savefig(OUT_DIR / 'rq3_time.pdf', bbox_inches='tight')
plt.show()

# %% [markdown]
# ### Single-column versions of Fig. RQ1 and Fig. RQ3
#
# Column width (3.5 in), same heights as the full-width versions above (2.3 in and 1.6 in), which are kept.
# Cloud model names are abbreviated (Gem FL = Gemini 3.1 Flash-Lite, GPT 5.2 = GPT-5.2, Mis L3 = Mistral Large 3);
# family names are printed above the bars as in the full-width figures.

# %%
COL_W = 3.5
MODEL_LABEL_SHORT = {**MODEL_LABEL, 'gemini-3.1-flash-lite': 'Gem\nFL', 'gpt-5.2-2025-12-11': 'GPT\n5.2',
                     'mistral-large-2512': 'Mis\nL3'}
FAM_LABEL_SHORT = {'Cloud': 'Commercial', 'Qwen3': 'Qwen3', 'Gemma3-IT': 'G3-IT', 'Gemma3-PT': 'G3-PT'}


def family_axis_column(ax, pos, top):
    ax.set_xticks(pos)
    ax.set_xticklabels([MODEL_LABEL_SHORT[m] for m in MODEL_ORDER], fontsize=6, linespacing=0.95)
    ax.tick_params(axis='x', length=0, pad=2)
    ax.tick_params(axis='y', labelsize=6.5)
    for f in FAMILIES:
        xs = pos[[MODEL_FAMILY[m] == f for m in MODEL_ORDER]]
        ax.text(xs.mean(), top, FAM_LABEL_SHORT[f], ha='center', va='bottom', color=MUTED, fontsize=6.5,
                fontweight='bold')
    seps = [(pos[i] + pos[i + 1]) / 2 for i in range(len(pos) - 1)
            if MODEL_FAMILY[MODEL_ORDER[i]] != MODEL_FAMILY[MODEL_ORDER[i + 1]]]
    for s_ in seps:
        ax.axvline(s_, color=GRID, linewidth=0.8, linestyle='--', zorder=0)
    ax.set_xlim(pos[0] - 0.55, pos[-1] + 0.55)


pos_c = model_positions(gap=0.4)

# Fig. RQ1, single column
fig, ax = plt.subplots(figsize=(COL_W, 2.3))
bars(ax, pos_c, rq1['pi_valid'].values, rq1['pi_valid_lo'].values, rq1['pi_valid_hi'].values, width=0.7)
ax.scatter(pos_c, rq1['pi_llm'], marker='D', s=9, facecolor='white', edgecolor=INK, linewidth=0.7, zorder=4)
ax.scatter(pos_c, rq1['parse'], marker='_', s=55, color=INK, linewidth=1.5, zorder=4)
ax.set_ylim(0, 1.04)
ax.set_yticks([0, .2, .4, .6, .8, 1])
ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0, decimals=0))
ax.set_ylabel('Share of diagrams', fontsize=7)
ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
family_axis_column(ax, pos_c, 1.05)
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
handles = [Patch(facecolor='#8a8984', label='π$_{valid}$ (95% CI)'),
           Line2D([], [], marker='D', markersize=3.5, markerfacecolor='white', markeredgecolor=INK,
                  markeredgewidth=0.7, linestyle='none', label='π$_{LLM}$'),
           Line2D([], [], marker='_', markersize=7, markeredgewidth=1.5, color=INK, linestyle='none',
                  label='Parse rate')]
ax.legend(handles=handles, loc='upper center', bbox_to_anchor=(0.5, -0.2), ncol=3, frameon=False, fontsize=6.5,
          handlelength=1.4, columnspacing=1.2, handletextpad=0.5)
fig.tight_layout()
fig.savefig(OUT_DIR / 'rq1_effectiveness_column.pdf', bbox_inches='tight')
plt.show()

# Fig. RQ3, single column
fig, ax = plt.subplots(figsize=(COL_W, 1.6))
bars(ax, pos_c, rq3['time_median'].values, rq3['time_q1'].values, rq3['time_q3'].values, width=0.7)
ax.set_ylabel('Time per\ndiagram (s)', fontsize=7)
ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
top = rq3['time_q3'].max() * 1.02
ax.set_ylim(0, top)
family_axis_column(ax, pos_c, top)
fig.tight_layout()
fig.savefig(OUT_DIR / 'rq3_time_column.pdf', bbox_inches='tight')
plt.show()

# Fig. RQ2: configuration effects (π and parse rate per dimension value) + time
dims = [('Few-shot examples', [0, 1, 2, 3], ['0', '1', '2', '3']),
        ('Grammar prompting', [False, True], ['No', 'Yes']),
        ('Grammar-constrained decoding (local)', ['no', 'yes'], ['No', 'Yes']),
        ('Training (Gemma3)', ['Gemma3-PT', 'Gemma3-IT'], ['PT', 'IT'])]
time_dims = {'Few-shot examples': 'Few-shot examples', 'Grammar prompting': 'Grammar prompting',
             'Grammar-constrained decoding (local)': 'GCD (local)'}
gemma_time = time_summary(diagrams[diagrams.family.isin(['Gemma3-IT', 'Gemma3-PT'])], ['family'])
print(gemma_time.round(2))
with plt.rc_context({'font.size': 7, 'axes.titlesize': 7, 'axes.labelsize': 7, 'xtick.labelsize': 6.5,
                     'ytick.labelsize': 6.5, 'legend.fontsize': 6.5}):
    fig, axes = plt.subplots(2, 4, figsize=(3.5, 2.6), sharey='row',
                             gridspec_kw={'width_ratios': [4, 2, 2, 2], 'height_ratios': [2, 1.1]})
titles = ['Few-shot', 'GP', 'GCD (local)', 'Gemma3']
for j, (dim, vals, ticks) in enumerate(dims):
    sub = conf[conf.dimension == dim].copy()
    sub['value'] = sub['value'].astype(object)
    sub = sub.set_index(sub['value'].map(str)).loc[[str(v) for v in vals]]
    x = np.arange(len(vals))
    ax = axes[0, j]
    w = 0.36
    ax.bar(x - w / 2, sub['pi_valid'], width=w, color='#2a78d6', edgecolor='white', linewidth=0.5, zorder=2, label='π$_{valid}$')
    ax.errorbar(x - w / 2, sub['pi_valid'], yerr=[sub['pi_valid'] - sub['pi_valid_lo'], sub['pi_valid_hi'] - sub['pi_valid']], fmt='none', ecolor=INK, elinewidth=0.6, capsize=1.5, zorder=3)
    ax.bar(x + w / 2, sub['parse'], width=w, color='#eb6834', edgecolor='white', linewidth=0.5, zorder=2, label='Parse rate')
    ax.errorbar(x + w / 2, sub['parse'], yerr=[sub['parse'] - sub['parse_lo'], sub['parse_hi'] - sub['parse']], fmt='none', ecolor=INK, elinewidth=0.8, capsize=2, zorder=3)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1.0, decimals=0))
    ax.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
    ax.set_title(titles[j], color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels([])
    ax2 = axes[1, j]
    if dim in time_dims:
        t = conf_time[conf_time.dimension == time_dims[dim]].copy()
        t = t.set_index(t['value'].map(lambda v: str(v) if not isinstance(v, float) else str(int(v)))).loc[[str(v) for v in vals]]
    else:
        t = gemma_time.set_index('family').loc[vals]
    ax2.bar(x, t['time_median'], width=0.5, color='#8a8984', edgecolor='white', zorder=2)
    ax2.errorbar(x, t['time_median'], yerr=[t['time_median'] - t['time_q1'], t['time_q3'] - t['time_median']], fmt='none', ecolor=INK, elinewidth=0.8, capsize=2, zorder=3)
    ax2.grid(axis='y', color=GRID, linewidth=0.5, zorder=0)
    ax2.set_xticks(x)
    ax2.set_xticklabels(ticks)
axes[0, 0].set_ylabel('Proportion', fontsize=7)
axes[1, 0].set_ylabel('Time (s)', fontsize=7)
fig.legend(*axes[0, 0].get_legend_handles_labels(), loc='upper center', bbox_to_anchor=(0.55, 1.06), ncol=2, frameon=False, fontsize=6.5)
for ax in axes.flat:
    ax.tick_params(labelsize=6.5)
    ax.title.set_fontsize(7)
fig.tight_layout(h_pad=0.3, w_pad=0.3)
fig.savefig(OUT_DIR / 'rq2_configuration.pdf', bbox_inches='tight')
plt.show()

# %% [markdown]
# ## Numbers quoted in the paper

# %%
summary = {
    'n_diagrams': int(len(diagrams)),
    'n_timed': int(diagrams['generation_duration_s'].notna().sum()),
    'n_specifications': int(len(ITEMS)),
    'n_parseable': int(diagrams['parse'].sum()),
    'overall': {k: float(v) for k, v in estimate({c: diagrams[c].sum() for c in SUM_COLS}, len(diagrams)).items()},
    'spearman_uniform_vs_strict_judge': {k: float(v) for k, v in rho_strict.items()},
}
(OUT_DIR / 'summary.json').write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))