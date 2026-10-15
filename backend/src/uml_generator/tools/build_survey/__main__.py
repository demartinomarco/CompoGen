"""Build the LimeSurvey import files of the human evaluation survey.

Reproduces the questionnaire of `CompoGen Evaluation.pdf` (the Microsoft Forms version): the
participant information sheet as the welcome text, the `Background` and `Expertise` question
groups, and one group per triplet of `resources/human_evaluation/data/` (prepared by
`notebooks/human_evaluation.ipynb`), each holding the specification and the two diagrams to
compare.

Writes the survey structure in the XML format LimeSurvey's survey import reads (`DBVersion` 480,
the LimeSurvey 6 export format, which 6.x and 7.x both import). How the diagrams get into the
survey depends on `--images`:

`upload` (default)
    The question text references `/upload/surveys/<SURVEY_ID>/images/<file>` and the renderings are
    written to a separate resource archive, under the `images/` top-level directory LimeSurvey's
    resource import requires. Import the structure first, the archive second; LimeSurvey rewrites
    the placeholder survey id in those paths to the id it assigns (`translateLinks()` in
    `common_helper.php`), so it never has to match the final survey. Importing resources needs
    `surveycontent` update permission on the survey, which its owner has.

`embed`
    Every rendering becomes a `data:image/png;base64,…` source inside the question text, so the
    `.lss` is the only file to upload. The question and group description columns are `mediumtext`,
    which leaves plenty of room for the ~60 KB a comparison adds. Only usable on a superadmin
    account: LimeSurvey's XSS purifier allows no `data:` scheme (only `http(s)`, `mailto`, `ftp`,
    `nntp`, `news`) and runs for everyone else (`LSWebUser::isXssFiltered()`), which strips the
    sources and leaves the comparison pages without diagrams.

`--format lsa` wraps the structure in a survey archive. It carries no more than the `.lss` does:
LimeSurvey 5, 6 and 7 all extract only `lss`/`lsr`/`lsi`/`lst` members from an archive, so the
diagrams cannot travel inside one, and importing an archive activates the survey at once.
"""

from __future__ import annotations

import argparse
import base64
import csv
import html
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_INPUT_DIR = Path("resources/human_evaluation/data")
DEFAULT_OUTPUT_DIR = Path("resources/human_evaluation/limesurvey")
STRUCTURE_FILENAME = "compogen_evaluation.lss"
RESOURCES_FILENAME = "compogen_evaluation_resources.zip"

IMAGES_EMBED = "embed"
IMAGES_UPLOAD = "upload"

FORMAT_LSS = "lss"
FORMAT_LSA = "lsa"
# LimeSurvey's own archive naming: survey_archive_<sid>.lsa holding survey_<sid>.lss. The importer
# picks the member by extension, and extracts nothing but lss/lsr/lsi/lst -- so the archive can
# carry the structure only, never the diagram files.
ARCHIVE_FILENAME = "survey_archive_{sid}.lsa"
ARCHIVE_MEMBER = "survey_{sid}.lss"

# Placeholder survey id, rewritten by LimeSurvey on import; only has to be free of collisions
# inside this file.
SURVEY_ID = 826401
DB_VERSION = 480
LANGUAGE = "en"
SURVEY_TITLE = "CompoGen Evaluation"

IMAGE_URL_PREFIX = f"/upload/surveys/{SURVEY_ID}/images"

QT_LIST_RADIO = "L"
QT_ARRAY = "F"
THEME_LIST_RADIO = "listradio"
THEME_ARRAY = "arrays/array"

# --- Texts of the Forms questionnaire -------------------------------------------------------

