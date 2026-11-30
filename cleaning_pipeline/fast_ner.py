"""Equivalent CRF features for pinned Underthesea 9.5.0, without quadratic scans.

The upstream template evaluator rebuilds every full sentence column for each
feature at each token. Here only the one/two tokens needed by a feature are read.
Models, templates, function implementations, tokenization and context are intact.
No monkey-patching of installed packages or truncation of input is performed.
"""
from functools import lru_cache
from importlib import import_module
from importlib.metadata import version
import re


@lru_cache(maxsize=256)
def parse_template(syntax):
    match = re.fullmatch(r'T\[(-?\d+)(?:,(-?\d+))?\](?:\[(\d+)\])?(?:\.(\w+))?', syntax)
    if match is None:
        raise ValueError('Unsupported Underthesea feature template')
    first, last, column, function = match.groups()
    return int(first), int(last) if last is not None else None, int(column or 0), function


def sentence_features(sentence, template, apply_function):
    specifications = [(syntax, *parse_template(syntax)) for syntax in template]
    count = len(sentence)
    result = []
    for index in range(count):
        features = []
        for syntax, first, last, column, function in specifications:
            begin = index + first
            if begin < 0:
                value = 'BOS'
            elif begin >= count or (last is not None and index + last >= count):
                value = 'EOS'
            else:
                if last is None:
                    value = sentence[begin][column]
                else:
                    # Match Python slice semantics of the upstream column slice.
                    value = ' '.join(row[column] for row in sentence[begin:index + last + 1])
                if function is not None:
                    value = apply_function(function, value)
            features.append(f'{syntax}={value}')
        result.append(features)
    return result


@lru_cache(maxsize=1)
def stages():
    stages = []
    for name, predictor in [('pos_tag', 'CRFPOSTagPredictor'),
                            ('chunking', 'CRFChunkingPredictor'), ('ner', 'CRFNERPredictor')]:
        model_module = import_module(f'underthesea.pipeline.{name}.model_crf')
        feature_module = import_module(f'underthesea.pipeline.{name}.tagged_feature')
        model = getattr(model_module, predictor).Instance()
        stages.append((model, feature_module.apply_function))
    return stages


def ner(sentence):
    from underthesea import ner as original_ner, word_tokenize
    if version('underthesea') != '9.5.0':
        return original_ner(sentence)
    tokens = [(word,) for word in word_tokenize(sentence)]
    for model, apply_function in stages():
        features = sentence_features([(*token, 'X') for token in tokens],
                                     model.transformer.template, apply_function)
        tags = model.model.tag(features)
        tokens = [(*token, tag) for token, tag in zip(tokens, tags)]
    return tokens
