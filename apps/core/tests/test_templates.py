"""Garde-fou sur les templates du projet."""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

# Une balise {{ … }} ou {% … %} contenant un retour à la ligne n'est pas reconnue par
# Django : son code source est affiché tel quel aux visiteurs.
SPLIT_TAG = re.compile(r'\{\{(?:(?!\}\}).)*?\n|\{%(?:(?!%\}).)*?\n', re.S)


class TemplateSyntaxTests(SimpleTestCase):
    def test_no_template_tag_is_split_over_several_lines(self):
        root = Path(settings.BASE_DIR) / 'templates'
        files = [p for p in root.rglob('*') if p.suffix in ('.html', '.txt')]
        self.assertTrue(files)
        offenders = []
        for path in files:
            text = path.read_text(encoding='utf-8')
            for match in SPLIT_TAG.finditer(text):
                line = text.count('\n', 0, match.start()) + 1
                offenders.append(f"{path.relative_to(root)}:{line}")
        self.assertEqual(offenders, [], "Balises Django coupées sur plusieurs lignes")