WELCOME_SECTIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Participant Information Sheet",
        (
            "We are conducting a research study on software architecture views expressed by UML "
            "component diagrams. The goal of this study is to better understand the expert's "
            "perception of UML component diagrams synthesized using different approaches. Your "
            "participation is voluntary. Before deciding whether to take part, please read this "
            "information carefully and take as much time as you need.",
        ),
    ),
    (
        "What does participation involve?",
        (
            "If you choose to participate, you will be asked to complete an online questionnaire. "
            "The survey includes questions asking, given a software specification, your preference "
            "between two possible architectural views realizing that software and represented by a "
            "UML component diagram.",
            "The questionnaire takes approximately <strong>60 minutes</strong> to complete.",
        ),
    ),
    (
        "Data collection and privacy",
        (
            "The survey is <strong>anonymous</strong>. No personally identifying information will "
            "be collected unless explicitly stated. All data will be processed in accordance with "
            "the <strong>General Data Protection Regulation (EU) 2016/679 (GDPR)</strong> and used "
            "exclusively for academic research purposes.",
        ),
    ),
    (
        "Risks and benefits",
        (
            "Participation in this study involves <strong>no known risks</strong>, as it consists "
            "solely of answering survey questions. While there are no direct benefits to individual "
            "participants, your responses will contribute to research aimed at improving tools, "
            "methods, and practices for Software Engineering processes.",
        ),
    ),
    (
        "Voluntary participation",
        (
            "Your participation is entirely voluntary. You may choose not to participate or stop "
            "the survey at any time without any consequences.",
        ),
    ),
    (
        "Data Protection Notice",
        (
            "Read the informative sheet according to Art. 13 of the General Data Protection "
            "Regulation (EU) 2016/679 (&ldquo;Regulation&rdquo; or &ldquo;GDPR&rdquo;): "
            '<a href="https://www.comp.kit.edu/english/datenschutz.php">'
            "https://www.comp.kit.edu/english/datenschutz.php</a>",
        ),
    ),
)

END_TEXT = "<p>Thank you for taking part in this study. Your answers have been recorded.</p>"

COMPARISON_GROUP_NAME = "Architectural view comparisons ({position}/{total})"
SPECIFICATION_HEADING = "<p><strong>Specification:</strong></p>"
COMPARISON_QUESTION = ("Considering the provided specification, which diagram better represents "
                       "the intended software architecture?")
DIAGRAM_HINT = ("This diagram is wider than the page: scroll sideways inside the frame below to see "
                "all of it.")
COMPARISON_ANSWERS = (
    ("A", "Diagram A"),
    ("B", "Diagram B"),
    ("EQ", "Both diagrams are equally suitable"),
    ("NO", "Neither diagram adequately represents the specification"),
)

FAMILIARITY_SCALE = ("Not familiar", "Slightly familiar", "Moderately familiar", "Very familiar", "Expert")
CONFIDENCE_SCALE = ("Not confident", "Slightly confident", "Moderately confident", "Confident",
                    "Very confident")


@dataclass(frozen=True)
class Answer:
    code: str
    text: str


@dataclass
class Question:
    code: str
    text: str
    type: str = QT_LIST_RADIO
    theme: str = THEME_LIST_RADIO
    answers: tuple[Answer, ...] = ()
    subquestions: tuple[Answer, ...] = ()
    other: bool = False
    mandatory: bool = True


@dataclass
class Group:
    name: str
    description: str = ""
    questions: list[Question] = field(default_factory=list)


def options(*texts: str) -> tuple[Answer, ...]:
    """Answer options numbered the LimeSurvey way (`A1`, `A2`, ...; answer codes hold 5 chars)."""
    return tuple(Answer(f"A{i}", text) for i, text in enumerate(texts, start=1))


def scale_question(code: str, text: str, row_label: str, scale: tuple[str, ...]) -> Question:
    """A single-row array question, the LimeSurvey equivalent of the Forms rating matrices."""
    return Question(code=code, text=text, type=QT_ARRAY, theme=THEME_ARRAY,
                    answers=options(*scale), subquestions=(Answer("SQ001", row_label),))


def background_group() -> Group:
    return Group("Background", questions=[
        Question("EDU", "Education level",
                 answers=options("High school", "Bachelor", "Master", "PhD")),
        Question("ROLE", "Current role", other=True,
                 answers=options("Bachelor's student", "Master's student", "PhD student",
                                 "Researcher/Postdoctoral researcher", "Professor",
                                 "Software engineer", "Software architect")),
        Question("YEARS", "Years of experience in software engineering",
                 answers=options("&lt; 1 year", "1-3 years", "4-7 years", "8-15 years",
                                 "&gt; 15 years")),
    ])


