"""Original infographic composed only from already checked article facts."""
import io,re,hashlib
from PIL import Image,ImageDraw
from . import card

def make(news):
 facts=[]
 for paragraph in news['text'].split('\n\n'):
  for sentence in re.split(r'(?<=[.!?…])\s+',paragraph):
   value=card.safe(sentence)
   if re.search(r'\d',value) and 25<=len(value)<=175:facts.append(value)
 if len(facts)<2:return None
 im=Image.new('RGB',(1280,720));d=ImageDraw.Draw(im)
 for y in range(720):
  t=y/719;d.line((0,y,1280,y),fill=(int(9+10*t),int(15+12*t),int(35+25*t)))
 for x in range(-400,1800,100):d.line((x,720,x+500,0),fill=(28,38,70),width=2)
 d.rounded_rectangle((40,32,260,73),radius=15,fill='#ffcb22');d.text((58,40),'ЦИФРЫ МАТЕРИАЛА',font=card.font(17),fill='#10172a')
 def wrap(text,size,width):
  f=card.font(size);lines=[];current=''
  for word in text.split():
   if f.getlength((current+' '+word).strip())>width and current:lines.append(current);current=word
   else:current=(current+' '+word).strip()
  if current:lines.append(current)
  return lines
 title=card.safe(news['title']);size=36
 while len(wrap(title,size,1160))>3 and size>25:size-=1
 for line_no,line in enumerate(wrap(title,size,1160)):
  d.text((56,95+line_no*(size+8)),line,font=card.font(size),fill='white')
 y=265
 for i,fact in enumerate(facts[:2],1):
  d.rounded_rectangle((48,y,1232,y+156),radius=22,fill='#182444',outline='#34496f',width=2)
  d.ellipse((70,y+40,136,y+106),fill='#ffcb22');d.text((91,y+53),str(i),font=card.font(28),fill='#11172a')
  for line_no,line in enumerate(wrap(fact,27,1020)):
   d.text((163,y+28+line_no*36),line,font=card.font(27),fill='white')
  y+=176
 d.text((53,675),'АИ СТАВИТ · собственная инфографика по фактам материала',font=card.font(20),fill='#a8b8d7')
 out=io.BytesIO();im.save(out,'PNG');data=out.getvalue()
 return {'bytes':data,'hash':hashlib.sha256(data).hexdigest()[:16],'owned':True,'role':'original_fact_infographic','author':'АИ СТАВИТ','license':'original','url':'','facts':facts[:2]}
