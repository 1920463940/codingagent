"""Color palette and style constants for the CodingAgent CLI.

Design principles:
- Low saturation, professional colour scheme
- No emoji in structural output
- Maximum 6 accent colours
- Rich-friendly style strings
"""

from rich.style import Style
from rich.theme import Theme

# ----------- palette -----------
SUCCESS  = "green"
WARNING  = "yellow"
ERROR    = "red"
TOOL     = "cyan"
HEADER   = "blue"
ANSWER   = "white"
MUTED    = "grey66"
DIM      = "grey42"
ACCENT   = "bright_cyan"
BORDER   = "grey35"

# semantic shortcuts
TOOL_OK       = SUCCESS
TOOL_FAIL     = ERROR
TOOL_CANCEL   = WARNING
APPROVAL_BG   = "yellow"

# ----------- Rich Theme -----------
RICH_THEME = Theme({
    "banner.title":    "bold bright_green",
    "banner.subtitle": "italic grey66",
    "cmd.prompt":      "bold bright_cyan",
    "cmd.help":        "dim",
    "panel.header":    "bold blue",
    "panel.tool":      "bold cyan",
    "panel.approval":  "bold yellow",
    "panel.error":     "bold red",
    "panel.summary":   "bold bright_green",
    "status.label":    "bright_cyan",
    "status.value":    "white",
    "rule":            "grey35",
    "muted":           "grey66",
    "dim":             "grey42",
})

# ----------- layout constants -----------
WIDTH = 80
SEPARATOR = "─" * WIDTH
SEPARATOR_DOUBLE = "═" * WIDTH

# ----------- tool display labels -----------
TOOL_LABELS: dict[str, str] = {
    "list_dir":    "LIST_DIR",
    "read_file":   "READ_FILE",
    "write_file":  "WRITE_FILE",
    "edit_file":   "EDIT_FILE",
    "apply_patch": "APPLY_PATCH",
    "bash":        "BASH",
    "git_status":  "GIT_STATUS",
    "git_diff":    "GIT_DIFF",
}

# ----------- tool descriptions -----------
TOOL_DESCRIPTIONS: dict[str, str] = {
    "list_dir":    "List directory contents",
    "read_file":   "Read UTF-8 text file",
    "write_file":  "Write text file (requires approval)",
    "edit_file":   "String replacement (requires approval)",
    "apply_patch": "Apply unified diff patch (requires approval)",
    "bash":        "Run pytest or py_compile",
    "git_status":  "Show working tree status",
    "git_diff":    "Show diff against HEAD",
}
