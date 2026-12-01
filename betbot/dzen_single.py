"""One coherent photo post for the news mirror, within Telegram's caption limit."""
import io
import re
from html import escape

from .postimg import plain


def units(text):
    return len(text.encode('utf-16-le')) // 2


def clean(text):
    text = plain(text)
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
    footer = ' '.join(tags)
    budget = 1024 - units(title + '\n\n' + footer) - 2
    selected = []
    for para in paras:
        if units('\n\n'.join(selected + [para])) <= budget:
            selected.append(para)
            continue
        # Extractive shortening uses existing complete sentences only.
        sentences = re.split(r'(?<=[.!?…])\s+(?=[А-ЯЁA-Z«\d\U0001F000-\U0001FFFF⚽])', para)
        fit = []
        for sentence in sentences:
            if not re.search(r'[.!?…][»”"]?$', sentence):
                continue
            candidate = '\n\n'.join(selected + [' '.join(fit + [sentence])])
            if units(candidate) <= budget:
                fit.append(sentence)
            else:
                break
        if fit:
            selected.append(' '.join(fit))
        # Keep a coherent prefix: later paragraphs may depend on omitted context.
        break
    if paras and not selected:
        raise ValueError('No complete lead fits the mirror photo caption')
    text = '<b>' + escape(title) + '</b>'
    if selected:
        text += '\n\n' + escape('\n\n'.join(selected))
    if footer:
        text += '\n\n' + footer
    assert units(plain(text)) <= 1024
    return text, supplied or '\n\n'.join(credits)


def attributed_image(png, credit):
    """Move necessary licence information onto the image, out of the story text."""
    from PIL import Image, ImageDraw
    from . import card
    image = Image.open(io.BytesIO(png)).convert('RGB')
    size = max(13, round(image.width / 80))
    font = card.font(size)
    probe = ImageDraw.Draw(image)
    lines = []
    credit = re.sub(r'^(?:Фото|Инфографика):\s*', '', plain(credit).strip())
    for paragraph in credit.splitlines():
        line = ''
        # Character wrapping also handles long Commons URLs without clipping.
        for char in paragraph:
            if probe.textlength(line + char, font=font) > image.width - 40:
                lines.append(line); line = ''
            line += char
        if line:
            lines.append(line)
    height = 20 + len(lines) * (size + 5)
    canvas = Image.new('RGB', (image.width, image.height + height), '#0c1228')
    canvas.paste(image)
    draw = ImageDraw.Draw(canvas)
    for i, line in enumerate(lines):
        draw.text((20, image.height + 10 + i * (size + 5)), line, font=font, fill='#aeb8d0')
    out = io.BytesIO(); canvas.save(out, 'PNG')
    return out.getvalue()
