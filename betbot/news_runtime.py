"""Load CPU inference dependencies, including a running worker after a code update."""
def ensure():
 try:
  # A long-lived runner can pull new code while still using old dependencies.
  # Check before importing the native extension: it cannot be unloaded safely.
  from importlib.metadata import version
  if version("tokenizers") != "0.23.3":
   raise ImportError("Incompatible tokenizers")
  import onnxruntime,tokenizers,pymorphy3
  return
 except ImportError:
  import os,subprocess,sys
  if os.environ.get('GITHUB_ACTIONS')!='true':raise RuntimeError('Install project requirements before local model inference') from None
  subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--no-cache-dir','onnxruntime>=1.20,<2','tokenizers==0.23.3','pymorphy3>=2.0'],check=True,timeout=100)
