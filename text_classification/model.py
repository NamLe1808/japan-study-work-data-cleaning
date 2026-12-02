"""Small trainable multinomial model for Vietnamese text, using the standard library."""

from collections import Counter
from math import log
import re

if __package__:
    from .training_examples import EXAMPLES
else:
    from training_examples import EXAMPLES


def features(text):
    tokens = re.findall(r"[^\W_]+", text.lower())
    return set(tokens) | {f'{a} {b}' for a, b in zip(tokens, tokens[1:])}


class TextModel:
    def __init__(self, human_examples=()):
        counts = {label: Counter() for label in EXAMPLES}
        self.human_counts = {label: 0 for label in EXAMPLES}
        reviewed_texts = set()
        for label, texts in EXAMPLES.items():
            for text in texts:
                counts[label].update(features(text))
        for text, label in human_examples:
            reviewed_texts.add(text)
            counts[label].update({feature: 3 for feature in features(text)})
            self.human_counts[label] += 1
        self.reviewed_text_count = len(reviewed_texts)
        self.has_reviews = bool(reviewed_texts)
        self.vocabulary = set().union(*counts.values())
        alpha = 0.75
        self.log_weights = {
            label: self._log_weights(words, alpha) for label, words in counts.items()
        }
        self.base_scores = {label: log(alpha / (words.total() + alpha * len(self.vocabulary)))
                            for label, words in counts.items()}

    def _log_weights(self, words, alpha):
        denominator = words.total() + alpha * len(self.vocabulary)
        return {term: log((count + alpha) / denominator) for term, count in words.items()}

    def score(self, text):
        terms = sorted(features(text) & self.vocabulary)
        # Limit how strongly a long text can concentrate the distribution.
        scale = max(5, len(terms)) ** 0.5
        scores = {}
        for label, weights in self.log_weights.items():
            scores[label] = sum(weights.get(term, self.base_scores[label]) for term in terms) / scale
        return scores, len(terms)

    def strongest_cues(self, text, leader, runner_up):
        """Return the source terms that contributed most to this pair's score gap."""
        first, second = self.log_weights[leader], self.log_weights[runner_up]
        terms = features(text) & self.vocabulary
        deltas = {term: first.get(term, self.base_scores[leader]) -
                  second.get(term, self.base_scores[runner_up]) for term in terms}
        ranked = sorted(deltas, key=lambda term: (-deltas[term], -len(term), term))
        return [term for term in ranked if deltas[term] > 0.25 and (len(term) > 2 or ' ' in term)][:3]
