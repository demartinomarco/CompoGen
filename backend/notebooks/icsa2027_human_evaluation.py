# %% [markdown]
# # ICSA 2027 — human evaluation (RQ5)
#
# Analysis of the LimeSurvey responses to the pairwise comparison survey
# (`resources/human_evaluation/limesurvey/`). Reads the **most recent** export in `results/survey/`,
# so new responses only require dropping the new export there and re-running this notebook.
# Outputs go to `results/icsa2027/human_eval_*`.
#
# * Only **complete** responses (all 14 comparisons answered) are analysed; partial ones are counted
#   and reported separately.
# * The export uses full answer texts and full question texts as headers (not the `T00`…`T13` codes),
#   so comparisons are mapped by column order. The survey structure (`compogen_evaluation.lss`) has a
#   fixed group/question order T00…T13 with no randomization, which this notebook re-checks.
# * Each main comparison pairs an expert diagram with a generated diagram that the automated evaluation
#   accepts unanimously; `ground_truth.csv` says which side (A/B) is the generated one.

# %%
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

pd.set_option('display.width', 200)
SURVEY_DIR = Path('../results/survey')
HE_DIR = Path('../resources/human_evaluation')
OUT_DIR = Path('../results/icsa2027')
OUT_DIR.mkdir(parents=True, exist_ok=True)

export = sorted(SURVEY_DIR.glob('survey_*_responses_*.csv'))[-1]
print('Export:', export.name)

# %% [markdown]
# ## Survey structure check: comparison order

# %%
lss = ET.parse(HE_DIR / 'limesurvey' / 'compogen_evaluation.lss').getroot()
rows = lambda sec: [] if lss.find(sec) is None else [{c.tag: (c.text or '') for c in r} for r in lss.find(sec).find('rows')]
groups = {g['gid']: int(g['group_order']) for g in rows('groups')}
questions = [q for q in rows('questions') if q['parent_qid'] == '0' and q['title'].startswith('T')]
order = [q['title'] for q in sorted(questions, key=lambda q: (groups[q['gid']], int(q['question_order'])))]
assert order == [f'T{i:02d}' for i in range(14)], order
assert not [a for a in rows('question_attributes') if 'random' in a['attribute']], 'randomized questions'
print('Comparison order in the survey:', order)

# %% [markdown]
# ## Responses

# %%
raw = pd.read_csv(export, encoding='utf-8-sig')
PROFILE = {
    'Education level': 'education', 'Current role': 'role', 'Current role [Other]': 'role_other',
    'Years of experience in software engineering': 'years',
    'How familiar are you with software architecture modeling? [Familiarity]': 'familiarity',
    'How often do you work with architectural diagrams?': 'frequency',
    'Approximately how many architecture diagrams have you created or reviewed?': 'diagrams_reviewed',
}
conf_col = [c for c in raw.columns if c.startswith('How confident')][0]
cmp_cols = [c for c in raw.columns if c.startswith('Considering the provided specification')]
assert len(cmp_cols) == 14
resp = raw[['Response ID', 'Last page'] + list(PROFILE) + [conf_col] + cmp_cols].copy()
resp.columns = ['response_id', 'last_page'] + list(PROFILE.values()) + ['confidence'] + order
resp = resp.replace({'&lt; 10': '< 10', '&lt; 1 year': '< 1 year'})
ANSWER = {'Diagram A': 'A', 'Diagram B': 'B', 'Both diagrams are equally suitable': 'EQ',
          'Neither diagram adequately represents the specification': 'NO'}
resp[order] = resp[order].replace(ANSWER)
n_answered = resp[order].notna().sum(axis=1)
complete = resp[n_answered == 14].copy()
partial = resp[(n_answered > 0) & (n_answered < 14)]
print(f'{len(resp)} response records: {len(complete)} complete, {len(partial)} partial '
      f'(answered {sorted(n_answered[(n_answered > 0) & (n_answered < 14)].tolist())} comparisons), '
      f'{(n_answered == 0).sum()} without comparisons')

