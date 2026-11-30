"""Actual keyless inference on GitHub; never publishes a post."""
import sys,os,time,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from betbot import local_writer,news
out=Path('work/newsroom-proof');out.mkdir(parents=True,exist_ok=True)
assert not os.environ.get('GROQ_KEY') and not os.environ.get('OPENROUTER_KEY'),'Keyless proof must not have provider keys'
start=time.monotonic();local_writer.start();setup=time.monotonic()-start
news._EDITORIAL_DEADLINE=time.monotonic()+180
messages=[{'role':'system','content':'Ответь только JSON на русском языке. Перескажи факт двумя короткими предложениями, сохрани счёт, команды и смысл. Не добавляй имён, цифр или причин. Формат {"title":"...","text":"..."}.'},{'role':'user','content':'Вымышленный пример для проверки программы: Север победил Юг со счётом 2:1. Победный гол забит во втором тайме. Это тест программы; публиковать его нельзя.'}]
answer,strong=news._ask(messages)
report={'setup_seconds':round(setup,1),'elapsed_seconds':round(time.monotonic()-start,1),'response':answer,'events':news._AI_EVENTS,'external_api_keys':False}
(out/'local-cpu.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
assert answer and '2:1' in answer.get('text','')+answer.get('title',''),report
assert any(e['provider']=='local_cpu' and e['status']==200 for e in news._AI_EVENTS),report
print(json.dumps(report,ensure_ascii=False))
