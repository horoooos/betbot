import json,unittest
from unittest.mock import patch,Mock
from betbot import news_stock, news_photos, photos


class FreeStockTests(unittest.TestCase):
    def page(self,licence='https://creativecommons.org/licenses/by/2.0/',photo='123',author='Автор'):
        value={'@graph':[{'@type':'ImageObject','contentUrl':f'https://live.staticflickr.com/1/{photo}_abc_b.jpg','license':licence,'author':{'name':author}}]}
        return ('<meta property="og:title" content="Galatasaray celebrate winning!"><script type="application/ld+json">'+json.dumps(value)+'</script>').encode()
    def test_primary_licence_and_author_override_search_index(self):
        response=Mock(status_code=200,content=self.page())
        record={'foreign_landing_url':'https://www.flickr.com/photos/owner/123','creator':'Incorrect index author'}
        with patch.object(news_stock.requests,'get',return_value=response):result=news_stock.flickr_verify(record)
        self.assertEqual(result['author'],'Автор');self.assertEqual(result['license'],'CC BY 2.0')
        self.assertEqual(result['source_url'],record['foreign_landing_url'])
    def test_restrictive_licence_wrong_image_and_missing_credit_rejected(self):
        for raw in [self.page('https://creativecommons.org/licenses/by-nc/2.0/'),self.page(photo='999'),self.page(author='')]:
            with patch.object(news_stock.requests,'get',return_value=Mock(status_code=200,content=raw)):
                self.assertIsNone(news_stock.flickr_verify({'foreign_landing_url':'https://www.flickr.com/photos/owner/123'}))
    def test_source_domain_cannot_redirect_to_untrusted_site(self):
        with patch.object(news_stock.requests,'get') as get:
            self.assertIsNone(news_stock.flickr_verify({'foreign_landing_url':'https://flickr.com.bad.test/photos/a/123'}))
        get.assert_not_called()
    def test_club_name_must_exist_in_primary_metadata(self):
        response=Mock(status_code=200);response.json.return_value={'results':[{'foreign_landing_url':'https://www.flickr.com/photos/o/123'}]}
        wrong={'title':'Arsenal celebrate','description':'London football match','license':'CC BY 2.0'}
        with patch.object(photos,'_wikidata_entity',return_value=({'identity_id':'Q1','identity_description':'football club'},'Galatasaray')),patch.object(news_stock.requests,'get',return_value=response),patch.object(news_stock,'flickr_verify',return_value=wrong):
            self.assertEqual(news_stock.club_candidates('Галатасарай','football'),[])
    def test_sport_category_does_not_make_comics_or_restaurants_relevant(self):
        for title in ('IDM-2023-comic-challenge-1176.jpg','Stadium restaurant cafe.jpg','A1 cm Furia UAV.jpg'):
            self.assertFalse(news_photos.acceptable_metadata({'title':title}))
        self.assertTrue(news_photos.acceptable_metadata({'title':'Rams Park stadium interior football match.jpg'}))
    def test_former_single_player_is_not_a_current_club_illustration(self):
        self.assertFalse(news_photos.acceptable_metadata({'role':'archive_club_illustration','title':'Allu NiP 2015.jpg','description':'Allu playing with Ninjas in Pyjamas in 2015.','captured_at':'2015-06-15'}))
        self.assertFalse(news_photos.acceptable_metadata({'role':'archive_club_illustration','title':'Ninjas in Pyjamas team photo','captured_at':'2015-06-15'}))


class NewsCreditDeliveryTests(unittest.TestCase):
    def test_published_news_body_has_no_photo_service_block(self):
        # Exercise the actual news publisher with the integration fixtures.
        from test_newsroom import NewsPublicationIntegrationTests
        _,send,mirror=NewsPublicationIntegrationTests().exercise()
        caption=send.call_args.args[1]
        self.assertNotIn('Фото:',caption);self.assertNotIn('creativecommons',__import__('betbot.postimg',fromlist=['plain']).plain(caption))
        self.assertNotIn('attribution',mirror.call_args.kwargs)
        self.assertNotIn('©',caption)
    def test_existing_story_uses_the_visually_reviewed_file_not_a_new_search_result(self):
        import sys,os,hashlib
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
        import news_stock_proof
        with patch.dict(os.environ,{'NEWS_APPLY_REPAIRS':'1'}),patch.object(news_stock_proof.telegram,'_call',return_value={'photo':[{}],'caption':'Исправленный текст.'}) as api:
            news_stock_proof.edit('aistavvit_dzen',1116,b'unreviewed different image','Исправленный текст.')
        sent=api.call_args.kwargs['files']['cover'][1]
        expected=json.loads(Path('data/news_corrections.json').read_text(encoding='utf-8'))['10768']['image_sha256']
        self.assertEqual(hashlib.sha256(sent).hexdigest(),expected)
