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

class EditorialRegressionTests(unittest.TestCase):
 def test_no_invented_first_names_inflation(self):
  source='Камил Гаджиев обсудил возможный бой Дзюбы и Смолова, а также поединок Мостового и Слуцкого.'
  self.assertFalse(desk.names_supported('Камил Гаджиев сравнил бой Игоря Мостового и Андрея Слуцкого.',source))
  self.assertTrue(desk.names_supported('Слова Камила Гаджиева о бое Дзюбы и Смолова.',source))
 def test_article_container_does_not_absorb_other_news(self):
  page='<html><div class="se-material-page__content"><p>Камил Гаджиев рассказал о возможном бое Артёма Дзюбы и Фёдора Смолова. Стороны ещё не договорились о поединке.</p></div><article><p>Другая новость: Константин Кондратов обсуждает переход тренера Кириченко в клуб и зарплату футболистов.</p></article></html>'
  with patch.object(news.requests,'get',return_value=Mock(text=page)):
   text,_=news._article({'link':'https://example.test/a'})
  self.assertIn('Гаджиев',text);self.assertNotIn('Кондратов',text);self.assertNotIn('Другая новость',text)
 def test_article_fails_closed_when_only_recommendations_exist(self):
  with patch.object(news.requests,'get',return_value=Mock(text='<article class="se-material--type-text"><p>'+('Рекомендуем другую новость. '*20)+'</p></article>')):
   self.assertEqual(news._article({'link':'https://example.test/a'})[0],'')
 def test_one_editorial_revision_then_stop(self):
  item={'title':'Исходник'};draft={'title':'Черновик','text':'Абзац'}
  with patch.object(desk,'review',side_effect=[{'passed':False,'review':{'reason':'Имя неверно'}},{'passed':True,'reason':'ready'}]),patch.object(news,'_rewrite',return_value=draft) as rewrite:
   result,quality=desk.prepare(item,[],rewrite,lambda _:None)
  self.assertTrue(quality['passed']);self.assertTrue(quality['revised']);self.assertEqual(rewrite.call_count,2)
  self.assertEqual(rewrite.call_args.args[0]['editorial_feedback'],'Имя неверно')
 def test_infographic_requires_actual_numerical_facts(self):
  from betbot.news_visual import make
  self.assertIsNone(make({'title':'Мнение о матче','text':'Тренер поделился мнением о своей команде.'}))
  result=make({'title':'Матч завершился победой хозяев','text':'Команда победила со счётом 2:1 в финальном матче турнира.\n\nРешающий гол был забит на 78-й минуте встречи.'})
  self.assertTrue(result['owned']);self.assertTrue(result['bytes'])
 def test_transient_failure_defers_article_without_permanent_loss(self):
  state={};item={'id':'one'};now=pd.Timestamp('2026-12-01T10:00:00Z')
  desk.defer(state,item,now,10);self.assertTrue(desk.deferred(state,item,now))
  self.assertFalse(desk.deferred(state,item,now+pd.Timedelta(minutes=11)))
