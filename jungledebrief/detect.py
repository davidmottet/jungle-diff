"""Détection des icônes de champions sur une image de minimap.

On connaît les 10 champions de la partie. Pour chacun, deux indices sont
combinés :

1. son portrait, recadré en disque, cherché par corrélation normalisée ;
2. l'anneau de couleur de son équipe (bleu ou rouge) autour de l'icône.

La taille des icônes et le rayon de l'anneau ne sont pas connus d'avance : ils
sont calibrés sur quelques images de la partie.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

DET_W = 384            # largeur de travail, en pixels
INNER = 0.78           # part du diamètre de l'icône utilisée pour comparer le portrait
MIN_STD = 5.0          # en dessous de cet écart-type local, la zone est trop unie pour compter
RING_BASE = 0.6        # facteur appliqué au score quand aucun anneau n'est visible
RING_FULL = 0.5        # part d'anneau visible à partir de laquelle le score n'est plus réduit
BG_GAIN = 2.5          # sévérité envers ce qui ressemble au décor immobile
OWNER_MARGIN = 0.10    # écart de score à partir duquel une icône « appartient » à un autre champion

# Fenêtres de couleur des anneaux, en HSV d'OpenCV (H sur 0..180).
RING_HSV = {
    "blue": {"h": [(88, 118)], "s_min": 105, "v_min": 85},
    "red": {"h": [(160, 180), (0, 10)], "s_min": 90, "v_min": 85},
}


def to_det(frame: np.ndarray) -> np.ndarray:
    """Ramène une image de minimap à la largeur de travail (BGR float32)."""
    h, w = frame.shape[:2]
    if w != DET_W:
        new_h = max(8, int(round(h * DET_W / w)))
        interp = cv2.INTER_AREA if w > DET_W else cv2.INTER_CUBIC
        frame = cv2.resize(frame, (DET_W, new_h), interpolation=interp)
    return frame.astype(np.float32)


def team_masks(det: np.ndarray) -> dict[str, np.ndarray]:
    """Pour chaque équipe, les pixels qui ont la couleur de ses anneaux (0 ou 1)."""
    hsv = cv2.cvtColor(np.clip(det, 0, 255).astype(np.uint8), cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    out = {}
    for team, spec in RING_HSV.items():
        hue = np.zeros(h.shape, bool)
        for lo, hi in spec["h"]:
            hue |= (h >= lo) & (h <= hi)
        out[team] = (hue & (s >= spec["s_min"]) & (v >= spec["v_min"])).astype(np.float32)
    return out


@dataclass
class Candidate:
    x: float       # centre, en fraction de la largeur (0..1)
    y: float       # centre, en fraction de la hauteur (0..1)
    score: float   # score combiné (portrait x anneau)
    zncc: float = 0.0
    ring: float = 0.0


@dataclass
class Prepared:
    img: np.ndarray
    var: np.ndarray
    rings: dict[str, np.ndarray] = field(default_factory=dict)


class IconMatcher:
    """Cherche les portraits (et les anneaux) sur une image de minimap."""

    def __init__(self, portraits: dict[str, np.ndarray], diameter: float, zoom: float = 0.9,
                 teams: dict[str, str] | None = None, ring_radius: float | None = None):
        self.diameter = float(diameter)
        self.zoom = float(zoom)
        self.teams = teams or {}
        self.ring_radius = ring_radius
        n = int(round(diameter * INNER))
        if n % 2 == 0:
            n += 1
        self.n = max(7, n)
        n = self.n
        mask = np.zeros((n, n), np.float32)
        cv2.circle(mask, (n // 2, n // 2), n // 2, 1.0, -1)
        self.mask = mask
        self.mask3 = np.repeat(mask[:, :, None], 3, axis=2)
        self.count = float(mask.sum())
        self.templates: dict[str, tuple[np.ndarray, float]] = {}
        for name, img in portraits.items():
            self.templates[name] = self._template(img)
        self._ring_kernel = self._make_ring_kernel(ring_radius) if ring_radius else None
        # Corrélation « habituelle » de chaque portrait avec le décor (tourelles, relief) :
        # ce qui ne bouge jamais n'est pas un champion.
        self.background: dict[str, np.ndarray] = {}

    def _template(self, portrait: np.ndarray) -> tuple[np.ndarray, float]:
        s = min(portrait.shape[:2])
        k = max(8, int(round(s * self.zoom * INNER)))
        o_y = (portrait.shape[0] - k) // 2
        o_x = (portrait.shape[1] - k) // 2
        crop = portrait[o_y:o_y + k, o_x:o_x + k, :3]
        interp = cv2.INTER_AREA if k >= self.n else cv2.INTER_CUBIC
        t = cv2.resize(crop, (self.n, self.n), interpolation=interp).astype(np.float32)
        mean = (t * self.mask3).sum(axis=(0, 1)) / self.count
        tm = (t - mean) * self.mask3
        var = float((tm * tm).sum())
        return tm, max(var, 1e-6)

    @staticmethod
    def _make_ring_kernel(radius: float) -> np.ndarray:
        half = int(np.ceil(radius + 2))
        yy, xx = np.mgrid[-half:half + 1, -half:half + 1]
        rr = np.hypot(xx, yy)
        k = ((rr >= radius - 1.3) & (rr <= radius + 1.3)).astype(np.float32)
        return k / max(1.0, float(k.sum()))

    def ring_maps(self, det: np.ndarray, radius: float | None = None) -> dict[str, np.ndarray]:
        """Pour chaque équipe : part de l'anneau qui a la bonne couleur, pour chaque centre possible."""
        kernel = self._ring_kernel if radius is None else self._make_ring_kernel(radius)
        if kernel is None:
            return {}
        half = kernel.shape[0] // 2
        out = {}
        for team, m in team_masks(det).items():
            padded = cv2.copyMakeBorder(m, half, half, half, half, cv2.BORDER_CONSTANT, value=0)
            out[team] = cv2.matchTemplate(padded, kernel, cv2.TM_CCORR)
        return out

    def prepare(self, det: np.ndarray) -> Prepared:
        """Calcule ce qui ne dépend pas du champion."""
        p = self.n // 2
        img = cv2.copyMakeBorder(det, p, p, p, p, cv2.BORDER_REPLICATE)
        var = cv2.matchTemplate(img * img, self.mask3, cv2.TM_CCORR)
        for c in range(3):
            s1 = cv2.matchTemplate(np.ascontiguousarray(img[:, :, c]), self.mask, cv2.TM_CCORR)
            var = var - s1 * s1 / self.count
        return Prepared(img, var, self.ring_maps(det))

    def zncc_map(self, name: str, prepared: Prepared) -> np.ndarray:
        tm, tvar = self.templates[name]
        num = cv2.matchTemplate(prepared.img, tm, cv2.TM_CCORR)
        floor = self.count * 3.0 * MIN_STD * MIN_STD
        score = num / np.sqrt(np.maximum(prepared.var, floor) * tvar)
        score[prepared.var < floor] = 0.0
        return score

    def score_maps(self, name: str, prepared: Prepared) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
        """(score combiné, corrélation du portrait, part d'anneau) pour chaque centre possible."""
        zncc = self.zncc_map(name, prepared)
        score = zncc
        bg = self.background.get(name)
        if bg is not None and bg.shape == zncc.shape:
            score = np.minimum(zncc, (zncc - bg) * BG_GAIN)
        ring = prepared.rings.get(self.teams.get(name, ""))
        if ring is None:
            return score.copy(), zncc, None
        factor = RING_BASE + (1.0 - RING_BASE) * np.clip(ring / RING_FULL, 0.0, 1.0)
        return score * factor, zncc, ring

    def learn_background(self, dets: list[np.ndarray]) -> None:
        """Apprend, sur des images réparties dans la partie, ce qui ressemble en permanence à chaque portrait."""
        if len(dets) < 8:
            self.background = {}
            return
        stacks: dict[str, list[np.ndarray]] = {name: [] for name in self.templates}
        for det in dets:
            prepared = self.prepare(det)
            for name in self.templates:
                stacks[name].append(self.zncc_map(name, prepared).astype(np.float16))
        self.background = {name: np.clip(np.median(np.stack(v), axis=0).astype(np.float32), 0.0, 1.0)
                           for name, v in stacks.items()}

    def candidates(self, det: np.ndarray, k: int = 6, threshold: float = 0.3,
                   names: list[str] | None = None, exclusive: bool = True) -> dict[str, list[Candidate]]:
        """Les k meilleures positions de chaque champion sur l'image."""
        prepared = self.prepare(det)
        h, w = det.shape[:2]
        radius = max(2, int(self.n * 0.6))
        out: dict[str, list[Candidate]] = {}
        for name in (names or list(self.templates)):
            score, zncc, ring = self.score_maps(name, prepared)
            found: list[Candidate] = []
            for _ in range(k):
                _, best, _, loc = cv2.minMaxLoc(score)
                if best < threshold:
                    break
                x, y = loc
                found.append(Candidate((x + 0.5) / w, (y + 0.5) / h, float(best),
                                       float(zncc[y, x]), float(ring[y, x]) if ring is not None else 0.0))
                cv2.circle(score, (x, y), radius, -1.0, -1)
            out[name] = found
        if exclusive:
            self._drop_owned(out, w, h)
        return out

    def _drop_owned(self, cands: dict[str, list[Candidate]], w: int, h: int) -> None:
        """Retire les candidats posés sur l'icône d'un autre champion nettement mieux reconnu."""
        reach = 0.35 * self.diameter
        tops = [(name, c) for name, v in cands.items() for c in v[:1]]
        for name, v in cands.items():
            kept = []
            for c in v:
                owned = False
                for other, o in tops:
                    if other == name:
                        continue
                    if (np.hypot((c.x - o.x) * w, (c.y - o.y) * h) <= reach
                            and o.score >= c.score + OWNER_MARGIN):
                        owned = True
                        break
                if not owned:
                    kept.append(c)
            cands[name] = kept

    def best(self, det: np.ndarray) -> dict[str, Candidate | None]:
        c = self.candidates(det, k=1, threshold=-1.0, exclusive=False)
        return {name: (v[0] if v else None) for name, v in c.items()}


