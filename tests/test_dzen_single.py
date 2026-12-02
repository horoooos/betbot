import io
import unittest
from unittest.mock import patch
from PIL import Image
from betbot.dzen_single import compose, attributed_image, units
from betbot.postimg import plain


class SingleNewsTests(unittest.TestCase):
    def test_credit_stays_off_image_and_is_not_duplicated_on_retry(self):
        attribution='Фото: Автор · CC BY 4.0\nhttps://commons.wikimedia.org/file\nhttps://creativecommons.org/licenses/by/4.0/'
        first,_=compose('⚽ Заголовок\n\nПолный текст новости.\n\n#футбол',attribution=attribution)
        again,_=compose(first)
        self.assertEqual(plain(again).count('© Автор'),1)
        self.assertNotIn('https://',plain(again))
        from betbot.dzen_single import attributed_image
        self.assertEqual(attributed_image(b'exact original bytes',attribution),b'exact original bytes')
    def test_merge_all_paragraphs_and_remove_credit_and_continuation_label(self):
        credit = 'Фото: Автор · CC BY 4.0\nhttps://commons.wikimedia.org/file\nhttps://creativecommons.org/licenses/by/4.0/'
        cap = '⚽ <b>Заголовок</b>\n\nПервый абзац.\n\n' + credit + '\n\n#футбол\n\n👇 Продолжение — в ответе'
        text, rights = compose(cap, '📖 <b>Продолжение</b>\n\nПоследний абзац.\n\n#футбол')
        self.assertIn('Первый абзац.', text); self.assertIn('Последний абзац.', text)
        self.assertNotIn('Продолжение', text); self.assertNotIn('Фото:', text)
        self.assertNotIn('commons', plain(text)); self.assertEqual(text.count('#футбол'), 1)
        self.assertIn('CC BY 4.0', rights)

    def test_long_story_ends_at_complete_sentence_under_utf16_limit(self):
        cap = '🎾 <b>Игрок выиграл матч</b>\n\n' + ('🎾 Игрок победил со счётом 2:1. ' * 70) + '\n\n#теннис'
        text, _ = compose(cap)
        self.assertLessEqual(units(plain(text)), 1024)
        body = plain(text).split('\n\n')[-2]
        self.assertTrue(body.endswith('.')); self.assertNotIn('…', body)

    def test_impossible_caption_fails_without_sending_chopped_text(self):
        with self.assertRaises(ValueError):
            compose('⚽ Заголовок\n\n' + ('Слово ' * 500) + '\n\n#футбол')

    def test_html_is_reescaped_after_joining(self):
        text, _ = compose('⚽ <b>А &amp; Б</b>\n\nСчёт &lt; 3.\n\n#футбол')
        self.assertIn('А &amp; Б', text); self.assertIn('&lt; 3.', text)

    def test_licence_panel_preserves_image_and_wraps_long_url(self):
        im = Image.new('RGB', (800, 450), 'red'); b = io.BytesIO(); im.save(b, 'PNG')
        png = attributed_image(b.getvalue(), 'Фото: Автор · CC BY-SA 3.0\nhttps://example.test/' + 'a' * 180)
        out = Image.open(io.BytesIO(png))
        self.assertEqual(out.size, (800,450))
        self.assertEqual(out.getpixel((200,449)),(255,0,0))
        self.assertEqual(out.getpixel((200, 200)), (255, 0, 0))
