"""Страницы сайта для поисковиков: новости и прогнозы на матчи из нашего Telegram-канала.

Источник — публичная страница канала t.me/s/aistavvit (посты, фото, ответы-разборы и live-ветки).
Каждая новость и каждый прогноз получает свою страницу с заголовком, описанием, разметкой schema.org
и попадает в sitemap.xml — так сайт находят в Яндексе и Google по запросам вида
«прогноз на матч Спартак — Зенит» и «новости футбола».
"""
from __future__ import annotations

import html as H
import json
import re
import time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
DOCS, DATA = ROOT / "docs", ROOT / "data"
CHANNEL_FILE = DATA / "channel.json"      # все посты канала (копится, чтобы история не терялась)
EVENTS_FILE = DATA / "match_events.json"  # ход завершённых матчей с ESPN (голы, карточки), берём один раз
SITE = "https://horoooos.github.io/betbot/"
CH = "aistavvit"
NEWS_TAGS = {"#футбол": "football", "#хоккей": "hockey", "#баскетбол": "basketball", "#теннис": "tennis", "#киберспорт": "esports"}
SPORT_RU = {"football": "Футбол", "hockey": "Хоккей", "basketball": "Баскетбол", "tennis": "Теннис", "esports": "Киберспорт"}
EMOJI = {"football": "⚽", "hockey": "🏒", "basketball": "🏀", "tennis": "🎾", "esports": "🎮"}
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
UA = {"User-Agent": "Mozilla/5.0 (compatible; AISTAVVIT-site/1.0)"}
# наши соцсети: ссылки в подвале каждой страницы и sameAs в разметке для поисковиков
SOCIAL = [("Telegram", "https://t.me/aistavvit"), ("ВКонтакте", "https://vk.ru/aistavvit"),
          ("Одноклассники", "https://ok.ru/group/70000012626015"), ("Дзен", "https://dzen.ru/id/5f075de89b77826e1e78ab92")]
SOCIAL_LINKS = " · ".join(f'<a href="{u}" rel="noopener">{t}</a>' for t, u in SOCIAL)


# ── канал ─────────────────────────────────────────────────────────────────────

def _clean(raw: str) -> str:
    """HTML поста из t.me → безопасный HTML для нашего сайта (жирный, курсив, код, ссылки, переносы)."""
    s = re.sub(r'<i class="emoji"[^>]*><b>(.*?)</b></i>', r"\1", raw, flags=re.S)
    s = re.sub(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", r"\1", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", "\n", s)
    out, pos = [], 0
    for m in re.finditer(r"<(/?)(\w+)([^>]*)>", s):
        out.append(s[pos:m.start()])
        close, tag, attrs = m.group(1), m.group(2).lower(), m.group(3)
        if tag in ("b", "strong", "i", "em", "u", "s", "code"):
            t = {"strong": "b", "em": "i"}.get(tag, tag)
            out.append(f"</{t}>" if close else f"<{t}>")
        elif tag == "a":
            href = re.search(r'href="([^"]+)"', attrs)
            if close:
                out.append("</a>")
            elif href and href.group(1).startswith("?q="):   # хештег канала
                out.append(f'<a href="https://t.me/s/{CH}{H.escape(href.group(1))}" rel="nofollow">')
            elif href and href.group(1).startswith("http"):
                out.append(f'<a href="{H.escape(href.group(1))}" rel="nofollow noopener" target="_blank">')
            else:
                out.append("<a>")
        pos = m.end()
    out.append(s[pos:])
    return "".join(out).strip()


def _plain(cleaned: str) -> str:
    return H.unescape(re.sub(r"<[^>]+>", "", cleaned))


def _parse(page: str) -> dict[int, dict]:
    posts = {}
    for chunk in page.split('data-post="' + CH + "/")[1:]:
        m = re.match(r"(\d+)", chunk)
        if not m:
            continue
        pid = int(m.group(1))
        text = re.search(r'<div class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', chunk, re.S)
        photo = re.search(r"tgme_widget_message_photo_wrap[^>]+background-image:url\('([^']+)'\)", chunk)             or re.search(r"tgme_widget_message_video_thumb[^>]+background-image:url\('([^']+)'\)", chunk)   # видео-пост — обложка ролика
        when = re.search(r'<time datetime="([^"]+)"', chunk)
        reply = re.search(r'class="tgme_widget_message_reply"[^>]*href="https://t\.me/' + CH + r'/(\d+)"', chunk)
        if not when:
            continue
        if text and len(_plain(text.group(1))) < 160 and re.search(r"\bpinned\b", _plain(text.group(1))):
            continue   # «… pinned a photo» — служебное сообщение о закреплении, не пост
        posts[pid] = {"id": pid, "t": when.group(1), "html": _clean(text.group(1)) if text else "",
                      "photo": photo.group(1) if photo else None, "reply": int(reply.group(1)) if reply else None}
    return posts


def _fetch(before: int | None) -> dict[int, dict]:
    url = f"https://t.me/s/{CH}" + (f"?before={before}" if before else "")
    try:
        r = requests.get(url, headers=UA, timeout=20)
        return _parse(r.text) if r.ok else {}
    except requests.RequestException:
        return {}


def latest_post_id() -> int:
    """Номер последнего поста канала (один быстрый запрос) — чтобы пересобрать сайт сразу после нового поста."""
    got = _fetch(None)
    return max(got) if got else 0


def sync_channel(max_pages: int = 25) -> dict[int, dict]:
    """Подтягивает новые посты канала, а старую историю докачивает понемногу (max_pages страниц за запуск)."""
    raw = json.loads(CHANNEL_FILE.read_text(encoding="utf-8")) if CHANNEL_FILE.exists() else {}
    store = {int(k): v for k, v in raw.get("posts", {}).items()}
    complete = raw.get("complete", False)
    known, pages, before = (max(store) if store else 0), 0, None
    while pages < max_pages:                      # 1) свежие посты — пока не дойдём до уже известных
        got = _fetch(before); pages += 1
        if not got:
            break
        store.update(got)
        if min(got) <= known or min(got) <= 1:
            break
        before = min(got); time.sleep(0.6)
    # 1б) свежие посты без картинки (видео-новости, разобранные до поддержки обложек) — перечитываем, до 4 страниц
    cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=3)
    holes = sorted((k for k, v in store.items() if not v.get("photo") and v.get("html") and pd.Timestamp(v["t"]) > cutoff), reverse=True)
    for _ in range(4):
        if not holes:
            break
        got = _fetch(holes[0] + 1); pages += 1
        if not got:
            break
        store.update({k: v for k, v in got.items() if v.get("photo") or k not in store})
        holes = [k for k in holes if k < min(got) and not store[k].get("photo")]
        time.sleep(0.6)
    while not complete and pages < max_pages:     # 2) история канала — от самого старого известного поста назад
        got = _fetch(min(store) if store else None); pages += 1
        if not got or min(got) >= min(store):
            complete = True
            break
        store.update(got)
        if min(got) <= 1:
            complete = True
        time.sleep(0.6)
    from .news_corrections import apply as apply_corrections
    store=apply_corrections(store)
    CHANNEL_FILE.write_text(json.dumps({"complete": complete, "posts": {str(k): v for k, v in sorted(store.items())}}, ensure_ascii=False), encoding="utf-8")
    return store


# ── вспомогательное ───────────────────────────────────────────────────────────

_TR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя", ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t",
                                                    "u", "f", "h", "ts", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya"]))


def slug(text: str, n: int = 70) -> str:
    s = "".join(_TR.get(c, c) for c in text.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:n].rstrip("-") or "post"


def _date_ru(t: pd.Timestamp) -> str:
    return f"{t.day} {MONTHS[t.month - 1]} {t.year}"


NEW_PAGES: list[str] = []   # новые страницы этого прохода — сообщаем о них поисковикам (IndexNow)
CHANGED_PAGES: list[str] = []   # изменённые существующие страницы — тоже переотправляем
INDEXNOW_KEY = "a1s7a9v0v1t2b3o4t5i6n7d8e9x0n1o2"   # тот же ключ лежит в docs/<ключ>.txt — так поисковик проверяет, что сайт наш


