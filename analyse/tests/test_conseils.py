"""Les conseils et les mots : complets, propres, et dits sans juger."""
from __future__ import annotations

import random
import re

import pytest
import resumes as R
from test_longgame import BAD_TEXT, strings

from analyse import axes, conseils
from analyse.roles import JUNGLE

#: ce qu'on n'écrit jamais à l'écran (l'outil d'entraînement et le premier « tour » ne sont pas visés)
FORBIDDEN = re.compile(
    r"vis-à-vis|matchup|\bclears?\b|full clear|\btempo\b|\bcycles?\b|uptime|\brat[ée]e?s?\b|à cause de|\bsetup\b|\bmacro\b|"
    r"\brotations?\b|\berreurs?\b|\bfautes?\b|aurais|moyenne|coupé ton|\(e\)|·e|—|"
    r"tu (?:es|étais|restes) (?:\w+ )?(?:mort|morte|parti|partie|arrivé|arrivée|prêt|prête|caché|cachée|seul|seule)\b", re.I)


def words(text: str) -> int:
    return max(len(s.split()) for s in re.split(r"(?<=[.!?])\s+", text)) if text else 0


def readable(text: str, where: object = "") -> None:
    assert not FORBIDDEN.search(text), (FORBIDDEN.search(text), text, where)
    assert not BAD_TEXT.search(text), (BAD_TEXT.search(text), text, where)
    assert words(text) <= 25, (words(text), text, where)


def shown(block: dict) -> list[str]:
    """Ce qui se lit à l'écran : tout sauf les identifiants."""
    codes = {"id", "state", "cause", "level", "rule", "scene", "tone", "tab", "case", "from", "game", "here",
             "axis", "kind", "way"}
    return [text for where, text in strings(block) if where.rsplit("/", 1)[-1] not in codes]


def tables() -> list[str]:
    rows = [t for step in JUNGLE.CONSEILS.values() for lines in step.values() if lines for t in lines]
    rows += [t for step in JUNGLE.TITLES.values() for t in step.values()] + list(JUNGLE.EVEN_TITLES.values())
    rows += list(JUNGLE.UNEVEN_TITLES.values()) + [t.format(foe="Vi") for t in JUNGLE.SILENT.values()]
    rows += [r[1] for r in JUNGLE.LADDER] + [r[2] for r in JUNGLE.LADDER]
    return rows + [conseils.MORE, conseils.HOLDS, JUNGLE.WARDS % 3, JUNGLE.WARDS_UNKNOWN, JUNGLE.REFERRAL]


def test_tables_are_complete_and_readable():
    assert len(JUNGLE.STEPS) == 7
    assert set(JUNGLE.CONSEILS) == set(JUNGLE.STEPS) == set(JUNGLE.TITLES) == set(JUNGLE.GENERAL)
    for step, causes in JUNGLE.CONSEILS.items():
        assert set(causes) | {None} == set(JUNGLE.TITLES[step])
        assert JUNGLE.GENERAL[step] in causes
        for cause, lines in causes.items():
            assert (step, cause) == ("ganks", "suivi") or len(lines) == len(conseils.LEVELS)
            for level in conseils.LEVELS:
                assert JUNGLE.advice(step, cause, level)
    for text in tables():
        readable(text)


def test_advice_falls_back_without_inventing():
    assert JUNGLE.advice("clear", None, "debuter") == JUNGLE.CONSEILS["clear"]["trou"][0]
    assert JUNGLE.advice("clear", "jamais vu", "autre") == JUNGLE.CONSEILS["clear"]["trou"][0]
    # L'autre jungler suit tes ganks : c'est le conseil de l'étape qui en parle.
    assert JUNGLE.advice("ganks", "suivi", "pro") == JUNGLE.CONSEILS["pister"]["reparti"][2]


def test_a_cause_changes_the_advice():
    """Deux causes d'une même étape ne disent jamais la même chose, au même niveau."""
    for step, causes in JUNGLE.CONSEILS.items():
        for i in range(3):
            said = [lines[i] for cause, lines in causes.items() if lines]
            twins = 1 if step == "avance" and i == 2 else 0        # « camps » et « creux » : la même chose à faire, au plus haut
            assert len(set(said)) == len(said) - twins, step


@pytest.mark.parametrize("champion", ["Evelynn", "Vi", "Kha'Zix", None])
def test_names_are_joined_correctly(champion):
    row = axes.states(R.mes(), R.digest())["clear"]
    text = JUNGLE.say("clear", row, champion)
    who = {"Evelynn": "qu'Evelynn", None: "que l'autre jungler"}.get(champion, "que %s" % champion)
    assert text == "Même vitesse %s sur le premier tour." % who


def test_words_over_many_games():
    """Sur 300 parties tirées au sort, à la suite : aucun mot interdit, aucune phrase de plus de 25 mots."""
    rnd, past, seen = random.Random(9), [], set()
    for i in range(300):
        d = R.drawn(rnd, i)
        a = R.analysis(d, rnd.choice([None, "top", "mid", "bot", "jungle"]), rnd.choice(["clear", "shared", "low"]),
                       [rnd.randint(-3000, 3000) for _ in range(20)] if rnd.random() < 0.7 else None)
        block = axes.build({}, a, d, past[-25:], rnd.choice(["", "silver", "platinum", "diamond"]))
        past.append(d)
        for text in shown(block):
            readable(text, d)
            seen.add(text)
        if block["main"]:
            m = block["main"]
            told = "%s %s %s" % (m["title"], m["why"], m["do"]["text"])
            assert len(told.split()) <= 70, told
    for text in shown(axes.overview(past)):
        readable(text)
    assert len(seen) > 800
