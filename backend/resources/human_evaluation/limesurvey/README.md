# CompoGen Evaluation — LimeSurvey survey

The human evaluation questionnaire of `CompoGen Evaluation.pdf` (the Microsoft Forms version) as a
LimeSurvey survey, generated from the triplets in `../data/`, as prepared by
`notebooks/human_evaluation.ipynb`:

```bash
uml-build-survey                      # or: python -m uml_generator.tools.build_survey
```

| File | Content |
| --- | --- |
| `compogen_evaluation.lss` | the survey: welcome text, the `Background` and `Expertise` groups, and the 14 comparison groups with their specifications |
| `compogen_evaluation_resources.zip` | the 28 diagram renderings, under the `images/` top-level directory the resource import requires |

Written against the survey import of LimeSurvey 6.x / 7.x (the structure declares `DBVersion` 480,
the LimeSurvey 6 export format, which both import). LimeSurvey 3.x and older cannot import it. The
structure itself imported cleanly on the KIT-hosted instance on 2026-10-07 — what failed there was
carrying the diagrams inside it, see "Why two files, and not one" below. The resource import of
step 2 has not been exercised yet.

## Import

1. *Surveys → Create or import a new survey → Import*, upload `compogen_evaluation.lss`.
2. Open the new survey, *Settings → Resources → Import resources ZIP archive*, upload
   `compogen_evaluation_resources.zip`. The PNGs land in `upload/surveys/<survey id>/images/`,
   where the question texts expect them: the structure references
   `/upload/surveys/826401/images/…` and LimeSurvey rewrites that placeholder id to the new one
   (`translateLinks()`). This step needs only `surveycontent` update permission on the survey, not
   a superadmin account. Equivalent on the server:
   `unzip compogen_evaluation_resources.zip -d upload/surveys/<survey id>/`.
3. *Preview survey* and page through the 14 comparisons. A missing diagram means the PNGs are not
   under `upload/surveys/<survey id>/images/`, or `png` is missing from `allowedresourcesuploads`
   in the instance configuration.
4. The survey is open-access (no participant table), so activating it yields the public link to
   distribute.

The diagrams are shown at full resolution inside horizontally scrollable frames: the renderings are
up to 4000 pixels wide and under 200 high, so scaling them to the page width would make the
component names unreadable.

### Why two files, and not one

Three single-file routes were tried or checked, and none works on a hosted account:

- **Diagrams embedded as `data:` URIs** (`uml-build-survey --images embed`). LimeSurvey purifies
  question text for every account that is not superadmin (`LSWebUser::isXssFiltered()` with the
  default `filterxsshtml`), and its purifier allows only the `http(s)`, `mailto`, `ftp`, `nntp` and
  `news` schemes. The survey imports, and the comparison pages come up without diagrams. Confirmed
  on the KIT-hosted instance on 2026-10-07. Usable only as superadmin.
- **A survey archive** (`uml-build-survey --format lsa`). It can be produced, but carries no more
  than the `.lss`: LimeSurvey 5, 6 and 7 all extract only `lss`/`lsr`/`lsi`/`lst` members from an
  archive (`importSurveyFile`, `case 'lsa'`), and its own archive export never includes resources
  either. Importing one also activates the survey immediately, leaving no room to preview it first.
- **Absolute `https://` image URLs** would survive the purifier, but need somewhere public to host
  the 28 PNGs and make the respondents' browsers fetch them from there.

The rest of the markup does survive purification: `overflow: auto`, `max-width: none`,
`height: auto`, `border`, `padding` and `margin-bottom` are all in HTMLPurifier's allowed CSS
properties, and LimeSurvey enables `CSS.AllowTricky`, which is where `overflow` is defined.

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