def _write(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    if path.suffix == ".html":
        url = SITE + path.relative_to(DOCS).as_posix()
        (NEW_PAGES if not path.exists() else CHANGED_PAGES).append(url)
    path.write_text(text, encoding="utf-8", newline=chr(10))   # одинаково на Windows и на сервере
    return True


def indexnow(extra: list[str] | None = None) -> int:
    """Мгновенно сообщаем Яндексу и Bing о новых страницах (протокол IndexNow) — индексация за минуты, а не дни."""
    urls = list(dict.fromkeys(NEW_PAGES + CHANGED_PAGES + (extra or [])))[:1000]
    NEW_PAGES.clear()
    CHANGED_PAGES.clear()
    if not urls:
        return 0
    body = {"host": "horoooos.github.io", "key": INDEXNOW_KEY, "keyLocation": f"{SITE}{INDEXNOW_KEY}.txt", "urlList": urls}
    ok = 0
    for api in ("https://yandex.com/indexnow", "https://api.indexnow.org/indexnow"):
        try:
            r = requests.post(api, json=body, timeout=20)
            ok += r.status_code in (200, 202)
            if r.status_code not in (200, 202):
                print(f"  ! IndexNow {api}: {r.status_code} {r.text[:120]}")
        except Exception as e:
            print(f"  ! IndexNow {api}: {e}")
    print(f"  IndexNow: отправлено страниц {len(urls)} (принято сервисами: {ok} из 2)")
    return len(urls)


def nav(prefix: str, on: str = "") -> str:
    items = [("matches.html", "Матчи онлайн", "live"), ("predictions/", "Прогнозы", "pred"), ("news/", "Новости", "news"), ("feed.html", "Лента", "feed"), ("top.html", "Рейтинг", "top")]
    links = "".join(f'<a href="{prefix}{u}"{" class=on" if k == on else ""}>{t}</a>' for u, t, k in items)
    return (f'<nav class="topnav"><a class="logo" href="{prefix}./">АИ СТАВИТ</a><div class="links">{links}'
            f'</div><div class="navacts"><a class="me" id="navUser" href="{prefix}profile.html">Войти</a></div></nav>')


def page(prefix: str, title: str, desc: str, canon: str, body: str, on: str = "", og_image: str | None = None,
         ld: list[dict] | None = None, og_type: str = "website") -> str:
    lds = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=True)}</script>' for x in (ld or []))
    metadata = lambda value: H.escape(value).encode('ascii','xmlcharrefreplace').decode('ascii')
    img = f'<meta property="og:image" content="{H.escape(og_image or SITE + "og.png")}"><meta name="twitter:card" content="summary_large_image">'
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta http-equiv="Content-Type" content="text/html; charset=utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{metadata(title)}</title><meta name="description" content="{metadata(desc[:300])}">
<link rel="canonical" href="{canon}"><link rel="alternate" type="application/rss+xml" title="АИ СТАВИТ — прогнозы и новости" href="{SITE}rss.xml"><meta name="robots" content="index,follow,max-image-preview:large">
<meta property="og:type" content="{og_type}"><meta property="og:title" content="{metadata(title)}"><meta property="og:description" content="{metadata(desc[:300])}">
<meta property="og:url" content="{canon}"><meta property="og:site_name" content="АИ СТАВИТ"><meta property="og:locale" content="ru_RU">{img}
<meta name="theme-color" content="#070b1a">
<link rel="icon" href="{prefix}favicon.ico" sizes="any"><link rel="icon" type="image/png" sizes="32x32" href="{prefix}favicon-32.png"><link rel="apple-touch-icon" href="{prefix}apple-touch-icon.png"><link rel="manifest" href="{prefix}site.webmanifest">
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@500;600;700;800;900&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{prefix}site.css?v=9">{lds}
</head><body><main>
{nav(prefix, on)}
{body}
<footer>АИ СТАВИТ — бесплатные прогнозы на спорт от искусственного интеллекта и честная статистика. Прогноз — не гарантия выигрыша. 18+.
<br><a href="https://t.me/{CH}">Telegram-канал @{CH}</a> · <a href="{prefix}./">Статистика бота</a> · <a href="{prefix}matches.html">Матчи онлайн</a> · <a href="{prefix}news/">Новости спорта</a> · <a href="{prefix}predictions/">Прогнозы на матчи</a>
<br><a href="{prefix}leagues.html">Справочник спорта</a> · <a href="{prefix}teams/">Команды и игроки</a> · <a href="{prefix}tournaments/">Турниры</a> · <a href="{prefix}follow.html">Мой спорт</a> · <a href="{prefix}digest/">Главное за день</a> · <a href="{prefix}tools.html">Калькуляторы ставок</a> · <a href="{prefix}school/">Школа ставок</a> · <a href="{prefix}top.html">Рейтинг прогнозистов</a>
<br>Прогнозы: <a href="{prefix}prognozy/futbol-segodnya.html">на футбол сегодня</a> · <a href="{prefix}prognozy/ekspress-dnya.html">экспресс дня</a> · <a href="{prefix}itogi/">итоги дня</a> · <a href="{prefix}prognozy/rpl.html">РПЛ</a> · <a href="{prefix}prognozy/apl.html">АПЛ</a> · <a href="{prefix}prognozy/liga-chempionov.html">Лига чемпионов</a> · <a href="{prefix}prognozy/hokkej-nhl.html">хоккей</a> · <a href="{prefix}prognozy/nba.html">НБА</a> · <a href="{prefix}prognozy/tennis.html">теннис</a> · <a href="{prefix}prognozy/kibersport.html">киберспорт</a> · <a href="{prefix}watch/">смотреть онлайн</a>
<br>Мы в соцсетях: {SOCIAL_LINKS} · <a href="https://vk.me/aistavvit" rel="noopener">написать в поддержку</a></footer>
</main><div class="sticky"><a class="a" href="{prefix}matches.html">📺 Онлайн</a><a class="b" href="https://t.me/{CH}">📲 Канал</a></div>
<script type="module">import("{prefix or './'}fb.js?v=12").then(fb => {{ fb.navUser(document.getElementById("navUser")); fb.track("{on or 'page'}");
  fb.countView(document.querySelector("[data-view]")); fb.showViews();
  const v = document.getElementById("votes"); if (v) fb.voteWidget(v, v.dataset.m, {{ finished: v.dataset.f === "1", botHit: v.dataset.h === "" ? null : v.dataset.h === "1" }}); }}).catch(() => {{}});</script>
</body></html>"""


def _crumbs(prefix: str, items: list[tuple[str, str | None]]) -> tuple[str, dict]:
    """items: (название, путь от корня сайта или None). prefix — как дойти до корня с текущей страницы."""
    html_ = " › ".join(f'<a href="{prefix}{u}">{H.escape(t)}</a>' if u is not None else H.escape(t) for t, u in items)
    ld = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": t, **({"item": SITE + u} if u is not None else {})}
        for i, (t, u) in enumerate(items)]}
    return f'<div class="crumbs">{html_}</div>', ld


# ── новости ───────────────────────────────────────────────────────────────────

def _news(store: dict[int, dict]) -> list[dict]:
    from .news_policy import publishable_photo
    try: provenance=json.loads((DATA/'state.json').read_text(encoding='utf-8')).get('newsroom',{}).get('published',[])
    except (OSError,ValueError): provenance=[]
    eligible={int(p['message_id']) for p in provenance if p.get('message_id') and publishable_photo(p.get('photo'))}
    from .news_corrections import apply as apply_corrections
    store=apply_corrections(dict(store))
    out = []
    # длинная новость: продолжение выходит ответом «📖 Продолжение» — на сайте склеиваем в один текст
    conts, skip = {}, set()
    for p in store.values():
        if _plain(p["html"]).lstrip().startswith("📖"):
            skip.add(p["id"])   # продолжение — не отдельная новость
            parent = p.get("reply")
            if not parent:   # страница канала не всегда показывает, на что это ответ — ищем новость чуть выше
                parent = next((j for j in range(p["id"] - 1, p["id"] - 4, -1)
                               if "Продолжение — в ответе" in (store.get(j) or {}).get("html", "")), None)
            c = p["html"].split("\n", 1)[1] if "\n" in p["html"] else ""
            if parent:
                conts[parent] = re.sub(r"\s*<a[^>]*>#[^<]+</a>\s*$", "", c.strip()).strip()
    for p in store.values():
        from .dzen import delivery_kind
        if any(marker in p.get("html", "") for marker in ("#новостивидео", "#дайджестновостей")):
            continue
        if delivery_kind(p.get("html", "")) != "новость":
            continue
        plain = _plain(p["html"]).strip()
        tail = plain.rsplit("\n", 1)[-1].strip()
        if tail not in NEWS_TAGS or p.get("reply") or p["id"] in skip:
            continue
        lines = [x for x in plain.split("\n") if x.strip()]
        if len(lines) < 3:
            continue
        title = re.sub(r"^[^\wА-Яа-яЁё«\"]+", "", lines[0]).strip()
        body_html = p["html"].split("\n", 1)[1] if "\n" in p["html"] else ""
        body_html = re.sub(r"\s*<a[^>]*>#[^<]+</a>\s*$", "", body_html.strip())
        body_html = re.sub(r"\s*👇 Продолжение — в ответе\s*", "\n", body_html).strip()
        complete = "Продолжение — в ответе" not in p["html"] or bool(conts.get(p["id"]))
        if conts.get(p["id"]):
            body_html += "\n\n" + conts[p["id"]]
        t = pd.Timestamp(p["t"]).tz_convert("Europe/Moscow")
        out.append({"id": p["id"], "title": title, "sport": NEWS_TAGS[tail], "t": t, "photo": p.get("photo"),
                    "photo_publishable":int(p["id"]) in eligible, "body": body_html.strip(), "complete": complete, "desc": " ".join(lines[1:3])[:240],
                    "url": f"news/{p['id']}-{slug(title)}.html"})
    return sorted(out, key=lambda x: x["t"], reverse=True)


def _news_page(n: dict, all_news: list[dict]) -> str:
    crumbs, bc = _crumbs("../", [("Главная", ""), ("Новости", "news/"), (SPORT_RU[n["sport"]], None)])
    paras = "".join(f"<p>{x}</p>" for x in n["body"].split("\n\n") if x.strip()).replace("\n", "<br>")
    more = [x for x in all_news if x["id"] != n["id"] and x["sport"] == n["sport"]][:4]
    cards = "".join(_news_card(x, "../") for x in more)
    canon = SITE + n["url"]
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": n["title"][:110], "datePublished": n["t"].isoformat(),
          "dateModified": n["t"].isoformat(), "inLanguage": "ru", "mainEntityOfPage": canon, "articleSection": SPORT_RU[n["sport"]],
          "publisher": {"@type": "Organization", "name": "АИ СТАВИТ", "url": SITE}, "author": {"@type": "Organization", "name": "АИ СТАВИТ"},
          **({"image": [n["photo"]]} if n["photo"] else {})}
    body = f"""{crumbs}<article class="post" data-view="news:{n['id']}">
