import unittest
from unittest.mock import patch
from betbot import news_photos as ph,news_policy,photos


class EditorialSourcePhotoTests(unittest.TestCase):
    def test_attributed_subject_is_eligible_without_claiming_no_credit_licence(self):
        p={'url':'https://upload.wikimedia.org/hero.jpg','source_url':'https://commons.wikimedia.org/wiki/File:Hero.jpg',
           'source':'Wikimedia Commons','identity_id':'Q1','identity_sport':'football',
           'license':'CC BY-SA 4.0','license_url':'https://creativecommons.org/licenses/by-sa/4.0/','attribution_required':'true'}
        self.assertTrue(news_policy.publishable_photo(p))
        self.assertFalse(news_policy.no_credit_photo(p))
        self.assertFalse(news_policy.publishable_photo({**p,'owned':True}))
        self.assertFalse(news_policy.publishable_photo({**p,'url':'file:///private.jpg'}))

    def test_source_lead_image_precedes_archive_and_keeps_provenance(self):
        with patch.object(photos,'names',return_value=['Stephen Curry']),patch.object(photos,'_wikidata_entity',return_value=({},'Stephen Curry')),\
             patch.object(photos,'_wikidata') as archive,patch.object(ph,'download',return_value=b'photo'),\
             patch.object(ph,'dhash',return_value='0'*16),patch('betbot.photo_clip.verify',return_value={'passed':True}):
            result=ph.find('Stephen Curry','Подробности новости','basketball',{},
                           source_images=['/photos/curry.jpg'],source_url='https://news.example/sport/article')
        archive.assert_not_called()
        self.assertEqual(result['url'],'https://news.example/photos/curry.jpg')
        self.assertEqual(result['source_url'],'https://news.example/sport/article')
        self.assertEqual(result['role'],'source_article_photo')
        self.assertEqual(result['license'],'not established by source')
        self.assertTrue(news_policy.publishable_photo(result))
        self.assertFalse(news_policy.no_credit_photo(result))

    def test_broken_source_picture_does_not_bypass_image_checks(self):
        with patch.object(photos,'names',return_value=[]),patch.object(ph,'download',return_value=None),\
             patch('betbot.news_entities.clubs',return_value=[]),patch.object(ph,'equipment_pools',return_value=[]):
            self.assertIsNone(ph.find('Тренер рассказал о матче','','football',{},
                                      source_images=['https://cdn.example/broken.jpg'],source_url='https://news.example/a'))

    def test_unknown_backlog_is_still_not_eligible(self):
        self.assertFalse(news_policy.publishable_photo({}))
        self.assertFalse(news_policy.publishable_photo({'url':'https://example.org/x.jpg','source_url':'https://example.org/a'}))

    def test_publisher_and_mirror_keep_rights_in_history_without_caption_block(self):
        from test_newsroom import NewsPublicationIntegrationTests
        actual=news_policy.publishable_photo
        def with_attributed_portrait(photo):
            photo.update(source='Wikimedia Commons',identity_id='Q1',identity_sport='football',
                         license='CC BY-SA 4.0',license_url='https://creativecommons.org/licenses/by-sa/4.0/',
                         attribution_required='true')
            return actual(photo)
        with patch.object(news_policy,'publishable_photo',side_effect=with_attributed_portrait):
            state,send,mirror=NewsPublicationIntegrationTests().exercise()
        send.assert_called_once();mirror.assert_called_once()
        for phrase in ('CC BY','Фото:','creativecommons','©'):
            self.assertNotIn(phrase,send.call_args.args[1])
        self.assertEqual(state['newsroom']['published'][0]['photo']['license'],'CC BY-SA 4.0')
        self.assertNotIn('attribution',mirror.call_args.kwargs)

    def test_commons_person_portrait_no_longer_filtered_by_licence_label(self):
        p={'url':'https://upload.wikimedia.org/hero.jpg','source_url':'https://commons.wikimedia.org/wiki/File:Hero.jpg',
           'source':'Wikimedia Commons','identity_id':'Q1','identity_sport':'football','identity_kind':'person',
           'primary_portrait':True,'title':'File:Hero.jpg','license':'CC BY-SA 3.0 de'}
        with patch.object(photos,'names',return_value=['Hero']),patch.object(photos,'_wikidata',return_value=([p],'Hero')),\
             patch.object(ph,'download',return_value=b'photo'),patch.object(ph,'dhash',return_value='0'*16),\
             patch('betbot.photo_clip.verify',return_value={'passed':True}):
            result=ph.find('Hero','','football',{})
        self.assertEqual(result['url'],p['url'])
