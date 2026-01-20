import os
import unittest

from uml_generator.evalutation.plantuml_parser import Parser


class TestParser(unittest.TestCase):

    def assertInvalid(self, text):
        with self.assertRaises(Exception) as ctx:
            Parser(text=text).parse()

        # Print the exception
        print("\n--- Parser exception ---")
        print(ctx.exception)
        print("------------------------\n")

    # 1. Missing @startuml
    def test_missing_startuml(self):
        self.assertInvalid(
            """
    [Component] -- Interface
    @enduml
    """
        )

    # 2. Missing @enduml
    def test_missing_enduml(self):
        self.assertInvalid(
            """@startuml
    [Component] -- Interface
    """
        )

    # 3. Missing closing ']' in component
    def test_unclosed_component(self):
        self.assertInvalid(
            """@startuml
    [Component -- Interface
    @enduml
    """
        )

    # 4. Space in interface (invalid token parsing)
    def test_space_in_interface(self):
        self.assertInvalid(
            """@startuml
    [abc]-- a bc
    @enduml
    """
        )

    # 5. Arrow missing dash entirely
    def test_missing_dashes(self):
        self.assertInvalid(
            """@startuml
    [Comp] Comp2
    @enduml
    """
        )

    # 6. Random text between definitions
    def test_random_garbage(self):
        self.assertInvalid(
            """@startuml
    [Comp] -- I1
    ??! invalid token !!
    [Other] -- I2
    @enduml
    """
        )

    # 7. Component never closes, infinite loop potential
    def test_component_never_ends(self):
        self.assertInvalid(
            """@startuml
    [BrokenComponent
    @enduml
    """
        )

    # 8. Missing target interface/component after arrow
    def test_missing_second_interface(self):
        self.assertInvalid(
            """@startuml
    [Comp] --
    @enduml
    """
        )

    # 9. Only arrow, no component or interface
    def test_arrow_only(self):
        self.assertInvalid(
            """@startuml
    --
    @enduml
    """
        )

    # 10. Unsupported characters inside interface name
    def test_invalid_interface_characters(self):
        self.assertInvalid(
            """@startuml
    [Comp] -- Invalid-Name!
    @enduml
    """
        )

    def test_component_diagrams(self):
        base_path = os.path.join(os.path.dirname(__file__), "..", "resources", "datasets", "polimi")

        for root, dirs, files in os.walk(base_path):
            for file in files:
                if file != "component_diagram.txt":
                    continue
                file_path = os.path.join(root, file)
                parser = Parser(path=file_path)
                self.assertTrue(parser.parse(), msg=f"Parsing failed for file: {file_path}")


if __name__ == "__main__":
    unittest.main()
