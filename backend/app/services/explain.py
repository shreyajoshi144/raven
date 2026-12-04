"""Plain-language explanation of one file, derived only from its own source (and the graph's connections).

Nothing is executed and nothing is invented: each sentence comes from a docstring/comment the authors wrote (marked "author") or
from what the syntax tree shows the code doing (marked "code"). Works without any AI provider."""
from __future__ import annotations

import ast
import re
from pathlib import PurePosixPath
from typing import Any

# third-party / stdlib libraries worth naming, in everyday words
LIBS = {
    "fastapi": "web API framework", "flask": "web framework", "django": "web framework", "starlette": "web toolkit", "uvicorn": "web server", "gunicorn": "web server",
    "streamlit": "data-app web UI", "gradio": "demo web UI", "pydantic": "data validation", "sqlalchemy": "database toolkit", "sqlmodel": "database models",
    "alembic": "database migrations", "psycopg": "PostgreSQL driver", "psycopg2": "PostgreSQL driver", "asyncpg": "PostgreSQL driver", "sqlite3": "SQLite database",
    "pymongo": "MongoDB driver", "motor": "MongoDB driver", "redis": "Redis cache / queue", "celery": "background job queue", "rq": "background job queue",
    "httpx": "HTTP client (calls other services)", "requests": "HTTP client (calls other services)", "aiohttp": "HTTP client/server", "urllib": "HTTP requests",
    "openai": "OpenAI models", "anthropic": "Claude models", "groq": "Groq-hosted models", "google": "Google APIs", "langchain": "LLM application framework",
    "langgraph": "agent workflows", "transformers": "machine-learning models", "sentence_transformers": "text embeddings", "torch": "machine learning",
    "chromadb": "vector database", "faiss": "vector search", "pinecone": "vector database", "tavily": "web search API",
    "pandas": "data tables", "numpy": "numerical computing", "sklearn": "machine learning", "jwt": "login tokens (JWT)", "jose": "login tokens (JWT)",
    "passlib": "password hashing", "bcrypt": "password hashing", "argon2": "password hashing", "dotenv": "loads settings from .env", "boto3": "Amazon Web Services",
    "stripe": "payments", "smtplib": "sends email", "subprocess": "starts other programs", "asyncio": "concurrent tasks", "threading": "parallel threads",
    "argparse": "command-line options", "click": "command-line tool", "typer": "command-line tool", "logging": "logging", "pytest": "testing", "unittest": "testing",
    "webbrowser": "opens the browser", "socket": "network sockets", "csv": "CSV files", "json": "JSON data", "pathlib": "file paths", "os": "operating system and environment",
}
_QUIET = {"__future__", "typing", "dataclasses", "enum", "abc", "collections", "functools", "itertools", "re", "sys", "time", "datetime", "uuid", "math", "contextlib"}
_VERBS = {"get": "Gets", "fetch": "Fetches", "load": "Loads", "read": "Reads", "list": "Lists", "find": "Finds", "search": "Searches", "create": "Creates", "add": "Adds",
          "insert": "Inserts", "save": "Saves", "write": "Writes", "update": "Updates", "set": "Sets", "delete": "Deletes", "remove": "Removes", "build": "Builds",
          "make": "Makes", "generate": "Generates", "compute": "Computes", "calculate": "Calculates", "check": "Checks", "validate": "Validates", "verify": "Verifies",
          "parse": "Parses", "format": "Formats", "render": "Renders", "send": "Sends", "run": "Runs", "start": "Starts", "stop": "Stops", "handle": "Handles",
          "process": "Processes", "convert": "Converts", "extract": "Extracts", "score": "Scores", "rank": "Ranks", "record": "Records", "register": "Registers",
          "login": "Logs in", "logout": "Logs out", "is": "Answers whether it is", "has": "Answers whether there is", "to": "Converts to", "init": "Initialises"}


def _first_para(text: str | None, limit: int = 600) -> str:
    if not text:
        return ""
    para = re.split(r"\n\s*\n", text.strip())[0]
    return " ".join(para.split())[:limit]


