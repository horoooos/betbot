import unittest,os
from unittest.mock import patch
from betbot import news_policy,news,newsroom,dzen,news_photos,growth_campaigns

ZERO={'license':'CC0 1.0','license_url':'https://creativecommons.org/publicdomain/zero/1.0/'}


class PhotoOnlyPolicyTests(unittest.TestCase):
    def test_only_confirmed_no_credit_licences_are_accepted(self):
        self.assertTrue(news_policy.no_credit_photo(ZERO))
        for value in ({**ZERO,'owned':True},{**ZERO,'attribution_required':True},
                      {'license':'CC BY 4.0','license_url':'https://creativecommons.org/licenses/by/4.0/'},
                      {**ZERO,'license_url':'https://unverified.test/cc0'}):
            self.assertFalse(news_policy.no_credit_photo(value))
    def test_no_picture_does_not_turn_into_our_infographic(self):
        from test_newsroom import NewsPublicationIntegrationTests
        probe=NewsPublicationIntegrationTests()
        state,send,_=probe.exercise(photo=False)
        send.assert_not_called();self.assertNotIn('fresh-one',state.get('news_seen',[]))
    def test_successful_photo_post_has_no_author_or_video(self):
        from test_newsroom import NewsPublicationIntegrationTests
        with patch.object(news.telegram,'send_video') as video:
            _,send,mirror=NewsPublicationIntegrationTests().exercise()
        send.assert_called_once();video.assert_not_called()
        for value in ['©','Фото:','CC0','лицензи']:self.assertNotIn(value,send.call_args.args[1])
        self.assertNotIn('attribution',mirror.call_args.kwargs)
    def test_generated_news_campaigns_are_disabled(self):
        import pandas as pd
        state={}
        with patch.object(growth_campaigns,'_news') as fetch:
            growth_campaigns.run(state,pd.Timestamp('2026-12-03T20:00:00+03:00'))
        fetch.assert_not_called();self.assertEqual(state['growth']['digest_status'],'disabled_photo_only')
    def test_unknown_or_attributed_backlog_does_not_reach_mirror(self):
        self.assertFalse(news_policy.no_credit_photo(news_policy.from_history({},123)))


