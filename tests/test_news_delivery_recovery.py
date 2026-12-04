import unittest,os,io
from unittest.mock import patch
import pandas as pd
from PIL import Image
from betbot import news,newsroom,news_photos as ph

class RotationTests(unittest.TestCase):
 def test_rejected_sport_does_not_starve_next_sport_on_next_pass(self):
  now=pd.Timestamp('2026-12-04T12:00:00Z');state={};attempts=[]
  def items(sport,deadline=None):
   return [{'id':sport+'-one','title':'Новая подробная новость о команде','desc':'Подробности события. '*20,'when':now,'link':'https://example.org/'+sport,'photo':None}]
  def reject(item,sources,rewrite,ask):
   attempts.append(item['id']);return None,{'passed':False,'reason':'no_valid_draft'}
  with patch.dict(os.environ,{'TELEGRAM_TOKEN':'test'}),patch.object(news,'ORDER',['esports','football']),patch.object(news,'MAX_TRIES',1),patch.object(news,'_items',side_effect=items),patch.object(news,'_article',return_value=('Подробности события и позиции участников. '*25,None)),patch.object(newsroom,'history',return_value=[]),patch.object(newsroom,'prepare',side_effect=reject):
   news.run(state,now,'АИ СТАВИТ');self.assertEqual(state['news_i'],1)
   state.pop('news_next',None);news.run(state,now,'АИ СТАВИТ')
  self.assertEqual(attempts,['esports-one','football-one'])

class PhotoPoolTests(unittest.TestCase):
 def photo(self,name='soccer ball',licence='CC0'):
  return {'url':'https://upload.wikimedia.org/'+name+'.jpg','source_url':'https://commons.wikimedia.org/wiki/File:'+name+'.jpg','license_url':'https://creativecommons.org/publicdomain/zero/1.0/','license':licence,'author':'A','title':name,'description':name,'identity_id':'Q1','identity_sport':'football','primary_portrait':True,'identity_kind':'person'}
 def jpeg(self):
  f=io.BytesIO();Image.new('RGB',(600,400),(30,100,40)).save(f,'JPEG');return f.getvalue()
 def test_licensed_candidate_after_first_six_is_not_lost(self):
  rows=[self.photo('old'+str(i),'CC BY 4.0') for i in range(8)]+[self.photo('valid subject')]
  with patch.object(ph.photos,'names',return_value=['Subject']),patch.object(ph.photos,'_wikidata',return_value=(rows,'Subject')),patch.object(ph,'download',return_value=self.jpeg()),patch('betbot.photo_clip.verify',return_value={'passed':True}):
   result=ph.find('Subject','Новость','football',{})
  self.assertIn('valid subject',result['url'])
 def test_neutral_equipment_fallback_is_a_real_licensed_photo(self):
  with patch.object(ph.photos,'names',return_value=['Unknown athlete']),patch.object(ph.photos,'_wikidata',return_value=([],'')),patch('betbot.news_entities.clubs',return_value=[]),patch.object(ph.photos,'_commons_search',return_value=[self.photo()]),patch.object(ph,'download',return_value=self.jpeg()),patch('betbot.photo_clip.verify',return_value={'passed':True}):
   result=ph.find('Unknown athlete','Новость','football',{})
  self.assertEqual(result['role'],'neutral_sport_equipment');self.assertEqual(result['query'],'soccer ball');self.assertFalse(result.get('owned'))
 def test_equipment_pool_rejects_other_people_and_required_credit(self):
  rows=[self.photo('soccer ball player portrait'),self.photo('Boy Kicking Soccer Ball at Adirondack Camp in NY'),self.photo('soccer ball','CC BY 4.0'),self.photo('soccer ball')]
  with patch.object(ph.photos,'_commons_search',return_value=rows):pool=next(ph.equipment_pools('football'))
  self.assertEqual([p['title'] for p in pool],['soccer ball'])

