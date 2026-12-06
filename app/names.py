"""Find existing customers whose name is close to a new one (pronunciation or spelling slips),
so the owner can confirm 'same person or new?' before a near-duplicate is created."""
from difflib import SequenceMatcher
import re

_SOUNDS = (('ee', 'i'), ('oo', 'u'), ('aa', 'a'), ('sh', 's'), ('th', 't'), ('dh', 'd'), ('ph', 'f'),
           ('bh', 'b'), ('kh', 'k'), ('gh', 'g'), ('z', 's'), ('w', 'v'), ('y', 'i'))


def _key(name):
    text = re.sub(r'[^a-z ]', '', name.casefold())
    for a, b in _SOUNDS:
        text = text.replace(a, b)
    text = re.sub(r'(.)\1+', r'\1', text)  # Rameshh -> Ramesh
    return ' '.join(text.split())


def similar_names(name, rows, limit=3, threshold=0.8):
    """Rows (dicts with 'name') that sound like `name`, best first; exact matches are excluded."""
    wanted = _key(name or '')
    if not wanted:
        return []
    scored = []
    for row in rows:
        if row['name'].casefold().strip() == name.casefold().strip():
            continue
        other = _key(row['name'])
        if not other:
            continue
        words, other_words = wanted.split(), other.split()
        partial = words[0] == other_words[0] and (set(words) <= set(other_words) or set(other_words) <= set(words))
        score = 1.0 if wanted == other else max(SequenceMatcher(None, wanted, other).ratio(), 0.9 if partial else 0)
        if score >= threshold:
            scored.append((score, row))
    scored.sort(key=lambda pair: -pair[0])
    return [row for _, row in scored[:limit]]
