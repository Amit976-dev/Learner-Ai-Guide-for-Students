"""Which desktop apps we watch, and how we recognise them."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TargetApp:
    key: str
    label: str
    process_names: tuple[str, ...]   # lower-case, without .exe
    title_words: tuple[str, ...]     # lower-case fallbacks for the window title
    focus: str                       # what Grok should look for


TARGET_APPS: tuple[TargetApp, ...] = (
    TargetApp(
        key="vscode",
        label="VS Code",
        process_names=("code", "code - insiders", "vscodium", "cursor"),
        title_words=("visual studio code",),
        focus=(
            "source code in the editor, red/yellow squiggles, the Problems panel, "
            "and any error output or stack trace in the terminal"
        ),
    ),
    TargetApp(
        key="excel",
        label="Excel",
        process_names=("excel",),
        title_words=("- excel",),
        focus=(
            "the formula bar and cells: #VALUE!, #REF!, #N/A, #DIV/0!, #NAME?, #SPILL!, "
            "wrong ranges, missing $ anchors, VLOOKUP/XLOOKUP mistakes, circular references"
        ),
    ),
    TargetApp(
        key="sql",
        label="SQL tool",
        process_names=(
            "ssms", "azuredatastudio", "mysqlworkbench", "dbeaver", "pgadmin4",
            "datagrip64", "datagrip", "heidisql", "sqldeveloper64w", "sqldeveloper",
        ),
        title_words=(
            "sql server management studio", "azure data studio", "mysql workbench",
            "dbeaver", "pgadmin", "datagrip", "heidisql", "sql developer",
        ),
        focus=(
            "the SQL query and the messages/results pane: syntax errors, missing GROUP BY "
            "columns, wrong JOIN conditions, NULL handling, ambiguous columns, inefficient queries"
        ),
    ),
    TargetApp(
        key="powerbi",
        label="Power BI",
        process_names=("pbidesktop",),
        title_words=("power bi desktop",),
        focus=(
            "DAX measures in the formula bar, Power Query (M) steps, visual error messages, "
            "relationship issues, and context mistakes such as missing CALCULATE/FILTER"
        ),
    ),
)


def match_app(process_name: str, title: str) -> TargetApp | None:
    proc = (process_name or "").lower().removesuffix(".exe")
    low_title = (title or "").lower()
    for app in TARGET_APPS:
        if proc in app.process_names:
            return app
    for app in TARGET_APPS:
        if any(w in low_title for w in app.title_words):
            return app
    return None
