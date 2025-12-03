class Parser:
    def __init__(self, path=None, text=None):
        if text is not None:
            self.content = text
        elif path is not None:
            with open(path, 'r') as f:
                self.content = f.read()
        else:
            raise ValueError("Either 'path' or 'text' must be given.")

        self.index = 0



    def peek_n(self, n: int = 1):
        return self.content[self.index:self.index+n]

    def consume_n(self, n: int = 1):
        self.index += n
        return self.content[self.index]

    def parse_relation(self):
        if self.peek_n() == '[':
            interface_name = self.parse_component()
        else:
            interface_name = self.parse_interface()

        self.parse_arrow()

        if self.peek_n() == '[':
            interface_name = self.parse_component()
        else:
            interface_name = self.parse_interface()

        self.consume_whitespace()

    def parse_arrow(self):
        self.consume_whitespace()

        self.expect('-')
        # Apparently, the second dash is optional
        if self.peek_n() == '-':
            self.consume_n()
        if self.peek_n() == '(':
            self.consume_n()

        self.consume_whitespace()

    def consume_whitespace(self):
        while self.peek_n().isspace():
            self.consume_n()

    def parse_interface(self):
        interface_name = ''
        while self.peek_n().isalnum() or self.peek_n() == '_':
            interface_name += self.consume_n()
        if interface_name == '':
            raise Exception('Interface name cannot be empty.')

        return interface_name

    def parse_component(self):
        self.consume_n()
        interface_name = ''
        # Interface name can basically contain anything, expect ']'
        while self.peek_n() != ']':
            interface_name += self.consume_n()
        self.expect(']')
        return interface_name

    def expect(self, expected):
        if self.peek_n(len(expected)) != expected:
            print(self.content[0:self.index])
            raise Exception('Expected char not found')
        self.consume_n(len(expected))

    def parse(self):
        if self.peek_n(9) != '@startuml':
            raise Exception('Missing @startuml at beginning of code')
        self.consume_n(9)

        self.consume_whitespace()

        while self.peek_n() == '[' or self.peek_n().isalnum():
            self.parse_relation()

        self.consume_whitespace()

        if self.peek_n(7) != '@enduml':
            print(self.content[0:self.index])
            raise Exception('Missing @enduml at beginning of code')
        self.consume_n(7)
        print("Valid PlantUML")
        return True