class EquipmentSubjectTests(unittest.TestCase):
 photo=PhotoPoolTests.photo
 def test_table_tennis_and_description_only_matches_are_not_tennis_equipment(self):
  rows=[self.photo('table tennis balls'),self.photo('tennis balls'),{**self.photo('Garriott Juggling'),'description':'tennis balls'}]
  with patch.object(ph.photos,'_commons_search',return_value=rows):pool=next(ph.equipment_pools('tennis'))
  self.assertEqual([p['title'] for p in pool],['tennis balls'])

class EvidenceFeedbackTests(unittest.TestCase):
 def test_wrong_number_anchor_reports_missing_number_and_paragraph(self):
  source={'id':'S1','title':'Матч команды завершился победой','text':'Команда выиграла важный матч. Итоговый счёт встречи составил 2:1.'}
  draft={'title':source['title'],'text':'Команда завершила встречу победой со счётом 2:1.'}
  answer={'approved':True,'risks':[],'headline':['S1.0'],'paragraphs':[{'index':0,'evidence':['S1.1']}]}
  result=newsroom.review(draft,[source],lambda _: (answer,True))
  self.assertEqual(result['reason'],'paragraph_number_mismatch');self.assertIn('2:1',result['review']['reason']);self.assertIn('index',result['review']['reason'])


class RichCpuWriterTests(unittest.TestCase):
 def test_reserve_schema_requires_a_full_body_or_explicit_rejection(self):
  from betbot.local_writer import draft_schema
  schema=draft_schema([{'role':'system','content':news.PROMPT}])
  self.assertEqual(schema['anyOf'][0]['properties']['ready']['enum'],[False])
  body=schema['anyOf'][1]['properties']['paragraphs']
  self.assertEqual(body['minItems'],4);self.assertGreaterEqual(body['items']['minLength']*body['minItems'],550)
 def test_copy_editor_cannot_merge_all_paragraphs_into_one_block(self):
  parts=['Команда сообщила о решении руководства после обсуждения итогов выступления и условий подготовки к следующему сезону.',
   'Тренер рассказал о работе молодых футболистов на занятиях и назвал главные задачи на время подготовки.',
   'Игроки проведут восстановительные занятия на своей базе после сложной игры и затем вернутся к общей программе тренировок.',
   'Следующая встреча пройдёт на домашнем стадионе, где команда продолжит борьбу за выход в следующий этап соревнований.']
  parts=[p+' '+p for p in parts];draft={'title':'Команда сообщила о планах на следующий матч','text':'\n\n'.join(parts),'sport':'football'}
  answer={'ready':True,'title':draft['title'],'text':' '.join(parts)}
  result=newsroom.copyedit(draft,lambda _: (answer,True))
  self.assertGreaterEqual(len(result['text'].split('\n\n')),4)


class PublishedNewsRegressionTests(unittest.TestCase):
 def test_model_emoji_cannot_override_the_actual_sport(self):
  from test_newsroom import NewsPublicationIntegrationTests
  _,send,_=NewsPublicationIntegrationTests().exercise(emoji='🎮')
  self.assertTrue(send.call_args.args[1].startswith('⚽'))
 def test_previous_record_is_not_presented_as_current_after_second_win(self):
  draft={'title':'Команда одержала вторую победу','text':'Команда одержала вторую победу.\n\nТаким образом, команда пока имеет одну победу и одно поражение.'}
  result=newsroom.review(draft,[],lambda _: self.fail('Contradiction must be detected before the model call'))
  self.assertEqual(result['reason'],'temporal_record_conflict')
 def test_report_link_boilerplate_does_not_pad_news(self):
  from betbot.editorial import clean
  text='Команда победила и продолжит выступление на турнире.\n\n📌 Подробные результаты доступны в репортаже на официальном сайте турнира.'
  self.assertEqual(clean(text),'Команда победила и продолжит выступление на турнире.')
