"""Shell completion scripts, generated from the argument parser."""

from __future__ import annotations

import argparse
from collections.abc import Collection, Mapping
from pathlib import Path

SHELLS = ("bash", "zsh", "fish")


def _commands(parser: argparse.ArgumentParser) -> dict[str, tuple[str, argparse.ArgumentParser]]:
    """Return the help text and the parser of each subcommand."""
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            helps = {choice.dest: choice.help or "" for choice in action._choices_actions}
            return {name: (helps[name], sub) for name, sub in action.choices.items()}
    return {}


def _help(action: argparse.Action) -> str:
    """Return the first sentence of a help text."""
    return (action.help or "").replace("%%", "%").split(". ")[0].rstrip(".")


def _values(action: argparse.Action, suggestions: Mapping[str, Collection[str]]) -> list[str]:
    """Return the values worth offering for an option or a positional argument."""
    found = action.choices or suggestions.get((action.option_strings or [""])[0], ())
    return [str(value) for value in found]


def _quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def _bash(parser: argparse.ArgumentParser, suggestions: Mapping[str, Collection[str]]) -> list[str]:
    commands = _commands(parser)
    top = [flag for action in parser._actions for flag in action.option_strings]
    values, words = [], []
    for name, (_, sub) in commands.items():
        offered: list[str] = []
        for action in sub._actions:
            offered += action.option_strings
            choices = " ".join(_values(action, suggestions))
            if not action.option_strings:
                offered += choices.split()
            elif action.nargs != 0:
                pattern = "|".join(f"{name}:{flag}" for flag in action.option_strings)
                if action.nargs == "?":
                    continue
                reply = f'COMPREPLY=($(compgen -W "{choices}" -- "$cur"))' if choices else ":"
                values.append(f"    {pattern}) {reply}; return ;;")
        words.append(f'    {name}) words="{" ".join(offered)}" ;;')
    return [
        "_skyline_3d() {",
        '  local cur="${COMP_WORDS[COMP_CWORD]}" prev="${COMP_WORDS[COMP_CWORD-1]}"',
        '  local command="" words="" i',
        "  COMPREPLY=()",
        "  # Bash splits --flag=value at the equals sign.",
        '  if [[ $cur == "=" ]]; then cur=""',
        '  elif [[ $prev == "=" ]]; then prev="${COMP_WORDS[COMP_CWORD-2]}"; fi',
        "  for ((i = 1; i < COMP_CWORD; i++)); do",
        '    case "${COMP_WORDS[i]}" in',
        f'    {"|".join(commands)}) command="${{COMP_WORDS[i]}}"; break ;;',
        "    esac",
        "  done",
        "  # An empty reply falls back to file names.",
        '  case "$command:$prev" in',
        *values,
        "  esac",
        '  case "$command" in',
        f'    "") words="{" ".join([*commands, *top])}" ;;',
        *words,
        "  esac",
        '  COMPREPLY=($(compgen -W "$words" -- "$cur"))',
        "}",
        "complete -o default -F _skyline_3d skyline-3d",
    ]


def _zsh_text(text: str) -> str:
    for character in "\\[]:":
        text = text.replace(character, "\\" + character)
    return text


def _zsh_specs(
    parser: argparse.ArgumentParser, suggestions: Mapping[str, Collection[str]]
) -> list[str]:
    specs = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            continue
        choices = " ".join(_values(action, suggestions))
        name = _zsh_text(str(action.metavar or action.dest))
        offer = f"({choices})" if choices else "_files" if action.type is Path else " "
        if not action.option_strings:
            repeat = "*" if action.nargs == "+" else ""
            specs.append(_quote(f"{repeat}:{name}:{offer}"))
            continue
        value = "" if action.nargs == 0 else f":{name}:{offer}"
        if action.nargs == "?":
            value = f":{value}"
        repeat = "*" if isinstance(action.default, list) else ""
        for flag in action.option_strings:
            specs.append(_quote(f"{repeat}{flag}[{_zsh_text(_help(action))}]{value}"))
    return specs


def _zsh(parser: argparse.ArgumentParser, suggestions: Mapping[str, Collection[str]]) -> list[str]:
    def arguments(indent: str, specs: list[str]) -> list[str]:
        lines = [f"{indent}_arguments", *(f"{indent}  {spec}" for spec in specs)]
        return [f"{line} \\" for line in lines[:-1]] + lines[-1:]

    commands = _commands(parser)
    top = [*_zsh_specs(parser, suggestions), "'1: :->command'", "'*:: :->rest'"]
    lines = [
        "#compdef skyline-3d",
        "_skyline_3d() {",
        "  local state line",
        "  typeset -A opt_args",
        *arguments("  ", top),
        "  case $state in",
        "  command)",
        "    local -a commands=(",
        *(f"      {_quote(f'{name}:{_zsh_text(text)}')}" for name, (text, _) in commands.items()),
        "    )",
        "    _describe command commands ;;",
        "  rest)",
        "    case $words[1] in",
    ]
    for name, (_, sub) in commands.items():
        lines += [f"    {name})", *arguments("      ", _zsh_specs(sub, suggestions)), "      ;;"]
    return [
        *lines,
        "    esac ;;",
        "  esac",
        "}",
        "# Works as a file in $fpath and with eval.",
        'if [[ $funcstack[1] == _skyline_3d ]]; then _skyline_3d "$@"',
        "else compdef _skyline_3d skyline-3d; fi",
    ]


def _fish_quote(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _fish(parser: argparse.ArgumentParser, suggestions: Mapping[str, Collection[str]]) -> list[str]:
    def options(sub: argparse.ArgumentParser, condition: str) -> list[str]:
        lines = []
        for action in sub._actions:
            if isinstance(action, argparse._SubParsersAction):
                continue
            choices = " ".join(_values(action, suggestions))
            parts = ["complete -c skyline-3d", f"-n {_fish_quote(condition)}"]
            if not action.option_strings:
                parts.append(f"-a {_fish_quote(choices)}" if choices else "-F")
                lines.append(" ".join(parts))
                continue
            if choices:
                parts.append(f"-x -a {_fish_quote(choices)}")
            elif action.type is Path:
                parts.append("-r -F")
            elif action.nargs is None:
                parts.append("-x")
            for flag in action.option_strings:
                kind = "-l" if flag.startswith("--") else "-s"
                name = f"{kind} {flag.lstrip('-')}"
                lines.append(" ".join([*parts, name, f"-d {_fish_quote(_help(action))}"]))
        return lines

    lines = ["complete -c skyline-3d -f", *options(parser, "__fish_use_subcommand")]
    for name, (text, _) in _commands(parser).items():
        lines.append(
            f"complete -c skyline-3d -n '__fish_use_subcommand' -a {name} -d {_fish_quote(text)}"
        )
    for name, (_, sub) in _commands(parser).items():
        lines += options(sub, f"__fish_seen_subcommand_from {name}")
    return lines


def completion_script(
    shell: str, parser: argparse.ArgumentParser, suggestions: Mapping[str, Collection[str]]
) -> str:
    """Return a script that completes the commands, flags and choices of a parser."""
    writers = {"bash": _bash, "zsh": _zsh, "fish": _fish}
    if shell not in writers:
        raise ValueError(f"Unsupported shell {shell!r}: expected one of {', '.join(SHELLS)}.")
    return "\n".join(writers[shell](parser, suggestions))
