"""One coherent photo post for the news mirror, within Telegram's caption limit."""
import io
import re
from html import escape

from .postimg import plain


def units(text):
    return len(text.encode('utf-16-le')) // 2


def clean(text):
    text = plain(text)
    text = re.sub(r'(?m)^\s*©[^\n]*', '', text)
    text = re.sub(r'(?:👇\s*)?Продолжение\s*—\s*в ответе', '', text)
    text = re.sub(r'^\s*📖\s*Продолжение\s*\n*', '', text)
    return text.strip()


def separate_credit(text):
    parts = re.split(r'\n\s*\n(?=(?:Фото|Инфографика):)', text, maxsplit=1)
    if len(parts) == 1:
        return text, ''
    body, tail = parts
    # Tags may follow the licence block; keep them with the story.
    tags = re.findall(r'#[\wА-Яа-яЁё]+', tail)
    credit = re.sub(r'#[\wА-Яа-яЁё]+', '', tail).strip()
    return body + ('\n\n' + ' '.join(tags) if tags else ''), credit


def credit_caption(credit):
    """A short linked copyright line outside the image; no printed long URLs."""
    lines=[line.strip() for line in plain(credit).splitlines() if line.strip()]
    if not lines or lines[0].startswith('Инфографика:'):return ''
    author=re.sub(r'^Фото:\s*','',lines[0]).split(' · ',1)[0]
    licence=lines[0].split(' · ',1)[1] if ' · ' in lines[0] else ''
    urls=[line for line in lines[1:] if line.startswith('https://')]
    source=next((url for url in urls if 'creativecommons.org' not in url),'')
    license_url=next((url for url in urls if 'creativecommons.org' in url),'')
    if not source or not license_url or not licence:raise ValueError('Incomplete photo attribution')
    return '<a href="'+escape(source,quote=True)+'">© '+escape(author)+'</a> · <a href="'+escape(license_url,quote=True)+'">'+escape(licence)+'</a> · оформление'


def existing_credit(caption):
    from bs4 import BeautifulSoup
    for line in caption.splitlines():
        if not plain(line).strip().startswith('©'):continue
        soup=BeautifulSoup(line,'html.parser')
        for tag in list(soup.find_all(True)):
            if tag.name!='a' or not str(tag.get('href','')).startswith('https://'):tag.unwrap()
            else:tag.attrs={'href':tag['href']}
        return str(soup)
    return ''


def compose(caption, continuation='', attribution=''):
    """Join first, then select complete sentences if the full story exceeds 1024 units.

    Full source content remains in the main channel. Never split HTML, words,
    emoji surrogate pairs, or append an unfinished sentence/ellipsis.
    """
    from .dzen import hashtags
    pieces, credits = [], []
    supplied = plain(attribution).strip()
    for text in (caption, continuation):
        text = clean(text)
        if supplied:
            text = text.replace(supplied, '')
        text, credit = separate_credit(text)
        if credit and credit not in credits:
            credits.append(credit)
        pieces.append(text)
    full = '\n\n'.join(pieces).strip()
    existing = re.findall(r'#[\wА-Яа-яЁё]+', full)
    extra = hashtags(full, 'новость', limit=7).split()
    tags = list(dict.fromkeys(existing + extra))[:9]
    body = re.sub(r'#[\wА-Яа-яЁё]+', '', full)
    paras = [p.strip() for p in re.split(r'\n\s*\n', body) if p.strip()]
    if not paras:
        raise ValueError('Empty mirror article')
    title = paras.pop(0)
    rights=supplied or '\n\n'.join(credits)
    copyright_line=credit_caption(rights) if rights else existing_credit(caption)
    footer=(copyright_line+'\n\n' if copyright_line else '')+' '.join(tags)
    budget = 1024 - units(title + '\n\n' + plain(footer)) - 2
    selected = []
    if units('\n\n'.join(paras))<=budget:
        selected=paras
    else:
        # Preserve the event, details AND context instead of spending the entire
        # caption on the first long paragraph and losing all following facts.
        chunks=[]
        for para in paras:
            sentences=re.split(r'(?<=[.!?…])\s+(?=[А-ЯЁA-Z«\d\U0001F000-\U0001FFFF⚽])',para)
            balanced=[];pending=''
            for sentence in sentences:
                pending=(pending+' '+sentence).strip()
                if pending.count('«')==pending.count('»') and re.search(r'[.!?…][»”"]?$',pending):
                    balanced.append(pending);pending=''
            if balanced:chunks.append(balanced)
        indexes=[]
        for i,sentences in enumerate(chunks[:6]):
            if units('\n\n'.join(selected+[sentences[0]]))<=budget:
                selected.append(sentences[0]);indexes.append(i);sentences.pop(0)
            elif i==0:break
        changed=True
        while changed:
            changed=False
            for position,i in enumerate(indexes):
                if not chunks[i]:continue
                candidate=list(selected);candidate[position]+=' '+chunks[i][0]
                if units('\n\n'.join(candidate))<=budget:
                    selected=candidate;chunks[i].pop(0);changed=True
    if paras and not selected:
        raise ValueError('No complete lead fits the mirror photo caption')
    text = '<b>' + escape(title) + '</b>'
    if selected:
        text += '\n\n' + escape('\n\n'.join(selected))
    if footer:
        text += '\n\n' + footer
    assert units(plain(text)) <= 1024
    return text, rights


def attributed_image(png, credit):
    """Compatibility helper: attribution belongs to the caption, never on the image."""
    return png
