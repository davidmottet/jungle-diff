# La recette de l'appli installable, lue par PyInstaller :  python -m PyInstaller plugin/paquet/jungle-diff.spec
#
# Sur un Mac, elle donne « Jungle Diff.app » pour la puce de ce Mac. Sous Linux, un simple dossier : c'est un essai de la
# recette, pas une version à donner. Deux réglages facultatifs, par variables d'environnement :
#   JUNGLE_DIFF_SITE       adresse du site proposée au premier lancement. Le paquet la contient alors en clair : ne la mets
#                          pas dans un paquet public.
#   JUNGLE_DIFF_IDENTITE   identité « Developer ID Application » pour signer. Sans elle, PyInstaller signe « ad hoc ».
import json
import os
import sys

from PyInstaller.utils.hooks import copy_metadata

HERE = SPECPATH                                     # donné par PyInstaller : le dossier de ce fichier
PLUGIN = os.path.dirname(HERE)
sys.path[:0] = [HERE, PLUGIN]
import icone                                        # noqa: E402
from jungledebrief import __version__, sync         # noqa: E402

NAME, MAC = "Jungle Diff", sys.platform == "darwin"
IDENTIFIER = "local.jungle-diff.appli"              # macOS range les autorisations sous ce nom : ne le change plus
MACOS_MIN = "14.0"                                  # la plus vieille version que nos bibliothèques acceptent (controle.py)
IDENTITY = os.environ.get("JUNGLE_DIFF_IDENTITE") or None

made = os.path.join(workpath, "fabrique")
icons = icone.write(made)
site = os.environ.get("JUNGLE_DIFF_SITE") or ""
with open(os.path.join(made, "fabrication.json"), "w", encoding="utf-8") as f:
    json.dump({"site": sync.site_address(site) if site else ""}, f)

package = os.path.join(PLUGIN, "jungledebrief")
datas = [(os.path.join(package, "web"), "jungledebrief/web"), (os.path.join(package, "data", "camps.json"), "jungledebrief/data"),
         (os.path.join(made, "fabrication.json"), "jungledebrief/data")]
for library in ("numpy", "opencv-python-headless", "mss", "certifi", "pywebview", "bottle", "proxy_tools", "typing_extensions"):
    datas += copy_metadata(library)                 # leurs licences partent avec elles

a = Analysis([os.path.join(HERE, "lancement.py")], pathex=[PLUGIN], datas=datas,
             # L'analyse reste sur le site, même quand son dossier est là. Le reste ne sert pas à l'appli.
             excludes=["analyse", "tkinter", "pytest", "_pytest", "setuptools", "PIL", "IPython", "matplotlib"])
strangers = sorted({name.split(".")[0] for name, *_ in a.pure} & {"analyse", "parties", "django"})
if strangers:
    raise SystemExit("L'appli ne doit pas contenir : " + ", ".join(strangers))
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [("X utf8", None, "OPTION")], exclude_binaries=True, name=NAME, console=False, upx=False,
          icon=icons["mac"] if MAC else None, codesign_identity=IDENTITY,
          entitlements_file=os.path.join(HERE, "droits.plist") if IDENTITY else None)
folder = COLLECT(exe, a.binaries, a.datas, name=NAME, upx=False)
if MAC:
    app = BUNDLE(folder, name=NAME + ".app", icon=icons["mac"], bundle_identifier=IDENTIFIER, version=__version__, info_plist={
        "CFBundleDisplayName": NAME,
        "CFBundleVersion": __version__,
        "CFBundleDevelopmentRegion": "fr",
        "CFBundleLocalizations": ["fr"],
        "LSMinimumSystemVersion": MACOS_MIN,
        "LSApplicationCategoryType": "public.app-category.utilities",
        "NSPrincipalClass": "NSApplication",
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "Logiciel libre, licence MIT",
        "CFBundleURLTypes": [{"CFBundleURLName": IDENTIFIER, "CFBundleTypeRole": "Viewer", "CFBundleURLSchemes": ["jungle-diff"]}],
        # La fenêtre montre une page servie par l'appli elle-même, en http://127.0.0.1. Depuis macOS 14, il faut le déclarer.
        "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True,
                                   "NSExceptionDomains": {"127.0.0.1": {"NSExceptionAllowsInsecureHTTPLoads": True}}},
        # Les phrases que macOS montre quand il te demande un accord.
        "NSDocumentsFolderUsageDescription": "Tes replays de League of Legends sont rangés dans Documents. Jungle Diff y lit "
                                             "seulement ceux-là.",
        "NSDownloadsFolderUsageDescription": "Jungle Diff y range le fichier de diagnostic, quand tu le demandes.",
        "NSLocalNetworkUsageDescription": "Utile seulement si ton site Jungle Diff est sur ton réseau local.",
    })
