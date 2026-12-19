"""Explicit background sound and final audio processing for the local composer."""
from __future__ import annotations
import math
from .errors import NTFError
from .media import probe, project_path

MAX_LAYERS = 8
DUCK_FIELDS = {'db', 'ramp_seconds', 'merge_gap_seconds'}
MIX_FIELDS = ('start_seconds', 'trim_start', 'duration_seconds', 'loop', 'volume',
              'fade_in_seconds', 'fade_out_seconds', 'duck')
LAYER_FIELDS = {'path', *MIX_FIELDS}
ENVELOPE_SAMPLES = 64


def _number(raw, name, default=0.0, label='background_audio'):
    value = raw.get(name, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise NTFError('background_audio_invalid', f'{label}: {name} must be a finite nonnegative number.')
    return float(value)


def _duck(raw, label):
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise NTFError('background_audio_invalid', f'{label}: duck must be an object with db, ramp_seconds and merge_gap_seconds.')
    unknown = sorted(set(raw) - DUCK_FIELDS)
    if unknown:
        raise NTFError('background_audio_invalid', f'{label}: unknown duck field {", ".join(unknown)}.',
                       {'allowed': sorted(DUCK_FIELDS)})
    db = raw.get('db', -10)
    if isinstance(db, bool) or not isinstance(db, (int, float)) or not math.isfinite(db) or not -60 <= db <= 0:
        raise NTFError('background_audio_invalid', f'{label}: duck.db must be between -60 and 0.')
    ramp = _number(raw, 'ramp_seconds', .6, label)
    if not 0 < ramp <= 5:
        raise NTFError('background_audio_invalid', f'{label}: duck.ramp_seconds must be greater than 0 and at most 5.')
    return {'db': float(db), 'ramp_seconds': ramp, 'merge_gap_seconds': _number(raw, 'merge_gap_seconds', 1.5, label)}


def _layer(root, raw, total, cache, label):
    if not isinstance(raw, dict) or not raw.get('path'):
        raise NTFError('background_audio_invalid', f'{label} requires a resolved project-local audio path.')
    path = project_path(root, raw['path'])
    info = probe(path)
    _misspelled(raw, label, LAYER_FIELDS | {'asset_id', 'kind', 'sha256'} | set(info))
    available = info.get('audio_duration_seconds', info.get('duration_seconds', 0))
    if not info.get('has_audio') or not available:
        raise NTFError('background_audio_invalid', f'{label}: selected background media has no measurable audio.')
    start = _number(raw, 'start_seconds', label=label)
    trim = _number(raw, 'trim_start', label=label)
    if start >= total or trim >= available:
        raise NTFError('background_audio_invalid', f'{label}: start or trim is beyond the available timeline.')
    loop = raw.get('loop', False)
    if not isinstance(loop, bool):
        raise NTFError('background_audio_invalid', f'{label}: loop must be true or false.')
    duration = _number(raw, 'duration_seconds', total-start if loop else min(available-trim, total-start), label)
    if duration <= 0 or duration > total-start+1e-6:
        raise NTFError('background_audio_invalid', f'{label}: duration must fit inside the film window.')
    if not loop and duration > available-trim+1e-6:
        raise NTFError('background_audio_short', f'{label}: media is too short; shorten its duration or explicitly enable loop.')
    fade_in = _number(raw, 'fade_in_seconds', label=label)
    fade_out = _number(raw, 'fade_out_seconds', label=label)
    if fade_in+fade_out > duration+1e-6:
        raise NTFError('background_audio_invalid', f'{label}: fades must fit inside its duration.')
    cache[str(path)] = info
    return {'path': str(path), 'start_seconds': start, 'trim_start': trim,
            'duration_seconds': duration, 'loop': loop, 'volume': _number(raw, 'volume', .15, label),
            'fade_in_seconds': fade_in, 'fade_out_seconds': fade_out, 'duck': _duck(raw.get('duck'), label),
            'metadata': info}


def _misspelled(raw, label, known):
    """Reject a key that differs from a mix field by one typed character, such as ``ducn`` for ``duck``.

    Other keys are left alone: once selection is resolved, a layer also carries the
    asset's own metadata, whose names are open-ended and can merely resemble a mix field.
    """
    for key in raw:
        if key in known or not isinstance(key, str):
            continue
        name = key.replace('_', '').lower()
        match = next((field for field in MIX_FIELDS if _one_typo_apart(name, field.replace('_', '').lower())), None)
        if match:
            raise NTFError('background_audio_invalid', f'{label}: unknown field {key}; did you mean {match}?',
                           {'field': key, 'suggested': match})


def _one_typo_apart(a, b):
    """Whether one inserted, deleted or replaced character, or two swapped neighbours, separates the names."""
    if a == b:   # the same name in another case
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) != len(b):
        shorter, longer = (a, b) if len(a) < len(b) else (b, a)
        return any(longer[:index] + longer[index + 1:] == shorter for index in range(len(longer)))
    differing = [index for index, (x, y) in enumerate(zip(a, b)) if x != y]
    return len(differing) == 1 or (len(differing) == 2 and differing[1] == differing[0] + 1
                                   and a[differing[0]] == b[differing[1]] and a[differing[1]] == b[differing[0]])