@dataclass
class Calibration:
    diameter: float                  # taille de référence des icônes, en pixels de travail
    zoom: float                      # part du portrait visible dans l'icône
    ring_radius: float | None        # rayon de l'anneau d'équipe, en pixels de travail
    ring_seen: float                 # part moyenne d'anneau vue sur les détections nettes
    typical: dict[str, float]        # score d'une bonne détection, par champion
    quality: float                   # score moyen obtenu (0..1)
    tried: list[tuple[float, float, float]]

    def to_json(self) -> dict:
        return {"diameter": self.diameter, "zoom": self.zoom, "ring_radius": self.ring_radius,
                "ring_seen": self.ring_seen, "typical": self.typical, "quality": self.quality,
                "tried": self.tried}

    @staticmethod
    def from_json(d: dict) -> "Calibration":
        return Calibration(d["diameter"], d["zoom"], d.get("ring_radius"), d.get("ring_seen", 0.0),
                           d.get("typical", {}), d.get("quality", 0.0), [tuple(t) for t in d.get("tried", [])])


def _evaluate(portraits, dets, diameter, zoom) -> tuple[float, dict[str, list[Candidate]]]:
    m = IconMatcher(portraits, diameter, zoom)
    per_champ: dict[str, list[Candidate]] = {name: [] for name in portraits}
    for det in dets:
        for name, cand in m.best(det).items():
            if cand is not None:
                per_champ[name].append(cand)
    tops = [float(np.percentile([c.score for c in v], 75)) if v else 0.0 for v in per_champ.values()]
    return (float(np.mean(tops)) if tops else 0.0), per_champ