def _words(name: str) -> list[str]:
    return [w.lower() for w in re.split(r"[_\s]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name.strip("_"))) if w]


def humanize(name: str) -> str:
    w = _words(name)
    if not w:
        return name
    head = _VERBS.get(w[0])
    return (head + " " + " ".join(w[1:])).strip() if head else " ".join(w).capitalize()


def _dotted(n: ast.AST) -> str:
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute):
        base = _dotted(n.value)
        return f"{base}.{n.attr}" if base else n.attr
    return ""


def _const(n: ast.AST | None) -> str | None:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "…" for v in n.values)
    return None


def _path_text(n: ast.AST) -> str | None:
    """`ROOT / ".env"` or `FRONTEND_DIR / "app.html"` -> a readable path."""
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        left, right = _path_text(n.left), _const(n.right)
        return f"{left}/{right}" if left and right else right
    if isinstance(n, ast.Name):
        return None if n.id in ("ROOT", "BASE_DIR", "BASE", "HERE") else n.id.lower().replace("_dir", "")
    return _const(n)


def _launch(call: ast.Call) -> str | None:
    """Describe a subprocess/uvicorn call that starts another program."""
    name = _dotted(call.func)
    if name in ("uvicorn.run",) and call.args:
        target = _const(call.args[0]) or _dotted(call.args[0]) or "the app"
        return f"Starts the web server for `{target}` with uvicorn"
    if name.split(".")[0] != "subprocess" and name not in ("os.system", "os.execvp"):
        return None
    arg = call.args[0] if call.args else None
    if isinstance(arg, (ast.List, ast.Tuple)):
        parts = [_const(e) or ("python" if _dotted(e) == "sys.executable" else _dotted(e) or "…") for e in arg.elts]
    else:
        parts = (_const(arg) or "").split() if arg is not None else []
    if not parts:
        return "Starts another program"
    for i, p in enumerate(parts):
        if p in ("uvicorn", "gunicorn") and i + 1 < len(parts):
            return f"Starts the web server for `{parts[i + 1]}` with {p}"
        if p == "streamlit":
            return f"Starts the Streamlit web app `{parts[-1] if parts[-1] != 'streamlit' else ''}`"
        if p == "http.server":
            return "Starts a simple static file web server"
    return f"Runs the command `{' '.join(parts[:6])}`"


