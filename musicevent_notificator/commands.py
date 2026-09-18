"""Telegram bot command handling. Each command is an isolated function
operating on an in-memory `State` and returning reply text; `COMMANDS` is
the dispatch table `handle_message` routes through.

Chat-ID authorization (ignoring messages from anyone but the owner) is a
cross-cutting concern handled in main.py, not here - this module only
cares about command semantics, not who's allowed to invoke them.
"""

from typing import Callable

from musicevent_notificator.domain.models import State, WatchRule

WATCH_TYPES = ("artist", "genre", "location")

HELP_TEXT = (
    "Commands:\n"
    "/watch <artist|genre|location> <value> - add to your watchlist\n"
    "/unwatch <artist|genre|location> <value> - remove from your watchlist\n"
    "/list - show your current watchlist\n"
    "/help - show this message"
)

CommandHandler = Callable[[State, int, list[str]], str]


def _find_rule(state: State, type_: str, value: str) -> WatchRule | None:
    for rule in state.watchlist:
        if rule.type == type_ and rule.value.lower() == value.lower():
            return rule
    return None


def _parse_watch_args(args: list[str]) -> tuple[str, str] | None:
    if len(args) < 2:
        return None
    type_ = args[0].lower()
    value = " ".join(args[1:]).strip()
    if type_ not in WATCH_TYPES or not value:
        return None
    return type_, value


def handle_start(state: State, chat_id: int, args: list[str]) -> str:
    if state.authorized_chat_id is None:
        state.authorized_chat_id = chat_id
    return "Hi! I'll notify you about RA events matching your watchlist.\n\n" + HELP_TEXT


def handle_help(state: State, chat_id: int, args: list[str]) -> str:
    return HELP_TEXT


def handle_watch(state: State, chat_id: int, args: list[str]) -> str:
    parsed = _parse_watch_args(args)
    if parsed is None:
        return "Usage: /watch <artist|genre|location> <value>"
    type_, value = parsed

    if _find_rule(state, type_, value) is not None:
        return f"Already watching {type_}: {value}"

    state.watchlist.append(WatchRule(type=type_, value=value))
    return f"Added {type_}: {value}"


def handle_unwatch(state: State, chat_id: int, args: list[str]) -> str:
    parsed = _parse_watch_args(args)
    if parsed is None:
        return "Usage: /unwatch <artist|genre|location> <value>"
    type_, value = parsed

    rule = _find_rule(state, type_, value)
    if rule is None:
        return f"Not watching {type_}: {value}"

    state.watchlist.remove(rule)
    return f"Removed {type_}: {value}"


def handle_list(state: State, chat_id: int, args: list[str]) -> str:
    if not state.watchlist:
        return "Your watchlist is empty. Add one with /watch <artist|genre|location> <value>."

    lines = ["Your watchlist:"]
    for type_ in WATCH_TYPES:
        values = [rule.value for rule in state.watchlist if rule.type == type_]
        if values:
            lines.append(f"{type_}: {', '.join(values)}")
    return "\n".join(lines)


COMMANDS: dict[str, CommandHandler] = {
    "start": handle_start,
    "help": handle_help,
    "watch": handle_watch,
    "unwatch": handle_unwatch,
    "list": handle_list,
}


def handle_message(state: State, chat_id: int, text: str) -> str:
    text = text.strip()
    if not text.startswith("/"):
        return "I only understand commands. Try /help."

    parts = text[1:].split()
    if not parts:
        return "I didn't understand that. Try /help."

    command, *args = parts
    handler = COMMANDS.get(command.lower())
    if handler is None:
        return "I didn't understand that. Try /help."

    return handler(state, chat_id, args)
