"""Emplacements et couleurs des bâtiments sur la minimap. Données seules : importable sans OpenCV ni NumPy."""
from __future__ import annotations

# Bâtiments de chaque équipe, en unités de jeu.
STRUCTURES = {
    "blue": [
        (981, 10441), (5846, 6396), (10504, 1029),        # tourelles extérieures
        (1512, 6699), (5048, 4812), (6919, 1483),         # tourelles intérieures
        (1169, 4287), (3651, 3696), (4281, 1253),         # tourelles d'inhibiteur
        (1748, 2270), (2177, 1807),                        # tourelles du nexus
        (1171, 3571), (3203, 3208), (3452, 1236),         # inhibiteurs
        (1551, 1659),                                      # nexus
    ],
    "red": [
        (4318, 13875), (8955, 8510), (13866, 4505),
        (7943, 13411), (9767, 10113), (13327, 8226),
        (10481, 13650), (11134, 11207), (13624, 10572),
        (12611, 13084), (13052, 12612),
        (11261, 13676), (11598, 11667), (13604, 11316),
        (13142, 12964),
    ],
}

# Couleurs d'équipe, en HSV d'OpenCV (H sur 0..180) ; plus larges que pour les anneaux.
TEAM_HSV = {
    "blue": {"h": [(85, 120)], "s_min": 95, "v_min": 80},
    "red": {"h": [(160, 180), (0, 10)], "s_min": 95, "v_min": 80},
}