class _Behaviour(ast.NodeVisitor):
    """What a block of code visibly does."""

    def __init__(self) -> None:
        self.acts: dict[str, None] = {}
        self.calls: dict[str, None] = {}
        self.env: list[tuple[str, int]] = []
        self.asks: dict[str, None] = {}      # what is requested from a data layer / service object
        self.returns: list[str] = []         # keys of a returned dictionary
        self.guarded = False

    def add(self, s: str) -> None:
        self.acts.setdefault(s, None)

    def visit_Call(self, n: ast.Call) -> None:  # noqa: N802
        d = _dotted(n.func)
        last = d.split(".")[-1]
        root = d.split(".")[0]
        launch = _launch(n)
        if launch:
            self.add(launch[0].lower() + launch[1:])
        elif root in ("httpx", "requests", "aiohttp") or d.endswith("urlopen"):
            self.add("calls an external service over HTTP")
        elif re.search(r"(chat\.completions|messages\.create|\.generate_content|responses\.create|\.ainvoke|\.invoke)$", d):
            self.add("calls an AI model")
        elif re.search(r"(session|db|cursor|conn|connection)\.(execute|query|get|scalars|scalar|fetch\w*)$", d, re.I) or last in ("find_one", "find"):
            self.add("reads from the database")
        if re.search(r"(session|db|cursor|conn|connection)\.(add|add_all|commit|delete|merge|insert)$", d, re.I) or last in ("insert_one", "update_one", "delete_one"):
            self.add("writes to the database")
        if last in ("send_message", "sendmail"):
            self.add("sends an email or message")
        if d in ("open",) or last in ("read_text", "write_text", "read_bytes", "write_bytes"):
            self.add("writes files" if last.startswith("write") else "reads or writes files")
        if d == "webbrowser.open":
            self.add("opens the web browser")
        if d in ("sys.exit", "exit"):
            self.add("can stop the program early")
        if d in ("os.getenv", "os.environ.get") and n.args and _const(n.args[0]):
            self.env.append((_const(n.args[0]) or "", n.lineno))
        owner = d.rsplit(".", 1)[0].lower() if "." in d else ""
        if re.search(r"(repo|repository|service|store|dao|client|manager|crud|memory|cache)", owner) and last not in ("get", "append", "items", "keys", "values", "format", "join", "strip", "lower"):
            self.asks.setdefault(" ".join(_words(last)), None)
        if re.search(r"(llm|model|provider|completion)", owner) and last in ("complete", "generate", "invoke", "ainvoke", "chat", "structured", "complete_json", "acomplete", "stream"):
            self.add("calls an AI model")
        if re.search(r"(vector|collection|chroma|faiss|index)", owner) and last in ("query", "search", "similarity_search", "add", "upsert", "count"):
            self.add("uses the vector search store")
        if isinstance(n.func, ast.Name):
            self.calls.setdefault(n.func.id, None)
        self.generic_visit(n)

    def visit_Subscript(self, n: ast.Subscript) -> None:  # noqa: N802
        if _dotted(n.value) == "os.environ" and _const(n.slice):
            self.env.append((_const(n.slice) or "", n.lineno))
        self.generic_visit(n)

    def visit_Try(self, n: ast.Try) -> None:  # noqa: N802
        self.guarded = self.guarded or bool(n.handlers)
        for x in n.body + n.orelse + n.finalbody:  # the except branches usually return empty defaults: not what the code is for
            self.visit(x)
        for h in n.handlers:
            for x in h.body:
                if not isinstance(x, ast.Return):
                    self.visit(x)

    def visit_Return(self, n: ast.Return) -> None:  # noqa: N802
        if isinstance(n.value, ast.Dict) and not self.returns:
            self.returns = [k.value.replace("_", " ") for k in n.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        self.generic_visit(n)

    def visit_Raise(self, n: ast.Raise) -> None:  # noqa: N802
        if isinstance(n.exc, ast.Call) and _dotted(n.exc.func).endswith("HTTPException"):
            code = next((k.value.value for k in n.exc.keywords if k.arg == "status_code" and isinstance(k.value, ast.Constant)), None) or (
                n.exc.args[0].value if n.exc.args and isinstance(n.exc.args[0], ast.Constant) else None)
            self.add(f"can reject the request with an error{f' {code}' if code else ''}")
        self.generic_visit(n)


def _behaviour(node: ast.AST) -> _Behaviour:
    b = _Behaviour()
    b.visit(node)
    return b


def _routes_of(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[tuple[str, str]]:
    out = []
    for d in fn.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in ("get", "post", "put", "patch", "delete", "websocket") and d.args and _const(d.args[0]) is not None:
            out.append((d.func.attr.upper(), _const(d.args[0]) or ""))
    return out


def _describe_function(fn: ast.FunctionDef | ast.AsyncFunctionDef, owner: str = "") -> dict[str, Any]:
    doc = _first_para(ast.get_docstring(fn), 400)
    b = _behaviour(fn)
    args = [a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs if a.arg not in ("self", "cls")]
    returns = ast.unparse(fn.returns)[:60] if fn.returns is not None else None
    routes = _routes_of(fn)
    acts = list(b.acts)[:5]
    detail = []
    if b.asks:
        detail.append("Relies on other objects to: " + ", ".join(list(b.asks)[:6]) + ".")
    if b.returns:
        detail.append("Returns " + ", ".join(b.returns[:8]) + ("…" if len(b.returns) > 8 else "") + ".")
    if b.guarded:
        detail.append("Handles errors instead of crashing.")
    if doc:
        summary, source = doc, "author"
    else:
        summary, source = humanize(fn.name) + ".", "code"
        if routes:
            summary = f"Handles {routes[0][0]} {routes[0][1] or '/'}: {humanize(fn.name).lower()}."
    return {"asks": list(b.asks)[:6], "gives": b.returns[:6], "detail": detail, "name": f"{owner}.{fn.name}" if owner else fn.name, "line": fn.lineno, "end_line": fn.end_lineno or fn.lineno, "summary": summary, "source": source,
            "takes": args[:8], "returns": returns, "does": acts, "calls": [c for c in b.calls if c not in {"len", "str", "int", "dict", "list", "set", "print", "range", "isinstance", "float", "bool", "super"}][:6],
            "route": f"{routes[0][0]} {routes[0][1] or '/'}" if routes else None, "private": fn.name.startswith("_")}


def _describe_class(c: ast.ClassDef) -> dict[str, Any]:
    bases = [_dotted(x).split(".")[-1] for x in c.bases]
    fields = [t.id for s in c.body if isinstance(s, (ast.Assign, ast.AnnAssign)) for t in (s.targets if isinstance(s, ast.Assign) else [s.target])
              if isinstance(t, ast.Name) and not t.id.startswith("_") and t.id != "model_config"]
    methods = [_describe_function(s, c.name) for s in c.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and not s.name.startswith("__")]
    table = next((s.value.value for s in c.body if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in s.targets)
                  and isinstance(s.value, ast.Constant)), None)
    doc = _first_para(ast.get_docstring(c), 400)
    if doc:
        summary, source = doc, "author"
    else:
        source = "code"
        shown = ", ".join(f for f in fields if f != "__tablename__")[:160]
        if table:
            summary = f"Database table `{table}`" + (f" storing {shown}." if shown else ".")
        elif {"BaseModel", "SQLModel", "TypedDict"} & set(bases) or any(isinstance(d, (ast.Name, ast.Call)) and "dataclass" in ast.unparse(d) for d in c.decorator_list):
            summary = "Data shape" + (f" with the fields {shown}." if shown else ".")
        elif any(b.endswith(("Error", "Exception")) for b in bases):
            summary = "A custom error type."
        elif "Enum" in bases or "StrEnum" in bases:
            summary = f"A fixed set of choices: {shown}."
        else:
            public = [m for m in methods if not m["private"]]
            summary = ("Main operations: " + "; ".join(m["summary"].rstrip(".")[:90] for m in public[:5]) + ".") if public else f"{humanize(c.name)}."
    return {"name": c.name, "line": c.lineno, "end_line": c.end_lineno or c.lineno, "summary": summary, "source": source, "bases": bases[:4], "fields": fields[:20], "methods": methods[:40]}


def _steps(tree: ast.Module, funcs: dict[str, ast.AST]) -> list[dict[str, Any]]:
    """What happens, in order, when the file is run as a program (module level and the __main__ block)."""
    out: list[dict[str, Any]] = []

    def add(line: int, text: str) -> None:
        if not out or out[-1]["text"] != text:
            out.append({"line": line, "text": text})

    def walk(stmts: list[ast.stmt], depth: int = 0) -> None:
        for s in stmts:
            if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)):
                continue
            if isinstance(s, ast.If) and isinstance(s.test, ast.Compare) and isinstance(s.test.left, ast.Name) and s.test.left.id == "__name__":
                walk(s.body, depth)
                continue
            exits = any(isinstance(x, ast.Call) and _dotted(x.func) in ("sys.exit", "exit") or isinstance(x, ast.Raise) for x in ast.walk(s))
            if isinstance(s, ast.If) and exits:
                missing = [x for x in ast.walk(s.test) if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "exists"]
                if missing:
                    what = _path_text(missing[0].func.value) if isinstance(missing[0].func, ast.Attribute) else None
                    add(s.lineno, f"Checks that `{what or 'a required file'}` exists, and stops with a message if not.")
                else:
                    add(s.lineno, f"Stops early if `{ast.unparse(s.test)[:70]}`.")
                continue
            calls = [x for x in ast.walk(s) if isinstance(x, ast.Call)]
            hit = False
            for c in calls:
                d = _dotted(c.func)
                launch = _launch(c)
                if launch:
                    add(c.lineno, launch + ".")
                    hit = True
                elif d.endswith("urlopen") or (d.split(".")[0] in ("requests", "httpx") and "health" in ast.unparse(c).lower()):
                    add(c.lineno, "Waits until the server answers its health check." if isinstance(s, (ast.For, ast.While)) else "Calls a URL over HTTP.")
                    hit = True
                elif d == "webbrowser.open":
                    add(c.lineno, "Opens the app in your web browser.")
                    hit = True
                elif d in funcs and depth < 2:
                    doc = _first_para(ast.get_docstring(funcs[d]), 140)  # type: ignore[arg-type]
                    add(c.lineno, f"Calls `{d}()`: {doc or humanize(d).lower() + '.'}")
                    hit = True
                elif d.endswith(".wait") and "." in d and any("Starts" in x["text"] for x in out):
                    add(c.lineno, "Keeps running until you stop it, then shuts the servers down.")
                    hit = True
                elif d.endswith(".include_router"):
                    add(c.lineno, f"Adds the endpoints from `{ast.unparse(c.args[0])[:50] if c.args else 'a router'}` to the app.")
                    hit = True
                elif d.endswith((".add_middleware",)):
                    add(c.lineno, f"Adds middleware `{ast.unparse(c.args[0])[:40] if c.args else ''}` (runs around every request).")
                    hit = True
                elif d.split(".")[-1] in ("FastAPI", "Flask"):
                    add(c.lineno, "Creates the web application.")
                    hit = True
                elif d.endswith(".mount"):
                    add(c.lineno, "Serves static files.")
                    hit = True
            if not hit and isinstance(s, (ast.For, ast.While, ast.With, ast.Try)):
                walk(s.body, depth + 1)

    walk(tree.body)
    return out[:20]