def expertise_group() -> Group:
    return Group("Expertise", questions=[
        scale_question("FAMIL", "How familiar are you with software architecture modeling?",
                       "Familiarity", FAMILIARITY_SCALE),
        Question("FREQ", "How often do you work with architectural diagrams?",
                 answers=options("Never", "A few times per year", "Monthly", "Weekly", "Daily")),
        Question("COUNT", "Approximately how many architecture diagrams have you created or "
                          "reviewed?",
                 answers=options("&lt; 10", "10-50", "50-100", "&gt; 100")),
        scale_question("CONF", "How confident are you in your ability to assess whether a software "
                               "architecture diagram correctly represents a textual specification",
                       "Confidence", CONFIDENCE_SCALE),
    ])


def welcome_text() -> str:
    blocks = []
    for heading, paragraphs in WELCOME_SECTIONS:
        blocks.append(f"<p><strong>{heading}</strong></p>")
        blocks.extend(f"<p>{paragraph}</p>" for paragraph in paragraphs)
    return "\n".join(blocks)


def specification_html(text: str) -> str:
    """One paragraph per line of the specification, keeping the indent of enumerated items."""
    paragraphs = []
    for line in text.strip("\n").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        style = ' style="margin-left: 1.5em;"' if line[:1].isspace() else ""
        paragraphs.append(f"<p{style}>{html.escape(stripped)}</p>")
    return "\n".join(paragraphs)


def image_filename(triplet_id: str, side: str) -> str:
    return f"triplet_{triplet_id}_{side}.png"


def image_source(triplet_dir: Path, triplet_id: str, side: str, images: str) -> str:
    """What the `src` of a diagram points at: the rendering itself, or the file it is uploaded as."""
    if images == IMAGES_EMBED:
        payload = base64.b64encode((triplet_dir / f"diagram_{side}.png").read_bytes()).decode()
        return f"data:image/png;base64,{payload}"
    return f"{IMAGE_URL_PREFIX}/{image_filename(triplet_id, side)}"


def diagram_frame(side: str, source: str) -> str:
    """A diagram at its natural size in a scrollable frame, under its title and scrolling hint.

    The renderings are up to 4000 pixels wide and under 200 high, so scaling them to the page
    width would make the component names unreadable. The hint sits between the title and the frame
    of every diagram, where a rater cannot start reading the diagram without passing it.
    """
    label = f"Diagram {side}"
    return (f"<p><strong>{label}</strong></p>\n"
            f"<p><em>{DIAGRAM_HINT}</em></p>\n"
            f'<div style="overflow: auto; border: 1px solid #cccccc; padding: 0.5em; '
            f'margin-bottom: 1.5em;">'
            f'<img src="{source}" alt="{label}" '
            f'style="max-width: none; height: auto;" /></div>')


def comparison_group(triplet_dir: Path, triplet_id: str, specification: str, position: int,
                     total: int, images: str) -> Group:
    question = Question(
        code=f"T{triplet_id}",
        text="\n".join([f"<p>{COMPARISON_QUESTION}</p>",
                        *(diagram_frame(side, image_source(triplet_dir, triplet_id, side, images))
                          for side in ("A", "B"))]),
        answers=tuple(Answer(code, text) for code, text in COMPARISON_ANSWERS),
    )
    return Group(name=COMPARISON_GROUP_NAME.format(position=position, total=total),
                 description=f"{SPECIFICATION_HEADING}\n{specification_html(specification)}",
                 questions=[question])


def read_triplet_ids(input_dir: Path) -> list[str]:
    """Triplet ids in presentation order, as `human_evaluation.ipynb` shuffled them."""
    with (input_dir / "ground_truth.csv").open(encoding="utf-8", newline="") as handle:
        triplet_ids = [row["triplet_id"] for row in csv.DictReader(handle)]
    if not triplet_ids:
        raise RuntimeError(f"no triplets listed in {input_dir / 'ground_truth.csv'}")
    return triplet_ids


def build_groups(input_dir: Path, triplet_ids: list[str], images: str) -> list[Group]:
    groups = [background_group(), expertise_group()]
    for position, triplet_id in enumerate(triplet_ids, start=1):
        triplet_dir = input_dir / triplet_id
        specification = (triplet_dir / "specification.txt").read_text(encoding="utf-8")
        for side in ("A", "B"):
            diagram = triplet_dir / f"diagram_{side}.png"
            if not diagram.is_file():
                raise FileNotFoundError(f"missing diagram rendering {diagram}")
        groups.append(comparison_group(triplet_dir, triplet_id, specification, position,
                                       len(triplet_ids), images))
    return groups


# --- Survey structure XML -------------------------------------------------------------------

