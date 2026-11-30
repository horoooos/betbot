"""Local multilingual sentence embeddings; no external inference endpoint."""
import tempfile
from pathlib import Path
import requests,numpy as np
REV='2c4055b12046f11709e9df2c122e59ffbdc2f900'
BASE='https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/'+REV+'/'
_model=None

def encode(texts):
 global _model
 if _model is None:
  from .news_runtime import ensure
  ensure()
  import onnxruntime as ort
  from tokenizers import Tokenizer
  root=Path(tempfile.gettempdir())/'aistavvit-embeddings'/REV;root.mkdir(parents=True,exist_ok=True)
  for name in ('tokenizer.json','onnx/model_quantized.onnx'):
   p=root/name
   if not p.exists():
    p.parent.mkdir(parents=True,exist_ok=True);r=requests.get(BASE+name,timeout=(15,100));r.raise_for_status();t=p.with_suffix('.tmp');t.write_bytes(r.content);t.replace(p)
  tokenizer=Tokenizer.from_file(str(root/'tokenizer.json'));tokenizer.enable_truncation(max_length=128);tokenizer.enable_padding(pad_id=tokenizer.token_to_id('[PAD]') or tokenizer.token_to_id('<pad>') or 0)
  opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
  model=ort.InferenceSession(str(root/'onnx/model_quantized.onnx'),opts,providers=['CPUExecutionProvider']);_model=model,tokenizer
 model,tokenizer=_model
 rows=tokenizer.encode_batch(texts);ids=np.array([v.ids for v in rows],dtype=np.int64);mask=np.array([v.attention_mask for v in rows],dtype=np.int64)
 feeds={v.name:ids if v.name=='input_ids' else np.zeros_like(ids) if v.name=='token_type_ids' else mask for v in model.get_inputs()}
 hidden=model.run(None,feeds)[0];vectors=(hidden*mask[:,:,None]).sum(1)/np.maximum(mask.sum(1,keepdims=True),1)
 vectors/=np.maximum(np.linalg.norm(vectors,axis=1,keepdims=True),1e-10)
 return vectors
