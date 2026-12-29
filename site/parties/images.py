"""Vérification des images sans bibliothèque de décodage : signature, structure et dimensions de l'en-tête.

L'image gardée est réécrite sans ses annexes (commentaires, EXIF, textes) : rien de personnel n'y reste.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

PNG = b"\x89PNG\r\n\x1a\n"
_PNG_KEPT = {b"IHDR", b"PLTE", b"tRNS", b"sRGB", b"gAMA", b"IDAT", b"IEND"}
_SOF = {0xC0, 0xC1, 0xC2}                  # JPEG courant, étendu et progressif


class BadImage(ValueError):
    pass


@dataclass(frozen=True)
class Image:
    data: bytes
    mime: str
    width: int
    height: int


def jpeg(data: bytes, side: int) -> Image:
    """Un JPEG dont les côtés font entre 16 et `side` pixels."""
    if not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
        raise BadImage("ce n'est pas un JPEG complet")
    out, pos, size = bytearray(b"\xff\xd8"), 2, None
    while True:
        if pos + 4 > len(data) or data[pos] != 0xFF:
            raise BadImage("en-tête JPEG illisible")
        marker, length = data[pos + 1], struct.unpack(">H", data[pos + 2:pos + 4])[0]
        end = pos + 2 + length
        if marker < 0xC0 or 0xD0 <= marker <= 0xD9 or length < 2 or end > len(data):
            raise BadImage("en-tête JPEG illisible")
        if marker in _SOF:
            if size or length < 8:
                raise BadImage("dimensions du JPEG illisibles")
            size = struct.unpack(">HH", data[pos + 5:pos + 9])[::-1]
        if marker == 0xDA:                 # début des données de l'image
            if not size:
                raise BadImage("dimensions du JPEG absentes")
            return _sized(bytes(out + data[pos:]), "image/jpeg", size, side)
        if not (0xE1 <= marker <= 0xEF or marker == 0xFE):
            out += data[pos:end]
        pos = end


def png(data: bytes, side: int) -> Image:
    """Un PNG dont les côtés font entre 16 et `side` pixels."""
    if not data.startswith(PNG):
        raise BadImage("ce n'est pas un PNG")
    out, pos, size, pixels = bytearray(PNG), len(PNG), None, False
    while True:
        if pos + 12 > len(data):
            raise BadImage("PNG incomplet")
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        end = pos + 12 + length
        if end > len(data) or zlib.crc32(data[pos + 4:end - 4]) != struct.unpack(">I", data[end - 4:end])[0]:
            raise BadImage("PNG abîmé")
        if (size is None) != (kind == b"IHDR"):
            raise BadImage("en-tête PNG illisible")
        if kind == b"IHDR":
            if length != 13:
                raise BadImage("en-tête PNG illisible")
            size = struct.unpack(">II", data[pos + 8:pos + 16])
        pixels = pixels or kind == b"IDAT"
        if kind in _PNG_KEPT:
            out += data[pos:end]
        if kind == b"IEND":
            if end != len(data) or not pixels:
                raise BadImage("PNG incomplet ou suivi d'autre chose")
            return _sized(bytes(out), "image/png", size, side)
        pos = end


def _sized(data: bytes, mime: str, size: tuple[int, int], side: int) -> Image:
    if not all(16 <= n <= side for n in size):
        raise BadImage("dimensions refusées")
    return Image(data, mime, *size)
