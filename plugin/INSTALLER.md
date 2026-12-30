# Installer l'appli sur ton Mac

Rien à taper : tu glisses l'appli dans Applications, et elle s'ouvre dans sa propre fenêtre. Il faut macOS 14 ou plus récent.

> L'appli est toute neuve. Elle a été préparée et essayée avec un replay simulé, pas encore avec le vrai jeu sur un vrai Mac.

## 1. Choisir le bon fichier

Menu Pomme, puis « À propos de ce Mac » :

| Tu lis | Prends |
|---|---|
| « Puce Apple M1 », M2, M3… | le fichier qui finit par `-Apple.dmg` |
| « Processeur Intel… » | le fichier qui finit par `-Intel.dmg` |

Pour l'instant, le fichier se prend sur GitHub, avec un compte : onglet « Actions » du projet, « Appli Mac », puis « Artifacts » en bas de la
page choisie. Prends la dernière ligne avec une coche verte, **lancée à la main** (« Manually run ») **sur la branche `main`**. Laisse les autres, dont
les fichiers contiennent le mot `essai` : elles viennent d'un travail en cours, parfois du code d'un inconnu que personne n'a relu. Le fichier
reste là 30 jours. Aucune version n'est publiée ailleurs.

## 2. L'installer

1. Ouvre le fichier `.dmg`.
2. Glisse « Jungle Diff » sur le dossier « Applications ».
3. Ouvre le dossier Applications et lance l'appli depuis là, pas depuis la fenêtre du `.dmg`.

## 3. La première ouverture

macOS va refuser d'ouvrir l'appli. C'est normal : elle n'est pas signée avec un compte payant d'Apple, donc Apple ne l'a pas vérifiée.
Autorise-la **seulement si tu as pris le fichier comme expliqué ci-dessus**. Dans le doute, ne l'ouvre pas.

1. Sur le message de macOS, clique sur « Terminé ». Ne mets pas l'appli à la corbeille.
2. Ouvre **Réglages Système**, puis **Confidentialité et sécurité**.
3. Descends jusqu'à **Sécurité**. À côté du nom de Jungle Diff, clique sur **Ouvrir quand même**.
4. Confirme avec « Ouvrir quand même » ou « Ouvrir », puis donne ton mot de passe.

Le bouton reste là environ une heure après ton essai. S'il n'y est plus, essaie d'ouvrir l'appli encore une fois. Ensuite, un double-clic
suffit. Les mots exacts peuvent changer un peu d'une version de macOS à l'autre. Sur un Mac géré par une entreprise ou une école, ce bouton
peut manquer.

## 4. Les accords que macOS te demande

| Quand | Pourquoi |
|---|---|
| Accéder au dossier Documents | tes replays y sont rangés |
| Enregistrer l'écran | pour filmer la minimap pendant le replay. L'appli ouvre la bonne page des Réglages. Active Jungle Diff, quitte l'appli, rouvre-la |
| Accéder au dossier Téléchargements | seulement si tu demandes un fichier de diagnostic |
| Accéder au réseau local | seulement si ton site est chez toi, sur le même réseau |

Avec les versions récentes de macOS, une question sur l'enregistrement de l'écran peut revenir de temps en temps. C'est macOS qui la pose.

## 5. La relier à ton site

Sur ton site, ouvre « Installer l'appli » et clique sur « Relier l'appli » : elle s'ouvre et te demande si c'est bien ton site. Tu peux aussi
taper son adresse dans l'appli. Le site montre alors le même code que l'appli. Compare-les, puis clique sur « Autoriser ».

Ensuite, ouvre un replay. La suite est dans [README.md](README.md#la-petite-appli).

## Mettre à jour

Quitte l'appli, puis glisse la nouvelle dans Applications et choisis « Remplacer ». Tes parties, tes réglages et le lien avec ton site sont
rangés ailleurs : ils restent.

Sans signature d'Apple, macOS voit chaque version comme une appli différente. Il faudra donc sans doute :

- refaire l'étape 3 ;
- **redonner l'autorisation d'enregistrer l'écran**. Le piège : Jungle Diff peut être encore cochée dans la liste alors que l'accord ne vaut
  plus. Dans ce cas, choisis-la, retire-la avec le bouton « - », rouvre l'appli et autorise-la à nouveau.

Une appli signée garderait ses autorisations d'une version à l'autre.

## Vérifier le fichier, si tu veux

La page GitHub où tu as pris le fichier affiche son empreinte SHA-256. Celle de ton fichier s'obtient dans le Terminal avec
`shasum -a 256`, suivi d'un espace et du fichier glissé dans la fenêtre. Les deux doivent être identiques.

## Si ça ne marche pas

- **L'appli affiche un message puis se ferme** : le détail est dans `appli.log`, dans le dossier de données. Dans le Finder, menu « Aller »,
  « Aller au dossier… », puis `~/Library/Application Support/JungleDebrief`.
- **« Jungle Diff » ne s'ouvre pas sur ton Mac** : vérifie que tu as pris le fichier de ta puce, et que tu as macOS 14 ou plus récent.

## Désinstaller

Mets l'appli à la corbeille. Pour effacer aussi tes parties et le lien avec ton site, supprime le dossier de données ci-dessus.

## Et sur Windows ?

Pas encore. Ce qu'il manque est écrit dans [CONTRIBUTING.md](../CONTRIBUTING.md#le-plugin-sur-windows).