def _calibrate_ring(portraits, teams, dets, diameter, zoom) -> tuple[float | None, float]:
    """Cherche le rayon où l'on voit le mieux l'anneau d'équipe autour des détections nettes."""
    m = IconMatcher(portraits, diameter, zoom)
    confident: list[tuple[int, str, int, int]] = []
    for i, det in enumerate(dets):
        for name, cand in m.best(det).items():
            if cand is not None and cand.score >= 0.75 and teams.get(name) in RING_HSV:
                h, w = det.shape[:2]
                confident.append((i, teams[name], int(cand.x * w), int(cand.y * h)))
    if len(confident) < 6:
        return None, 0.0
    best_r, best_v = None, 0.0
    r = 0.50 * m.n
    while r <= 1.00 * m.n:
        vals = []
        maps = [m.ring_maps(det, radius=r) for det in dets]
        for i, team, x, y in confident:
            rm = maps[i][team]
            y0, y1 = max(0, y - 1), min(rm.shape[0], y + 2)
            x0, x1 = max(0, x - 1), min(rm.shape[1], x + 2)
            vals.append(float(rm[y0:y1, x0:x1].max()))
        v = float(np.mean(vals))
        if v > best_v:
            best_r, best_v = r, v
        r += 0.5
    if best_v < 0.30:
        return None, best_v
    return float(best_r), best_v


