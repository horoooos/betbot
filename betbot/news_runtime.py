"""Load CPU inference dependencies, including a running worker after a code update."""
def ensure():
 try:
  import onnxruntime,tokenizers,pymorphy3
  return
 except ImportError:
  import os,subprocess,sys
  if os.environ.get('GITHUB_ACTIONS')!='true':raise RuntimeError('Install project requirements before local model inference') from None
  subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','onnxruntime>=1.20,<2','tokenizers>=0.21,<1','pymorphy3>=2.0'],check=True,timeout=100)
