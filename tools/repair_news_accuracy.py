"""Correct the confirmed Grishin story in owned Telegram posts, without duplicates."""
import sys, json, io, re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from betbot import news, news_visual, newsroom, telegram
from betbot.dzen_single import compose, units
from betbot.postimg import plain
from betbot.news_checks import quantities_supported

OUT=Path('work/news-accuracy-proof');OUT.mkdir(parents=True,exist_ok=True)
SOURCE='https://www.sport-express.ru/football/rfpl/news/grishin-nazval-agentskimi-vbrosami-informaciyu-pro-interes-k-kislyaku-so-storony-galatasaraya-2480862/'
TITLE='Гришин прокомментировал слухи об интересе «Галатасарая» к Кисляку'
BODY='''Бывший полузащитник ЦСКА Александр Гришин отреагировал на сообщения о возможном переходе Матвея Кисляка в «Галатасарай».

💬 Гришин назвал эти слухи «агентскими вбросами». Он не исключает трансфер, но сомневается, что игрок уедет за 25 млн евро.

📝 По данным турецкого журналиста Тамера Айери, предложение составляет 25 млн евро плюс ещё 5 млн бонусами и 20% от суммы последующей продажи футболиста.

📊 В сезоне-2026/27 21-летний Кисляк провёл за ЦСКА 21 матч, забил один гол и отдал три результативные передачи.'''
FACTS='''По информации Тамера Айери, предложение за Кисляка составляет 25 млн евро плюс ещё 5 млн евро бонусами.

В сезоне-2026/27 Кисляк сыграл за ЦСКА 21 матч, забил 1 гол и отдал 3 результативные передачи.'''

def build(verify_source=True):
    if verify_source:
        original,_=news._article({'link':SOURCE})
        assert len(original)>300 and 'Айери' in original
        assert quantities_supported(BODY,original),'Do not repair from an unverifiable source'
    cover=news_visual.make({'title':TITLE,'text':FACTS});assert cover and cover['owned']
    (OUT/'cover.png').write_bytes(cover['bytes'])
    im=Image.open(io.BytesIO(cover['bytes'])).convert('RGB');im.save(OUT/'10489.jpg',quality=90)
    mirror,_=compose('⚽ <b>'+TITLE+'</b>\n\n'+BODY+'\n\n#футбол')
    main=re.sub(r'\n\n#[\s\S]*$', '\n\n#футбол',mirror)
    assert units(plain(mirror))<=1024 and 'плюс ещё 5 млн' in mirror
    (OUT/'caption.txt').write_text(mirror,encoding='utf-8')
    return cover['bytes'],main,mirror

if __name__=='__main__':
    png,main,mirror=build()
    report=[]
    for channel,mid,caption in [('aistavvit',10489,main),('aistavvit_dzen',1077,mirror)]:
        try:
            result=telegram._call('editMessageMedia',chat_id='@'+channel,message_id=mid,
                media=json.dumps({'type':'photo','media':'attach://cover','caption':caption,'parse_mode':'HTML'},ensure_ascii=False),files={'cover':('news.png',png,'image/png')})
            assert result.get('photo') and 'плюс ещё 5 млн' in result['caption']
        except RuntimeError as exc:
            if 'message is not modified' not in str(exc):raise
        report.append({'channel':channel,'message_id':mid,'corrected':True,'visual':'original_fact_infographic'})
    # Normalize malformed tags in the two other examples found in the audit.
    import requests
    from bs4 import BeautifulSoup
    for mid in (1073,1075):
        response=requests.get(f'https://t.me/aistavvit_dzen/{mid}?embed=1&mode=tme',timeout=25)
        response.raise_for_status();soup=BeautifulSoup(response.content,'html.parser')
        nodes=soup.select('.tgme_widget_message_text');assert nodes
        node=nodes[-1]
        for br in node.find_all('br'):br.replace_with('\n')
        original=re.sub(r'#[\wА-Яа-яЁё]+','',node.get_text()).strip()
        assert any(word in original for word in ('Клейтон','Кириченко'))
        caption,_=compose(original+'\n\n#футбол')
        try:
            telegram._call('editMessageCaption',chat_id='@aistavvit_dzen',message_id=mid,caption=caption,parse_mode='HTML')
        except RuntimeError as exc:
            if 'message is not modified' not in str(exc):raise
        report.append({'channel':'aistavvit_dzen','message_id':mid,'tags_corrected':True})
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Corrected existing news: 10489 and 1077; no new publication')
