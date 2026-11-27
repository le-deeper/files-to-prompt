"""Gestionnaires d'écriture en sortie standard, fichiers découpés et paquetages."""

from abc import ABC, abstractmethod
import os

import click


class PromptWriter(ABC):
    """Interface abstraite pour l'écriture des documents formatés."""

    @abstractmethod
    def write_header(self):
        """Écrit l'en-tête global de sortie si nécessaire."""

    @abstractmethod
    def write_doc(self, doc_lines, pkg_name="root"):
        """Écrit les lignes d'un document formaté."""

    @abstractmethod
    def close(self):
        """Finalise et ferme les flux de sortie ouverts."""


class StdoutWriter(PromptWriter):
    """Gestionnaire d'écriture vers la sortie standard."""

    def __init__(self, claude_xml=False):
        self.claude_xml = claude_xml

    def write_header(self):
        """Écrit la balise XML ouvrante sur la sortie standard."""
        if self.claude_xml:
            click.echo("<documents>")

    def write_doc(self, doc_lines, pkg_name="root"):
        """Affiche les lignes d'un document sur la sortie standard."""
        for line in doc_lines:
            click.echo(line)

    def close(self):
        """Écrit la balise XML fermante sur la sortie standard."""
        if self.claude_xml:
            click.echo("</documents>")


class ChunkedFileWriter(PromptWriter):
    """Gestionnaire d'écriture vers un ou plusieurs fichiers UTF-8 avec limite de lignes."""

    def __init__(self, output_path, max_lines=None, claude_xml=False, lazy_open=False):
        self.output_path = output_path
        self.max_lines = max_lines
        self.claude_xml = claude_xml
        self.file_idx = 1
        self.cur_lines = 0
        self.xml_idx = 1
        self.fp = None
        if not lazy_open:
            self._open_file()

    def _build_path(self):
        """Construit le chemin du fichier courant selon son ordre de création."""
        if self.file_idx == 1:
            return self.output_path
        stem, ext = os.path.splitext(self.output_path)
        return f"{stem}_{self.file_idx}{ext}"

    def _open_file(self):
        """Ouvre un nouveau fichier de sortie en UTF-8."""
        target_path = self._build_path()
        parent_dir = os.path.dirname(target_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        self.fp = open(target_path, "w", encoding="utf-8")
        self.cur_lines = 0
        self.xml_idx = 1
        if self.claude_xml:
            print("<documents>", file=self.fp)
            self.cur_lines += 1

    def _close_file(self):
        """Ferme proprement le fichier de sortie actif."""
        if self.fp is not None:
            if self.claude_xml:
                print("</documents>", file=self.fp)
            self.fp.close()
            self.fp = None

    def write_header(self):
        """Garantit l'ouverture du fichier initial."""
        if self.fp is None:
            self._open_file()

    def write_doc(self, doc_lines, pkg_name="root"):
        """Écrit un document et crée un nouveau fichier si la limite de lignes est dépassée."""
        prepared_lines = list(doc_lines)
        if self.claude_xml and prepared_lines:
            prepared_lines[0] = f'<document index="{self.xml_idx}">'

        doc_line_count = sum(line.count("\n") + 1 for line in prepared_lines)
        closing_lines = 1 if self.claude_xml else 0

        if self.fp is None:
            self._open_file()
        elif (
            self.max_lines is not None
            and self.cur_lines > 0
            and (self.cur_lines + doc_line_count + closing_lines) > self.max_lines
        ):
            self._close_file()
            self.file_idx += 1
            self._open_file()
            if self.claude_xml and prepared_lines:
                prepared_lines[0] = f'<document index="{self.xml_idx}">'

        for line in prepared_lines:
            print(line, file=self.fp)
        self.cur_lines += doc_line_count
        if self.claude_xml:
            self.xml_idx += 1

    def close(self):
        """Ferme le fichier de sortie courant."""
        self._close_file()


class PackageOutputRouter(PromptWriter):
    """Routeur d'écriture créant un fichier dédié par paquetage racine."""

    def __init__(self, output_dir, max_lines=None, claude_xml=False):
        self.output_dir = output_dir
        self.max_lines = max_lines
        self.claude_xml = claude_xml
        self.pkg_writers = {}

    def write_header(self):
        """Initialise le routage sans créer de fichier vide prématurément."""
        return None

    def write_doc(self, doc_lines, pkg_name="root"):
        """Délègue l'écriture du document au gestionnaire du paquetage correspondant."""
        if pkg_name not in self.pkg_writers:
            pkg_file = os.path.join(self.output_dir, f"{pkg_name}.txt")
            self.pkg_writers[pkg_name] = ChunkedFileWriter(
                output_path=pkg_file,
                max_lines=self.max_lines,
                claude_xml=self.claude_xml,
                lazy_open=True,
            )
        self.pkg_writers[pkg_name].write_doc(doc_lines, pkg_name=pkg_name)

    def close(self):
        """Ferme l'ensemble des fichiers de paquetages ouverts."""
        for writer in self.pkg_writers.values():
            writer.close()