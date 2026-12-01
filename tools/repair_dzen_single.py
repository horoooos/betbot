"""Merge the owner's Grishin news example in place; no duplicate publication."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import requests
from bs4 import BeautifulSoup
from betbot import telegram
from betbot.dzen_single import compose, attributed_image, units
from betbot.postimg import plain

out = Path('work/dzen-single-proof'); out.mkdir(parents=True, exist_ok=True)
posts = json.loads(Path('data/channel.json').read_text(encoding='utf-8'))['posts']
source = posts['10489']
assert 'Гришин' in plain(source['html']) and 'Кисляк' in plain(source['html'])
tails = [p['html'] for p in posts.values() if str(p.get('reply')) == '10489']
caption, credit = compose(source['html'], '\n\n'.join(tails))
assert 'результативные передачи' in caption and 'Фото:' not in caption
assert units(plain(caption)) <= 1024
image = requests.get(source['photo'], timeout=30); image.raise_for_status()
png = attributed_image(image.content, credit)
(out/'cover.png').write_bytes(png)
(out/'caption.txt').write_text(caption, encoding='utf-8')
media = {'type':'photo','media':'attach://cover','caption':caption,'parse_mode':'HTML'}
try:
    result = telegram._call('editMessageMedia', chat_id='@aistavvit_dzen', message_id=1077,
                            media=json.dumps(media, ensure_ascii=False), files={'cover':('news.png',png,'image/png')})
    assert result.get('photo') and 'результативные передачи' in result['caption']
except RuntimeError as exc:
    if 'message is not modified' not in str(exc): raise
# Delete only the confirmed continuation belonging to the pictured post.
page = requests.get('https://t.me/aistavvit_dzen/1078?embed=1&mode=tme', timeout=30)
page.raise_for_status(); soup = BeautifulSoup(page.content, 'html.parser')
nodes = soup.select('.tgme_widget_message_text')
deleted = False
if nodes:
    text = nodes[-1].get_text(' ',strip=True)
    assert 'Продолжение' in text and 'Кисляк' in text, 'Refuse to delete unrelated news'
    telegram._call('deleteMessage',chat_id='@aistavvit_dzen',message_id=1078)
    deleted = True
(out/'report.json').write_text(json.dumps({'message_id':1077,'caption_units':units(plain(caption)),
    'full_last_paragraph':True,'photo':True,'continuation_deleted':deleted},ensure_ascii=False),encoding='utf-8')
print('Merged news in place: 1077; complete caption; photograph; no buttons')