# %% [markdown]
# ## Participants (complete responses)

# %%
profile = {k: complete[k].fillna('').replace('', np.nan).value_counts().to_dict()
           for k in ['education', 'role', 'years', 'familiarity', 'frequency', 'diagrams_reviewed', 'confidence']}
for k, v in profile.items():
    print(f'{k:18s}', v)
pd.Series({k: str(v) for k, v in profile.items()}).to_csv(OUT_DIR / 'human_eval_participants.csv', header=['counts'])

# %% [markdown]
# ## Mapping answers to expert vs. generated

# %%
gt = pd.read_csv(HE_DIR / 'data' / 'ground_truth.csv', dtype={'triplet_id': str})
gt['qid'] = 'T' + gt['triplet_id']
gt['family'] = gt['diagram_A_description'].where(gt['generated_side'] == 'A', gt['diagram_B_description'])
gt['generator'] = gt['family'].str.split(' ').str[0].where(gt['group'] == 'main')


def family(gen):
    if not isinstance(gen, str):
        return None
    if 'Qwen' in gen:
        return 'Qwen3'
    if '-it' in gen:
        return 'Gemma3-IT'
    if '-pt' in gen:
        return 'Gemma3-PT'
    return 'Cloud'


gt['family'] = gt['generator'].map(family)
long = complete.melt(id_vars=['response_id'], value_vars=order, var_name='qid', value_name='answer')
long = long.merge(gt[['qid', 'group', 'generated_side', 'specification_dataset', 'specification_item',
                      'generator', 'family']], on='qid')


def outcome(r):
    if r['answer'] in ('EQ', 'NO'):
        return {'EQ': 'equal', 'NO': 'neither'}[r['answer']]
    if r['group'] != 'main':
        return 'side ' + r['answer']
    return 'generated' if r['answer'] == r['generated_side'] else 'expert'


long['outcome'] = long.apply(outcome, axis=1)
long.to_csv(OUT_DIR / 'human_eval_answers_long.csv', index=False)
main = long[long['group'] == 'main']

# %% [markdown]
# ## Main comparisons: generated vs. expert

# %%
dist = main['outcome'].value_counts().reindex(['generated', 'expert', 'equal', 'neither'], fill_value=0)
print(dist.to_dict(), ' n =', len(main))
decisive = main[main['outcome'].isin(['generated', 'expert'])]
k, n = int((decisive['outcome'] == 'generated').sum()), len(decisive)
test = binomtest(k, n, 0.5)
ci = test.proportion_ci(method='exact')
not_worse = main['outcome'].isin(['generated', 'equal']).mean()
summary = {
    'n_complete': len(complete), 'n_partial': len(partial), 'n_main_answers': len(main),
    'generated': int(dist['generated']), 'expert': int(dist['expert']),
    'equal': int(dist['equal']), 'neither': int(dist['neither']),
    'pref_generated_decisive': k / n, 'pref_ci_lo': ci.low, 'pref_ci_hi': ci.high, 'sign_test_p': test.pvalue,
    'generated_not_worse': not_worse,
}
print({k_: (round(v, 3) if isinstance(v, float) else v) for k_, v in summary.items()})

# Per rater (answers of the same rater are not independent: report the spread)
per_rater = (main.assign(gen=main['outcome'] == 'generated', exp=main['outcome'] == 'expert')
             .groupby('response_id')[['gen', 'exp']].sum())
per_rater['pref_generated'] = per_rater['gen'] / (per_rater['gen'] + per_rater['exp'])
print(per_rater)
summary['raters_preferring_generated'] = int((per_rater['gen'] > per_rater['exp']).sum())
summary['raters_preferring_expert'] = int((per_rater['gen'] < per_rater['exp']).sum())

# Per comparison (majority over raters) and by family / dataset
per_cmp = (main.pivot_table(index=['qid', 'specification_dataset', 'generator', 'family'], columns='outcome',
                            values='response_id', aggfunc='count', fill_value=0)
           .reindex(columns=['generated', 'expert', 'equal', 'neither'], fill_value=0).reset_index())
