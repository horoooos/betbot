"""Read-only proof: a real CC0 photograph and a substantial sourced news draft."""
import sys,json,time,html,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pandas as pd
from PIL import Image
from betbot import news,news_photos,news_policy,newsroom,card,dzen_single

OUT=Path('work/photo-only-proof');OUT.mkdir(parents=True,exist_ok=True)
report={'at':pd.Timestamp.now(tz='UTC').isoformat(),'attempts':[],'public_posts_sent':0}
try:
    # This is explicitly a venue test, not a misleading cover for an unrelated article.
    photo=news_photos.find('Taube Family Tennis Stadium','Taube Family Tennis Stadium — теннисный стадион.','tennis',{})
    report['live_photo_search_available']=bool(photo)
    if photo:
        assert news_policy.publishable_photo(photo) and not photo.get('owned')
        cover=card.news_card(photo['bytes'],'Теннисный стадион Taube Family Tennis Stadium','ТЕННИС','АИ СТАВИТ','tennis',credit='',require_photo=True)
        assert Image.open(io.BytesIO(cover)).size==(1280,720)
        (OUT/'photo.png').write_bytes(cover)
        report['photo']={k:v for k,v in photo.items() if k!='bytes'}
    else:
        # External search availability is reported separately from writing quality.
        # The production policy defers news rather than inventing a replacement.
        report['photo_status']='external_search_unavailable; production would defer'
    original_ask=news._ask
    report['response_shapes']=[]
    def traced_ask(messages):
        answer,strong=original_ask(messages)
        if isinstance(answer,dict):
            report['response_shapes'].append({'role':messages[0]['content'][:45],
                'keys':list(answer),'answer':answer,'text_characters':len(str(answer.get('text',''))),
                'paragraph_lengths':[len(str(v)) for v in answer.get('paragraphs',[]) if isinstance(v,str)]})
        return answer,strong
    news._ask=traced_ask
    deadline=time.monotonic()+900
    now=pd.Timestamp.now(tz='UTC')
    candidates=news._items('football',deadline=deadline)
    for item in candidates[:24]:
        if time.monotonic()>deadline-70 or len(report['attempts'])>=3:break
        body,_=news._article(item)
        if len(body)<900:continue
        sources=newsroom.research({**item,'body':body},candidates,news._article)
        enriched={**item,'body':'\n\n'.join('['+s['id']+'] '+s['title']+'\n'+s['text'] for s in sources)}
        news._EDITORIAL_DEADLINE=deadline
        draft,quality=newsroom.prepare(enriched,sources,news._rewrite,news._ask)
        record={'source':item['link'],'source_characters':len(body),'status':quality['reason'],'quality':quality}
        if draft:record.update(title=draft['title'],characters=len(draft['text']),paragraphs=len(draft['text'].split('\n\n')))
        report['attempts'].append(record)
        if quality['passed']:
            assert news_policy.depth(draft['text'])['passed']
            caption,_=dzen_single.compose('⚽ <b>'+html.escape(draft['title'])+'</b>\n\n'+html.escape(draft['text'])+'\n\n#футбол')
            assert '©' not in caption and 'Фото:' not in caption
            (OUT/'article.json').write_text(json.dumps(draft,ensure_ascii=False,indent=2),encoding='utf-8')
            (OUT/'mirror.html').write_text(caption,encoding='utf-8')
            report['rich_article']={**record,'checks':quality.get('checks'),'source_count':len(sources),'mirror_units':dzen_single.units(dzen_single.plain(caption))}
            break
    assert report.get('rich_article'),'No real article passed the rich-news evidence gate'
except Exception as exc:
    report['failure']=type(exc).__name__+': '+str(exc)[:240]
    raise
finally:
    report['ai_events']=news._AI_EVENTS
    (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in ('photo','attempts','ai_events')},ensure_ascii=False))