def calibrate(portraits: dict[str, np.ndarray], dets: list[np.ndarray],
              teams: dict[str, str] | None = None,
              frac_range: tuple[float, float] = (0.045, 0.125)) -> Calibration:
    """Trouve la taille des icônes, le cadrage des portraits et le rayon des anneaux."""
    if not dets:
        raise ValueError("aucune image pour la calibration")
    teams = teams or {}
    w = dets[0].shape[1]
    tried: list[tuple[float, float, float]] = []
    coarse = dets[:: max(1, len(dets) // 6)][:6]
    best = (-1.0, 0.0, 0.9)
    lo, hi = frac_range[0] * w, frac_range[1] * w
    d = lo
    while d <= hi + 1e-6:
        q, _ = _evaluate(portraits, coarse, d, 0.9)
        tried.append((round(d, 2), 0.9, round(q, 4)))
        if q > best[0]:
            best = (q, d, 0.9)
        d *= 1.10
    _, d0, _ = best
    best = (-1.0, d0, 0.9)
    for zoom in (0.65, 0.75, 0.85, 0.95, 1.0, 0.9):
        for d in (d0 * 0.90, d0 * 0.95, d0, d0 * 1.05, d0 * 1.10):
            q, _ = _evaluate(portraits, coarse, d, zoom)
            tried.append((round(d, 2), zoom, round(q, 4)))
            if q > best[0]:
                best = (q, d, zoom)
    _, d1, z1 = best
    ring_radius, ring_seen = _calibrate_ring(portraits, teams, dets, d1, z1)
    final = IconMatcher(portraits, d1, z1, teams=teams, ring_radius=ring_radius)
    per_champ: dict[str, list[float]] = {name: [] for name in portraits}
    for det in dets:
        for name, cand in final.best(det).items():
            if cand is not None:
                per_champ[name].append(cand.score)
    typical = {name: (float(np.percentile(v, 85)) if v else 0.0) for name, v in per_champ.items()}
    quality = float(np.mean(list(typical.values()))) if typical else 0.0
    # Un champion presque toujours recouvert par un autre (duo de bot lane) obtient un score
    # « habituel » trop bas : on ne descend pas sous 85 % du niveau médian des autres.
    if typical:
        floor = 0.85 * float(np.median(list(typical.values())))
        typical = {name: max(v, floor) for name, v in typical.items()}
    return Calibration(diameter=float(d1), zoom=float(z1), ring_radius=ring_radius, ring_seen=ring_seen,
                       typical=typical, quality=quality, tried=tried)


def matcher_from(portraits: dict[str, np.ndarray], teams: dict[str, str], cal: Calibration) -> IconMatcher:
    return IconMatcher(portraits, cal.diameter, cal.zoom, teams=teams, ring_radius=cal.ring_radius)


def threshold_for(cal: Calibration, name: str) -> float:
    """Score minimal pour retenir une détection de ce champion."""
    return max(0.42, 0.68 * cal.typical.get(name, 0.0))