class RichNewsTests(unittest.TestCase):
    def test_evidence_ids_resolve_to_exact_original_fragments(self):
        source={'id':'S1','title':'Команда победила в матче со счётом 2:1',
                'text':'Команда победила соперника со счётом 2:1. Затем футболисты отправились отдыхать после напряжённого матча.'}
        draft={'title':'Команда выиграла встречу со счётом 2:1','text':'Команда выиграла у соперника со счётом 2:1.'}
        answer={'approved':True,'risks':[],'headline':['S1.0'],'paragraphs':[{'index':0,'evidence':['S1.1']}]}
        result=newsroom.review(draft,[source],lambda _: (answer,True))
        self.assertTrue(result['passed'])
        self.assertEqual(result['evidence']['paragraphs'][0]['evidence'][0]['quote'],'Команда победила соперника со счётом 2:1.')
        answer['paragraphs'][0]['evidence']=['S1.missing']
        self.assertEqual(newsroom.review(draft,[source],lambda _: (answer,True))['reason'],'unverifiable_evidence')
    def test_writer_joins_all_structured_paragraphs(self):
        parts=['Команда сообщила о продлении соглашения с главным тренером после обсуждения итогов сезона.',
               'Наставник продолжит работу с молодыми футболистами и проведёт подготовку на домашней базе.',
               'Руководство обсудило выступление команды и поддержало предложенную тренером программу занятий.',
               'Следующую встречу футболисты проведут на своём стадионе, а тренировки начнутся после отдыха.']
        item={'title':'Клуб сообщил о решении руководства','desc':'\n\n'.join(parts),'body':'\n\n'.join(parts)}
        data={'sport':'football','title':'Клуб сохранил тренера после обсуждения сезона','paragraphs':parts}
        with patch.object(news,'_ask',return_value=(data,False)):
            result=news._rewrite(item)
        self.assertEqual(result['text'].split('\n\n'),parts)
    def test_copy_editor_cannot_replace_the_full_article_with_an_intro(self):
        text=('Команда выиграла матч и прошла в следующий этап соревнований. '*5+'\n\n'+
              'Тренер рассказал о работе игроков на тренировках и оценил подготовку к следующей встрече. '*5)
        draft={'title':'Команда победила и продолжит борьбу за кубок','text':text,'sport':'football'}
        shortened={'ready':True,'title':draft['title'],'text':text[:160]}
        result=newsroom.copyedit(draft,lambda _: (shortened,True))
        self.assertGreaterEqual(len(result['text']),len(text))
    def test_one_sentence_stub_cannot_pass_even_if_editor_would_approve(self):
        draft={'title':'Тренер поделился ожиданиями от матча','text':'Тренер рассказал о предстоящей игре и назвал своего соперника.'}
        with patch.object(news,'_ask') as ask:
            result=newsroom.review(draft,[],ask,require_depth=True)
        self.assertEqual(result['reason'],'body_too_thin');ask.assert_not_called()
    def test_draft_is_not_silently_cut_before_full_evidence_review(self):
        text=('Команда продлила соглашение с наставником после обсуждения итогов сезона. '+
              'Это решение приняли на заседании руководства клуба, где обсудили подготовку игроков.\n\n'+
              'Тренер рассказал о занятиях и отметил работу молодых футболистов в основной группе.\n\n'+
              'В следующем матче команда сыграет на домашнем стадионе перед своими болельщиками.')
        data={'sport':'football','title':'Клуб сохранил наставника после обсуждения сезона','text':text}
        item={'title':'Команда сообщила о решении руководства','desc':text,'body':text}
        with patch.object(news,'_ask',return_value=(data,False)):
            result=news._rewrite(item)
        self.assertEqual(result['text'],text)
    def test_repeated_filler_does_not_make_a_rich_article(self):
        para='Тренер команды рассказал о подготовке игроков к предстоящему матчу и оценил работу своей команды. '*3
        self.assertFalse(news_policy.depth('\n\n'.join([para]*3))['passed'])
    def test_mirror_keeps_context_from_later_paragraphs(self):
        from betbot.dzen_single import compose
        paras=['Команда выиграла матч со счётом 2:1. '+'Первый тайм проходил в упорной борьбе. '*12,
               'Решающий гол был забит после перерыва. '+'Хозяева активно атаковали через фланги. '*12,
               'Теперь команда занимает третье место в таблице. '+'Следующая встреча пройдёт на домашнем стадионе. '*8]
        result,_=compose('⚽ Заголовок новости\n\n'+'\n\n'.join(paras)+'\n\n#футбол')
        self.assertIn('Решающий гол',result);self.assertIn('третье место',result)
    def test_two_secondary_sources_have_unique_ids(self):
        import pandas as pd
        now=pd.Timestamp('2026-12-03T12:00:00Z');title='Команда Спартак победила Зенит в матче Кубка'
        item={'title':title,'link':'https://one.test/a','when':now,'body':'Сведения о матче. '*30}
        candidates=[{**item,'link':'https://two.test/a'},{**item,'link':'https://three.test/a'}]
        rows=newsroom.research(item,candidates,lambda _:('Сведения о матче. '*30,None))
        self.assertEqual([r['id'] for r in rows],['S1','S2','S3'])


class PhotoFailureTests(unittest.TestCase):
    def test_strict_cover_rejects_broken_photo_without_generating_art(self):
        from betbot import card
        with patch.object(card,'ai_card') as fallback:
            with self.assertRaises(ValueError):
                card.news_card(b'broken','Заголовок','Футбол',require_photo=True)
        fallback.assert_not_called()

    def test_broken_mirror_photo_never_generates_a_placeholder(self):
        from betbot import postimg
        with patch.object(postimg,'_get',return_value=None), patch.object(postimg,'_card') as fallback:
            self.assertIsNone(postimg.image_for({'photo':'https://example.org/broken.jpg'},'новость'))
        fallback.assert_not_called()


