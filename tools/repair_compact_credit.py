"""Prepare/review a correct football portrait, then update the same two posts."""
import sys,io,json,hashlib,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import requests
from bs4 import BeautifulSoup
from PIL import Image
from betbot import photos,news_photos,card,telegram,pages
from betbot.dzen_single import attributed_image,compose

OUT=Path('work/compact-credit');OUT.mkdir(parents=True,exist_ok=True)
TITLE='Алексей Медведев стал спортивным директором академии «Ростова»'


def caption(channel,mid):
    response=requests.get(f'https://t.me/{channel}/{mid}?embed=1&mode=tme',timeout=25)
    response.raise_for_status();soup=BeautifulSoup(response.content,'html.parser')
    nodes=soup.select('.tgme_widget_message_text');assert nodes
    result=pages._clean(nodes[-1].decode_contents())
    assert 'Медведев' in result and 'Ростов' in result
    return result


def prepare():
    pool,_=photos._wikidata('Алексей Медведев','football')
    picture=next(p for p in pool if p['title']=='File:Alexey Medvedev.jpg' and p['identity_id']=='Q951448' and news_photos.licensed(p))
    raw=news_photos.download(picture['url']);assert raw
    png=card.news_card(raw,TITLE,'ФУТБОЛ','АИ СТАВИТ','football',credit='')
    rights='Фото: '+picture['author']+' · '+picture['license']+'\n'+picture.get('source_short_url',picture['source_url'])+'\n'+picture['license_url']+'\nИзменения: кадрирование и оформление.'
    png=attributed_image(png,rights)
    assert Image.open(io.BytesIO(png)).size==(1280,720)
    (OUT/'cover.png').write_bytes(png)
    Image.open(io.BytesIO(png)).convert('RGB').save(OUT/'10739.jpg',quality=92)
    (OUT/'source.json').write_text(json.dumps({k:v for k,v in picture.items() if k!='bytes'},ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    if os.environ.get('APPLY_REVIEWED_CREDIT')!='1':
        prepare()
    else:
        png=Path('docs/rss-images/10739.jpg').read_bytes()
        record=json.loads(Path('data/news_corrections.json').read_text(encoding='utf-8'))['10739']
        assert hashlib.sha256(png).hexdigest()==record['image_sha256']
        assert Image.open(io.BytesIO(png)).size==(1280,720)
        report=[]
        for channel,mid in [('aistavvit',10739),('aistavvit_dzen',1114)]:
            text,_=compose(caption(channel,mid),attribution=record["attribution"])
            if channel=="aistavvit":
                import re
                text=re.sub(r"\n\n#[\s\S]*$", "\n\n#футбол",text)
            try:
                result=telegram._call('editMessageMedia',chat_id='@'+channel,message_id=mid,
                  media=json.dumps({'type':'photo','media':'attach://cover','caption':text,'parse_mode':'HTML'},ensure_ascii=False),files={'cover':('news.jpg',png,'image/jpeg')})
                assert result.get('photo')
            except RuntimeError as exc:
                if 'message is not modified' not in str(exc):raise
            report.append({'channel':channel,'message_id':mid,'size':[1280,720],'reviewed_sha256':record['image_sha256']})
        (OUT/'applied.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Updated the two existing posts: correct football portrait, no bottom credit panel')