votes = per_cmp[['generated', 'expert', 'equal', 'neither']]
per_cmp['majority'] = np.where(per_cmp['generated'] > per_cmp['expert'], 'generated',
                               np.where(per_cmp['generated'] < per_cmp['expert'], 'expert', 'tie'))  # plurality of generated vs expert
summary_cmp = per_cmp['majority'].value_counts().to_dict()
print(per_cmp.to_string())
per_cmp.to_csv(OUT_DIR / 'human_eval_per_comparison.csv', index=False)
print('Comparisons by plurality (generated vs expert votes):', summary_cmp)
by_fam = main.groupby('family')['outcome'].value_counts().unstack(fill_value=0)
by_ds = main.groupby('specification_dataset')['outcome'].value_counts().unstack(fill_value=0)
print(by_fam, by_ds, sep='\n')
by_fam.to_csv(OUT_DIR / 'human_eval_by_family.csv')
by_ds.to_csv(OUT_DIR / 'human_eval_by_dataset.csv')

# %% [markdown]
# ## Agreement, side bias, canaries

# %%
def fleiss_kappa(table):
    """table: items x categories counts, same number of raters per item."""
    t = np.asarray(table, dtype=float)
    n = t.sum(axis=1)[0]
    p_j = t.sum(axis=0) / t.sum()
    p_i = ((t ** 2).sum(axis=1) - n) / (n * (n - 1))
    p_bar, p_e = p_i.mean(), (p_j ** 2).sum()
    return (p_bar - p_e) / (1 - p_e)


kappa = fleiss_kappa(per_cmp[['generated', 'expert', 'equal', 'neither']].values)
summary['fleiss_kappa_main'] = kappa
print('Fleiss kappa (main, 4 categories):', round(kappa, 3))

ab = long[long['answer'].isin(['A', 'B'])]
side = binomtest(int((ab['answer'] == 'A').sum()), len(ab), 0.5)
summary.update(side_A=int((ab['answer'] == 'A').sum()), side_AB=len(ab), side_p=side.pvalue)
print(f'Side A chosen in {summary["side_A"]}/{summary["side_AB"]} decisive answers (p = {side.pvalue:.3f})')

canary = long[long['group'] != 'main'].groupby('group')['answer'].value_counts().unstack(fill_value=0)
print(canary)
canary.to_csv(OUT_DIR / 'human_eval_canaries.csv')
for g in canary.index:
    summary['canary_' + g] = canary.loc[g].to_dict()

summary.update({'comparisons_' + k: v for k, v in summary_cmp.items()})

# %% [markdown]
# ## What did the automated judges say about the surveyed diagrams?
#
# The generated diagrams were selected because every retained metric variant accepts them. GPT-5.2 was
# not retained (calibrated F1 < 0.7, rejects most diagrams); its decisions on the same diagrams show
# which judge the human preferences side with.

# %%
import re

llm = pd.read_csv('../results/generation/eval_llm_binary.csv', low_memory=False)
llm = llm[llm['judge model name'].isin(['gpt-5.2-2025-12-11', 'gemini-3.1-flash-lite'])]
llm['mode'] = llm['mode'].replace({'extrinsinc': 'extrinsic'})
llm = llm[(llm['mode'] == 'intrinsic') | (llm['comparison diagram tag'] == 'base')]
llm['dec'] = llm['decision'].map({True: 1, False: 0, 'True': 1, 'False': 0})


def key_of(src):
    m = re.match(r'(\w+)__(.+?)__fs-(\d)__gp-(\d)(?:__gcd-(\d))?/runs/(\w+)/(.+)__seed-(\d+)/', src)
    host, model, fs, gp, gcd, ds, item, seed = m.groups()
    model = re.sub(r'-q4_0$', '', model)  # the judge file drops the Gemma quantization suffix
    return model, int(fs), gp == '1', None if gcd is None else gcd == '1', ds, item, int(seed)


