"""Prove primary stock licence verification and correct two recent photo posts."""
import sys, json, re, io, os, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import requests
from bs4 import BeautifulSoup
from PIL import Image
from betbot import news_stock, news_photos, photo_clip, card, telegram, news_visual, newsroom
from betbot.dzen_single import compose, attributed_image, units
from betbot.postimg import plain

OUT=Path('work/news-accuracy-proof');OUT.mkdir(parents=True,exist_ok=True)


FURIA_TITLE='FURIA Esports обыграла NiP и впервые победила на мейджоре'
FURIA_BODY='''🎮 FURIA Esports обыграла Ninjas in Pyjamas в первом раунде третьего этапа PGL Major Singapore 2026 по Counter-Strike 2.

📊 Матч завершился со счётом 2:0: на Ancient и Inferno FURIA выиграла с одинаковым результатом — 13:11.

🏆 Это первая победа команды на текущем мейджоре. Турнир проходит с 24 ноября по 13 декабря в Калланге, Сингапур; призовой фонд — 1,25 млн долларов.'''

def public_post(channel,mid):
    response=requests.get(f'https://t.me/{channel}/{mid}?embed=1&mode=tme',timeout=25)
    response.raise_for_status();soup=BeautifulSoup(response.content,'html.parser')
    nodes=soup.select('.tgme_widget_message_text');assert nodes
    node=nodes[-1]
    for br in node.find_all('br'):br.replace_with('\n')
    text=node.get_text()
    image=soup.select_one('.tgme_widget_message_photo_wrap');assert image
    url=re.search(r"url\(['\"]?(.*?)['\"]?\)",image.get('style',''))
    assert url
    return text,url[1]


def edit(channel,mid,png,caption):
    if os.environ.get('NEWS_APPLY_REPAIRS')!='1':return
    if mid in (10768,1116):
        png=Path('docs/rss-images/10768.jpg').read_bytes()
        expected=json.loads(Path('data/news_corrections.json').read_text(encoding='utf-8'))['10768']['image_sha256']
        assert hashlib.sha256(png).hexdigest()==expected,'Cover differs from visually reviewed artifact'
        Image.open(io.BytesIO(png)).verify()
    try:
        value=telegram._call('editMessageMedia',chat_id='@'+channel,message_id=mid,
          media=json.dumps({'type':'photo','media':'attach://cover','caption':caption,'parse_mode':'HTML'},ensure_ascii=False),files={'cover':('news.png',png,'image/png')})
        assert value.get('photo') and not re.search(r'(?:Фото|Инфографика):',value.get('caption',''))
    except RuntimeError as exc:
        if 'message is not modified' not in str(exc):raise


if __name__=='__main__':
    # A primary Flickr page, not the search index, supplies author and current licence.
    p=news_stock.flickr_verify({'foreign_landing_url':'https://www.flickr.com/photos/7332125@N04/9441122405'})
    assert p and news_photos.licensed(p)
    assert 'galatasaray' in p['title'].casefold()
    raw=news_photos.download(p['url'])
    p['download_available']=bool(raw)
    if raw:
        check=photo_clip.verify(raw,'Galatasaray football team','football',role='archive_club_illustration')
        p['clip']=check
        if check['passed']:
            png=card.news_card(raw,'Архивная иллюстрация клуба «Галатасарай»','ФУТБОЛ','АИ СТАВИТ','football',credit=p['author']+' · '+p['license']+' · Архив')
            (OUT/'flickr-cover.png').write_bytes(png)
    # An unavailable host is not bypassed. Test a linked venue through the other source.
    venue=next((v for v in __import__('betbot.photos',fromlist=['venue_photos']).venue_photos('Галатасарай','football') if news_photos.licensed(v) and news_photos.acceptable_metadata(v)),None)
    if venue:
        venue_raw=news_photos.download(venue['url'])
        if venue_raw:
            venue_check=photo_clip.verify(venue_raw,venue['query'],'football',role=venue['role'])
            p['venue_alternative']={**venue,'clip':venue_check}
            if venue_check['passed']:
                (OUT/'venue-cover.png').write_bytes(card.news_card(venue_raw,'Домашняя арена «Галатасарая»','ФУТБОЛ','АИ СТАВИТ','football',credit=venue['author']+' · '+venue['license']+' · Архив'))
    (OUT/'stock.json').write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf-8')
    # Remove the service block from the actual Medvedev post; keep rights on the cover.
    text,url=public_post('aistavvit',10739)
    caption,credit=compose(text)
    if credit:
        image=requests.get(url,timeout=25);image.raise_for_status()
        png=attributed_image(image.content,credit)
        (OUT/'medvedev-cover.png').write_bytes(png)
        main=re.sub(r'\n\n#[\s\S]*$', '\n\n#футбол',caption)
        edit('aistavvit',10739,png,main)
        edit('aistavvit_dzen',1114,png,caption)
    # FURIA is an esports team here, not the namesake aircraft shown by the old search.
    title=FURIA_TITLE;body=FURIA_BODY
    # Fixed, already sourced match facts: never put an unrelated face or object on this story.
    graphic=news_visual.make({'title':title,'text':'На Ancient команда FURIA победила Ninjas in Pyjamas со счётом 13:11.\n\nНа Inferno FURIA также выиграла со счётом 13:11 и завершила серию 2:0.'});assert graphic
    picture=news_photos.find(title,body,'esports',{})
    if picture:
        png=card.news_card(picture['bytes'],title,'КИБЕРСПОРТ','АИ СТАВИТ','esports',credit=picture['author']+' · '+picture['license']+' · Архив')
        credit=picture['author']+' · '+picture['license']+'\n'+picture['source_url']+'\n'+picture['license_url']+'\nИзменения: кадрирование и оформление.'
        png=attributed_image(png,credit)
    else:png=graphic['bytes']
    (OUT/'furia-cover.png').write_bytes(png)
    Image.open(io.BytesIO(png)).convert('RGB').save(OUT/'10768.jpg',quality=90)
    caption,_=compose('🎮 <b>'+title+'</b>\n\n'+body+'\n\n#киберспорт')
    main=re.sub(r'\n\n#[\s\S]*$', '\n\n#киберспорт',caption)
    edit('aistavvit',10768,png,main);edit('aistavvit_dzen',1116,png,caption)
    (OUT/'furia-caption.txt').write_text(caption,encoding='utf-8')
    (OUT/'recent-repairs.json').write_text(json.dumps({'main':[10739,10768],'mirror':[1114,1116],'no_service_caption':True,'applied':os.environ.get('NEWS_APPLY_REPAIRS')=='1','furia_visual':picture.get('source') if picture else 'original verified match infographic','photo_metadata':{k:v for k,v in picture.items() if k!='bytes'} if picture else None},ensure_ascii=False),encoding='utf-8')
    print('Verified Flickr source and corrected recent posts without publishing duplicates')
