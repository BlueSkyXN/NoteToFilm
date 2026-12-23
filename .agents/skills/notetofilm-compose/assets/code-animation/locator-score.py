"""机柜定位的示意配乐。点击在左，亮灯在右，音效与画面共用动作时点。"""
import json
from pathlib import Path

cues = json.loads(Path(__file__).with_name('locator.json').read_text(encoding='utf-8'))
click = cues['click']
light = click + cues['response']
focus = light + cues['hold']
DUR = focus + cues['tail']


def score(S):
    keys = S.bus('keys', gain=.34, highpass=100)
    action = S.bus('action')
    keys.add(S.keys(['D3', 'A3', 'E4'], 1.6, index=.65), .08)
    action.add(S.mallet('A4', .45), cues['select'], gain=.32, pan=-.4)
    keys.add(S.keys(['G3', 'D4'], .55, index=.7), click - .85)
    action.add(S.click(.7), click, gain=.43, pan=-.35)
    # 点击后留白。回答落在第一次亮灯上，后续闪烁不重复提示。
    action.add(S.mallet('D5', .72, material='vibes'), light, gain=.55, pan=.4)
    action.add(S.mallet('A5', .65, material='vibes'), light + .15, gain=.21, pan=.4)
    keys.add(S.keys(['G3', 'B3', 'D4'], .8, index=.7), focus)
    keys.add(S.keys(['D3', 'A3', 'E4', 'F#4'], 1.45, index=.5), focus + 1)
    S.master(lufs=-19, ceiling_db=-2)
