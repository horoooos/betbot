"""Correct only confirmed terminology mistakes in two owned news posts."""
import sys,json,html
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import requests
from bs4 import BeautifulSoup
from betbot import editorial,telegram,news_visual
out=Path('work/news-term-repair');out.mkdir(parents=True,exist_ok=True)
state=json.loads(Path('data/state.json').read_text(encoding='utf-8'))
entry=next(p for p in state['newsroom']['published'] if p.get('message_id')==10483)
facts=entry.get('photo',{}).get('facts',[])
corrected=news_visual.make({'title':editorial.clean(entry['title']),'text':'\n\n'.join(editorial.clean(p) for p in facts)})
assert corrected,'No verified numeric graphic to repair'
(out/'corrected-cover.png').write_bytes(corrected['bytes'])
report=[]
for channel,mid in [('aistavvit',10483),('aistavvit_dzen',1075)]:
 r=requests.get(f'https://t.me/{channel}/{mid}',params={'embed':1,'mode':'tme'},timeout=25);r.raise_for_status()
 soup=BeautifulSoup(r.content,'html.parser');nodes=soup.select('.tgme_widget_message_text');assert nodes,'Public caption unavailable'
 node=nodes[-1]
 for br in node.find_all('br'):br.replace_with('\n')
 for tag in list(node.find_all(True)):
  if tag.name not in ('b','i','u','s','code','pre','a','blockquote'):tag.unwrap();continue
  tag.attrs={k:v for k,v in tag.attrs.items() if tag.name=='a' and k=='href'}
 caption=editorial.clean(node.decode_contents())
 media={'type':'photo','media':'attach://cover','caption':caption,'parse_mode':'HTML'}
 result=telegram._call('editMessageMedia',chat_id='@'+channel,message_id=mid,media=json.dumps(media,ensure_ascii=False),files={'cover':('news.png',corrected['bytes'],'image/png')})
 report.append({'channel':channel,'message_id':mid,'photo':bool(result.get('photo')),'caption_corrected':'безголов' not in result.get('caption','').lower()})
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
