"""Age cut can be switched off and preferred places come first in the queue."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bot"))

import descobrir  # noqa: E402


def job(key, fonte, local, score=1, publicada=None):
    return key, {"id": key, "status": "nova", "fonte": fonte, "local": local, "score": score,
                 "publicada": publicada, "titulo": "Desenvolvedor Junior"}


class QueuePriority(unittest.TestCase):
    def test_preferred_place_beats_linkedin_and_score(self):
        fila = {"vagas": dict([job("a", "linkedin", "remoto", 9), job("b", "solides", "Natal/RN (presencial)", 1),
                               job("c", "solides", "Internacional - Curitiba", 5)])}
        cfg = {"prioridade_local": ["natal", "rn"], "embargo_dias": 0}
        self.assertEqual([v["id"] for v in descobrir.pendentes(fila, cfg)], ["b", "a", "c"])

    def test_without_preference_the_order_is_unchanged(self):
        fila = {"vagas": dict([job("b", "solides", "Natal/RN", 1), job("a", "linkedin", "remoto", 9)])}
        self.assertEqual([v["id"] for v in descobrir.pendentes(fila)], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
