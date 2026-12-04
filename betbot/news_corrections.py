"""Reviewed corrections survive stale public Telegram caches and site rebuilds."""
import json
from pathlib import Path

FILE=Path(__file__).resolve().parents[1]/'data/news_corrections.json'


def apply(store):
    if not FILE.exists():return store
    corrections=json.loads(FILE.read_text(encoding='utf-8'))
    for key,correction in corrections.items():
        pid=int(key)
        if pid not in store:continue
        store[pid]={**store[pid],'html':correction['html'],**({'photo':correction['photo']} if 'photo' in correction else {})}
    return store
