"""The generated LimeSurvey files must carry every triplet exactly once, and be importable.

Importable here means: well-formed XML in the structure LimeSurvey's import reads (one row per
table entry, question codes it accepts), carrying the diagrams either embedded as data URIs or as
paths that match the names in the resource archive -- LimeSurvey rewrites the survey id in those
paths on import, not the file names.
"""

from __future__ import annotations

import base64
import re
import unittest
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from uml_generator.tools.build_survey.__main__ import (
    IMAGES_EMBED,
    IMAGES_UPLOAD,
    SURVEY_ID,
    background_group,
    build_groups,
    build_structure_xml,
    expertise_group,
    read_triplet_ids,
    write_resources_archive,
)

TRIPLET_IDS = ["00", "01", "02"]
SPECIFICATION = "A system with <angle brackets> & an ampersand.\n    1. First step.\n"


def write_input(directory: Path) -> None:
    rows = ["triplet_id,group,specification_dataset,specification_item"]
    for triplet_id in TRIPLET_IDS:
        rows.append(f"{triplet_id},main,se2_exams,2020010{triplet_id}")
        triplet_dir = directory / triplet_id
        triplet_dir.mkdir()
        (triplet_dir / "specification.txt").write_text(SPECIFICATION, encoding="utf-8")
        for side in ("A", "B"):
            (triplet_dir / f"diagram_{side}.png").write_bytes(
                b"\x89PNG\r\n\x1a\n" + f"{triplet_id}{side}".encode())
    (directory / "ground_truth.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")


class TestBuildSurvey(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.input_dir = Path(self._tmp.name)
        write_input(self.input_dir)
        self.triplet_ids = read_triplet_ids(self.input_dir)
        self.groups = build_groups(self.input_dir, self.triplet_ids, IMAGES_EMBED)
        self.document = ElementTree.fromstring(build_structure_xml(self.groups))

    def tearDown(self):
        self._tmp.cleanup()

    def rows(self, table: str) -> list[ElementTree.Element]:
        return self.document.findall(f"{table}/rows/row")

    def question_texts(self, document: ElementTree.Element) -> str:
        return " ".join(row.findtext("question") or ""
                        for row in document.findall("question_l10ns/rows/row"))

    def test_one_group_per_triplet_after_the_two_profile_groups(self):
        self.assertEqual(len(self.rows("groups")), len(TRIPLET_IDS) + 2)
        names = [row.findtext("group_name") for row in self.rows("group_l10ns")]
        self.assertEqual(names[:2], ["Background", "Expertise"])
        self.assertEqual(names[2:], [f"Architectural view comparisons ({i}/3)" for i in (1, 2, 3)])

    def test_question_codes_identify_the_triplet(self):
        codes = [row.findtext("title") for row in self.rows("questions")]
        profile = [question.code
                   for group in (background_group(), expertise_group())
                   for question in group.questions]
        self.assertEqual(codes, profile + [f"T{triplet_id}" for triplet_id in TRIPLET_IDS])
        for code in codes:
            self.assertRegex(code, r"^[A-Za-z][A-Za-z0-9]{0,19}$", "LimeSurvey question code")

    def test_every_question_is_mandatory_and_has_a_text_and_options(self):
        texts = {row.findtext("qid"): row.findtext("question") for row in self.rows("question_l10ns")}
        answered = {row.findtext("qid") for row in self.rows("answers")}
        for row in self.rows("questions"):
            qid = row.findtext("qid")
            self.assertEqual(row.findtext("mandatory"), "Y", qid)
            self.assertTrue(texts.get(qid), qid)
            self.assertIn(qid, answered, qid)

    def test_subquestions_belong_to_an_imported_question(self):
        qids = {row.findtext("qid") for row in self.rows("questions")}
        texts = {row.findtext("qid"): row.findtext("question") for row in self.rows("question_l10ns")}
        self.assertEqual(len(self.rows("subquestions")), 2)  # the two rating scales
        for row in self.rows("subquestions"):
            self.assertIn(row.findtext("parent_qid"), qids)
            self.assertTrue(texts.get(row.findtext("qid")))

    def test_ids_are_unique_across_questions_and_subquestions(self):
        qids = [row.findtext("qid") for row in self.rows("questions") + self.rows("subquestions")]
        self.assertEqual(len(qids), len(set(qids)))
        aids = [row.findtext("aid") for row in self.rows("answers")]
        self.assertEqual(len(aids), len(set(aids)))
        self.assertEqual(sorted(aids), sorted(row.findtext("aid") for row in self.rows("answer_l10ns")))

    def test_comparison_options_keep_the_sides_distinguishable(self):
        comparison_qids = {row.findtext("qid") for row in self.rows("questions")
                           if row.findtext("title").startswith("T")}
        answers = {row.findtext("aid"): row.findtext("code") for row in self.rows("answers")
                   if row.findtext("qid") in comparison_qids}
        self.assertEqual(sorted(set(answers.values())), ["A", "B", "EQ", "NO"])
        for row in self.rows("answers"):
            self.assertLessEqual(len(row.findtext("code")), 5, "LimeSurvey answer code length")

    def test_answer_options_escape_the_comparison_operators(self):
        answers = [row.findtext("answer") for row in self.rows("answer_l10ns")]
        self.assertIn("&lt; 1 year", answers)
        self.assertIn("&gt; 100", answers)
        self.assertFalse([answer for answer in answers if re.search(r"<[^a-z/]", answer)])

    def test_specification_is_escaped_and_indents_enumerated_items(self):
        description = self.rows("group_l10ns")[2].findtext("description")
        self.assertIn("&lt;angle brackets&gt; &amp; an ampersand", description)
        self.assertIn('<p style="margin-left: 1.5em;">1. First step.</p>', description)

    def test_diagram_paths_match_the_resource_archive(self):
        groups = build_groups(self.input_dir, self.triplet_ids, IMAGES_UPLOAD)
        texts = self.question_texts(ElementTree.fromstring(build_structure_xml(groups)))
        referenced = set(re.findall(rf'src="/upload/surveys/{SURVEY_ID}/images/([^"]+)"', texts))
        archive_path = self.input_dir / "resources.zip"
        write_resources_archive(self.input_dir, self.triplet_ids, archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
        self.assertEqual(len(names), 2 * len(TRIPLET_IDS))
        self.assertEqual(referenced, {name.removeprefix("images/") for name in names})
        self.assertTrue(all(name.startswith("images/") for name in names),
                        "LimeSurvey only imports resources from a top-level images/ directory")

    def test_embedded_diagrams_carry_the_renderings_in_the_structure_file(self):
        texts = self.question_texts(self.document)
        embedded = re.findall(r'src="data:image/png;base64,([^"]+)"', texts)
        on_disk = [(self.input_dir / t / f"diagram_{side}.png").read_bytes()
                   for t in self.triplet_ids for side in "AB"]
        self.assertEqual([base64.b64decode(source) for source in embedded], on_disk)
        self.assertNotIn("/upload/surveys/", texts,
                         "an embedded survey must not depend on uploaded resources")


if __name__ == "__main__":
    unittest.main()
