"""导轨滑动与落锁声。未推到底时只有滑动声。"""
import json
from pathlib import Path

cue = json.loads(Path(__file__).with_name('latch.json').read_text(encoding='utf-8'))
DUR = cue['duration']


def score(S):
    fx = S.bus('slide', highpass=95)
    fx.add(S.whoosh(cue['stop'] - cue['start'], start=340, end=930, peak=.43, pan=.3),
           cue['start'], gain=.12)
    if cue['depth'] == cue['fullDepth']:
        fx.add(S.click(.7), cue['lock'], gain=.7)
        fx.add(S.impact(.08), cue['lock'], gain=.18)
    S.master(lufs=-23, ceiling_db=-3)
