import os
import sys
from fnmatch import fnmatch

import click

from .path_utils import norm_path, read_utf8, resolve_pkg, validate_pkg_dir
from .writers import ChunkedFileWriter, PackageOutputRouter, StdoutWriter

global_index = 1

EXT_TO_LANG = {
    "py": "python",
    "c": "c",
    "cpp": "cpp",
    "java": "java",
    "js": "javascript",
    "ts": "typescript",
    "html": "html",
    "css": "css",
    "xml": "xml",
    "json": "json",
    "yaml": "yaml",
    "yml": "yaml",
    "sh": "bash",
    "rb": "ruby",
}


def should_ignore(path, gitignore_rules):
    for rule in gitignore_rules:
        if fnmatch(os.path.basename(path), rule):
            return True
        if os.path.isdir(path) and fnmatch(os.path.basename(path) + "/", rule):
            return True
    return False


def read_gitignore(path):
    gitignore_path = os.path.join(path, ".gitignore")
    if os.path.isfile(gitignore_path):
        with open(gitignore_path, "r", encoding="utf-8") as f:
            return [
                line.strip() for line in f if line.strip() and not line.startswith("#")
            ]
    return []


def add_line_numbers(content):
    lines = content.splitlines()

    padding = len(str(len(lines)))

    numbered_lines = [f"{i + 1:{padding}}  {line}" for i, line in enumerate(lines)]
    return "\n".join(numbered_lines)


def print_path(writer, path, content, cxml, markdown, line_numbers):
    clean_path = norm_path(path)
    if cxml:
        print_as_xml(writer, clean_path, content, line_numbers)
    elif markdown:
        print_as_markdown(writer, clean_path, content, line_numbers)
    else:
        print_default(writer, clean_path, content, line_numbers)


def print_default(writer, path, content, line_numbers):
    writer(path)
    writer("---")
    if line_numbers:
        content = add_line_numbers(content)
    writer(content)
    writer("")
    writer("---")


def print_as_xml(writer, path, content, line_numbers):
    global global_index
    writer(f'<document index="{global_index}">')
    writer(f"<source>{path}</source>")
    writer("<document_content>")
    if line_numbers:
        content = add_line_numbers(content)
    writer(content)
    writer("</document_content>")
    writer("</document>")
    global_index += 1


def print_as_markdown(writer, path, content, line_numbers):
    lang = EXT_TO_LANG.get(path.split(".")[-1], "")
    # Figure out how many backticks to use
    backticks = "```"
    while backticks in content:
        backticks += "`"
    writer(path)
    writer(f"{backticks}{lang}")
    if line_numbers:
        content = add_line_numbers(content)
    writer(content)
    writer(f"{backticks}")


def _emit_file(
    base_path,
    file_path,
    writer,
    claude_xml,
    markdown,
    line_numbers,
    pkg_mode=False,
    single_root=True,
):
    """Lit un fichier en UTF-8, le formate et le transmet au gestionnaire de sortie."""
    clean_file_path = norm_path(file_path)
    try:
        content = read_utf8(file_path)
    except UnicodeDecodeError:
        warning_message = (
            f"Warning: Skipping file {clean_file_path} due to UnicodeDecodeError"
        )
        click.echo(click.style(warning_message, fg="red"), err=True)
        return

    if isinstance(writer, callable.__class__) and not hasattr(writer, "write_doc"):
        print_path(writer, clean_file_path, content, claude_xml, markdown, line_numbers)
        return

    doc_lines = []
    print_path(
        doc_lines.append, clean_file_path, content, claude_xml, markdown, line_numbers
    )
    pkg_name = (
        resolve_pkg(base_path, file_path, single_root=single_root)
        if pkg_mode
        else "root"
    )
    writer.write_doc(doc_lines, pkg_name=pkg_name)


def process_path(
    path,
    extensions,
    include_hidden,
    ignore_files_only,
    ignore_gitignore,
    gitignore_rules,
    ignore_patterns,
    writer,
    claude_xml,
    markdown,
    line_numbers=False,
    pkg_mode=False,
    single_root=True,
    excluded_abs_path=None,
):
    if os.path.isfile(path):
        if excluded_abs_path and os.path.abspath(path) == excluded_abs_path:
            return
        _emit_file(
            path,
            path,
            writer,
            claude_xml,
            markdown,
            line_numbers,
            pkg_mode=pkg_mode,
            single_root=single_root,
        )
    elif os.path.isdir(path):
        for root, dirs, files in os.walk(path):
            # On ignore le dossier ou fichier de sortie s'il se trouve dans l'arborescence
            if excluded_abs_path:
                dirs[:] = [
                    d
                    for d in dirs
                    if os.path.abspath(os.path.join(root, d)) != excluded_abs_path
                ]
                files = [
                    f
                    for f in files
                    if os.path.abspath(os.path.join(root, f)) != excluded_abs_path
                ]

            if not include_hidden:
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                files = [f for f in files if not f.startswith(".")]

            if not ignore_gitignore:
                gitignore_rules.extend(read_gitignore(root))
                dirs[:] = [
                    d
                    for d in dirs
                    if not should_ignore(os.path.join(root, d), gitignore_rules)
                ]
                files = [
                    f
                    for f in files
                    if not should_ignore(os.path.join(root, f), gitignore_rules)
                ]

            if ignore_patterns:
                if not ignore_files_only:
                    dirs[:] = [
                        d
                        for d in dirs
                        if not any(fnmatch(d, pattern) for pattern in ignore_patterns)
                    ]
                files = [
                    f
                    for f in files
                    if not any(fnmatch(f, pattern) for pattern in ignore_patterns)
                ]

            if extensions:
                files = [f for f in files if f.endswith(extensions)]

            for file in sorted(files):
                file_path = os.path.join(root, file)
                _emit_file(
                    path,
                    file_path,
                    writer,
                    claude_xml,
                    markdown,
                    line_numbers,
                    pkg_mode=pkg_mode,
                    single_root=single_root,
                )


