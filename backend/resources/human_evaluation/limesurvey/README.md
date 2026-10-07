# CompoGen Evaluation — LimeSurvey survey

The human evaluation questionnaire of `CompoGen Evaluation.pdf` (the Microsoft Forms version) as a
LimeSurvey survey. Both files are generated from the triplets in `../data/`, as prepared by
`notebooks/human_evaluation.ipynb`:

```bash
uml-build-survey                      # or: python -m uml_generator.tools.build_survey
```

| File | Content |
| --- | --- |
| `compogen_evaluation.lss` | survey structure: welcome text, `Background`, `Expertise` and the 14 comparison groups |
| `compogen_evaluation_resources.zip` | the 28 diagram renderings, under the `images/` directory the resource import requires |

Written against the survey import of LimeSurvey 6.x / 7.x (the structure declares `DBVersion` 480,
the LimeSurvey 6 export format, which both import). LimeSurvey 3.x and older cannot import it. The
files have not been imported into a live instance yet, so step 3 below is worth doing carefully.

## Import

1. **Structure** — *Surveys → Create or import a new survey → Import*, upload
   `compogen_evaluation.lss`. LimeSurvey assigns a new survey id; note it, the diagrams live under
   it.
2. **Resources** — open the new survey, *Settings → Resources → Import resources ZIP archive*,
   upload `compogen_evaluation_resources.zip`. The 28 PNGs land in
   `upload/surveys/<survey id>/images/`, where the question texts expect them: the structure file
   references `/upload/surveys/826401/images/…` and LimeSurvey rewrites that placeholder id to the
   new one on import.
   Equivalent on the server: `unzip compogen_evaluation_resources.zip -d upload/surveys/<survey id>/`.
3. **Check** — *Preview survey* and page through the 14 comparisons. If a diagram is missing, the
   PNGs are not under `upload/surveys/<survey id>/images/`, or `png` is missing from
   `allowedresourcesuploads` in the instance configuration.
4. **Activate** — the survey is open-access (no participant table), so activating it yields the
   public link to distribute.

The diagrams are shown at full resolution inside horizontally scrollable frames: the renderings are
up to 4000 pixels wide and under 200 high, so scaling them to the page width would make the
component names unreadable.

## Settings already in the file

Anonymous responses, no date stamp, no IP address, no referrer, no response timings — matching the
privacy statement in the welcome text. One question group per page (so one comparison per page),
backwards navigation and progress bar on, all questions mandatory, question numbers shown without
the question codes.

Nothing in the structure file names a person: administrator, administrator email, theme and the
notification addresses are all set to *inherit*, so they follow the survey group of the instance.
Set them in *Settings → General settings* if the survey needs its own.

## Reading the responses back

Export under *Responses → Export responses* with **answer codes** (not full answer text), which
gives one column per question:

| Column | Question | Values |
| --- | --- | --- |
| `EDU`, `ROLE`, `YEARS` | `Background` | `A1`…`A7` in the order of the options; `ROLE` also answers `-oth-`, with the typed role in `ROLE[other]` |
| `FAMIL[SQ001]`, `CONF[SQ001]` | the two rating scales | `A1` (lowest) … `A5` (highest) |
| `FREQ`, `COUNT` | `Expertise` | `A1`…`A5` in the order of the options |
| `T00`…`T13` | the comparisons | `A`, `B`, `EQ` (equally suitable), `NO` (neither) |

The comparison columns are named after the `triplet_id` of `../data/ground_truth.csv`, so a response
table melted to `triplet_id, rater_id, preferred` joins straight onto it: `generated_side` there
tells which of `A`/`B` was the generated diagram (`both` and `none` mark the two canary triplets),
together with the source and the automatic scores of each diagram.