rows_ = []
for _, r in gt[gt['group'] == 'main'].iterrows():
    src = r['diagram_A_source'] if r['generated_side'] == 'A' else r['diagram_B_source']
    model, fs, gp, gcd, ds, item, seed = key_of(src)
    sel = llm[(llm['generator model name'] == model) & (llm['few shot numbers'] == fs) &
              (llm['grammar prompting'].astype(str) == str(gp)) & (llm['seed'] == seed) &
              (llm['dataset name'] == ds) & (llm['item name'].astype(str) == item)]
    if gcd is not None:
        sel = sel[sel['grammar constrained decoding'].astype(str) == str(gcd)]
    d = sel.groupby(['judge model name', 'mode'])['dec'].max()
    rows_.append({'qid': r['qid'], **{f'{j.split("-")[0]}_{m}': v for (j, m), v in d.items()}})
judges = pd.DataFrame(rows_).merge(per_cmp[['qid', 'generated', 'expert', 'majority']], on='qid')
print(judges.to_string())
judges.to_csv(OUT_DIR / 'human_eval_vs_judges.csv', index=False)
for c in [c for c in judges.columns if c.startswith(('gpt', 'gemini'))]:
    summary[f'accepted_by_{c}'] = int(judges[c].sum())

pd.Series(summary).to_csv(OUT_DIR / 'human_eval_summary.csv', header=['value'])
print(pd.Series(summary))
# %% [markdown]
# ## Connectivity of the surveyed diagrams
#
# Architecture heuristics of the 12 surveyed generated diagrams (from `eval_heuristics.csv`) next to those of
# the expert diagram they were compared with: do the comparisons lost by the generated diagram differ in how
# components are connected? Qualitative only (12 diagrams).

# %%
heur = pd.read_csv('../results/generation/eval_heuristics.csv', low_memory=False)
heur['model'] = heur['generator model name'].str.replace(r'-q4_0$', '', regex=True)
gt_heur = pd.read_csv('../results/generation/eval_heuristics_groundtruth.csv')
gt_heur = gt_heur[gt_heur['tag'] == 'base']
H = ['num_components', 'num_interfaces', 'num_connectors', 'orphan_components', 'unresolved_dependencies']
rows_ = []
for _, r in gt[gt['group'] == 'main'].iterrows():
    src = r['diagram_A_source'] if r['generated_side'] == 'A' else r['diagram_B_source']
    model, fs, gp, gcd, ds, item, seed = key_of(src)
    sel = heur[(heur['model'] == model) & (heur['few shot numbers'] == fs) &
               (heur['grammar prompting'].astype(str) == str(gp)) & (heur['seed'] == seed) &
               (heur['dataset name'] == ds) & (heur['item name'].astype(str) == item)]
    if gcd is not None:
        sel = sel[sel['grammar constrained decoding'].astype(str) == str(gcd)]
    assert len(sel) == 1, (r['qid'], len(sel))
    ex = gt_heur[(gt_heur['dataset name'] == ds) & (gt_heur['item name'].astype(str) == item)][H].mean()
    rows_.append({'qid': r['qid'], **{f'gen_{h}': sel.iloc[0][h] for h in H},
                  **{f'expert_{h}': ex[h] for h in H}})
surv_heur = pd.DataFrame(rows_).merge(per_cmp[['qid', 'family', 'generated', 'expert', 'majority']], on='qid')
surv_heur['dep_ratio'] = surv_heur['gen_num_connectors'] / surv_heur['expert_num_connectors']
surv_heur.to_csv(OUT_DIR / 'human_eval_connectivity.csv', index=False)
print(surv_heur[['qid', 'family', 'gen_num_components', 'expert_num_components', 'gen_num_connectors',
                 'expert_num_connectors', 'dep_ratio', 'gen_orphan_components', 'gen_unresolved_dependencies',
                 'generated', 'expert', 'majority']].to_string())
