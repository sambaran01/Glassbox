"""Glassbox command line interface."""

import typer

from glassbox import __version__

app = typer.Typer(no_args_is_help=True)


@app.callback()
def main() -> None:
    """Glassbox command line tools."""


@app.command()
def version() -> None:
    """Print the installed Glassbox version."""
    typer.echo(__version__)
