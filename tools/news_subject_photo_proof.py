"""Read-only live identity, licence and CLIP proof; never sends public posts."""
import sys,json,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
from betbot import photos,news_photos,news_policy,card

out=Path('work/news-subject-proof');out.mkdir(parents=True,exist_ok=True)
report={'public_posts_sent':0,'identities':[]}
try:
    for name,sport,expected in [('Стефен Карри','basketball','Q352159'),('Павел Дорофеев','hockey','Q60677539')]:
        entity,en=photos._wikidata_entity(name,sport)
        assert entity.get('identity_id')==expected and en,(name,entity.get('identity_id'),en)
        report['identities'].append({'name':name,'id':entity['identity_id'],'international_name':en})
    photo=news_photos.find('Стефен Карри рассказал о будущем в баскетболе','Стефен Карри — баскетболист Golden State Warriors.','basketball',{})
    assert photo and photo['identity_id']=='Q352159' and photo['role']=='archive_subject_portrait','No verified hero photograph'
    assert news_policy.publishable_photo(photo) and photo['clip']['passed']
    cover=card.news_card(photo['bytes'],'Стефен Карри: фото героя вместо стадиона','БАСКЕТБОЛ','АИ СТАВИТ','basketball',credit='',require_photo=True)
    assert Image.open(io.BytesIO(cover)).size==(1280,720)
    (out/'cover.png').write_bytes(cover)
    report['photo']={k:v for k,v in photo.items() if k!='bytes'}
    source=news_photos.find('Stephen Curry','Stephen Curry basketball','basketball',{},
                           source_images=[photo['url']],source_url=photo['source_url'])
    assert source and source['role']=='source_article_photo' and source['url']==photo['url']
    assert source['clip']['passed'] and news_policy.publishable_photo(source)
    report['source_image_path']={k:v for k,v in source.items() if k!='bytes'}
finally:
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