SURVEY_FIELDS = (
    "sid", "gsid", "admin", "adminemail", "anonymized", "format", "savetimings", "template",
    "language", "additional_languages", "datestamp", "usecookie", "allowregister", "allowsave",
    "autonumber_start", "autoredirect", "allowprev", "printanswers", "ipaddr", "refurl",
    "showsurveypolicynotice", "publicstatistics", "publicgraphs", "listpublic", "htmlemail",
    "sendconfirmation", "tokenanswerspersistence", "assessments", "usecaptcha", "usetokens",
    "bounce_email", "emailresponseto", "emailnotificationto", "tokenlength", "showxquestions",
    "showgroupinfo", "shownoanswer", "showqnumcode", "bounceprocessing", "showwelcome",
    "showprogress", "questionindex", "navigationdelay", "nokeyboard", "alloweditaftercompletion",
    "ipanonymize",
)

# Everything the study does not depend on stays on 'I' (inherit from the survey group), the value
# a LimeSurvey 6 export writes for an untouched setting.
SURVEY_ROW = {
    "sid": SURVEY_ID,
    "gsid": 1,
    "admin": "inherit",
    "adminemail": "inherit",
    "anonymized": "Y",  # responses are not linked to participants
    "format": "G",  # one page per question group, i.e. one comparison per page
    "savetimings": "N",
    "template": "inherit",
    "language": LANGUAGE,
    "datestamp": "N",  # no submission timestamps, no IP, no referrer: the survey is anonymous
    "usecookie": "I",
    "allowregister": "I",
    "allowsave": "I",
    "autonumber_start": 0,
    "autoredirect": "I",
    "allowprev": "Y",
    "printanswers": "I",
    "ipaddr": "N",
    "refurl": "N",
    "showsurveypolicynotice": 0,
    "publicstatistics": "N",
    "publicgraphs": "N",
    "listpublic": "N",
    "htmlemail": "I",
    "sendconfirmation": "I",
    "tokenanswerspersistence": "I",
    "assessments": "I",
    "usecaptcha": "I",
    "usetokens": "N",  # open-access link, no participant table
    "bounce_email": "inherit",
    "emailresponseto": "inherit",
    "emailnotificationto": "inherit",
    "tokenlength": -1,
    "showxquestions": "I",
    "showgroupinfo": "B",  # the specification is the group description, it has to be shown
    "shownoanswer": "I",
    "showqnumcode": "N",  # numbered questions as in the Forms version, without the question codes
    "bounceprocessing": "N",
    "showwelcome": "Y",
    "showprogress": "Y",
    "questionindex": 0,
    "navigationdelay": 0,
    "nokeyboard": "I",
    "alloweditaftercompletion": "I",
    "ipanonymize": "I",
}

LANGUAGESETTINGS_FIELDS = (
    "surveyls_survey_id", "surveyls_language", "surveyls_title", "surveyls_description",
    "surveyls_welcometext", "surveyls_endtext", "surveyls_policy_notice",
    "surveyls_policy_notice_label", "surveyls_url", "surveyls_urldescription",
    "surveyls_dateformat", "surveyls_numberformat",
)

GROUP_FIELDS = ("gid", "sid", "group_order", "randomization_group", "grelevance")
GROUP_L10N_FIELDS = ("id", "gid", "group_name", "description", "language")
QUESTION_FIELDS = ("qid", "parent_qid", "sid", "gid", "type", "title", "preg", "other", "mandatory",
                   "question_order", "scale_id", "same_default", "relevance", "modulename",
                   "encrypted", "question_theme_name", "same_script")
SUBQUESTION_FIELDS = QUESTION_FIELDS
QUESTION_L10N_FIELDS = ("id", "qid", "question", "help", "language", "script")
ANSWER_FIELDS = ("aid", "qid", "code", "sortorder", "assessment_value", "scale_id")
ANSWER_L10N_FIELDS = ("id", "aid", "answer", "language")


def _cdata(value: str) -> str:
    return value.replace("]]>", "]]]]><![CDATA[>")


def _field_xml(name: str, value: object, indent: str) -> str:
    if value is None or value == "":
        return f"{indent}<{name}/>"
    return f"{indent}<{name}><![CDATA[{_cdata(str(value))}]]></{name}>"


