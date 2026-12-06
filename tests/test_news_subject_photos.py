import unittest
from unittest.mock import patch
from betbot import photos,news_policy,news_photos


class SubjectPhotoTests(unittest.TestCase):
    def test_international_name_and_aliases_are_not_lost(self):
        entity={'labels':{'ru':{'value':'Стефен Карри'},'mul':{'value':'Stephen Curry'}},
                'descriptions':{'ru':{'value':'американский баскетболист'}},
                'aliases':{'en':[{'value':'Steph Curry'}]}}
        with patch.object(photos,'_get',side_effect=[{'search':[{'id':'Q352159'}]},{'entities':{'Q352159':entity}}]) as get:
            result,en=photos._wikidata_entity('Стефен Карри','basketball')
        self.assertEqual(en,'Stephen Curry');self.assertIn('Steph Curry',result['identity_aliases'])
        self.assertIn('mul',get.call_args.kwargs['languages'])

    def test_wrong_initial_results_do_not_prevent_reversed_person_lookup(self):
        wrong={'labels':{'ru':{'value':'Тебекин, Павел Дорофеевич'}},'descriptions':{'ru':{'value':'политик'}}}
        right={'labels':{'ru':{'value':'Дорофеев, Павел Игоревич'},'en':{'value':'Pavel Dorofeyev'}},
               'descriptions':{'ru':{'value':'российский хоккеист'}}}
        responses=[{'search':[{'id':'Qwrong'}]},{'entities':{'Qwrong':wrong}},
                   {'search':[{'id':'Q60677539'}]},{'entities':{'Q60677539':right}}]
        with patch.object(photos,'_get',side_effect=responses) as get:
            result,en=photos._wikidata_entity('Павел Дорофеев','hockey')
        self.assertEqual(result['identity_id'],'Q60677539');self.assertEqual(en,'Pavel Dorofeyev')
        self.assertEqual(get.call_args_list[2].kwargs['search'],'Дорофеев, Павел')

    def pd(self):
        return {'source':'Wikimedia Commons','source_url':'https://commons.wikimedia.org/wiki/File:Curry.jpg',
                'url':'https://upload.wikimedia.org/curry.jpg','license':'Public domain','license_url':'',
                'attribution_required':'false','commons_rights':{'Copyrighted':'False','UsageTerms':'Public domain',
                'AttributionRequired':'false','Restrictions':'','License':'pd'}}

    def test_verified_public_domain_does_not_need_an_invented_cc_licence(self):
        p=self.pd()
        self.assertTrue(news_policy.no_credit_photo(p));self.assertTrue(news_photos.licensed(p))
        for change in ({'commons_rights':{}},{'source_url':'https://commons.wikimedia.org.bad.test/wiki/File:Curry.jpg'},
                       {'attribution_required':'true'},{'commons_rights':{**p['commons_rights'],'Copyrighted':'True'}},
                       {'commons_rights':{**p['commons_rights'],'Restrictions':'Personality rights'}}):
            self.assertFalse(news_policy.no_credit_photo({**p,**change}))

    def test_spouse_and_teammate_descriptions_are_not_identity_proof(self):
        p={'identity_kind':'person','title':'File:Ayesha Curry.jpg','description':'Wife of Stephen Curry',
           'identity_aliases':['Stephen Curry','Steph Curry']}
        self.assertFalse(news_photos.subject_matches(p,'Stephen Curry','Стефен Карри'))
        self.assertTrue(news_photos.subject_matches({**p,'title':'File:Joe Biden Steph Curry Steve Kerr.jpg'},'Stephen Curry','Стефен Карри'))
        self.assertFalse(news_photos.subject_matches({**p,'title':'File:Stephen Curryson.jpg'},'Stephen Curry','Стефен Карри'))

    def test_other_sport_venue_cannot_illustrate_basketball(self):
        p={'role':'club_venue_illustration','identity_sport':'basketball','title':'IIHF USA Canada ice hockey arena'}
        self.assertFalse(news_photos.acceptable_metadata(p))

    def test_failed_named_person_search_does_not_become_a_stadium_or_ball(self):
        row={'identity_id':'Q352159','identity_kind':'person','identity_sport':'basketball',
             'primary_portrait':True,'license':'CC BY 4.0'}
        with patch.object(photos,'names',return_value=['Стефен Карри']),patch.object(photos,'_wikidata',return_value=([row],'')),\
             patch.object(photos,'venue_photos') as venues,patch.object(news_photos,'equipment_pools') as equipment:
            self.assertIsNone(news_photos.find('Стефен Карри','','basketball',{}))
        venues.assert_not_called();equipment.assert_not_called()

    def test_primary_portrait_precedes_newer_gallery_image(self):
        base={**self.pd(),'identity_kind':'person','identity_id':'Q352159','identity_sport':'basketball',
              'description':'Stephen Curry basketball','title':'File:Stephen Curry.jpg'}
        rows=[{**base,'primary_portrait':False,'captured_at':'2026','url':base['url']+'?new'},
              {**base,'primary_portrait':True,'captured_at':'2023'}]
        with patch.object(photos,'names',return_value=['Стефен Карри']),patch.object(photos,'_wikidata',return_value=(rows,'Stephen Curry')),\
             patch.object(news_photos,'download',return_value=b'image'),patch.object(news_photos,'dhash',return_value='0'*16),\
             patch('betbot.photo_clip.verify',return_value={'passed':True}):
            result=news_photos.find('Стефен Карри','','basketball',{})
        self.assertTrue(result['primary_portrait'])
