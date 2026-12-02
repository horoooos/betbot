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
  self.assertEqual(api.call_count,1);self.assertNotIn('reply_to_message_id',api.call_args.kwargs)
  self.assertIn('Последний абзац',api.call_args.kwargs['caption']);self.assertNotIn('reply_markup',api.call_args.kwargs)
  self.assertFalse(state.get('dz_continuations'))
 def test_legacy_continuations_are_retained_without_new_reply_posts(self):
  state={'dz_continuations':{'7':{'message_id':42,'text':'Полный абзац.','tag':''}}}
  with patch.object(dzen.telegram,'_call') as api:dzen.flush_continuations(state)
  api.assert_not_called();self.assertIn('7',state['dz_legacy_continuations'])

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
  with patch.object(desk,'copyedit',side_effect=lambda d,a:d),patch.object(desk,'review',side_effect=[{'passed':False,'review':{'reason':'Имя неверно'}},{'passed':True,'reason':'ready'}]),patch.object(news,'_rewrite',return_value=draft) as rewrite:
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

class NewsPublicationIntegrationTests(unittest.TestCase):
 def exercise(self,photo=True,approved=True):
  from image_fixture import JPEG
  now=pd.Timestamp('2026-12-01T10:00:00+03:00')
  item={'id':'fresh-one','title':'Дмитрий Булыкин рассказал о матче','desc':'Данные о матче.','when':now.tz_convert('UTC'),'link':'https://example.test/a','photo':None}
  draft={'sport':'football','title':'Булыкин оценил игру команды в матче','text':'⚽ Команда сыграла вничью в прошедшем матче.\n\nТренер поделился мнением о действиях футболистов.','emoji':'⚽'}
  picture={'bytes':JPEG,'url':'https://upload.wikimedia.org/p.jpg','source_url':'https://commons.wikimedia.org/wiki/File:p.jpg','license_url':'https://creativecommons.org/licenses/by/4.0/','author':'Автор','license':'CC BY 4.0','hash':'0123456789abcdef'} if photo else None
  state={}
  with patch.object(news,'_items',return_value=[item]),patch.object(news,'_article',return_value=('Подробный материал о матче и его участниках. '*20,None)),patch.object(desk,'history',return_value=[]),patch.object(desk,'prepare',return_value=(draft,{'passed':approved,'reason':'ready' if approved else 'unsupported_name'})),patch.object(desk,'semantic_check',return_value={'duplicate':False,'embedding':[1.,0.]}),patch.object(ph,'find',return_value=picture),patch('betbot.news_visual.make',return_value=None),patch.object(news.card,'news_card',return_value=JPEG),patch.object(news.telegram,'send_photo',return_value=77) as send,patch('betbot.promotion.attach_news_links'),patch.object(dzen,'post_news') as mirror:
   news.run(state,now,'АИ СТАВИТ')
  return state,send,mirror
 def test_all_gates_pass_then_photo_and_full_mirror_delivery_are_recorded(self):
  state,send,mirror=self.exercise()
  send.assert_called_once();mirror.assert_called_once()
  self.assertEqual(state['newsroom']['published'][0]['message_id'],77)
  self.assertIn('fresh-one',state['news_seen']);self.assertIn('0123456789abcdef',state['newsroom']['image_hashes'])
 def test_no_picture_means_no_publication_and_retry_without_losing_article(self):
  state,send,mirror=self.exercise(photo=False)
  send.assert_not_called();mirror.assert_not_called()
  self.assertNotIn('fresh-one',state['news_seen']);self.assertTrue(state['newsroom']['deferred'])
 def test_failed_fact_check_cannot_be_overridden_by_good_image(self):
  state,send,mirror=self.exercise(approved=False)
  send.assert_not_called();mirror.assert_not_called()
  self.assertEqual(state['newsroom']['checks'][0]['status'],'unsupported_name')

class CaptionRightsTests(unittest.TestCase):
 def test_mirror_moves_licence_onto_image_and_sends_one_complete_caption(self):
  from image_fixture import JPEG
  attribution='Фото: Автор · CC BY 4.0\nhttps://commons.wikimedia.org/wiki/File:a.jpg\nhttps://creativecommons.org/licenses/by/4.0/'
  caption='⚽ <b>Команда выиграла матч</b>\n\n'+('Завершённое предложение о матче. '*18)+'\n\n#футбол'
  with patch.dict(os.environ,{'TELEGRAM_TOKEN':'test'}),patch.object(dzen.telegram,'_call',return_value={'message_id':9}) as api:
   dzen.post_news(JPEG,caption,77,state={},continuation='Последний абзац.',attribution=attribution)
  self.assertEqual(api.call_count,1)
  photo=api.call_args.kwargs['caption'];self.assertNotIn('Фото:',photo);self.assertNotIn('creativecommons',dzen.unescape(__import__('re').sub(r'<[^>]+>','',photo)))
  self.assertIn('Последний абзац.',photo);self.assertNotIn('reply_markup',api.call_args.kwargs)
  self.assertEqual(api.call_args.kwargs['files']['photo'][1],JPEG)
  self.assertIn('© Автор',photo)
 def test_language_editor_cannot_invent_new_numbers(self):
  draft={'title':'Команда победила в матче','text':'Команда выиграла со счётом 2:1. Затем футболисты поблагодарили зрителей на трибунах и отправились отдыхать.'}
  answer={'ready':True,'title':draft['title'],'text':draft['text'].replace('2:1','4:0')}
  self.assertIsNone(desk.copyedit(draft,lambda _: (answer,True)))


class HouseStyleTests(unittest.TestCase):
 def test_copy_editor_cannot_remove_the_channel_paragraph_style(self):
  out=desk.decorate('Матч завершился ничьей.\n\nКоманда занимает третье место в таблице.\n\nПо словам тренера, следующий матч важен.','football')
  self.assertTrue(out.startswith('⚽'));self.assertIn('\n\n📊 ',out);self.assertIn('\n\n💬 ',out)
  self.assertEqual(desk.decorate(out,'football'),out)


class SportsTermsTests(unittest.TestCase):
 def test_no_headless_draw_in_published_russian(self):
  from betbot.editorial import clean
  self.assertEqual(clean('Матч закончился безголовой ничьей 0:0.'),'Матч закончился безголевой ничьей 0:0.')
  self.assertEqual(clean('Безголовая ничья.'),'Безголевая ничья.')
  self.assertEqual(clean('Описание безголовой куклы.'),'Описание безголовой куклы.')


class InfographicLayoutTests(unittest.TestCase):
 def test_long_title_and_facts_wrap_inside_image_with_patched_pillow(self):
  from betbot.news_visual import make
  article={'title':'Защитник команды рассказал о спорном эпизоде в концовке матча и объяснил свою позицию',
           'text':'Защитник команды заявил, что не совершил нарушения в концовке матча 16-го тура чемпионата, который закончился безголевой ничьей 0:0.\n\nКоманда после матча удерживает 31 очко и занимает третье место в турнирной таблице чемпионата страны.'}
  result=make(article);im=Image.open(io.BytesIO(result['bytes'])).convert('RGB')
  white=lambda pixel:min(pixel)>200
  self.assertTrue(any(white(p) for p in im.crop((50,140,1230,230)).getdata()),'Title has no second line')
  self.assertFalse(any(white(p) for p in im.crop((1240,90,1280,630)).getdata()),'Text runs off the right edge')
