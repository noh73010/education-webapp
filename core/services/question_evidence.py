"""Publish only audit notes that still match the full question content."""
import json
import hashlib
from functools import lru_cache
from django.contrib.staticfiles import finders
from pathlib import Path

from core.services.content_review import content_fingerprint


@lru_cache(maxsize=1)
def evidence_catalog():
    path = Path(__file__).resolve().parents[1] / 'data/realtor_evidence.json'
    return json.loads(path.read_text(encoding='utf-8'))


@lru_cache(maxsize=256)
def image_digest(path, modified_ns):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def question_evidence(mission):
    entry = evidence_catalog().get(mission.external_id)
    if not entry or entry['fingerprint'] != content_fingerprint(mission):
        return None
    if entry.get('image'):
        image = getattr(mission, 'question_image', None)
        if not image or image.static_path != entry['image']['path']:
            return None
        path = finders.find(image.static_path)
        if not path:
            return None
        try:
            digest = image_digest(path, Path(path).stat().st_mtime_ns)
        except OSError:
            return None
        if digest != entry['image']['sha256']:
            return None
    return entry
