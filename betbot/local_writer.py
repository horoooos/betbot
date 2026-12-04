"""CPU Qwen reserve on a GitHub runner. Localhost only; no hosted inference API."""
import os,sys,time,json,hashlib,tarfile,subprocess,tempfile
from pathlib import Path
import requests
ROOT=Path(tempfile.gettempdir())/'aistavvit-local-writer-3b'
RUNTIME='https://github.com/ggml-org/llama.cpp/releases/download/b12868/llama-b12868-bin-ubuntu-x64.tar.gz'
RUNTIME_SHA='9b9c9b99fa5b68ee36da8eaac1e1d7ab1c5969e295fd579e3f7a0d8a1e1f9d59'
MODEL='https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/7dabda4d13d513e3e842b20f0d435c732f172cbe/qwen2.5-3b-instruct-q4_k_m.gguf'
MODEL_SHA='626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d'
URL='http://127.0.0.1:8788'

def enabled():return sys.platform.startswith('linux') and os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('NEWS_LOCAL_MODEL','1')=='1'

def download(url,path,sha):
 if path.exists():return
 path.parent.mkdir(parents=True,exist_ok=True);part=path.with_suffix('.part');digest=hashlib.sha256()
 try:
  with requests.get(url,stream=True,timeout=(15,90)) as response:
   response.raise_for_status()
   with part.open('wb') as out:
    for block in response.iter_content(1024*1024):digest.update(block);out.write(block)
  if digest.hexdigest()!=sha:raise ValueError('Local inference asset checksum mismatch')
  part.replace(path)
 except Exception:
  part.unlink(missing_ok=True);raise

def start():
 if not enabled():raise RuntimeError('Local writer runs only on GitHub Linux runners')
 marker=ROOT/'server.pid'
 try:
  pid=int(marker.read_text());os.kill(pid,0)
  r=requests.get(URL+'/health',timeout=2)
  if r.status_code==200:return
 except (OSError,ValueError,requests.RequestException):pass
 ROOT.mkdir(parents=True,exist_ok=True)
 archive=ROOT/'runtime.tar.gz';download(RUNTIME,archive,RUNTIME_SHA)
 binary=next((ROOT/'runtime').rglob('llama-server'),None) if (ROOT/'runtime').exists() else None
 if binary is None:
  with tarfile.open(archive) as tar:tar.extractall(ROOT/'runtime',filter='data')
  binary=next((ROOT/'runtime').rglob('llama-server'),None)
 if binary is None:raise RuntimeError('CPU runtime has no server binary')
 model=ROOT/'qwen.gguf';download(MODEL,model,MODEL_SHA)
 env={**os.environ,'LD_LIBRARY_PATH':str(binary.parent)+':'+os.environ.get('LD_LIBRARY_PATH','')}
 log=(ROOT/'runtime.log').open('ab')
 process=subprocess.Popen([str(binary),'-m',str(model),'--host','127.0.0.1','--port','8788','-c','8192','-t',str(min(4,os.cpu_count() or 2)),'-ngl','0','--parallel','1'],stdout=log,stderr=log,env=env)
 marker.write_text(str(process.pid))
 for _ in range(60):
  if process.poll() is not None:raise RuntimeError('CPU runtime stopped during initialization')
  try:
   if requests.get(URL+'/health',timeout=2).status_code==200:return
  except requests.RequestException:pass
  time.sleep(1)
 raise RuntimeError('CPU runtime did not become ready')

def review_schema(messages):
 if not messages or 'главный редактор' not in messages[0].get('content','').lower():return None
 try:request=json.loads(messages[-1]['content'])
 except (ValueError,TypeError,KeyError):return None
 if not isinstance(request.get('evidence'),list) or not isinstance(request.get('body'),list):return None
 ids=[r['id'] for r in request['evidence'] if isinstance(r,dict) and isinstance(r.get('id'),str)]
 indexes=[str(r['index']) for r in request['body'] if isinstance(r,dict) and isinstance(r.get('index'),int)]
 if not ids or not indexes:return None
 refs={'type':'array','items':{'type':'string','enum':ids}}
 properties={i:{'type':'object','properties':{'evidence':refs},'required':['evidence'],'additionalProperties':False} for i in indexes}
 return {'type':'object','properties':{'approved':{'type':'boolean'},'reason':{'type':'string'},
    'risks':{'type':'array','items':{'type':'string'}},'headline':refs,
    'paragraphs':{'type':'object','properties':properties,'required':indexes,'additionalProperties':False}},
    'required':['approved','reason','risks','headline','paragraphs'],'additionalProperties':False}


def draft_schema(messages):
 if not messages or 'полноценную спортивную новость' not in messages[0].get('content',''):return None
 return {'anyOf':[
  {'type':'object','properties':{'ready':{'enum':[False]}},'required':['ready'],'additionalProperties':False},
  {'type':'object','properties':{'ready':{'enum':[True]},
   'sport':{'type':'string','enum':['football','hockey','basketball','tennis','esports','other']},
   'title':{'type':'string','minLength':15,'maxLength':100},
   'paragraphs':{'type':'array','minItems':4,'maxItems':6,'items':{'type':'string','minLength':150,'maxLength':450}},
   'emoji':{'type':'string','enum':['⚽','🏒','🏀','🎾','🎮']}},
   'required':['ready','sport','title','paragraphs','emoji'],'additionalProperties':False}
 ]}


def complete(messages,timeout=180):
 start()
 review=review_schema(messages)
 schema=review or draft_schema(messages)
 fmt={'type':'json_schema','json_schema':{'name':'editorial_review','strict':True,'schema':schema}} if schema else {'type':'json_object'}
 if review:
  messages=[dict(m) for m in messages]
  messages[0]['content']+=' Ответ paragraphs — объект с ключами номеров абзацев, например {"0":{"evidence":["S1.1"]}}. Для каждого абзаца выбери все подтверждающие фрагменты. headline — только номера фрагментов, не цитаты.'
 r=requests.post(URL+'/v1/chat/completions',json={'messages':messages,'temperature':.25,'max_tokens':1800,'response_format':fmt},timeout=timeout)
 r.raise_for_status();payload=r.json();raw=payload['choices'][0]['message']['content']
 answer=json.loads(raw[raw.index('{'):raw.rindex('}')+1],strict=False)
 if schema and isinstance(answer.get('paragraphs'),dict):
  answer['paragraphs']=[{'index':int(i),'evidence':row.get('evidence',[])} for i,row in answer['paragraphs'].items()]
 return answer,payload.get('usage',{})
