# Fabriquer l'appli installable

Pour l'installer, lis plutôt [INSTALLER.md](../INSTALLER.md). Ici, on la fabrique.

GitHub le fait sur de vrais Mac ([appli.yml](../../.github/workflows/appli.yml)) : à chaque demande de fusion qui touche `plugin/`, ou à la main
(onglet « Actions », « Appli Mac », « Run workflow »). Il teste le plugin, fabrique l'appli pour chaque puce, l'installe depuis son image
disque, l'ouvre et lui fait faire tout le parcours avec un replay et un site simulés. L'image disque et son empreinte restent en pièces
jointes 30 jours. Rien n'est publié.

| Fichier | Rôle |
|---|---|
| `jungle-diff.spec` | la recette, lue par PyInstaller |
| `lancement.py` | le point d'entrée : journal `appli.log`, et message du système si l'appli ne s'ouvre pas |
| `icone.py` | dessine l'icône |
| `image_disque.py`, `Lis-moi si macOS bloque.txt` | ce que montre le `.dmg` |
| `controle.py` | relit l'appli : puce, version de macOS, bibliothèques oubliées |
| `essai.py` | ouvre l'appli et déroule tout le parcours |
| `exigences.in`, `exigences.txt`, `exigences-outils.txt`, `installer.sh` | les bibliothèques, versions et empreintes figées |
| `signer.sh`, `droits.plist` | la signature d'Apple, pour plus tard |

## Le faire toi-même

Sur un Mac, avec Python 3.13, depuis la racine du projet :

```sh
python3.13 -m venv .venv-paquet && source .venv-paquet/bin/activate
bash plugin/paquet/installer.sh
python -m PyInstaller --noconfirm plugin/paquet/jungle-diff.spec
python plugin/paquet/controle.py "dist/Jungle Diff.app" arm64            # x86_64 sur un Mac Intel
python plugin/paquet/essai.py "dist/Jungle Diff.app" --traces traces
python -m dmgbuild -s plugin/paquet/image_disque.py -D app="dist/Jungle Diff.app" "Jungle Diff" Jungle-Diff.dmg
```

Quitte Jungle Diff avant l'essai, et laisse-le finir. Il se sert d'un dossier de données jetable, tes parties ne risquent rien.

**Une appli déjà réglée sur ton site** : ajoute `JUNGLE_DIFF_SITE=https://ton-site.example` devant la commande PyInstaller. L'adresse est alors
écrite en clair dans l'appli. Ne le fais pas dans le workflow : sur un projet public, tout le monde peut lire ses journaux et ses pièces jointes.

Sous Linux, la même recette donne un dossier au lieu d'une appli, et `essai.py` marche avec `--sans-fenetre`. C'est utile pour vérifier la
recette, pas pour distribuer.

## Les choix, et pourquoi

- **Une appli par puce.** OpenCV et NumPy sont distribués séparément pour Apple et Intel : une seule appli pour les deux n'est pas possible
  sans les recompiler.
- **macOS 14 au moins.** C'est ce que demandent les versions de NumPy (et d'OpenCV sur Intel) que nous figeons.
- **Une vraie fenêtre avec pywebview.** Raison dans `jungledebrief/fenetre.py`. Son guide conseille py2app sur Mac. Nous gardons PyInstaller, qu'il
  prend aussi en charge, parce que la recette s'essaie sous Linux.
- **L'identifiant `local.jungle-diff.appli` ne change plus** : macOS range les autorisations sous ce nom.

## Mettre les bibliothèques à jour

Change la date, relance, puis relis la différence :

```sh
cd plugin/paquet
uv pip compile exigences.in --universal --python-version 3.13 --generate-hashes --exclude-newer 2026-12-15 --no-header -o exigences.txt
```

`exigences-outils.txt` doit garder la même version de setuptools que `exigences.txt` (un test le vérifie). OpenCV reste sous la version 5 tant
que macOS 14 est accepté.

## Signer, le jour où il y a un compte Apple Developer

Avec une signature, l'appli s'ouvre sans passer par les Réglages et garde ses autorisations d'une version à l'autre. Il faut un compte payant et un
certificat « Developer ID Application ». Les deux étapes existent déjà dans le workflow. Elles sont sautées tant que le secret
`MAC_CERTIFICAT` n'existe pas, et ne tournent jamais pour une demande de fusion. Les secrets à créer dans les réglages du projet :

| Secret | Contenu |
|---|---|
| `MAC_CERTIFICAT` | le certificat et sa clé, exportés en `.p12`, puis encodés en base64 |
| `MAC_CERTIFICAT_MOT_DE_PASSE` | le mot de passe choisi à l'export |
| `MAC_COMPTE_APPLE`, `MAC_EQUIPE` | l'adresse du compte Apple et l'identifiant d'équipe |
| `MAC_MOT_DE_PASSE_NOTAIRE` | un mot de passe pour application, créé sur la page du compte Apple |

`signer.sh` n'a jamais tourné, faute de certificat. `droits.plist` autorise un usage de la mémoire que ctypes demande sans doute sur Intel : à
retirer si l'appli signée marche sans.

## Ce qui n'a pas encore été vu sur un Mac

La recette, le parcours et les tests ont tourné sous Linux. Le premier passage sur GitHub dira le reste. Chaque ligne a son étape dans le
workflow, avec un message lisible :

| Étape du workflow | Ce qu'elle apprend |
|---|---|
| Installer les bibliothèques | les versions figées s'installent sur les deux puces |
| Tests du plugin sur Mac | le plugin passe ses tests ailleurs que sous Linux |
| Fabriquer, Relire, Vérifier la signature | l'appli est complète, pour la bonne puce, avec une signature « ad hoc » valable |
| Fabriquer l'image disque, Installer | le `.dmg` s'ouvre et l'appli s'en copie |
| Ouvrir l'appli | la fenêtre s'affiche, les liens `jungle-diff://` arrivent, une seule copie tourne, le replay simulé est filmé et envoyé |
| « À REGARDER » dans cette étape | la question avant de quitter, et l'arrêt propre avec « Quitter » |

En cas d'échec, l'étape montre l'écran où l'appli est restée et son journal. Les images de l'écran sont dans la pièce jointe `essai-Apple` ou
`essai-Intel`.

Même au vert, GitHub ne peut pas vérifier : le blocage de la première ouverture, l'autorisation d'enregistrer l'écran et ce qu'elle devient après
une mise à jour, l'accès au dossier Documents, et le vrai jeu. Il faut un Mac et une personne devant.
