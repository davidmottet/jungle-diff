#!/bin/bash
# La signature et la vérification par Apple (« notarisation »). JAMAIS ESSAYÉ : il faut un compte Apple Developer payant.
# Le workflow saute ces deux étapes tant que le secret MAC_CERTIFICAT n'existe pas. Ce qu'il faut créer : README.md.
#
#   signer.sh certificat         range le certificat dans un trousseau jetable, et donne son identité à la suite
#   signer.sh notarier FICHIER   signe l'image disque, l'envoie à Apple, attend la réponse, et agrafe le résultat
set -euo pipefail
trousseau="${RUNNER_TEMP:?ce script tourne sur une machine jetable de GitHub}/signature.keychain-db"

identite() {
  security find-identity -v -p codesigning "$trousseau" | awk '/"Developer ID Application/ {print $2; exit}'
}

case "${1:-}" in
  certificat)
    fichier="$RUNNER_TEMP/certificat.p12"
    secret="$(openssl rand -hex 24)"
    printf '%s' "$MAC_CERTIFICAT" | base64 --decode > "$fichier"
    security create-keychain -p "$secret" "$trousseau"
    security set-keychain-settings -lut 21600 "$trousseau"
    security unlock-keychain -p "$secret" "$trousseau"
    security import "$fichier" -P "$MAC_CERTIFICAT_MOT_DE_PASSE" -A -t cert -f pkcs12 -k "$trousseau"
    security set-key-partition-list -S apple-tool:,apple: -k "$secret" "$trousseau" > /dev/null
    security list-keychain -d user -s "$trousseau"
    rm -f "$fichier"
    trouve="$(identite)"
    [ -n "$trouve" ] || { echo "Ce certificat n'est pas un « Developer ID Application »."; exit 1; }
    echo "JUNGLE_DIFF_IDENTITE=$trouve" >> "$GITHUB_ENV"
    ;;
  notarier)
    image="${2:?nom du fichier manquant}"
    codesign --force --timestamp --sign "$(identite)" "$image"
    xcrun notarytool submit "$image" --wait \
      --apple-id "$MAC_COMPTE_APPLE" --team-id "$MAC_EQUIPE" --password "$MAC_MOT_DE_PASSE_NOTAIRE"
    xcrun stapler staple "$image"
    xcrun stapler validate "$image"
    ;;
  *) echo "usage : signer.sh certificat | notarier FICHIER"; exit 2 ;;
esac
