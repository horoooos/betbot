"""CPU-only CLIP ONNX checks. No hosted inference or paid API."""
import io,json,os,tempfile
from pathlib import Path
import requests,numpy as np
from PIL import Image,ImageOps
REV='6b7c523703ae26e39be4b03774966f8571c7f523'
BASE='https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/'+REV+'/'
CACHE=Path(tempfile.gettempdir())/'aistavvit-clip'/REV
_models=None

def asset(name):
 p=CACHE/name
 if not p.exists():
  p.parent.mkdir(parents=True,exist_ok=True)
  r=requests.get(BASE+name,timeout=(15,100));r.raise_for_status()
  temp=p.with_suffix('.tmp');temp.write_bytes(r.content);temp.replace(p)
 return p

def load():
 global _models
 if _models is not None:return _models
 from .news_runtime import ensure
 ensure()
 import onnxruntime as ort
 from tokenizers import Tokenizer
 opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
 vision=ort.InferenceSession(str(asset('onnx/vision_model_quantized.onnx')),opts,providers=['CPUExecutionProvider'])
 text=ort.InferenceSession(str(asset('onnx/text_model_quantized.onnx')),opts,providers=['CPUExecutionProvider'])
 tokenizer=Tokenizer.from_file(str(asset('tokenizer.json')));tokenizer.enable_truncation(max_length=77);tokenizer.enable_padding(length=77,pad_id=49407,pad_token='<|endoftext|>')
 config=json.loads(asset('preprocessor_config.json').read_text())
 _models=vision,text,tokenizer,config
 return _models

def verify(data,entity,sport,role=""):
 try:
  vision,text,tokenizer,cfg=load()
  labels=[f'a photograph of {entity}',f'a {dict(football="soccer",hockey="ice hockey").get(sport,sport)} sports photograph',
          'a screenshot with text or an advertisement','a cartoon illustration','a landscape without people']
  if role in ('club_venue_illustration','archive_club_illustration','neutral_sport_equipment'):
   labels.append('a close-up portrait of a single person')
  if role=='neutral_sport_equipment':
   labels.extend(['a person posing with sports equipment','a group of people playing sports','a table tennis or ping pong ball','a juggler','a child kicking a soccer ball','a person holding a ball'])
  if role=='source_article_photo':
   labels.extend(['an empty stadium without players','a ball or sports equipment without people'])
  encoded=tokenizer.encode_batch(labels)
  ids=np.array([v.ids for v in encoded],dtype=np.int64);mask=np.array([v.attention_mask for v in encoded],dtype=np.int64)
  feeds={v.name:ids if v.name=='input_ids' else mask for v in text.get_inputs()}
  vectors=text.run(None,feeds)[0]
  im=ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert('RGB');w,h=im.size
  scale=224/min(w,h);im=im.resize((round(w*scale),round(h*scale)),Image.Resampling.BICUBIC)
  left=(im.width-224)//2;top=(im.height-224)//2;im=im.crop((left,top,left+224,top+224))
  pixels=np.asarray(im,dtype=np.float32)/255
  pixels=(pixels-np.array(cfg['image_mean']))/np.array(cfg['image_std'])
  embedding=vision.run(None,{'pixel_values':pixels.transpose(2,0,1)[None].astype(np.float32)})[0]
  embedding=embedding/np.linalg.norm(embedding,axis=-1,keepdims=True)
  vectors=vectors/np.linalg.norm(vectors,axis=-1,keepdims=True)
  scores=(embedding@vectors.T)[0];positive=float(scores[0] if role=='neutral_sport_equipment' else max(scores[:2]));negative=float(max(scores[2:]))
  # This is a conservative topic filter, not face recognition or a calibrated truth probability.
  margin=.035 if role in ('club_venue_illustration','archive_club_illustration','neutral_sport_equipment') else 0
  return {'passed':positive>=.18 and positive-negative>margin,'subject_similarity':round(float(scores[0]),4),'sport_similarity':round(float(scores[1]),4),'negative_similarity':round(negative,4),'model_revision':REV}
 except Exception as exc:return {'passed':False,'status':'unavailable','error':type(exc).__name__}