<span class="tag">{EMOJI[n['sport']]} {SPORT_RU[n['sport']]} · {_date_ru(n['t'])}, {n['t']:%H:%M} МСК<span class="vw" data-views="news:{n['id']}"></span></span>
<h1>{H.escape(n['title']).encode('ascii','xmlcharrefreplace').decode('ascii')}</h1>
{f'<img class="cover" src="{H.escape(n["photo"])}" alt="{H.escape(n["title"])}" loading="eager">' if n['photo'] else ''}
<div class="body">{paras}</div>
<p class="muted small">Новость опубликована в Telegram-канале <a href="https://t.me/{CH}/{n['id']}">@{CH}</a>.</p>
<div class="row" style="margin-top:14px"><a class="btn gold" href="https://t.me/{CH}">📲 Все новости и прогнозы в Telegram</a><a class="btn ghost" href="../matches.html">📺 Матчи онлайн</a></div>
</article>
{f'<h2>Ещё новости: {SPORT_RU[n["sport"]].lower()}</h2><div class="grid">{cards}</div>' if cards else ''}"""
    return page("../", f"{n['title']} — новости спорта · АИ СТАВИТ", n["desc"] or n["title"], canon, body, "news", n["photo"], [ld, bc], "article")


def _news_card(n: dict, prefix: str) -> str:
    img = (f'<img src="{H.escape(n["photo"])}" alt="{H.escape(n["title"])}" loading="lazy" onerror="{PH_SWAP}" data-e="{EMOJI[n["sport"]]}">'
           if n["photo"] else f'<div class="ph">{EMOJI[n["sport"]]}</div>')
    return (f'<a class="card nc" href="{prefix}{n["url"]}">{img}<div class="b"><span class="tag">{EMOJI[n["sport"]]} {SPORT_RU[n["sport"]]} · '
            f'{n["t"].day} {MONTHS[n["t"].month - 1]}<span class="vw" data-views="news:{n["id"]}"></span></span><b>{H.escape(n["title"])}</b><p>{H.escape(n["desc"][:150])}…</p></div></a>')


# фото из Telegram со временем перестают открываться — вместо пустого квадрата показываем значок спорта
PH_SWAP = "const s=document.createElement('span');s.className='ph';s.textContent=this.dataset.e;this.replaceWith(s)"
SPORT_COLOR = {"football": "#2ecc71", "hockey": "#4aa3ff", "basketball": "#ff8a3d", "tennis": "#d4e157", "esports": "#b06bff"}
ARCHIVE_CSS = """<style>
.arch-f{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.arch-f button{font:700 13px Montserrat,system-ui,sans-serif;color:#cfd6ee;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.12);
  border-radius:999px;padding:7px 14px;cursor:pointer;transition:.15s}
.arch-f button.on,.arch-f button:hover{color:#0b1020;background:#ffc400;border-color:#ffc400}
.arch-d{margin:18px 0 8px;font:800 13px Montserrat,system-ui,sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#ffc400;
  display:flex;align-items:center;gap:10px}
.arch-d:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,rgba(255,196,0,.4),transparent)}
.arch{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.arch a{display:flex;align-items:center;gap:12px;padding:10px;border-radius:16px;text-decoration:none;color:#fff;
  background:rgba(255,255,255,.035);border:1px solid rgba(255,255,255,.08);transition:transform .15s,background .15s,border-color .15s}
.arch a:hover{transform:translateY(-2px);background:rgba(255,255,255,.07);border-color:rgba(255,196,0,.45)}
.arch img,.arch .ph{flex:none;width:78px;height:54px;border-radius:11px;object-fit:cover;background:#1b2240}
.arch .ph{display:grid;place-items:center;font-size:24px;background:linear-gradient(135deg,var(--c),#1b2240 75%)}
.arch .t{min-width:0;display:flex;flex-direction:column;gap:4px}
.arch .t b{font-size:14px;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.arch .m{font-size:11px;font-weight:700;color:#8f9bbf;display:flex;align-items:center;gap:6px}
.arch .m i{width:8px;height:8px;border-radius:50%;background:var(--c)}
@media (max-width:720px){.arch{grid-template-columns:1fr}.arch img,.arch .ph{width:68px;height:48px}}
</style>
"""


def _archive(news: list[dict], now: pd.Timestamp | None = None) -> str:
    """📚 Архив новостей: по дням, с миниатюрой фото, видом спорта и временем; фильтр по видам спорта."""
    if not news:
        return ""
    today = (now or pd.Timestamp.now(tz="Europe/Moscow")).tz_convert("Europe/Moscow").normalize()
    days: dict = {}
    for n in news:
        days.setdefault(n["t"].tz_convert("Europe/Moscow").normalize(), []).append(n)
    names_ = {0: "Сегодня", 1: "Вчера"}
    out = []
    for d, items in sorted(days.items(), reverse=True):
        ago = (today - d).days
        label = names_.get(ago, f"{d.day} {MONTHS[d.month - 1]}")
        rows = "".join(
            f'<a href="../{n["url"]}" data-s="{n["sport"]}" style="--c:{SPORT_COLOR.get(n["sport"], "#ffc400")}">'
            + (f'<img src="{H.escape(n["photo"])}" alt="" loading="lazy" onerror="{PH_SWAP}" data-e="{EMOJI[n["sport"]]}">'
               if n.get("photo") else f'<span class="ph">{EMOJI[n["sport"]]}</span>')
            + f'<span class="t"><b>{H.escape(n["title"])}</b><span class="m"><i></i>{SPORT_RU[n["sport"]]} · '
            f'{n["t"].tz_convert("Europe/Moscow"):%H:%M}</span></span></a>' for n in items)
        out.append(f'<div class="arch-day"><div class="arch-d">{label}</div><div class="arch">{rows}</div></div>')
    sports_ = [s for s in ("football", "hockey", "basketball", "tennis", "esports") if any(n["sport"] == s for n in news)]
    chips = '<button class="on" data-f="">Все</button>' + "".join(
        f'<button data-f="{s}">{EMOJI[s]} {SPORT_RU[s]}</button>' for s in sports_)
    js = """<script>(()=>{const f=document.querySelector('.arch-f');if(!f)return;f.onclick=e=>{const b=e.target.closest('button');if(!b)return;
f.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));const s=b.dataset.f;
document.querySelectorAll('.arch a').forEach(a=>a.style.display=!s||a.dataset.s===s?'':'none');
document.querySelectorAll('.arch-day').forEach(d=>d.style.display=[...d.querySelectorAll('a')].some(a=>a.style.display!=='none')?'':'none');};})();</script>"""
    return f'{ARCHIVE_CSS}<h2>📚 Архив новостей</h2><div class="arch-f">{chips}</div>{"".join(out)}{js}'


def _news_index(news: list[dict]) -> str:
    crumbs, bc = _crumbs("../", [("Главная", ""), ("Новости спорта", None)])
    blocks = ""
    for sp in ("football", "hockey", "basketball", "tennis", "esports"):
        items = [n for n in news if n["sport"] == sp][:6]
        if items:
            blocks += f'<h2 id="{sp}">{EMOJI[sp]} {SPORT_RU[sp]}</h2><div class="grid">{"".join(_news_card(n, "../") for n in items)}</div>'
    body = f"""{crumbs}<h1>Новости спорта <span>сегодня</span></h1>
<p class="lead">Главные новости футбола, хоккея, НБА, тенниса и киберспорта — коротко и по делу, каждый час. Из нашего Telegram-канала @{CH}.</p>
<h2>🆕 Свежие новости</h2><div class="grid">{"".join(_news_card(n, "../") for n in news[:12])}</div>{blocks}
{_archive(news[12:150])}"""
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Новости спорта", "url": SITE + "news/"}
    return page("../", "Новости спорта сегодня: футбол, хоккей, НБА, теннис — АИ СТАВИТ",
                "Свежие новости спорта каждый час: футбол, хоккей НХЛ и КХЛ, баскетбол НБА, теннис и киберспорт. Коротко, с фото и без воды.",
                SITE + "news/", body, "news", news[0]["photo"] if news else None, [ld, bc])


# ── прогнозы на матчи ─────────────────────────────────────────────────────────

def _pred_posts(store: dict[int, dict]) -> list[tuple[int, str, pd.Timestamp]]:
    return [(p["id"], _plain(p["html"]), pd.Timestamp(p["t"]).tz_convert("Europe/Moscow").normalize().tz_localize(None))
            for p in store.values() if not p.get("reply") and "ПРОГНОЗ" in p["html"][:200]]


def _find_post(cands: list, home: str, away: str, day: str) -> int | None:
    """Пост с прогнозом старого матча — по названиям команд (для матчей, которых уже нет в памяти бота)."""
    pat, d = f"{home} — {away}", pd.Timestamp(day)
    best = None
    for pid, text, t in cands:
        if pat in text and abs((t - d).days) <= 1:
            best = pid
    return best


def _events(m: dict) -> list[str]:
    """Ход завершённого матча с ESPN: голы, карточки, удаления (берём один раз и храним)."""
    cache = json.loads(EVENTS_FILE.read_text(encoding="utf-8")) if EVENTS_FILE.exists() else {}
    key = f"{m.get('sport', 'football')}|{m['id']}"
    if key in cache:
        return cache[key]
    return []


def fetch_events(items: list[dict], limit: int = 10) -> None:
    cache = json.loads(EVENTS_FILE.read_text(encoding="utf-8")) if EVENTS_FILE.exists() else {}
    done = 0
    for m in items:
        key = f"{m.get('sport', 'football')}|{m['id']}"
        if key in cache or not m.get("finished") or not m.get("path") or m.get("sport") == "tennis":
            continue
        if done >= limit:
            break
        done += 1
        try:
            d = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/{m['path']}/summary?event={m['id']}", timeout=20).json()
        except Exception:
            continue
        out = []
        if m.get("sport", "football") == "football":
            ru = {"goal": "⚽ Гол", "goal---header": "⚽ Гол головой", "goal---volley": "⚽ Гол с лёта", "goal---free-kick": "⚽ Гол со штрафного",
                  "penalty---scored": "⚽ Гол с пенальти", "own-goal": "⚽ Автогол", "yellow-card": "🟨 Жёлтая", "red-card": "🟥 Красная",
                  "penalty---missed": "❌ Незабитый пенальти", "penalty---saved": "🧤 Сейв на пенальти"}
            for e in d.get("keyEvents", []):
                k = (e.get("type") or {}).get("type", "")
                if k not in ru:
                    continue
                who = ", ".join(x["athlete"]["displayName"] for x in e.get("participants", [])[:1] if x.get("athlete"))
                team = (e.get("team") or {}).get("displayName", "")
                out.append(f"{(e.get('clock') or {}).get('displayValue', '')} {ru[k]}: {who}{' (' + team + ')' if team else ''}".strip())
        else:
            for p in d.get("plays", []):
                if p.get("scoringPlay") and (m.get("sport") == "hockey" or (p.get("scoreValue") or 0) >= 3):
                    out.append(f"{(p.get('period') or {}).get('displayValue', '')} {(p.get('clock') or {}).get('displayValue', '')} · "
                               f"{p.get('text', '')} ({p.get('awayScore')}:{p.get('homeScore')})")
            out = out[-25:]
        cache[key] = out[:40]
        time.sleep(0.3)
    EVENTS_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def _league_of(div, sport: str) -> str:
    """Название турнира по коду лиги из results.csv (для старых матчей, у которых в памяти бота его уже нет)."""
    from . import live
    try:
        return live._league({"div": str(div), "sport": sport}) if isinstance(div, str) and div else ""
    except Exception:
        return ""


def _matches(stores: dict, results: pd.DataFrame, store: dict[int, dict], now: pd.Timestamp) -> list[dict]:
    """Все матчи с прогнозом: свежие из памяти бота + завершённые из results.csv за 60 дней."""
    from . import live, sports
    from .site import _bot_block
    out = {}
    for m in stores.values():
        if not m.get("msg_id") or "ru" not in m.get("home", {}) or not m.get("main"):
            continue
        sport = m.get("sport", "football")
        path = f"soccer/{m['slug']}" if sport == "football" and m.get("slug") else (sports.LEAGUES.get(m.get("div"), ("",) * 5)[3] or "")
        btn = live._tracker(m, sport, m["home"]["ru"], m["away"]["ru"])
        out[(sport, str(m["id"]))] = {"id": str(m["id"]), "sport": sport, "home": m["home"]["ru"], "away": m["away"]["ru"],
            "hl": (m["home"].get("logo") or [None, None])[1] if isinstance(m["home"].get("logo"), list) else m["home"].get("logo"),
            "al": (m["away"].get("logo") or [None, None])[1] if isinstance(m["away"].get("logo"), list) else m["away"].get("logo"),
            "kickoff": pd.Timestamp(m["kickoff"]).tz_convert("Europe/Moscow"), "league": live._league(m), "msg": m["msg_id"],
            "selection_mode":m["main"].get("strategy"), "tip": m["main"]["label"], "odds": m["main"].get("odds"), "p": m["main"].get("p"), "bot": _bot_block(m),
            "path": path, "live": btn[1] if btn else None, "venue": m.get("venue")}
    try:   # ⚡ live-прогнозы: находим по тем же командам, чтобы показать на странице матча
        from . import pro
        lb = pro.live_bets()
        pairs = {(x["home"], x["away"]): x for x in out.values()}
        for _, r in lb.iterrows():
            mt = str(r.get("match") or "")
            h_, sep, a_ = mt.partition(" — ")
            m0 = pairs.get((h_, a_ if sep else ""))
            if m0 is not None:
                m0["lt"] = {"label": str(r.get("label") or ""), "odds": r.get("min_odds"), "p": r.get("p"),
                            "ok": str(r.get("hit")).lower() in ("true", "1", "1.0")}
    except Exception as e:
        print(f"  ! live на страницах матчей не собрались: {e}")
    if results is not None and len(results):
        recent = results[pd.to_datetime(results["date"]) >= (now.tz_localize(None).normalize() - pd.Timedelta(days=60))]
        cands = _pred_posts(store)
        for _, r in recent.iterrows():
            sport = r["sport"] if isinstance(r.get("sport"), str) else "football"
            key = (sport, str(r["id"]))
            hit = str(r["main_hit"]).lower() in ("true", "1", "1.0")
            if key in out:
                out[key].update(score=str(r["score"]), hit=hit, finished=True)
                continue
            msg = _find_post(cands, str(r["home"]), str(r["away"]), str(r["date"]))
            if not msg:
                continue
            out[key] = {"id": str(r["id"]), "sport": sport, "home": str(r["home"]), "away": str(r["away"]), "hl": None, "al": None,
                        "kickoff": pd.Timestamp(store[msg]["t"]).tz_convert("Europe/Moscow") + pd.Timedelta(hours=1),
                        "league": _league_of(r.get("div"), sport),
                        "msg": msg, "tip": str(r["main_label"]), "odds": float(r["main_odds"]) if pd.notna(r["main_odds"]) else None,
                        "p": None, "bot": None, "path": "", "live": None, "venue": None, "score": str(r["score"]), "hit": hit, "finished": True}
    for m in out.values():
        m["url"] = f"predictions/{m['kickoff']:%Y-%m-%d}-{slug(m['home'] + ' ' + m['away'], 60)}-{m['id']}.html"
        m.setdefault("finished", False)
    return sorted(out.values(), key=lambda m: m["kickoff"], reverse=True)



_RU_EVENT = [
    ("Slap Shot", "щелчок"), ("Wrist Shot", "кистевой бросок"), ("Tip-In", "подставление"),
    ("Snap Shot", "бросок"), ("Backhand", "неудобной"), ("Deflection", "рикошет"),
    ("Wrap Around", "обводка ворот"), ("Goal", "гол"), ("assists:", "передачи:"), ("assist:", "передача:"),
    ("none", "—"), ("Power Play", "большинство"), ("Short Handed", "меньшинство"),
    ("Penalty", "удаление"), ("Faceoff", "вбрасывание"), ("Save", "сейв"), ("Blocked Shot", "блок"),
    ("Giveaway", "потеря"), ("Takeaway", "отбор"), ("Icing", "проброс"), ("Offside", "офсайд"),
    ("1st", "1-й"), ("2nd", "2-й"), ("3rd", "3-й"), ("OT", "ОТ"), ("Period", "период"),
]


def _ru_event(text: str) -> str:
    """Событие матча с ESPN — по-русски (термины; имена игроков оставляем латиницей)."""
    out = text
    for en, ru in _RU_EVENT:
        out = out.replace(en, ru)
    return out


def _match_page(m: dict, store: dict[int, dict], all_m: list[dict]) -> str:
    from .sports import public_model_label
    title_teams = f"{m['home']} — {m['away']}"
    day = _date_ru(m["kickoff"])
    pred = store.get(m["msg"], {})
    pred={**pred,'html':public_model_label(pred.get('html',''))}
    thread = sorted([{**p,'html':public_model_label(p.get('html',''))} for p in store.values() if p.get("reply") == m["msg"]], key=lambda p: p["id"])
    if m.get('selection_mode')=='external_trial':
        from .source_trial import public_text
        pred['html']=public_text(pred.get('html',''))
        thread=[{**p,'html':public_text(p['html'])} for p in thread]
    analysis = [p for p in thread if "#live" not in p["html"][-60:] and "#итог" not in p["html"][-60:]]
    livep = [p for p in thread if p not in analysis]
    crumbs, bc = _crumbs("../", [("Главная", ""), ("Прогнозы", "predictions/"), (title_teams, None)])
    logo = lambda u: f'<img src="{H.escape(u)}" alt="" loading="lazy">' if u else ""
    from .pages_extra import team_url
    tl = lambda n: f'<a href="../{team_url(m["sport"], n)}" style="text-decoration:none">{H.escape(n)}</a>'
    sc = m.get("score", "").replace(":", " : ") if m.get("finished") else "vs"
    res = ""
    if m.get("finished"):
        res = f'<span class="badge {"ok" if m.get("hit") else "no"}">{"✅ Прогноз зашёл" if m.get("hit") else "❌ Прогноз не зашёл"}</span>'
    else:
        res = '<span class="badge wait">⏳ Матч ещё не сыгран</span>'
    lt = m.get("lt")
    liveline = ""
    if lt:
        ok = bool(lt.get("ok"))
        try:
            odds_lt = f"{float(lt.get('odds')):.2f}"
        except (TypeError, ValueError):
            odds_lt = "—"
        liveline = (f'<div class="card" style="margin-top:10px;border-color:rgba(124,58,237,.5);background:linear-gradient(90deg,rgba(124,58,237,.18),rgba(124,58,237,.04))">'
                    f'<b>⚡ LIVE-прогноз бота</b> · {H.escape(lt.get("label") or "")} · кэф {odds_lt}'
                    f'{f" · шанс {round((lt.get('p') or 0) * 100)}%" if lt.get("p") else ""} — '
                    f'<span class="badge {"ok" if ok else "no"}">{"✅ зашёл" if ok else "❌ не зашёл"}</span></div>')
    chances = ""
    b = m.get("bot")
    if b and b.get("markets"):
        rows = "".join(f'<div class="mr"><span>{H.escape(l)}</span><div class="mb"><i style="width:{p * 100:.0f}%;background:{"#2ecc71" if p >= .6 else "#ffc400" if p >= .45 else "#ff7a3d"}"></i></div>'
                       f'<span class="pc">{p * 100:.0f}%</span><span class="o">{f"{o:.2f}" if o else "—"}</span></div>' for l, p, o in b["markets"])
        sc_ = "".join(f'<span class="badge wait" style="margin:2px">{H.escape(s)} · {p * 100:.0f}%</span>' for s, p in (b.get("scores") or []))
        chances = (f'<h2>📊 Шансы по всем рынкам</h2><div class="card">{rows}'
                   f'{f"<p class=small style=margin-top:10px>Самые вероятные счета: {sc_}</p>" if sc_ else ""}'
                   f'{f"<p class=muted small>{H.escape(b["center"])}</p>" if b.get("center") else ""}</div>')
    ev = _events(m)
    game = ""
    if livep or ev:
        game = '<h2>🏟 Как прошёл матч</h2><div class="card tl">' + "".join(f'<div class="pre">{p["html"]}</div>' for p in livep) + \
               "".join(f"<div>{H.escape(_ru_event(e))}</div>" for e in ev) + "</div>"
    watch = (f'<a class="btn red" href="../{H.escape(m["live"].split("/betbot/")[-1])}">{"🎮 Счёт по картам" if m["sport"]=="esports" else "▶ Повтор матча" if m.get("finished") else "📺 Смотреть онлайн"}</a>'
             if m.get("live") else "")
    others = [x for x in all_m if x is not m and x["kickoff"].date() == m["kickoff"].date()][:8]
    pct = f" — шанс {m['p'] * 100:.0f}%" if m.get("p") else ""
    desc = (f"Прогноз на матч {title_teams} {day}: {m['tip']}{pct}, кэф {m['odds']:.2f}. " if m.get("odds") else f"Прогноз на матч {title_teams} {day}: {m['tip']}. ") + \
           (f"{m.get('league', '')}. Шансы команд, разбор, составы и ход игры онлайн." if not m.get("finished") else f"Итог {m.get('score', '')}. Разбор матча и ход игры.")
    ld = {"@context": "https://schema.org", "@type": "SportsEvent", "name": title_teams, "startDate": m["kickoff"].isoformat(),
          "sport": SPORT_RU.get(m["sport"], ""), "eventStatus": "https://schema.org/EventScheduled",
          "competitor": [{"@type": "SportsTeam", "name": m["home"]}, {"@type": "SportsTeam", "name": m["away"]}],
          "homeTeam": {"@type": "SportsTeam", "name": m["home"]}, "awayTeam": {"@type": "SportsTeam", "name": m["away"]},
          "description": desc, "url": SITE + m["url"], **({"location": {"@type": "Place", "name": m["venue"]}} if m.get("venue") else {})}
    body = f"""{crumbs}<span class="tag">{EMOJI.get(m['sport'], '')} {H.escape(m.get('league') or SPORT_RU.get(m['sport'], ''))} · {day}, {m['kickoff']:%H:%M} МСК</span>
<h1>Прогноз на матч {H.escape(title_teams)}: <span>{H.escape(m['tip'])}</span></h1>
<div class="card"><div class="teams">{logo(m.get('hl'))}<b>{tl(m['home'])}</b><span class="sc">{H.escape(sc)}</span><b>{tl(m['away'])}</b>{logo(m.get('al'))}</div>
<div style="text-align:center">{res}</div>
<div class="row" style="justify-content:center;margin-top:12px">{watch}<a class="btn gold" href="https://t.me/{CH}/{m['msg']}">📲 Прогноз в Telegram</a></div></div>
{liveline}
<h2>🎯 Прогноз бота</h2><div class="card pre">{pred.get('html') or H.escape(m['tip'])}</div>
{_betboom(f"{m['home']} — {m['away']}: {m['tip']}", m['tip'], m['home'], m['sport']) if not m.get('finished') else ''}
<div class="card" id="votes" data-m="{H.escape(m['id'])}" data-f="{'1' if m.get('finished') else '0'}" data-h="{('1' if m.get('hit') else '0') if m.get('finished') else ''}" style="margin-top:10px"></div>
{chances}
{''.join(f'<h2>🔎 Полный разбор матча</h2><div class="card pre">{p["html"]}</div>' for p in analysis[:2])}
{game}
{f'<h2>Другие прогнозы на {day}</h2><div class="grid">' + "".join(_match_card(x, "../") for x in others) + "</div>" if others else ""}"""
    img = pred.get("photo")
    odds = f", кэф {m['odds']:.2f}" if m.get("odds") else ""   # как ищут: «прогноз на матч … ставка … кэф»
    return page("../", f"Прогноз на матч {title_teams} {m['kickoff']:%d.%m.%Y}: ставка {m['tip']}{odds} — АИ СТАВИТ", desc, SITE + m["url"], body, "pred", img, [ld, bc], "article")


BB_SPORT = "https://betboom.ru/sport/"   # обычная ссылка на линию BetBoom (реферальная — только баннер на главной)


def bb_url(sport: str) -> str:
    return BB_SPORT + {"football": "football", "hockey": "hockey", "basketball": "basketball", "tennis": "tennis"}.get(sport, "")

def _utm(url: str, source: str = "site", medium: str = "button", content: str = "", campaign: str = "betbot") -> str:
    """Метки UTM для партнёрских ссылок BetBoom — видно, откуда пришли переходы и регистрации."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    parts = urlsplit(url)
    q = dict(parse_qsl(parts.query))
    q.update({"utm_source": source, "utm_medium": medium, "utm_campaign": campaign})
    if content:
        q["utm_content"] = content
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(q), parts.fragment))


def bb_search(home: str, sport: str = "") -> str:
    """Поиск BetBoom по команде: betboom.ru/search?query=… сразу показывает её матчи с коэффициентами."""
    import re
    from urllib.parse import quote
    words = [w for w in re.split(r"[\s.()]+", home or "") if len(w) >= (2 if sport == "tennis" else 3)]
    key = (words[-1] if sport == "tennis" else max(words, key=len)) if words else (home or "")   # теннис — по фамилии
    if re.search(r"[A-Za-z]", key) and not re.search(r"[А-Яа-яЁё]", key):   # в BetBoom всё по-русски: Brest → Брест
        from .names import translit
        key = translit(key)
    return _utm("https://betboom.ru/search?query=" + quote(key), "site", "search", content=sport)



def _betboom(bet: str, label: str, home: str, sport: str = "") -> str:
    """Кнопка «повторить ставку бота»: поиск BetBoom по команде (матч в списке сверху) + ставка копируется в буфер."""
    return (f'<a class="bbm" href="{bb_search(home, sport)}" target="_blank" rel="noopener sponsored" data-bet="{H.escape(bet)}" '
            f'onclick="try{{navigator.clipboard.writeText(this.dataset.bet)}}catch(e){{}}">💰 Поставить «{H.escape(label)}» в BetBoom'
            f'<small>Откроется BetBoom с этим матчем, ставка скопируется — выберите её. 18+</small></a>')


def _match_card(m: dict, prefix: str) -> str:
    st = (f'<span class="badge {"ok" if m.get("hit") else "no"}">{H.escape(m.get("score", ""))} {"✅" if m.get("hit") else "❌"}</span>' if m.get("finished")
          else f'<span>{m["kickoff"]:%d.%m %H:%M}</span>')
    card = (f'<a class="card mc" href="{prefix}{m["url"]}"><div class="t"><span>{EMOJI.get(m["sport"], "")} {H.escape(m.get("league") or SPORT_RU.get(m["sport"], ""))}</span>{st}</div>'
            f'<b>{H.escape(m["home"])} — {H.escape(m["away"])}</b><span class="p">🎯 {H.escape(m["tip"])}{f" · {m["odds"]:.2f}" if m.get("odds") else ""}'
            f'{f" · шанс {m["p"] * 100:.0f}%" if m.get("p") else ""}</span>'
            + (f'<span class="p" style="display:block;color:#c4b5fd;font-size:12px;margin-top:4px">⚡ LIVE: {H.escape(m["lt"]["label"])}'
               f'{f" · {float(m["lt"]["odds"]):.2f}" if m["lt"].get("odds") else ""}'
               f' {"✅" if m["lt"].get("ok") else "❌"}</span>' if isinstance(m.get("lt"), dict) else "")
            + '</a>')
    if m.get("finished"):
        return card
    # «Поставить»: BetBoom по реферальной ссылке; ставка бота копируется, чтобы быстро найти её в линии
    bet = f'{m["home"]} — {m["away"]}: {m["tip"]}'
    put = (f'<a class="put" href="{bb_search(m["home"], m["sport"])}" target="_blank" rel="noopener sponsored" data-bet="{H.escape(bet)}" title="Откроется BetBoom с этим матчем; ставка скопируется" '
           f'onclick="try{{navigator.clipboard.writeText(this.dataset.bet)}}catch(e){{}}"><span>Поставить</span><b>{H.escape(m["tip"])}'
           f'{f" · {m["odds"]:.2f}" if m.get("odds") else ""}</b><i>BetBoom →</i></a>')
    return f'<div class="mcw">{card}{put}</div>'


def _pred_index(ms: list[dict], now: pd.Timestamp) -> str:
    crumbs, bc = _crumbs("../", [("Главная", ""), ("Прогнозы на матчи", None)])
    upcoming = sorted([m for m in ms if not m.get("finished") and m["kickoff"] > now - pd.Timedelta(hours=3)], key=lambda m: m["kickoff"])
    done = [m for m in ms if m.get("finished")][:60]
    try:   # ⚡ live-ставки: дописываем в карточку того же матча, одиночных — максимум 3
        from . import pro
        by, order = {}, []
        for _, r in pro.live_bets().tail(40).iterrows():
            if str(r.get("hit")) in ("", "nan", "None"):
                continue
            mt = str(r.get("match") or "")
            h_, sep, a_ = mt.partition(" — ")
            fin = r.get("final")
            fin = "" if fin is None or (isinstance(fin, float) and fin != fin) else str(fin)
            lv = {"label": str(r.get("label") or ""), "odds": pd.to_numeric(r.get("min_odds"), errors="coerce"),
                  "ok": str(r["hit"]).lower() in ("true", "1", "1.0")}
            key = (h_ or mt, a_ if sep else "")
            if key not in by:
                by[key] = lv
                order.append((key, lv, str(r["date"])[:10], fin))
        used = set()
        for m in done:
            key = (m["home"], m["away"])
            if key in by and key not in used:
                m["lt"] = by[key]
                used.add(key)
        extra = []
        for key, lv, day, fin in order:
            if key in used:
                continue
            if len(extra) >= 3:
                break
            extra.append({"sport": "", "league": "⚡ LIVE-ставка", "home": key[0], "away": key[1],
                          "tip": lv["label"], "odds": lv["odds"], "p": None, "score": fin,
                          "hit": lv["ok"], "finished": True, "url": "live.html", "date": day,
                          "live_only": True})
        done = extra + done
        done.sort(key=lambda m: str(m.get("date") or ""), reverse=True)
    except Exception as e:
        print(f"  ! live в результатах не собрались: {e}")
    hits = sum(1 for m in done if m.get("hit"))
    body = f"""{crumbs}<h1>Прогнозы на спорт <span>на сегодня и завтра</span></h1>
<p class="lead">Бесплатные прогнозы на футбол, хоккей, баскетбол и теннис от искусственного интеллекта: шансы по всем рынкам, разбор каждого матча и честный итог. Из последних {len(done)} прогнозов зашло {hits}.</p>
<h2>⏳ Ближайшие матчи</h2><div class="grid">{"".join(_match_card(m, "../") for m in upcoming) or '<div class="card muted">Новые прогнозы появляются за час до начала матча.</div>'}</div>
<h2>✅ Последние результаты</h2><div class="grid">{"".join(_match_card(m, "../") for m in done)}</div>"""
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Прогнозы на спорт", "url": SITE + "predictions/"}
    return page("../", "Прогнозы на спорт сегодня бесплатно: футбол, хоккей, НБА, теннис — АИ СТАВИТ",
                "Бесплатные прогнозы на сегодня от ИИ: футбол, хоккей НХЛ, баскетбол НБА, теннис. Шансы, коэффициенты, разбор матча и честная статистика.",
                SITE + "predictions/", body, "pred", None, [ld, bc])


# ── сборка ────────────────────────────────────────────────────────────────────

def _rss(news: list[dict], ms: list[dict], store: dict[int, dict], now: pd.Timestamp, *, feed_name="rss.xml") -> str:
    """docs/rss.xml — последние новости и прогнозы (RSS 2.0, полный текст в content:encoded).
    Её забирают Дзен, читалки новостей, агрегаторы и поисковики."""
    from email.utils import format_datetime
    x = lambda s: H.escape(str(s or ""), quote=False)
    items = []
    for n in news[:40]:
        if feed_name.startswith('rss-vk') and not n.get('photo'):continue
        # ASCII-safe source metadata; new native-source links may use vk.cc.
        is_vk = feed_name.startswith('rss-vk')
        item_link = SITE+n['vk_article_url'] if is_vk and n.get('vk_article_url') else (SITE+n['url'] if feed_name=='rss-vk-article.xml' else n.get('rss_link') or SITE+n['url'])
        if is_vk and n.get('rss_source_link'):
            item_link=n['rss_source_link']
        item_title = re.sub(r'^[^\wА-Яа-яЁё«"]+', '', n['title']) if is_vk else n['title']
        item_guid = n.get('vk_guid',SITE+n['url']) if is_vk else SITE+n['url']
        if is_vk and n.get('vk_compact_rss'):
            # Keep the complete article and footer in one HTML text node.
            # Character references stay inside CDATA until the HTML decoder.
            from .vk_rss import announcement
            from .vk_rss import import_caption
            body=import_caption(n)
        elif feed_name == "rss-vk.xml":
            # Keep paragraph breaks inside one text node. Importers that strip
            # tags and whitespace-only nodes otherwise concatenate <p> blocks.
            from .vk_rss import wall_description
            text=wall_description(n) if n.get('vk_article_url') else n['body'].strip()
            body = '<pre style="white-space:pre-wrap;font:inherit">' + H.escape(text) + '</pre>'
        elif feed_name == "rss-vk-article.xml":
            from .vk_rss import wall_description
            body = "\n\n".join(f"<p>{H.escape(_plain(p)).replace(chr(10), '<br>')}</p>" for p in wall_description(n).split("\n\n") if p.strip())
        else:
            body = "".join(f"<p>{H.escape(p)}</p>" for p in n["body"].split(chr(10) * 2) if p.strip())
        photo_html = (f'<img src="{H.escape(n["photo"], quote=True)}" width="{int(n.get("photo_width", 800))}" height="{int(n.get("photo_height", 450))}" alt="{H.escape(n["title"], quote=True)}">' if n.get('photo') else '')
        if photo_html and feed_name.startswith("rss-vk"):
            photo_html += "\n\n"
        description = _plain(n['body']) if feed_name.startswith('rss-vk') else n['desc']
        if is_vk:
            from .vk_rss import announcement
            description = H.unescape(re.sub(r"<[^>]+>", "", body)) if n.get("vk_compact_rss") else announcement(n)
        items.append((pd.Timestamp(n["t"]), f"""<item><title>{x(item_title)}</title><link>{x(item_link)}</link><guid isPermaLink="true">{x(item_guid)}</guid>
<pubDate>{format_datetime(pd.Timestamp(n['t']).to_pydatetime())}</pubDate><category>{x(SPORT_RU.get(n['sport'], 'Спорт'))}</category>
<description>{x(description)}</description><content:encoded>{('<![CDATA['+(photo_html+body).replace(']]>',']]&gt;')+']]>') if is_vk and n.get('vk_compact_rss') else x(photo_html + body)}</content:encoded>
{f'<enclosure url="{x(n["photo"])}" type="image/jpeg" length="{int(n.get("photo_bytes") or 0)}"/><img>{x(n["photo"])}</img><media:content url="{x(n["photo"])}" type="image/jpeg" medium="image"/><media:thumbnail url="{x(n["photo"])}"/>' if n.get('photo') else ''}</item>"""))
    for m in [m for m in ms if not m.get("finished")][:30]:
        post = store.get(int(m["msg"])) if str(m.get("msg", "")).isdigit() else None
        when = pd.Timestamp(post["t"]) if post else pd.Timestamp(m["kickoff"]) - pd.Timedelta(hours=1)
        title = f"Прогноз на матч {m['home']} — {m['away']}: {m['tip']}"
        desc = (f"{m.get('league', '')} · {_date_ru(m['kickoff'])}, {m['kickoff']:%H:%M} МСК. Прогноз бота: {m['tip']}"
                + (f", кэф {m['odds']:.2f}" if m.get("odds") else "") + (f", шанс {m['p'] * 100:.0f}%" if m.get("p") else "") + ".")
        html = (post or {}).get("html") or H.escape(desc)
        photo = (post or {}).get("photo")
        items.append((when, f"""<item><title>{x(title)}</title><link>{SITE}{m['url']}</link><guid isPermaLink="true">{SITE}{m['url']}</guid>
<pubDate>{format_datetime(when.to_pydatetime())}</pubDate><category>Прогнозы</category>
<description>{x(desc)}</description><content:encoded><![CDATA[{(f'<img src="{photo}">' if photo else '') + html.replace(chr(10), '<br>')}]]></content:encoded>
{f'<enclosure url="{x(photo)}" type="image/jpeg" length="0"/>' if photo else ''}</item>"""))
    items.sort(key=lambda it: it[0], reverse=True)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">
<channel><title>{'АИ СТАВИТ — свежие новости спорта' if feed_name.startswith('rss-vk') else 'АИ СТАВИТ — прогнозы на спорт и новости'}</title><link>{SITE}</link>
<description>{'Свежие новости спорта с иллюстрациями к публикациям.' if feed_name.startswith('rss-vk') else 'Бесплатные прогнозы на футбол, хоккей, НБА и теннис от искусственного интеллекта, честная статистика и свежие новости спорта.'}</description>
<language>ru</language><lastBuildDate>{format_datetime(now.to_pydatetime())}</lastBuildDate>
<atom:link href="{SITE}{feed_name}" rel="self" type="application/rss+xml"/>
<image><url>{SITE}icon-192.png</url><title>АИ СТАВИТ</title><link>{SITE}</link></image>
{chr(10).join(it[1] for it in items[:60])}
</channel></rss>
"""
    return xml.encode('ascii','xmlcharrefreplace').decode('ascii') if feed_name.startswith('rss-vk') else xml


def _vk_results(store: dict, now: pd.Timestamp) -> list[dict]:
    """RSS also delivers finished-match cards while wall photo upload is blocked."""
    activation = DATA / 'vk_results_since.txt'
    if not activation.exists():
        return []
    since = pd.Timestamp(activation.read_text(encoding='utf-8').strip())
    out = []
    for pid, post in store.items():
        text = _plain(post.get('html', '')).strip()
        if not re.search(r'(?<!\w)#итог(?!\w)', text, re.I) or not post.get('photo'):
            continue
        when = pd.Timestamp(post['t'])
        if not since <= when <= now or now - when > pd.Timedelta(hours=24):
            continue
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            continue
        sport = next((sport for tag, sport in NEWS_TAGS.items() if tag in text), None)
        if not sport:
            sport = next((s for s, icon in [('football','⚽'),('hockey','🏒'),('basketball','🏀'),('tennis','🎾'),('esports','🎮')] if icon in text), 'football')
        out.append(dict(id=int(pid), title=lines[0], body='\n\n'.join(line for line in lines[1:] if not line.strip().startswith('#')),
                        desc=text, sport=sport, t=when, photo=post['photo'], complete=True,
                        kind='result', url='vk-articles/'+str(pid)+'.html'))
    return out


def _vk_rss(news: list[dict], now: pd.Timestamp, *, article=False) -> str:
    """Native VK import feed: only new illustrated news, never the old backlog."""
    since = pd.Timestamp((DATA / "vk_rss_since.txt").read_text(encoding="utf-8").strip())
    if since.tzinfo is None:
        raise ValueError("VK RSS start timestamp must include a timezone")
    article_since = DATA / "vk_rss_article_since.txt"
    if article and article_since.exists():
        since = max(since, pd.Timestamp(article_since.read_text(encoding="utf-8").strip()))
    from .growth_campaigns import saved_digest
    digest=saved_digest()
    if digest:
        news=[n for n in news if n['title']!=digest['title']]+[digest]
    from .vk_rss import is_news
    selected = [n for n in news if is_news(n) and n.get("photo_publishable",True) and n.get("photo") and n.get("complete", True) and since <= pd.Timestamp(n["t"]) <= now
                and now - pd.Timestamp(n["t"]) <= pd.Timedelta(hours=24)]
    probe = DATA / "vk_rss_probe.json"
    if probe.exists():
        entry = json.loads(probe.read_text(encoding="utf-8"))
        published = pd.Timestamp(entry["t"])
        if entry.get("photo_publishable") is True and since <= published <= now and now - published <= pd.Timedelta(hours=24):
            selected.append(entry)
    seed = DATA / "vk_rss_article_seed.json"
    if seed.exists():
        entry = json.loads(seed.read_text(encoding="utf-8"))
        published = pd.Timestamp(entry["t"])
        if entry.get("photo_publishable") is True and since <= published <= now and now - published <= pd.Timedelta(hours=24):
            selected.append(entry)
    illustrated = []
    transport_file = DATA / 'vk_rss_ascii_since.txt'
    transport_since = pd.Timestamp(transport_file.read_text(encoding='utf-8').strip()) if transport_file.exists() else None
    unified_file=DATA/'vk_rss_unified_since.txt'
    unified_since=pd.Timestamp(unified_file.read_text(encoding='utf-8').strip()) if unified_file.exists() else None
    footer_file=DATA/'vk_rss_footer_since.txt'
    footer_since=pd.Timestamp(footer_file.read_text(encoding='utf-8').strip()) if footer_file.exists() else None
    caption_file=DATA/'vk_rss_caption_since.txt'
    caption_since=pd.Timestamp(caption_file.read_text(encoding='utf-8').strip()) if caption_file.exists() else None
    format_file = DATA / "vk_rss_format_since.txt"
    format_since = pd.Timestamp(format_file.read_text(encoding="utf-8").strip()) if format_file.exists() else None
    links_file = DATA / "vk_rss_links.json"
    links = json.loads(links_file.read_text(encoding="utf-8")) if links_file.exists() else {}
    old_links = dict(links)
    for n in selected:
        if format_since is not None and pd.Timestamp(n["t"]) >= format_since:
            from .vk_rss import prepare
            from .vk import ShortLinkError
            try:
                n = prepare(n, links)
            except ShortLinkError:
                print(f"  ! VK RSS: новость {n['id']} ожидает короткую ссылку")
                continue
        image = DOCS / "rss-images" / f"{int(n['id'])}.jpg"
        from .vk_rss import image_valid,public_image_ready
        if image.exists() and not image_valid(image.read_bytes()):
            image.unlink()
        if not image.exists():
            from .postimg import as_jpeg
            try:
                response = requests.get(n["photo"], headers=UA, timeout=15)
                response.raise_for_status()
                data = as_jpeg(response.content)
                if not image_valid(data):
                    raise ValueError("not a valid full-size image")
                image.parent.mkdir(parents=True, exist_ok=True)
                temporary = image.with_suffix(".tmp")
                temporary.write_bytes(data)
                temporary.replace(image)
            except (requests.RequestException, ValueError):
                print(f"  ! VK RSS: изображение новости {n['id']} пока недоступно")
                continue
        n={**n, "photo": SITE + f"rss-images/{int(n['id'])}.jpg", "photo_bytes": image.stat().st_size}
        from PIL import Image
        try:
            with Image.open(image) as picture:n['photo_width'],n['photo_height']=picture.size
        except OSError:
            print(f"  VK RSS: повреждена обложка {n['id']} — новость отложена")
            continue
        # Also fix queued older entries; keep their GUIDs/links unchanged so
        # already imported posts are not deliberately published a second time.
        if caption_since is not None and now>=caption_since:
            n['vk_compact_rss']=True
        unified=unified_since is None or pd.Timestamp(n['t'])>=unified_since
        if unified or (article and (transport_since is None or pd.Timestamp(n['t'])>=transport_since)):
            from .vk_rss import article_page
            path=f"vk-articles/{int(n['id'])}.html"
            (DOCS/'vk-articles').mkdir(parents=True,exist_ok=True)
            n['vk_article_url']=path
            if footer_since is not None and pd.Timestamp(n['t'])>=footer_since:
                n['vk_native_link']=True
            # Publish the source even if shortening has to wait until next pass.
            (DOCS/path).write_text(article_page(n),encoding='ascii')
            if n.get('vk_native_link'):
                from .vk import _short, ShortLinkError
                try:
                    source_url=SITE+path
                    if (DATA/'vk_rss_full_since.txt').exists():
                        from .vk_rss import public_source_ready
                        source_url+='?v=full-news-2'
                        if not public_source_ready(source_url,n['photo']):
                            print(f"  VK RSS: источник {n['id']} ожидает публикации страницы и обложки")
                            continue
                    source_short=_short(source_url,{'vk_shortlinks':links})
                except ShortLinkError:
                    print(f"  ! VK RSS: новость {n['id']} ожидает короткий адрес источника")
                    continue
                n['rss_source_link']='https://'+source_short
            if unified_since is not None and unified:
                # Every URI VK may use now points to the same ASCII-safe source.
                n['vk_guid']=SITE+path
        if not public_image_ready(n['photo'],cache=True):
            print(f"  VK RSS: обложка {n['id']} не подтверждена на сайте — новость отложена")
            continue
        illustrated.append(n)
    if links != old_links:
        links_file.write_text(json.dumps(links, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return _rss(illustrated, [], {}, now, feed_name="rss-vk-article.xml" if article else "rss-vk.xml")


def build(stores: dict, results: pd.DataFrame, now: pd.Timestamp, max_pages: int = 25) -> dict:
    """Синхронизирует канал, пишет страницы новостей и прогнозов, sitemap.xml и robots.txt.
    Возвращает блоки для главной (свежие новости и ближайшие прогнозы)."""
    from . import source_trial
    source_trial.remap(stores)
    store = sync_channel(max_pages)
    news = _news(store)
    ms = _matches(stores, results, store, now)
    fetch_events(ms)
    changed = 0
    for n in news[:400]:
        changed += _write(DOCS / n["url"], _news_page(n, news))
    changed += _write(DOCS / "news" / "index.html", _news_index(news))
    for m in ms:
        changed += _write(DOCS / m["url"], _match_page(m, store, ms))
    changed += _write(DOCS / "predictions" / "index.html", _pred_index(ms, now))
    from . import pages_extra
    extra = pages_extra.build_teams(ms, news, now) + pages_extra.build_school()
    from . import growth
    extra += growth.build(news, ms, now)
    _write(DOCS / "tools.html", pages_extra.build_tools())
    extra += ["tools.html", "top.html", "leagues.html"]
    try:   # подборки под запросы «прогнозы на футбол сегодня», «прогнозы на РПЛ», «экспресс дня» и т.д.
        from . import hubs
        extra += hubs.build(ms, now)
    except Exception as e:
        print(f"  ! подборки прогнозов не собрались: {e}")
    try:   # «Итоги дня» с картинкой для репостов
        from . import recap_page
        extra += recap_page.build(results, now)
    except Exception as e:
        print(f"  ! итоги дня не собрались: {e}")
    try:   # страницы турниров (таблица и расписание) — тоже в поиск
        from . import directory
        extra += [f"league.html?p={x['p'].replace('/', '%2F')}" for x in directory._leagues()]
    except Exception:
        pass
    urls = [("", "hourly", "1.0"), ("matches.html", "hourly", "0.9"), ("predictions/", "hourly", "0.9"), ("news/", "hourly", "0.9"), ("feed.html", "hourly", "0.6")]
    # чистка: прогнозы вне окна и старые новости (иначе копятся тысячи страниц-сирот)
    keep_pred = {m["url"] for m in ms}
    for f in (DOCS / "predictions").glob("*.html"):
        if f.name != "index.html" and f"predictions/{f.name}" not in keep_pred:
            try:
                f.unlink()
            except OSError:
                pass
    keep_news = {n["url"] for n in news[:400]}
    for f in (DOCS / "news").glob("*.html"):
        if f.name != "index.html" and f"news/{f.name}" not in keep_news:
            try:
                if now.timestamp() - f.stat().st_mtime > 30 * 86400:
                    f.unlink()
            except OSError:
                pass
    sm = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u, f, pr in urls:
        sm.append(f"<url><loc>{SITE}{u}</loc><changefreq>{f}</changefreq><priority>{pr}</priority></url>")
    for n in news[:400]:
        sm.append(f"<url><loc>{SITE}{n['url']}</loc><lastmod>{n['t']:%Y-%m-%d}</lastmod><priority>0.6</priority></url>")
    for u in extra:
        sm.append(f"<url><loc>{SITE}{u}</loc><changefreq>daily</changefreq><priority>0.6</priority></url>")
    for m in ms:
        sm.append(f"<url><loc>{SITE}{m['url']}</loc><lastmod>{m['kickoff']:%Y-%m-%d}</lastmod><priority>{'0.8' if not m.get('finished') else '0.5'}</priority></url>")
    # «смотреть онлайн» на каждый матч (betbot/watch.py): имя файла начинается с даты матча
    sm.append(f"<url><loc>{SITE}watch/</loc><changefreq>hourly</changefreq><priority>0.9</priority></url>")
    for f in sorted((DOCS / "watch").glob("20*.html")):
        sm.append(f"<url><loc>{SITE}watch/{f.name}</loc><lastmod>{f.name[:10]}</lastmod><priority>0.8</priority></url>")
    sm.append("</urlset>")
    try:
        _write(DOCS / "rss.xml", _rss(news, ms, store, now))
        vk_items = news
        _write(DOCS / "rss-vk.xml", _vk_rss(vk_items, now))
        _write(DOCS / "rss-vk-article.xml", _vk_rss(vk_items, now, article=True))
    except Exception as e:
        print(f"  ! RSS не собралась: {e}")
    _write(DOCS / "sitemap.xml", "\n".join(sm))
    _write(DOCS / "robots.txt", f"User-agent: *\nAllow: /\nDisallow: /betbot/admin.html\nDisallow: /betbot/profile.html\n\nSitemap: {SITE}sitemap.xml\n")
    print(f"Страницы сайта: новостей {len(news)}, прогнозов {len(ms)}, изменено {changed}")
    upcoming = sorted([m for m in ms if not m.get("finished") and m["kickoff"] > now - pd.Timedelta(hours=2)], key=lambda m: m["kickoff"])[:6]
    return {"news": "".join(_news_card(n, "") for n in news[:6]), "preds": "".join(_match_card(m, "") for m in upcoming)}