def _table_xml(name: str, fields: tuple[str, ...], rows: list[dict]) -> list[str]:
    lines = [f" <{name}>", "  <fields>"]
    lines += [f"   <fieldname>{fieldname}</fieldname>" for fieldname in fields]
    lines += ["  </fields>", "  <rows>"]
    for row in rows:
        lines.append("   <row>")
        lines += [_field_xml(fieldname, row.get(fieldname, ""), "    ") for fieldname in fields]
        lines.append("   </row>")
    lines += ["  </rows>", f" </{name}>"]
    return lines


@dataclass
class _Tables:
    """The rows of every table the survey structure file carries, with their ids assigned."""

    groups: list[dict] = field(default_factory=list)
    group_l10ns: list[dict] = field(default_factory=list)
    questions: list[dict] = field(default_factory=list)
    subquestions: list[dict] = field(default_factory=list)
    question_l10ns: list[dict] = field(default_factory=list)
    answers: list[dict] = field(default_factory=list)
    answer_l10ns: list[dict] = field(default_factory=list)


def _add_question(tables: _Tables, question: Question, gid: int, qid: int, order: int) -> None:
    tables.questions.append({
        "qid": qid, "parent_qid": 0, "sid": SURVEY_ID, "gid": gid, "type": question.type,
        "title": question.code, "other": "Y" if question.other else "N",
        "mandatory": "Y" if question.mandatory else "N", "question_order": order, "scale_id": 0,
        "same_default": 0, "relevance": 1, "encrypted": "N",
        "question_theme_name": question.theme, "same_script": 0,
    })
    tables.question_l10ns.append({
        "id": len(tables.question_l10ns) + 1, "qid": qid, "question": question.text,
        "language": LANGUAGE,
    })


def _add_subquestions(tables: _Tables, question: Question, gid: int, parent_qid: int,
                      next_qid: int) -> int:
    for order, subquestion in enumerate(question.subquestions, start=1):
        tables.subquestions.append({
            "qid": next_qid, "parent_qid": parent_qid, "sid": SURVEY_ID, "gid": gid,
            "type": question.type, "title": subquestion.code, "other": "N", "mandatory": "N",
            "question_order": order, "scale_id": 0, "same_default": 0, "relevance": 1,
            "encrypted": "N", "question_theme_name": question.theme, "same_script": 0,
        })
        tables.question_l10ns.append({
            "id": len(tables.question_l10ns) + 1, "qid": next_qid, "question": subquestion.text,
            "language": LANGUAGE,
        })
        next_qid += 1
    return next_qid


def _add_answers(tables: _Tables, question: Question, qid: int, next_aid: int) -> int:
    for sortorder, answer in enumerate(question.answers):
        tables.answers.append({
            "aid": next_aid, "qid": qid, "code": answer.code, "sortorder": sortorder,
            "assessment_value": 0, "scale_id": 0,
        })
        tables.answer_l10ns.append({
            "id": len(tables.answer_l10ns) + 1, "aid": next_aid, "answer": answer.text,
            "language": LANGUAGE,
        })
        next_aid += 1
    return next_aid


def build_tables(groups: list[Group]) -> _Tables:
    tables = _Tables()
    next_qid = 1
    next_aid = 1
    for gid, group in enumerate(groups, start=1):
        tables.groups.append({"gid": gid, "sid": SURVEY_ID, "group_order": gid, "grelevance": 1})
        tables.group_l10ns.append({
            "id": gid, "gid": gid, "group_name": group.name, "description": group.description,
            "language": LANGUAGE,
        })
        for order, question in enumerate(group.questions, start=1):
            qid = next_qid
            next_qid += 1
            _add_question(tables, question, gid, qid, order)
            next_qid = _add_subquestions(tables, question, gid, qid, next_qid)
            next_aid = _add_answers(tables, question, qid, next_aid)
    return tables


