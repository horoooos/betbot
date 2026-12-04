import unittest
from unittest.mock import patch
import pandas as pd
from betbot import newsroom, photos, news_photos, dzen
from betbot.news_checks import quantities_supported, money_relations, topic_limited


class QuantitativeMeaningTests(unittest.TestCase):
    source='Клуб готов заплатить 25 миллионов евро, еще 5 предусмотрены в виде бонусов. Также включены 20 процентов от перепродажи.'
    def test_extra_bonus_is_not_included_in_base_price(self):
        self.assertFalse(quantities_supported('Клуб заплатит 25 млн евро, включая 5 млн евро бонусов.',self.source))
        self.assertTrue(quantities_supported('Предложение: 25 млн евро плюс 5 млн евро бонусами.',self.source))
    def test_maximum_is_not_a_fixed_price_or_minimum(self):
        self.assertFalse(quantities_supported('Цена составит 25 млн евро.','Цена составит до 25 млн евро.'))
        self.assertFalse(quantities_supported('Цена от 25 млн евро.','Цена до 25 млн евро.'))
        self.assertTrue(quantities_supported('Цена до 25 млн евро.','Клуб готов заплатить до 25 миллионов евро.'))
    def test_currency_changes_are_not_accepted(self):
        self.assertFalse(quantities_supported('Цена 25 млн долларов.','Цена 25 млн евро.'))
    def test_reviewer_approval_cannot_override_relation_error(self):
        draft={'title':'Клуб предложил условия трансфера игрока','text':'Клуб готов заплатить 25 млн евро, включая 5 млн евро бонусов.'}
        proof=[{'source':'S1','quote':self.source}]
        answer={'approved':True,'risks':[],'headline':proof,'paragraphs':[{'index':0,'evidence':proof}]}
        result=newsroom.review(draft,[{'id':'S1','title':'Трансфер игрока','text':self.source}],lambda _: (answer,True))
        self.assertEqual(result['reason'],'quantity_relation_mismatch')


class PhotoIdentityTests(unittest.TestCase):
    def test_sport_identity_rejects_another_profession_and_sport(self):
        self.assertFalse(photos.sport_identity('российский спортивный комментатор, фигурное катание','football'))
        self.assertTrue(photos.sport_identity('Russian association football player and coach','football'))
    def test_ambiguous_search_result_never_reaches_download_or_clip(self):
        with patch.object(photos,'names',return_value=['Александр Гришин']),patch.object(photos,'_wikidata',return_value=([],'')),patch.object(news_photos,'openverse') as broad,patch.object(news_photos,'download') as get,patch.object(news_photos,'equipment_pools',return_value=[]):
            self.assertIsNone(news_photos.find('Александр Гришин','бывший футболист','football',{}))
        broad.assert_not_called();get.assert_not_called()
    def test_conflicting_image_description_rejected_even_with_identity_id(self):
        photo={'identity_id':'Q1','identity_sport':'football','description':'Татьяна Тарасова и комментатор. Фигурное катание.'}
        with patch.object(photos,'names',return_value=['Александр Гришин']),patch.object(photos,'_wikidata',return_value=([photo],'Alexandr Grishin')),patch.object(news_photos,'download') as get,patch.object(news_photos,'equipment_pools',return_value=[]):
            self.assertIsNone(news_photos.find('Александр Гришин','','football',{}))
        get.assert_not_called()
    def test_wikidata_skips_first_same_name_commentator_and_uses_footballer(self):
        def entity(description):
            return {'descriptions':{'ru':{'value':description}},'labels':{'ru':{'value':'Александр Гришин'},'en':{'value':'Aleksandr Grishin'}}}
        answers=[{'search':[{'id':'Qwrong'},{'id':'Qright'}]}, {'entities':{'Qwrong':entity('российский спортивный комментатор'),'Qright':entity('российский футболист и тренер')}}]
        with patch.object(photos,'_get',side_effect=answers),patch.object(photos,'_commons_files',return_value=['portrait.jpg']),patch.object(photos,'_commons_info',return_value=[{'url':'https://example.test/a.jpg'}]):
            result,_=photos._wikidata('Александр Гришин','football')
        self.assertEqual(result[0]['identity_id'],'Qright')


class EditorialPresentationTests(unittest.TestCase):
    def test_club_and_surname_are_not_glued_together(self):
        tags=dzen.hashtags('⚽ Гендиректор «Факела» подтвердил интерес к тренеру «Ростова» Кириченко\n#футбол','новость')
        for value in ('#Факел','#Ростов','#Кириченко'):self.assertIn(value,tags)
        for value in ('#Гендиректор','#Факела','#РостоваКириченко'):self.assertNotIn(value,tags.split())
    def test_inflected_club_name_normalized(self):
        self.assertIn('#Спартак',dzen.hashtags('⚽ Булыкин высказался о матче со «Спартаком»','новость').split())
    def test_repeated_pins_become_contextual_and_decoration_is_idempotent(self):
        text='Первый абзац.\n\n📌 Клуб может предложить контракт.\n\n📌 За трансфер предусмотрены бонусы.\n\n📌 Игрок забил 3 гола и отдал 2 передачи.'
        result=newsroom.decorate(text,'football')
        self.assertIn('\n\n📝 ',result)
        self.assertEqual(result,newsroom.decorate(result,'football'))


class TopicDiversityTests(unittest.TestCase):
    now=pd.Timestamp('2026-12-01T10:00:00Z')
    def history(self):return [{'title':'Булыкин оценил матч «Факела» со «Спартаком»','lead':'Команды сыграли 0:0.','at':'2026-12-01T08:30:00Z'}, {'title':'Клейтон об игре «Факела» против «Спартака»','lead':'Итог 0:0.','at':'2026-12-01T09:00:00Z'}]
    def test_third_view_of_same_fixture_waits_but_other_fixture_does_not(self):
        self.assertTrue(topic_limited('Кондратов оценил матч «Факел» — «Спартак»','Игра закончилась 0:0.',self.history(),self.now))
        self.assertFalse(topic_limited('«ЦСКА» сыграл с «Зенитом»','Матч завершился 2:1.',self.history(),self.now))
    def test_real_result_update_and_major_news_remain_eligible(self):
        self.assertFalse(topic_limited('«Факел» обыграл «Спартак» 1:0','Новый результат.',self.history(),self.now))
        self.assertFalse(topic_limited('«Факел» подписал контракт с игроком «Спартака»','Новый переход.',self.history(),self.now))
    def test_old_coverage_does_not_permanently_block_topic(self):
        self.assertFalse(topic_limited('«Факел» — «Спартак»','Комментарии.',self.history(),self.now+pd.Timedelta(hours=5)))


class PublishedCorrectionTests(unittest.TestCase):
    def test_stale_channel_cache_cannot_restore_wrong_news_on_site(self):
        from betbot import pages
        store={10489:{'id':10489,'html':'⚽ Старый заголовок\n\n25 млн включая бонусы.\n\n#футбол',
                      'photo':'https://example.test/wrong.jpg','t':'2026-11-30T22:25:10Z','reply':None}}
        result=pages._news(store)[0]
        self.assertIn('плюс ещё 5 млн',result['body'])
        self.assertTrue(result['photo'].endswith('/rss-images/10489.jpg'))
        self.assertEqual(store[10489]['photo'],'https://example.test/wrong.jpg')