def _cli_options(tree: ast.Module) -> list[str]:
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_argument" and n.args and _const(n.args[0]):
            help_ = next((_const(k.value) for k in n.keywords if k.arg == "help"), None)
            out.append(f"{_const(n.args[0])}" + (f": {help_}" if help_ else ""))
    return out[:15]


def explain_python(path: str, source: str) -> dict[str, Any]:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return {"category": "Python file", "purpose": "Raven could not parse this file (it may use newer Python syntax).", "purpose_source": "code", "functions": [], "classes": [], "steps": [],
                "endpoints": [], "env": [], "uses": [], "run": [], "options": []}
    funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    functions = [_describe_function(n) for n in funcs.values()]
    for f in functions:
        helpers = [c for c in f["calls"] if c in funcs and c != f["name"]]
        if helpers:
            f["detail"].insert(0, "Uses these helpers from this file: " + ", ".join(helpers[:5]) + ".")
    classes = [_describe_class(n) for n in tree.body if isinstance(n, ast.ClassDef)]
    steps = _steps(tree, funcs)
    whole = _behaviour(tree)
    routes = [{"route": f["route"], "handler": f["name"], "summary": f["summary"], "line": f["line"]} for f in functions + [m for c in classes for m in c["methods"]] if f["route"]]
    imports: dict[str, None] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imports.setdefault(a.name.split(".")[0], None)
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            imports.setdefault(n.module.split(".")[0], None)
    uses = [{"name": m, "what": LIBS[m]} for m in imports if m in LIBS and m not in _QUIET and m not in ("json", "pathlib", "os", "logging")]
    has_main = any(isinstance(n, ast.If) and "__name__" in ast.unparse(n.test) for n in tree.body)
    creates_app = any(isinstance(n, ast.Call) and _dotted(n.func).split(".")[-1] in ("FastAPI", "Flask") for n in ast.walk(tree))
    launches = any("Starts" in s["text"] for s in steps)
    name = PurePosixPath(path).name
    stem = PurePosixPath(path).stem
    parts = {p.lower() for p in PurePosixPath(path).parts[:-1]}
    if stem == "__init__":
        category = "Package marker"
    elif name.startswith("test_") or "tests" in parts:
        category = "Tests"
    elif launches and not routes:
        category = "Launcher: starts the project"
    elif creates_app:
        category = "Application entry point"
    elif routes:
        category = "API endpoints"
    elif any(c["summary"].startswith("Database table") for c in classes):
        category = "Database models"
    elif classes and all(c["summary"].startswith("Data shape") for c in classes):
        category = "Data shapes (schemas)"
    elif has_main or (steps and not functions and not classes):
        category = "Script you run directly"
    elif stem in ("config", "settings", "constants"):
        category = "Configuration"
    else:
        category = "Module: reusable code"
    doc = ast.get_docstring(tree)
    if not doc:
        head = []
        for line in source.split("\n")[:25]:
            if line.startswith("#!") or not line.strip() and not head:
                continue
            if not line.startswith("#"):
                break
            head.append(line.lstrip("# "))
        doc = "\n".join(head).strip() or None
    if doc:
        purpose, purpose_source = " ".join(doc.strip().split("\n\n")[0].split())[:900], "author"
        more = [" ".join(p.split()) for p in doc.strip().split("\n\n")[1:3]]
    else:
        more, purpose_source = [], "code"
        public = [f for f in functions if not f["private"]]
        bits = []
        if category == "Package marker":
            bits.append("Marks this folder as a Python package" + (" and re-exports names from it." if tree.body else "."))
        elif routes:
            bits.append(f"This file answers {len(routes)} request type(s) from the frontend or other clients:")
            by_name = {f["name"]: f for f in functions}
            for rt in routes[:6]:
                f = by_name.get(rt["handler"])
                extra = "" if not f else " ".join(([f["summary"]] if f["source"] == "author" else []) + (["It " + ", ".join(f["does"][:3]) + "."] if f["does"] else []))
                bits.append(f"{rt['route']} ({humanize(rt['handler']).lower()}). {extra}".strip())
        elif category == "Database models":
            bits.append("Defines the database tables: " + ", ".join(c["name"] for c in classes[:6]) + ".")
        else:
            offers = [f"{f['name']}()" for f in public[:4]]
            names = [c["name"] for c in classes[:4]]
            lead = []
            if names:
                lead.append("defines " + ", ".join(names) + (f" and {len(classes) - 4} more" if len(classes) > 4 else ""))
            if offers:
                lead.append("provides " + ", ".join(offers) + (f" and {len(public) - 4} more" if len(public) > 4 else ""))
            if not lead and tree.body:
                assigned = [t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name) and not t.id.startswith("_")]
                lead.append("holds shared values: " + ", ".join(assigned[:6]) if assigned else "gathers imports for other files")
            bits.append(f"{humanize(stem)}: {' and '.join(lead) if lead else 'an empty module'}.")
            for c in classes[:3]:
                if c["source"] == "author":
                    bits.append(f"{c['name']}: {c['summary']}")
                for m in [m for m in c["methods"] if not m["private"]][:4]:
                    sentence = []
                    if m["source"] == "author":
                        sentence.append(m["summary"].rstrip("."))
                    if m["asks"]:
                        sentence.append("uses other objects to " + ", ".join(m["asks"]))
                    if m["gives"]:
                        sentence.append("returns " + ", ".join(m["gives"]) + (" and more" if len(m["gives"]) == 6 else ""))
                    if m["does"]:
                        sentence.append(", ".join(m["does"][:3]))
                    if sentence:
                        bits.append(f"{m['name']}() " + "; ".join(sentence) + ".")
            if public:
                bits.append("What the functions do: " + " ".join(f"{f['name']} - {f['summary'].rstrip('.')[:110]};" for f in public[:4]))
        if whole.acts and not routes:
            bits.append("Along the way it " + ", ".join(list(whole.acts)[:4]) + ".")
        purpose = " ".join(bits)
    run = []
    if has_main or category.startswith("Launcher") or category.startswith("Script"):
        run.append(f"python {path}")
    env: dict[str, int] = {}
    for k, line in whole.env:
        env.setdefault(k, line)
    return {"category": category, "purpose": purpose, "purpose_more": more, "purpose_source": purpose_source, "functions": functions[:80], "classes": classes[:40], "steps": steps,
            "endpoints": routes[:60], "env": [{"name": k, "line": v} for k, v in env.items()][:30], "uses": uses[:20], "run": run, "options": _cli_options(tree)}


