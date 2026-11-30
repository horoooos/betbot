"""CPU Qwen reserve on a GitHub runner. Localhost only; no hosted inference API."""
import os,sys,time,json,hashlib,tarfile,subprocess,tempfile
from pathlib import Path
import requests
ROOT=Path(tempfile.gettempdir())/'aistavvit-local-writer'
RUNTIME='https://github.com/ggml-org/llama.cpp/releases/download/b12868/llama-b12868-bin-ubuntu-x64.tar.gz'
RUNTIME_SHA='9b9c9b99fa5b68ee36da8eaac1e1d7ab1c5969e295fd579e3f7a0d8a1e1f9d59'
MODEL='https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf'
MODEL_SHA='6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e'
URL='http://127.0.0.1:8787'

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
 process=subprocess.Popen([str(binary),'-m',str(model),'--host','127.0.0.1','--port','8787','-c','8192','-t','2','-ngl','0','--parallel','1'],stdout=log,stderr=log,env=env)
 marker.write_text(str(process.pid))
 for _ in range(60):
  if process.poll() is not None:raise RuntimeError('CPU runtime stopped during initialization')
  try:
   if requests.get(URL+'/health',timeout=2).status_code==200:return
  except requests.RequestException:pass
  time.sleep(1)
 raise RuntimeError('CPU runtime did not become ready')

def complete(messages,timeout=150):
 start()
 r=requests.post(URL+'/v1/chat/completions',json={'messages':messages,'temperature':.25,'max_tokens':1800,'response_format':{'type':'json_object'}},timeout=timeout)
 r.raise_for_status();payload=r.json();raw=payload['choices'][0]['message']['content']
 return json.loads(raw[raw.index('{'):raw.rindex('}')+1],strict=False),payload.get('usage',{})