def build_structure_xml(groups: list[Group]) -> str:
    tables = build_tables(groups)
    languagesettings = {
        "surveyls_survey_id": SURVEY_ID,
        "surveyls_language": LANGUAGE,
        "surveyls_title": SURVEY_TITLE,
        "surveyls_welcometext": welcome_text(),
        "surveyls_endtext": END_TEXT,
        "surveyls_dateformat": 9,
        "surveyls_numberformat": 0,
    }

    lines = ['<?xml version="1.0" encoding="UTF-8"?>', "<document>",
             " <LimeSurveyDocType>Survey</LimeSurveyDocType>",
             f" <DBVersion>{DB_VERSION}</DBVersion>",
             " <languages>", f"  <language>{LANGUAGE}</language>", " </languages>"]
    lines += _table_xml("surveys", SURVEY_FIELDS, [SURVEY_ROW])
    lines += _table_xml("surveys_languagesettings", LANGUAGESETTINGS_FIELDS, [languagesettings])
    lines += _table_xml("groups", GROUP_FIELDS, tables.groups)
    lines += _table_xml("group_l10ns", GROUP_L10N_FIELDS, tables.group_l10ns)
    lines += _table_xml("questions", QUESTION_FIELDS, tables.questions)
    lines += _table_xml("subquestions", SUBQUESTION_FIELDS, tables.subquestions)
    lines += _table_xml("question_l10ns", QUESTION_L10N_FIELDS, tables.question_l10ns)
    lines += _table_xml("answers", ANSWER_FIELDS, tables.answers)
    lines += _table_xml("answer_l10ns", ANSWER_L10N_FIELDS, tables.answer_l10ns)
    lines.append("</document>")
    return "\n".join(lines) + "\n"


def write_survey_archive(structure: str, path: Path) -> None:
    """The structure as a `.lsa` survey archive.

    LimeSurvey 5, 6 and 7 all extract only `lss`/`lsr`/`lsi`/`lst` members from an archive, so this
    holds the structure file alone, and they all activate the survey right after importing one.
    """
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(ARCHIVE_MEMBER.format(sid=SURVEY_ID), structure)


def write_resources_archive(input_dir: Path, triplet_ids: list[str], path: Path) -> int:
    """The diagram renderings, under the `images/` directory LimeSurvey's resource import wants."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for triplet_id in triplet_ids:
            for side in ("A", "B"):
                archive.write(input_dir / triplet_id / f"diagram_{side}.png",
                              arcname=f"images/{image_filename(triplet_id, side)}")
        return len(archive.namelist())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_DIR,
                        help="Directory with the triplets and ground_truth.csv.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_DIR,
                        help="Directory the survey structure and the resource archive are written to.")
    parser.add_argument("--images", choices=[IMAGES_UPLOAD, IMAGES_EMBED], default=IMAGES_UPLOAD,
                        help="'upload' references the renderings as survey resources and writes "
                             "the archive to import alongside the structure; works on any account. "
                             "'embed' puts them into the structure file as data URIs, making it the "
                             "only file to upload, but needs a superadmin account (see the module "
                             "docstring).")
    parser.add_argument("--format", choices=[FORMAT_LSS, FORMAT_LSA], default=FORMAT_LSS,
                        help="Wrap the structure in a '.lsa' survey archive instead of writing it "
                             "as a plain '.lss'. Same content either way; importing a '.lsa' also "
                             "activates the survey immediately.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    triplet_ids = read_triplet_ids(args.input)
    groups = build_groups(args.input, triplet_ids, args.images)
    structure = build_structure_xml(groups)

    args.output.mkdir(parents=True, exist_ok=True)
    if args.format == FORMAT_LSA:
        structure_path = args.output / ARCHIVE_FILENAME.format(sid=SURVEY_ID)
        write_survey_archive(structure, structure_path)
    else:
        structure_path = args.output / STRUCTURE_FILENAME
        structure_path.write_text(structure, encoding="utf-8")

    questions = sum(len(group.questions) for group in groups)
    size = structure_path.stat().st_size / 1024
    print(f"Wrote {structure_path} ({size:.0f} KB): {len(groups)} question groups, "
          f"{questions} questions ({len(triplet_ids)} comparisons).")
    if args.images == IMAGES_EMBED:
        print(f"The {2 * len(triplet_ids)} diagrams are embedded, so this is the only file to "
              f"import. Check that they show up in the preview: a non-superadmin account strips "
              f"them, and needs --images {IMAGES_UPLOAD} instead.")
    else:
        resources_path = args.output / RESOURCES_FILENAME
        rendered = write_resources_archive(args.input, triplet_ids, resources_path)
        print(f"Wrote {resources_path}: {rendered} diagram renderings, to import as survey "
              f"resources after the structure.")

    if args.format == FORMAT_LSA:
        print("Importing an archive activates the survey right away; deactivate it first if the "
              "structure still needs edits.")


if __name__ == "__main__":
    main()