def read_paths_from_stdin(use_null_separator):
    if sys.stdin.isatty():
        # No ready input from stdin, don't block for input
        return []

    stdin_content = sys.stdin.read()
    if use_null_separator:
        paths = stdin_content.split("\0")
    else:
        paths = stdin_content.split()
    return [p for p in paths if p]


@click.command()
@click.argument("paths", nargs=-1, type=click.Path(exists=True))
@click.option("extensions", "-e", "--extension", multiple=True)
@click.option(
    "--include-hidden",
    is_flag=True,
    help="Include files and folders starting with .",
)
@click.option(
    "--ignore-files-only",
    is_flag=True,
    help="--ignore option only ignores files",
)
@click.option(
    "--ignore-gitignore",
    is_flag=True,
    help="Ignore .gitignore files and include all files",
)
@click.option(
    "ignore_patterns",
    "--ignore",
    multiple=True,
    default=[],
    help="List of patterns to ignore",
)
@click.option(
    "output_file",
    "-o",
    "--output",
    type=click.Path(writable=True),
    help="Output to a file instead of stdout",
)
@click.option(
    "claude_xml",
    "-c",
    "--cxml",
    is_flag=True,
    help="Output in XML-ish format suitable for Claude's long context window.",
)
@click.option(
    "markdown",
    "-m",
    "--markdown",
    is_flag=True,
    help="Output Markdown with fenced code blocks",
)
@click.option(
    "line_numbers",
    "-n",
    "--line-numbers",
    is_flag=True,
    help="Add line numbers to the output",
)
@click.option(
    "--null",
    "-0",
    is_flag=True,
    help="Use NUL character as separator when reading from stdin",
)
@click.option(
    "pkgs",
    "--pkgs",
    is_flag=True,
    help="Crée un fichier par paquetage racine dans le dossier spécifié par -o.",
)
@click.option(
    "max_lines",
    "--max",
    type=int,
    default=None,
    help="Nombre maximal de lignes par fichier généré avec -o.",
)
@click.version_option()
def cli(
    paths,
    extensions,
    include_hidden,
    ignore_files_only,
    ignore_gitignore,
    ignore_patterns,
    output_file,
    claude_xml,
    markdown,
    line_numbers,
    null,
    pkgs,
    max_lines,
):
    """
    Takes one or more paths to files or directories and outputs every file,
    recursively, each one preceded with its filename like this:

    \b
        path/to/file.py
        ----
        Contents of file.py goes here
        ---
        path/to/file2.py
        ---
        ...

    If the `--cxml` flag is provided, the output will be structured as follows:

    \b
        <documents>
        <document path="path/to/file1.txt">
        Contents of file1.txt
        </document>
        <document path="path/to/file2.txt">
        Contents of file2.txt
        </document>
        ...
        </documents>

    If the `--markdown` flag is provided, the output will be structured as follows:

    \b
        path/to/file1.py
        ```python
        Contents of file1.py
        ```
    """
    # Reset global_index for pytest
    global global_index
    global_index = 1

    if max_lines is not None:
        if max_lines <= 0:
            raise click.BadParameter(
                "Err: La valeur de --max doit être un entier strictement positif."
            )
        if not output_file:
            raise click.UsageError(
                "Err: L'option --max nécessite un chemin de sortie via -o ou --output."
            )

    stdin_paths = read_paths_from_stdin(use_null_separator=null)

    # Combine paths from arguments and stdin
    paths = [*paths, *stdin_paths]

    excluded_abs_path = os.path.abspath(output_file) if output_file else None
    if pkgs:
        output_dir = validate_pkg_dir(output_file)
        excluded_abs_path = os.path.abspath(output_dir)
        out_writer = PackageOutputRouter(
            output_dir=output_dir,
            max_lines=max_lines,
            claude_xml=claude_xml,
        )
    elif output_file:
        out_writer = ChunkedFileWriter(
            output_path=output_file,
            max_lines=max_lines,
            claude_xml=claude_xml,
        )
    else:
        out_writer = StdoutWriter(claude_xml=claude_xml)

    gitignore_rules = []
    single_root = len(paths) == 1
    try:
        for idx, path in enumerate(paths):
            if not os.path.exists(path):
                raise click.BadArgumentUsage(f"Path does not exist: {path}")
            if not ignore_gitignore:
                gitignore_rules.extend(read_gitignore(os.path.dirname(path)))
            if idx == 0:
                out_writer.write_header()
            process_path(
                path,
                extensions,
                include_hidden,
                ignore_files_only,
                ignore_gitignore,
                gitignore_rules,
                ignore_patterns,
                out_writer,
                claude_xml,
                markdown,
                line_numbers,
                pkg_mode=pkgs,
                single_root=single_root,
                excluded_abs_path=excluded_abs_path,
            )
    finally:
        out_writer.close()