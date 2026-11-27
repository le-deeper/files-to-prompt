"""Utilitaires de normalisation des chemins, lecture UTF-8 et résolution des paquetages."""

import os
import re

import click


def norm_path(path):
    """Normalise les séparateurs de chemin Windows et Unix vers le format slash."""
    unified = path.replace("\\", "/")
    return re.sub(r"(?<!^)/+", "/", unified)


def read_utf8(file_path):
    """Lit le contenu texte d'un fichier encodé en UTF-8."""
    with open(file_path, "r", encoding="utf-8-sig") as f:
        return f.read()


def validate_pkg_dir(output_path):
    """Vérifie que le chemin de sortie est un dossier sans extension et le crée si besoin."""
    if not output_path:
        raise click.UsageError(
            "Err: L'option --pkgs nécessite un dossier de sortie via -o ou --output."
        )

    clean_path = os.path.normpath(output_path)
    if os.path.exists(clean_path) and not os.path.isdir(clean_path):
        raise click.BadParameter(
            f"Err: Le chemin '{norm_path(output_path)}' existe déjà et n'est pas un dossier."
        )

    _, ext = os.path.splitext(os.path.basename(clean_path))
    if ext:
        raise click.BadParameter(
            f"Err: Le chemin '{norm_path(output_path)}' ne doit pas comporter d'extension avec --pkgs."
        )

    os.makedirs(clean_path, exist_ok=True)
    return clean_path


def resolve_pkg(base_path, file_path, single_root=True):
    """Détermine le nom du paquetage racine associé à un fichier."""
    if os.path.isfile(base_path):
        return "root"

    if not single_root:
        pkg_name = os.path.basename(os.path.normpath(base_path))
        return pkg_name if pkg_name and pkg_name != "." else "root"

    rel_path = norm_path(os.path.relpath(file_path, base_path))
    parts = [part for part in rel_path.split("/") if part and part != "."]
    if len(parts) <= 1:
        return "root"
    return parts[0]