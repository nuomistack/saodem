import unittest

from saodem.apps import Claude, Codex


class ClassifyTest(unittest.TestCase):
    def test_claude_intro(self):
        self.assertEqual(Claude().classify([]), 'intro')

    def test_claude_print_direct(self):
        self.assertEqual(Claude().classify(['-p', 'hi']), 'direct')

    def test_claude_continue_resume(self):
        self.assertEqual(Claude().classify(['-c']), 'resume')

    def test_claude_mcp_direct(self):
        self.assertEqual(Claude().classify(['mcp', 'list']), 'direct')

    def test_codex_resume_resume(self):
        self.assertEqual(Codex().classify(['resume']), 'resume')


if __name__ == '__main__':
    unittest.main()