class QualityRegressionTests(unittest.TestCase):
    def test_nonbreaking_spaces_do_not_hide_a_copied_article(self):
        text='Команда одержала победу в решающей встрече турнира и продолжит подготовку на домашней базе.'
        source={'id':'S1','title':'Команда победила в решающем матче','text':text.replace(' ','\u00a0')}
        draft={'title':'Команда победила в решающем матче','text':text}
        answer={'approved':True,'risks':[],'headline':['S1.0'],'paragraphs':[{'index':0,'evidence':['S1.1']}]}
        result=newsroom.review(draft,[source],lambda _: (answer,True))
        self.assertFalse(result['passed']);self.assertFalse(result['checks']['not_long_copy'])

    def test_unclosed_quote_and_unfinished_paragraph_are_rejected(self):
        text='«После напряжённой игры команда вернулась на базу, чтобы продолжить подготовку'
        source={'id':'S1','title':'Команда готовится к следующему матчу','text':text+'.'}
        draft={'title':source['title'],'text':text}
        answer={'approved':True,'risks':[],'headline':['S1.0'],'paragraphs':[{'index':0,'evidence':['S1.1']}]}
        result=newsroom.review(draft,[source],lambda _: (answer,True))
        self.assertFalse(result['passed']);self.assertFalse(result['checks']['complete_sentences']);self.assertFalse(result['checks']['balanced_quotes'])


class QuoteRegressionTests(unittest.TestCase):
    def test_mirror_never_splits_a_multisentence_quote(self):
        from betbot.dzen_single import compose,plain
        caption='⚽ <b>Тренер поделился ожиданиями от следующей игры</b>\n\nКоманда готовится к важному матчу.\n\n«'+('Тренер оценил подготовку игроков и рассказал о занятиях. '*18)+'», — сообщил клуб.\n\nСледующий матч состоится на домашнем стадионе.\n\n#футбол'
        text,_=compose(caption)
        self.assertEqual(plain(text).count('«'),plain(text).count('»'))
        self.assertIn('Следующий матч',text)

    def test_paraphrase_cannot_be_presented_as_a_direct_quote(self):
        text='«После напряжённой игры команда вернулась на базу и продолжит подготовку к следующему матчу».'
        source={'id':'S1','title':'Команда готовится к следующему матчу','text':'После трудной встречи футболисты отправились на базу для подготовки к очередной игре.'}
        draft={'title':source['title'],'text':text}
        answer={'approved':True,'risks':[],'headline':['S1.0'],'paragraphs':[{'index':0,'evidence':['S1.1']}]}
        result=newsroom.review(draft,[source],lambda _: (answer,True))
        self.assertFalse(result['passed']);self.assertFalse(result['checks']['quotes_exact'])


class LocalReviewSchemaTests(unittest.TestCase):
    def test_cpu_schema_requires_each_actual_paragraph_and_only_known_evidence_ids(self):
        import json
        from betbot.local_writer import review_schema
        request={'evidence':[{'id':'S1.0','text':'Заголовок'},{'id':'S1.1','text':'Подробности'}], 'body':[{'index':0,'text':'Первый абзац'},{'index':1,'text':'Второй абзац'}]}
        schema=review_schema([{'role':'system','content':'Ты главный редактор'},{'role':'user','content':json.dumps(request)}])
        self.assertEqual(schema['properties']['paragraphs']['required'],['0','1'])
        self.assertFalse(schema['properties']['paragraphs']['additionalProperties'])
        self.assertEqual(schema['properties']['headline']['items']['enum'],['S1.0','S1.1'])


class CupLanguageTests(unittest.TestCase):
    def test_cup_path_name_has_correct_prepositional_case(self):
        from betbot.editorial import clean
        self.assertEqual(clean('В Путе РПЛ и в Путе Регионов.'),'В Пути РПЛ и в Пути Регионов.')