def _merge(windows, gap):
    merged = []
    for start, end in sorted(windows):
        if merged and start - merged[-1][1] < gap:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def plan_background(root, raw, total, cache, voice_windows=()):
    """Plan one background layer (an object) or several (a list).

    A layer with ``duck`` is lowered by ``duck.db`` while narration plays; the
    narration windows closer than ``merge_gap_seconds`` count as one window.
    """
    if raw is None:
        return None
    if isinstance(raw, list):
        if not 1 <= len(raw) <= MAX_LAYERS:
            raise NTFError('background_audio_invalid', f'background_audio list needs 1 to {MAX_LAYERS} layers.')
        items = [(item, f'background_audio[{index}]') for index, item in enumerate(raw)]
    else:
        items = [(raw, 'background_audio')]
    layers = []
    for item, label in items:
        layer = _layer(root, item, total, cache, label)
        if layer['duck']:
            layer['duck']['windows'] = [[round(start, 3), round(end, 3)]
                                        for start, end in _merge(voice_windows, layer['duck']['merge_gap_seconds'])]
        layers.append(layer)
    return layers if isinstance(raw, list) else layers[0]


def _gain(layer):
    """The volume filter: constant, or a per-frame envelope that dips under narration.

    The envelope reaches the full dip at each window's start, ramping down over
    ``ramp_seconds`` before it and back up over ``ramp_seconds`` after its end.
    Times are local to the layer, whose stream starts at its own start_seconds.
    ``eval=frame`` holds one value for a whole frame, and frames of a decoded file
    span tens of milliseconds, so the envelope gets frames of its own short length.
    """
    duck = layer['duck']
    if not duck:
        return f"volume={layer['volume']}"
    ramp, offset, length = duck['ramp_seconds'], layer['start_seconds'], layer['duration_seconds']
    terms = []
    for start, end in duck['windows']:
        start, end = start - offset, end - offset
        if end + ramp <= 0 or start - ramp >= length:
            continue
        terms.append(f'clip(min((t-({start - ramp:.3f}))/{ramp:.3f},(({end + ramp:.3f})-t)/{ramp:.3f}),0,1)')
    if not terms:
        return f"volume={layer['volume']}"
    while len(terms) > 1:   # a balanced max() tree keeps the expression shallow for long films
        terms = [f'max({a},{b})' for a, b in zip(terms[::2], terms[1::2])] + (terms[-1:] if len(terms) % 2 else [])
    depth = 1 - 10 ** (duck['db'] / 20)
    return (f"asetnsamples=n={ENVELOPE_SAMPLES},"
            f"volume='{layer['volume']:.5f}*(1-{depth:.5f}*{terms[0]})':eval=frame")


def final_audio_arguments(settings, background, total, stems=False, *, audio_index=0, cut_samples=None):
    """FFmpeg inputs and filters for the final mix, plus the stem labels to write.

    Input audio_index is the scene audio (narration and kept native sound); each
    background layer is the next input. Stems are taken before loudness
    processing, so compare their levels with each other rather than with the film.
    """
    layers = background if isinstance(background, list) else ([background] if background else [])
    inputs, filters, stem_labels = [], [], []
    voice = f'[{audio_index}:a:0]'
    if cut_samples is not None:
        # 硬切列表逐段换算时间戳时会舍入。按实际采样计时，并把尾端对齐到全片窗口。
        filters.append(voice + f'asetpts=N/SR/TB,atrim=end_sample={cut_samples},apad=whole_len={cut_samples}[timed]')
        voice = '[timed]'
    if stems:
        filters.append(voice + 'asplit=2[voice][stem_voice]')
        voice = '[voice]'
        stem_labels.append(('voice', '[stem_voice]'))
    beds = []
    for index, layer in enumerate(layers, 1):
        if layer['loop']:
            inputs += ['-stream_loop', '-1']
        inputs += ['-i', layer['path']]
        duration = layer['duration_seconds']
        chain = (f"[{audio_index + index}:a:0]atrim=start={layer['trim_start']}:duration={duration},asetpts=PTS-STARTPTS,"
                 'aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,'
                 f"{_gain(layer)}")
        if layer['fade_in_seconds']:
            chain += f",afade=t=in:st=0:d={layer['fade_in_seconds']}"
        if layer['fade_out_seconds']:
            chain += f",afade=t=out:st={duration-layer['fade_out_seconds']}:d={layer['fade_out_seconds']}"
        delay = round(layer['start_seconds']*48000)
        chain += f',adelay=delays={delay}S:all=1,apad,atrim=duration={total}'
        label = f'[bed{index}]'
        if stems:
            chain += f',asplit=2{label}[stem_bed{index}]'
            stem_labels.append((f'background-{index:02d}', f'[stem_bed{index}]'))
        else:
            chain += label
        filters.append(chain)
        beds.append(label)
    stream = voice
    if beds:
        filters.append(f"{voice}{''.join(beds)}amix=inputs={1 + len(beds)}:duration=first:dropout_transition=0:normalize=0[mixed]")
        stream = '[mixed]'
    loudness = settings.get('audio_loudness_lufs')
    if loudness is not None:
        filters.append(f"{stream}loudnorm=I={loudness}:TP={settings['audio_true_peak_db']}:LRA=9[master]")
    elif beds:
        filters.append(f'{stream}alimiter=limit=0.95:level=0:latency=1[master]')
    elif stems or cut_samples is not None:
        filters.append(f'{stream}anull[master]')
    return inputs, ';'.join(filters) if filters else None, stem_labels
