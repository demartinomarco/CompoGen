import unittest

from pydantic import ValidationError

from uml_generator.utils.chat_message import Message


class TestParseRenderedTemplate(unittest.TestCase):
    def test_parses_single_each_role(self):
        text = """
        <system>sys</system>
        <user>hello</user>
        <assistant>true</assistant>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual([m.role for m in msgs], ["system", "user", "assistant"])
        self.assertEqual([m.content for m in msgs], ["sys", "hello", "true"])

    def test_preserves_order_multiple_turns(self):
        text = """
        <system>instructions</system>
        <user>q1</user>
        <assistant>false</assistant>
        <user>q2</user>
        <assistant>true</assistant>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(
            [m.role for m in msgs], ["system", "user", "assistant", "user", "assistant"]
        )
        self.assertEqual(
            [m.content for m in msgs], ["instructions", "q1", "false", "q2", "true"]
        )

    def test_strips_outer_whitespace_only(self):
        text = """
        <user>
            hello
        </user>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].role, "user")
        self.assertEqual(msgs[0].content, "hello")

    def test_keeps_inner_newlines_and_markdown(self):
        text = """
        <user>
        ## Title

        Line 1
        Line 2

        ```plantuml
        @startuml
        [A] -- I
        @enduml
        ```
        </user>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(len(msgs), 1)
        c = msgs[0].content
        self.assertIn("## Title", c)
        self.assertIn("Line 1\n        Line 2", c)  # inner whitespace/newlines retained
        self.assertIn("```plantuml", c)
        self.assertIn("@startuml", c)
        self.assertIn("@enduml", c)

    def test_case_insensitive_tags(self):
        text = """
        <SYSTEM>sys</SYSTEM>
        <User>hi</User>
        <AsSiStAnT>false</AsSiStAnT>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual([m.role for m in msgs], ["system", "user", "assistant"])
        self.assertEqual([m.content for m in msgs], ["sys", "hi", "false"])

    def test_ignores_non_tag_text(self):
        text = """
        garbage before
        <user>hello</user>
        garbage between
        <assistant>true</assistant>
        garbage after
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual([m.role for m in msgs], ["user", "assistant"])
        self.assertEqual([m.content for m in msgs], ["hello", "true"])

    def test_skips_empty_blocks(self):
        text = """
        <user>   </user>
        <assistant>

        </assistant>
        <user>ok</user>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].role, "user")
        self.assertEqual(msgs[0].content, "ok")

    def test_unclosed_tag_not_parsed(self):
        text = """
        <user>hello</user>
        <assistant>true
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].role, "user")
        self.assertEqual(msgs[0].content, "hello")

    def test_nested_tags_are_treated_as_literal_content(self):
        # The regex is non-greedy, so it should stop at </user> and keep inner "<assistant>..</assistant>" as text.
        text = """
        <user>
          outer
          <assistant>inner</assistant>
        </user>
        """
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].role, "user")
        self.assertIn("outer", msgs[0].content)
        self.assertIn("<assistant>inner</assistant>", msgs[0].content)

    def test_pydantic_validation_still_applies_on_manual_construction(self):
        # parse_rendered_template skips empty content, so test the model itself still rejects empty content
        with self.assertRaises(ValidationError):
            Message(role="user", content="")  # min_length=1

    def test_no_tags_returns_empty_list(self):
        text = "no tags here"
        msgs = Message.parse_rendered_template(text)
        self.assertEqual(msgs, [])


if __name__ == "__main__":
    unittest.main()