_JS_FN = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\s+([A-Za-z_$][\w$]*)|(?:const|let)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>)", re.M)
_JS_FETCH = re.compile(r"""(?:fetch|axios(?:\.(get|post|put|patch|delete))?|api(?:\.(get|post|put|delete))?|get|post)\(\s*[`'"]((?:https?://[^`'"\s]+)?/[^`'"\s)]*)""")


def explain_other(path: str, source: str) -> dict[str, Any]:
    """Frontend and setup files: the author's own header comment plus what is plainly visible in the text."""
    name = PurePosixPath(path).name
    ext = PurePosixPath(path).suffix.lower()
    functions, endpoints, purpose, source_kind, uses = [], [], "", "code", []
    m = re.match(r"\s*(?:/\*+([\s\S]*?)\*/|<!--([\s\S]*?)-->|((?://.*\n)+))", source)
    if m:
        raw = next(g for g in m.groups() if g)
        kept = [re.sub(r"^\s*(\*|//)\s?", "", ln).strip(" =═-─━*#/|") for ln in raw.split("\n")]  # drop banner rules around header comments
        purpose = " ".join(" ".join(k for k in kept if re.search(r"[A-Za-z]{2}", k)).split())[:600]
        purpose_has = len(purpose) > 15
        source_kind = "author" if purpose_has else "code"
        purpose = purpose if purpose_has else ""
    lines = source.split("\n")
    if ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".vue"):
        category = "Frontend code"
        for mm in _JS_FN.finditer(source):
            fn = mm.group(1) or mm.group(2)
            line = source.count("\n", 0, mm.start()) + 1
            prev = lines[line - 2].strip() if line >= 2 else ""
            comment = prev.lstrip("/* ").rstrip("*/ ") if prev.startswith(("//", "/*", "*")) else ""
            component = fn[0].isupper() and ext in (".jsx", ".tsx")
            functions.append({"name": fn, "line": line, "end_line": line, "summary": comment or (f"Screen or component: {humanize(fn)}." if component else humanize(fn) + "."),
                              "source": "author" if comment else "code", "does": [], "calls": [], "takes": [], "returns": None, "route": None, "private": False})
        for mm in _JS_FETCH.finditer(source):
            endpoints.append({"route": f"{(mm.group(1) or mm.group(2) or 'CALL').upper()} {mm.group(3)}", "handler": "", "summary": "Request sent from this file to the backend.",
                              "line": source.count("\n", 0, mm.start()) + 1})
        uses = [{"name": u, "what": "imported library"} for u in dict.fromkeys(re.findall(r"""(?:from|require\()\s*['"]([^./'"][^'"]*)['"]""", source))][:12]
        if not purpose:
            names = ", ".join(f["name"] for f in functions[:6])
            purpose = f"Browser code{f' defining {names}' if names else ''}." + (f" It talks to the backend ({len(endpoints)} request(s))." if endpoints else "")
    elif ext in (".html", ".htm"):
        category = "Web page"
        title = re.search(r"<title>(.*?)</title>", source, re.S | re.I)
        heads = [re.sub(r"<[^>]+>", "", h).strip() for h in re.findall(r"<h[12][^>]*>(.*?)</h[12]>", source, re.S | re.I)][:5]
        purpose = purpose or (f"Page titled “{' '.join(title.group(1).split())}”." if title else "A web page.") + (f" Sections: {'; '.join(h for h in heads if h)}." if heads else "")
        uses = [{"name": s, "what": "script loaded by this page"} for s in re.findall(r"<script[^>]+src=['\"]([^'\"]+)", source)][:10]
    elif ext in (".css", ".scss"):
        category = "Styles"
        sel = list(dict.fromkeys(re.findall(r"^\s*\.([A-Za-z][\w-]*)", source, re.M)))[:10]
        purpose = purpose or f"Visual styling ({len(lines)} lines)." + (f" Styles classes such as {', '.join(sel)}." if sel else "")
    else:
        category = {"readme.md": "Project readme", "dockerfile": "Container build recipe", "docker-compose.yml": "Multi-service run configuration", "requirements.txt": "Python dependency list",
                    "package.json": "JavaScript project manifest", ".env.example": "Example settings", "procfile": "Process start commands", "pyproject.toml": "Python project manifest"}.get(name.lower(), "Setup or documentation file")
        if name.lower().endswith(".md"):
            body = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith(("#", "!", "<", "|", "[!", "`", "-", "*", ">"))]
            purpose = " ".join(body[:3])[:500] or "Documentation."
            source_kind = "author"
        else:
            purpose = purpose or f"{category} ({len(lines)} lines)."
    return {"category": category, "purpose": purpose, "purpose_more": [], "purpose_source": source_kind, "functions": functions[:60], "classes": [], "steps": [], "endpoints": endpoints[:30],
            "env": [], "uses": uses, "run": [], "options": []}


def explain_file(path: str, content: str | None) -> dict[str, Any]:
    if content is None:
        return {"category": "Not stored", "purpose": "Raven did not store this file's text (binary, too large, excluded or not a supported type), so it cannot explain it.", "purpose_source": "code",
                "purpose_more": [], "functions": [], "classes": [], "steps": [], "endpoints": [], "env": [], "uses": [], "run": [], "options": []}
    return explain_python(path, content) if path.endswith(".py") else explain_other(path, content)
