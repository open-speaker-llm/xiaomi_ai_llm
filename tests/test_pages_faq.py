"""Keep the published FAQ in sync with the two Markdown sources."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import build_pages_faq as faq


class PagesFAQTests(unittest.TestCase):
    def test_checked_in_pages_and_full_text_are_current(self):
        result = subprocess.run(
            [sys.executable, faq.__file__, "--check"], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_questions_need_unique_anchors(self):
        question = '<a id="speaker"></a>\n\n## Which model?\n\nS12A\n'
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "faq.md"
            for extra, message in (("## Missing\n", "stable anchor"), (question, "duplicate")):
                with self.subTest(message=message):
                    source.write_text(question + "\n" + extra, encoding="utf-8")
                    with self.assertRaisesRegex(SystemExit, message):
                        faq.parse(source)

    def test_json_ld_preserves_the_question_and_answer(self):
        question = "What does <speaker> mean?"
        answer = "Type `</script>`."
        page = faq.page(False, "", {"example": (question, answer)})
        data = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
        self.assertIsNotNone(data)
        graph = json.loads(data.group(1))["@graph"]
        item = next(obj for obj in graph if obj["@type"] == "FAQPage")["mainEntity"][0]
        self.assertEqual(item["name"], question)
        self.assertEqual(item["acceptedAnswer"]["text"], "Type </script>.")
