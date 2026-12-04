"""Real source, CPU editing and real licensed photo. Never sends public posts."""
import sys,json,os,time,io
from pathlib import Path
from unittest.mock import patch
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from betbot import news,news_photos,newsroom,dzen,card
OUT=Path('work/news-delivery-proof');OUT.mkdir(parents=True,exist_ok=True)
report={'responses':[],'public_posts_sent':0,'at':pd.Timestamp.now(tz='UTC').isoformat(),'attempts':[]}
original_ask=news._ask
def traced_ask(messages):
 result,strong=original_ask(messages)
 report['responses'].append({'role':messages[0]['content'][:60],'answer':result})
 return result,strong
news._ask=traced_ask
try:
 if '--photos-only' in sys.argv:
  picture=news_photos.find('Футбольный мяч','Новости футбола, футбольный мяч на газоне.','football',{})
  assert picture and picture.get('role')=='neutral_sport_equipment','No verified neutral football photo'
  png=card.news_card(picture['bytes'],'Новости футбола: события и решения клубов','ФУТБОЛ','АИ СТАВИТ','football',require_photo=True)
  (OUT/'cover.png').write_bytes(png)
  report['photograph']={k:v for k,v in picture.items() if k!='bytes'}
  report['mode']='photograph_only'
  raise SystemExit(0)
 deadline=time.monotonic()+1000
 pool=news._items('football',deadline=deadline)
 candidates=[]
 for item in pool[:18]:
  body,photo=news._article(item)
  if 1000<=len(body)<=4000:candidates.append((item,body,photo))
  if len(candidates)>=4:break
 # Prefer substantial material, without spending the entire pass on one failing sport.
 candidates.sort(key=lambda row:-len(row[1]))
 assert candidates,'No substantial source articles available'
 for item,body,photo in candidates[:2]:
  state={};now=pd.Timestamp.now(tz='UTC')
  with patch.dict(os.environ,{'TELEGRAM_TOKEN':'verification-only'}),patch.object(news,'ORDER',['football']),patch.object(news,'_items',return_value=[item]),patch.object(news,'_article',return_value=(body,photo)),patch.object(news.telegram,'send_photo',return_value=777) as send,patch.object(news.telegram,'send',return_value=[778]),patch('betbot.promotion.attach_news_links'),patch.object(dzen,'post_news') as mirror:
   news.run(state,now,'АИ СТАВИТ')
  report['attempts'].append({'source':item['link'],'checks':state.get('newsroom',{}).get('checks',[]),'ai':state.get('newsroom',{}).get('last_ai_events',[])})
  if send.called:
   png,caption=send.call_args.args[:2];(OUT/'cover.png').write_bytes(png);(OUT/'caption.html').write_text(caption,encoding='utf-8')
   published=state['newsroom']['published'][-1]
   report['published_simulation']={k:v for k,v in published.items() if k!='embedding'}
   assert not published['photo'].get('owned')
   assert published['quality']['passed'] and published['quality']['metrics']['paragraph_count']>=3
   assert 'Фото:' not in caption and '©' not in caption
   mirror.assert_called_once();break
  if time.monotonic()>deadline:break
 assert report.get('published_simulation'),'No article reached the photo publication path'
except Exception as exc:
 report['failure']=type(exc).__name__+': '+str(exc)[:240];raise
finally:
 (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({k:v for k,v in report.items() if k not in ('attempts','published_simulation')},ensure_ascii=False))
