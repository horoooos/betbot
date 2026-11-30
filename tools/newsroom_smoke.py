"""Read-only production-source editorial proof. No public posts or state writes."""
import sys,json,time,io,html
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd,numpy as np
from betbot import card,news,newsroom as desk,news_photos as ph,news_embeddings,photo_clip,news_visual
out=Path('work/newsroom-proof');out.mkdir(parents=True,exist_ok=True)
report={'at':pd.Timestamp.now(tz='UTC').isoformat(),'attempts':[]}
try:
 vectors=news_embeddings.encode(['Спартак победил Зенит и вышел в финал Кубка России.','Зенит уступил Спартаку в кубке, победитель сыграет в финале.','Теннисист снялся с турнира из-за травмы.'])
 report['embeddings']={'related':float(vectors[0]@vectors[1]),'unrelated':float(vectors[0]@vectors[2])}
 assert report['embeddings']['related']>report['embeddings']['unrelated']+.15
 # A positive photo is selected only from verified subject metadata and a free licence.
 examples=[]
 for entity,sport in [('Дмитрий Булыкин','football'),('Александр Овечкин','hockey')]:
  p=ph.find(entity,'',sport,{})
  if p:
   examples.append({k:v for k,v in p.items() if k!='bytes'});(out/'licensed-photo.png').write_bytes(p['bytes'])
   (out/'photo-check.png').write_bytes(card.news_card(p['bytes'],entity+': что важно знать о последних событиях','СПОРТ','АИ СТАВИТ',sport,credit='Архивное фото · '+p['license']))
   break
 report['photo_examples']=examples
 assert examples,'No verified licensed photo passed the local CLIP gate'
 now=pd.Timestamp.now(tz='UTC');candidates=news._items('football')
 for item in candidates[:4]:
  body,_=news._article(item)
  if len(body)<300:continue
  sources=desk.research({**item,'body':body},candidates,news._article)
  enriched={**item,'body':'\n\n'.join('['+s['id']+'] '+s['title']+'\n'+s['text'] for s in sources)}
  news._EDITORIAL_DEADLINE=time.monotonic()+180
  draft,quality=desk.prepare(enriched,sources,news._rewrite,news._ask)
  if not draft:
   report['attempts'].append({'title':item['title'],'status':'no_valid_draft'});time.sleep(20);continue
  report['attempts'].append({'title':item['title'],'status':quality['reason'],'quality':quality,'draft':draft,'sources':[{'id':s['id'],'url':s['url'],'title':s['title']} for s in sources]})
  if not quality['passed']:time.sleep(20)
  if quality['passed']:
   actual=ph.find(draft['title'],draft['text'],'football',{})
   if actual:
    cover=card.news_card(actual['bytes'],draft['title'],'ФУТБОЛ','АИ СТАВИТ','football',credit='Архивное фото · '+actual['license'])
    report['article_visual']={k:v for k,v in actual.items() if k!='bytes'}
   else:
    actual=news_visual.make(draft)
    if not actual:
     report['attempts'][-1]['status']='actual_visual_unavailable';continue
    cover=actual['bytes'];report['article_visual']={k:v for k,v in actual.items() if k!='bytes'}
   (out/'cover.png').write_bytes(cover)
   (out/'article.html').write_text('<!doctype html><meta charset="utf-8"><style>body{background:#0b1027;color:white;max-width:740px;margin:40px auto;font:18px/1.65 system-ui;padding:20px}img{width:100%;border-radius:16px}p{margin:22px 0}h1{font-size:30px;line-height:1.3}</style><img src="cover.png"><h1>'+html.escape(draft['title'])+'</h1>'+''.join('<p>'+html.escape(p)+'</p>' for p in draft['text'].split('\n\n')),encoding='utf-8')
   graphic=news_visual.make(draft)
   if graphic:(out/'infographic.png').write_bytes(graphic['bytes'])
   break
 assert any(a['status']=='ready' for a in report['attempts']),'No live article passed the evidence gate'
except Exception as exc:
 report['failure']=type(exc).__name__+': '+str(exc)[:180]
 raise
finally:
 report['ai_events']=news._AI_EVENTS
 (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({k:v for k,v in report.items() if k!='attempts'},ensure_ascii=False))
