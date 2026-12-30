# Ce que montre l'image disque quand on l'ouvre : l'appli, une flèche, le dossier Applications. Lu par dmgbuild :
#   dmgbuild -s plugin/paquet/image_disque.py -D app="dist/Jungle Diff.app" "Jungle Diff" Jungle-Diff.dmg
import os.path

app = defines["app"]                                                                        # noqa: F821  (donné par dmgbuild)
note = os.path.join(defines.get("paquet", "plugin/paquet"), "Lis-moi si macOS bloque.txt")   # noqa: F821

format = "UDZO"
files = [app, note]
symlinks = {"Applications": "/Applications"}
icon = os.path.join(app, "Contents", "Resources", "Jungle Diff.icns")
background = "builtin-arrow"
window_rect = ((200, 200), (640, 420))
icon_size = 112
text_size = 13
icon_locations = {os.path.basename(app): (140, 120), "Applications": (500, 120), os.path.basename(note): (320, 300)}
