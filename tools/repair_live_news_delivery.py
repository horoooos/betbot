"""Apply the reviewed caption correction to the two posts, preserving photos."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from betbot import telegram
from betbot.dzen_single import compose,units,plain
caption=json.loads(Path('data/news_corrections.json').read_text(encoding='utf-8'))['10991']['html']
mirror,_=compose(caption)
report=[]
for channel,mid,text in [('@aistavvit',10991,caption),('@aistavvit_dzen',1139,mirror)]:
 assert units(plain(text))<=1024
 try:
  result=telegram._call('editMessageCaption',chat_id=channel,message_id=mid,caption=text,parse_mode='HTML')
  assert isinstance(result,dict) and result.get('photo'),'Expected to preserve the existing photo'
  assert result.get('caption')==plain(text),'Telegram returned a different caption'
  report.append({'channel':channel,'message_id':mid,'edited':True,'photo_preserved':True})
 except RuntimeError as exc:
  if 'message is not modified' not in str(exc):raise
  report.append({'channel':channel,'message_id':mid,'already_correct':True})
out=Path('work/news-delivery-repair');out.mkdir(parents=True,exist_ok=True)
(out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
