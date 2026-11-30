import io,unittest,os
from unittest.mock import patch,Mock
import pandas as pd
from PIL import Image
from betbot import newsroom as desk,news_photos as ph,photos,news,dzen

class NewsDeskTests(unittest.TestCase):
 def article(self):return {'title':'Спартак выиграл дерби со счётом 2:1','text':'⚽ Спартак победил соперника 2:1 и вышел в финал.\n\n🏆 Решающий гол команда забила во втором тайме.'}
 def sources(self):return [{'id':'S1','url':'https://example.test/a','title':'Спартак победил в дерби 2:1','text':'Спартак выиграл у соперника со счётом 2:1 и вышел в финал. Решающий гол был забит во втором тайме.'}]
 def approved(self):
  source=self.sources()[0]['text']
  return {'approved':True,'risks':[],'headline':[{'source':'S1','quote':source}], 'paragraphs':[{'index':i,'evidence':[{'source':'S1','quote':source}]} for i in range(2)]}
 def test_no_fabricated_evidence_or_numbers(self):
  self.assertTrue(desk.review(self.article(),self.sources(),lambda _: (self.approved(),True))['passed'])
  bad=self.approved();bad['paragraphs'][1]['evidence'][0]['quote']='Соперник проиграл со счётом 9:0.'
  self.assertFalse(desk.review(self.article(),self.sources(),lambda _: (bad,True))['passed'])
  altered={**self.article(),'text':self.article()['text'].replace('2:1','3:1')}
  self.assertEqual(desk.review(altered,self.sources(),lambda _: (self.approved(),True))['reason'],'paragraph_number_mismatch')
 def test_reviewer_unavailable_or_unapproved_fails_closed(self):
  for answer in (None,{'approved':False},{'approved':True,'risks':['conflict']}):
   self.assertFalse(desk.review(self.article(),self.sources(),lambda _: (answer,False))['passed'])
 def test_missing_paragraph_is_not_verified(self):
  answer=self.approved();answer['paragraphs'].pop()
  self.assertFalse(desk.review(self.article(),self.sources(),lambda _:(answer,True))['passed'])
 def test_duplicate_rephrasing_and_meaningful_score_update(self):
  text='Спартак победил Зенит и вышел в финал Кубка России со счётом 2:1'
  old=[{'title':text,'lead':text,'message_id':7}]
  self.assertEqual(desk.duplicate(text,text,old),7)
  self.assertIsNone(desk.duplicate(text.replace('2:1','3:1'),text.replace('2:1','3:1'),old))
 def test_research_uses_distinct_domain_and_same_event(self):
  now=pd.Timestamp('2026-12-01T10:00:00Z');item={'title':'Спартак победил Зенит в дерби Кубка России','link':'https://one.test/a','body':'A'*300,'when':now}
  clone={**item,'link':'https://one.test/other'};other={**item,'link':'https://two.test/a'};unrelated={**item,'title':'Синнер снялся с турнира','link':'https://three.test/a'}
  with patch.object(news,'_article',return_value=('B'*300,None)) as article:
   result=desk.research(item,[clone,other,unrelated],article)
  self.assertEqual(len(result),2);self.assertEqual(article.call_count,1)
 def test_licence_is_a_gate_not_a_score(self):
  base={'url':'https://a.test/p.jpg','source_url':'https://a.test/file','license_url':'https://creativecommons.org/licenses/by/4.0/','author':'Автор','license':'CC BY 4.0'}
  self.assertTrue(ph.licensed(base))
  for value in ('','CC BY-NC 4.0','CC BY-ND 4.0','All rights reserved'):self.assertFalse(ph.licensed({**base,'license':value}))
  self.assertFalse(ph.licensed({**base,'source_url':''}))
 def test_visual_duplicate_detects_changed_encoding_not_only_url(self):
  im=Image.new('RGB',(800,450),'white');im.paste('black',(0,0,400,450));a=io.BytesIO();b=io.BytesIO();im.save(a,'PNG');im.save(b,'JPEG',quality=95)
  value=ph.dhash(a.getvalue());self.assertTrue(ph.repeated(ph.dhash(b.getvalue()),[value]))
 def test_names_respects_disabled_single_surnames(self):
  self.assertNotIn('Случайный',photos.names('Случайный заголовок новости',singles=False))
  self.assertIn('Дмитрий Булыкин',photos.names('Дмитрий Булыкин разобрал эпизод',singles=False))
 def test_openrouter_request_never_routes_to_paid_provider(self):
  response=Mock(status_code=200);response.json.return_value={'choices':[{'message':{'content':'{"ok":true}'}}]}
  with patch.dict(os.environ,{'GROQ_KEY':'','OPENROUTER_KEY':'key'}),patch.object(news,'_models',return_value=['model:free']),patch.object(news.requests,'post',return_value=response) as post:
   answer,_=news._ask([])
  self.assertTrue(answer['ok']);self.assertEqual(post.call_args.kwargs['json']['provider']['max_price'],{'prompt':0,'completion':0})
 def test_dzen_long_news_preserves_continuation_without_buttons(self):
  state={};result={'message_id':42}
  with patch.dict(os.environ,{'TELEGRAM_TOKEN':'test'}),patch.object(dzen.telegram,'_call',return_value=result) as api:
   dzen.post_news(b'png','⚽ Новость\n\nПервый абзац.\n\n👇 Продолжение — в ответе\n\n#футбол',7,state=state,continuation='Последний абзац не теряется.')
  self.assertEqual(api.call_count,2);self.assertEqual(api.call_args.kwargs['reply_to_message_id'],42)
  self.assertIn('Последний абзац',api.call_args.kwargs['text']);self.assertNotIn('reply_markup',api.call_args.kwargs)
  self.assertEqual(state['dz_continuations'],{})
 def test_failed_mirror_continuation_is_retryable(self):
  state={'dz_continuations':{'7':{'message_id':42,'text':'Полный абзац.','tag':''}}}
  with patch.object(dzen.telegram,'_call',side_effect=RuntimeError()):dzen.flush_continuations(state)
  self.assertIn('7',state['dz_continuations'])
  with patch.object(dzen.telegram,'_call',return_value={}):dzen.flush_continuations(state)
  self.assertEqual(state['dz_continuations'],{})
