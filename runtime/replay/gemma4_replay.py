"""4DEVA edit-call replay: diagnose Gemma 4 edit_file/write_file failures from harness traces.

Package code does the parsing and rendering: vLLM 0.19.1's Gemma4ToolParser and _parse_gemma4_args (install the hosts'
wheelhouse first, see install_wheelhouse) and the model's own chat template and tokenizer (transformers). This module only
finds trace files, keeps what the checks need in memory, and counts. It never writes code or task text.

Use in a Kaggle notebook (CPU is enough; attach the wheelhouse, the model and any input holding trace_<task>.json files):
    import sys; sys.path.insert(0, '/kaggle/input/<this dataset>/replay')
    import gemma4_replay as R
    R.install_wheelhouse()                      # or install_wheelhouse('/kaggle/input/.../wheelhouse')
    ctx = R.load_package()                      # or load_package('/kaggle/input/.../model folder')
    print(R.verify(ctx))
    sources = R.discover()                      # every attached input with harness traces, cleaned in memory
    report = R.run(ctx, sources)                # counts per source; R.write(report, '/kaggle/working') saves them
"""
from __future__ import annotations

import collections
import csv
import glob
import gzip
import hashlib
import itertools
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

INPUT_ROOT = os.environ.get('REPLAY_INPUT_ROOT', '/kaggle/input')   # where Kaggle mounts attached inputs
MAX_TRACE_BYTES = int(os.environ.get('REPLAY_MAX_TRACE_BYTES', str(200 * 1024 * 1024)))

EDIT = {'edit_file', 'write_file'}
REQ = {'edit_file': {'filepath', 'old_string', 'new_string'}, 'write_file': {'filepath', 'content'}}
KNOWN = {'edit_file': {'filepath', 'old_string', 'new_string', 'allow_multiple'}, 'write_file': {'filepath', 'content'}}
KEYS = ('filepath', 'old_string', 'new_string', 'content', 'allow_multiple')
SWALLOWED = re.compile(r',\s*(filepath|old_string|new_string|content|allow_multiple)\s*:\s*$')
EXPECTED_SHA256 = {  # the files our runs of gemma-4-31b-it-qat-w4a16-ct recorded, and the v0.19.1 parser
    'chat_template.jinja': '94899c0f917d93f6fe81c95744d1e8ddab2d21d39228d2e4aec1fb2a25bff413',
    'tokenizer.json': 'cc8d3a0ce36466ccc1278bf987df5f71db1719b9ca6b4118264f45cb627bfe0f',
    'gemma4_tool_parser.py': '682b2152b76c',
}


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _one(pattern: str, what: str, root: str) -> Path:
    hits = sorted(glob.glob(os.path.join(root, '**', pattern), recursive=True))
    if not hits:
        raise FileNotFoundError(f'no {what} ({pattern}) under {root}: attach it or pass its path')
    dirs = sorted({str(Path(h).parent) for h in hits})
    if len(dirs) > 1:
        raise RuntimeError(f'{len(dirs)} folders hold {pattern} under {root}: pass the one to use: {dirs}')
    return Path(dirs[0])


def install_wheelhouse(wheels: str | None = None, exclude: tuple = ('cutlass',), root: str = INPUT_ROOT) -> dict:
    """Install a local wheelhouse offline: no index, no dependency resolution, only the wheels in that folder."""
    wdir = Path(wheels) if wheels else _one('swegemma-*.whl', 'harness wheelhouse', root)
    tmp = Path(tempfile.mkdtemp(prefix='wheelhouse-'))
    for w in sorted(wdir.glob('*.whl')):
        if not any(x in w.name.lower() for x in exclude):
            os.symlink(w.resolve(), tmp / w.name)
    r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--no-index', '--no-deps', '--force-reinstall',
                        *sorted(map(str, tmp.glob('*.whl')))], capture_output=True, text=True)
    import importlib
    importlib.invalidate_caches()
    from importlib.metadata import version
    return {'pip_exit': r.returncode, **{p: version(p) for p in ('vllm', 'transformers')}}


class Ctx:
    """The package objects every check uses."""

    def __init__(self, model_dir: Path):
        import vllm.tool_parsers.gemma4_tool_parser as G4
        from transformers import AutoTokenizer
        try:
            from vllm.entrypoints.openai.chat_completion.protocol import ChatCompletionRequest
        except ImportError:
            from vllm.entrypoints.openai.protocol import ChatCompletionRequest
        self.model_dir = Path(model_dir)
        self.G4 = G4
        self.PARSE = G4._parse_gemma4_args
        self.Q = G4.STRING_DELIM
        self.TOK = AutoTokenizer.from_pretrained(str(model_dir))
        self.TOK.chat_template = (self.model_dir / 'chat_template.jinja').read_text()
        self.SERVER = G4.Gemma4ToolParser(self.TOK)
        self.REQ_OBJ = ChatCompletionRequest(model='m', messages=[{'role': 'user', 'content': 'x'}],
                                             tools=[{'type': 'function', 'function': {'name': 'edit_file', 'parameters': {'type': 'object', 'properties': {}}}}])
        self.TOOLS = [{'type': 'function', 'function': {'name': n, 'description': 'x', 'parameters': {
            'type': 'object', 'properties': {k: {'type': 'string'} for k in ks}, 'required': ks}}}
            for n, ks in (('edit_file', ['filepath', 'old_string', 'new_string']), ('write_file', ['filepath', 'content']))]
        self.hashes = {'chat_template.jinja': sha256(self.model_dir / 'chat_template.jinja'),
                       'tokenizer.json': sha256(self.model_dir / 'tokenizer.json'),
                       'gemma4_tool_parser.py': sha256(G4.__file__)}

    def server_parse(self, text: str) -> list:
        """Exactly what the server does with a reply."""
        res = self.SERVER.extract_tool_calls(text, self.REQ_OBJ)
        return [(c.function.name, json.loads(c.function.arguments)) for c in (res.tool_calls or [])]

    def template_writes(self, name: str, args: dict) -> str:
        """Exactly what the chat template writes for an earlier call into the next prompt."""
        msgs = [{'role': 'user', 'content': 'u'},
                {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'c1', 'type': 'function', 'function': {'name': name, 'arguments': args}}]},
                {'role': 'tool', 'tool_call_id': 'c1', 'name': name, 'content': '{}'}]
        m = self.SERVER.tool_call_regex.search(self.TOK.apply_chat_template(msgs, tools=self.TOOLS, tokenize=False, add_generation_prompt=True))
        return m.group(0) if m else ''


def load_package(model_dir: str | None = None, root: str = INPUT_ROOT) -> Ctx:
    """model_dir: the model folder whose chat_template.jinja and tokenizer.json to use (no weights are loaded).
    Without it, the single attached folder holding a chat_template.jinja is used; several raise an error."""
    return Ctx(Path(model_dir) if model_dir else _one('chat_template.jinja', 'model folder', root))


def verify(ctx: 'Ctx', expected: dict | None = None) -> dict:
    """Compare the loaded files with reference hashes (default: those our runs of gemma-4-31b-it-qat-w4a16-ct recorded)."""
    expected = EXPECTED_SHA256 if expected is None else expected
    return {k: ('match' if ctx.hashes.get(k, '').startswith(v) else 'DIFFERS') for k, v in expected.items()}


# --- display: structure only ----------------------------------------------------------------------------------------
def mask(text: str, Q: str = '<|"|>') -> str:
    """Call tags, the delimiter token and the five parameter names stay; every other run of text becomes <n chars>,
    keeping only a quote character at its start or end so the quoting style stays visible."""
    struct = re.compile(r'(<\|tool_call>\s*call\s*[:\s,]\s*\w+\s*\{|\}<tool_call\|>|' + re.escape(Q)
                        + r'|(?<![\w])(?:' + '|'.join(KEYS) + r')\s*:)')
    out = []
    for i, part in enumerate(struct.split(text)):
        if i % 2:
            out.append(part); continue
        if not part:
            continue
        lead = part[0] if part[0] in ('"', "'") else ''
        m = re.search(r'([`"\'])?(,\s*)$', part)
        tail = ((m.group(1) or '') + (m.group(2) or '')) if m else ''
        core = len(part) - len(lead) - len(tail)
        out.append(lead + (f'⟨{core} chars⟩' if core > 0 else '') + tail)
    return ''.join(out)


def show_keys(args) -> list:
    return [k if k in KEYS else f'⟨key of {len(k)} chars⟩' for k in args]


# --- inputs: find and clean ------------------------------------------------------------------------------------------
_STOP = {'output', 'diag_out', 'harness_results', 'results', 'traces'}


def _source_of(path: str, root: str) -> str:
    keep = []
    for p in Path(path).relative_to(root).parts:
        if p in _STOP or p.startswith(('results_', 'arena_', 'trace_')):
            break
        keep.append(p)
    return '/'.join(keep) or Path(path).parent.name


def clean_trace(path: str) -> tuple[list, list]:
    """Keep only the call order, edit/write arguments, and reply text still holding <|tool_call>."""
    if os.path.getsize(path) > MAX_TRACE_BYTES:
        raise ValueError(f'{path} is larger than {MAX_TRACE_BYTES} bytes')
    with open(path, encoding='utf-8') as f:
        t = json.load(f)
    if not isinstance(t, dict):
        raise ValueError(f'{path} is not a harness trace')
    calls, raw = [], []
    for s in t.get('steps', []):
        for c in s.get('tool_calls') or []:
            name = c.get('function_name')
            calls.append([name, c.get('arguments') if name in EDIT else None])
        msg = s.get('message')
        if isinstance(msg, str) and '<|tool_call>' in msg:
            raw.append({'run': '', 'task': Path(path).stem[6:], 'text': msg[msg.index('<|tool_call>'):]})
    return calls, raw


def discover(root: str = INPUT_ROOT) -> dict:
    """Every input under root with harness trace files, plus any recorded_edit_calls.json(.gz) record."""
    sources: dict = {}
    for rec in sorted(glob.glob(os.path.join(root, '**', 'recorded_edit_calls.json*'), recursive=True)):
        if os.path.getsize(rec) > MAX_TRACE_BYTES:
            continue
        b = Path(rec).read_bytes()
        P = json.loads(gzip.decompress(b) if rec.endswith('.gz') else b)
        if not (isinstance(P, dict) and isinstance(P.get('traces'), list)):
            continue
        sources[f'record: {_source_of(str(Path(rec).parent), root)}'] = {'traces': [t['calls'] for t in P['traces']], 'raw': P['raw_replies']}
    for p in sorted(glob.glob(os.path.join(root, '**', 'trace_*.json'), recursive=True)):
        try:
            calls, raw = clean_trace(p)
        except (ValueError, OSError, UnicodeDecodeError):
            continue
        S = sources.setdefault(_source_of(p, root), {'traces': [], 'raw': []})
        S['traces'].append(calls); S['raw'] += raw
    return sources


# --- checks -----------------------------------------------------------------------------------------------------------
def raw_counts(ctx: Ctx, raws: list) -> collections.Counter:
    C = collections.Counter()
    for x in raws:
        C['raw replies'] += 1
        C['parsed by the server as recorded'] += bool(ctx.server_parse(x['text']))
        for n, a in ctx.server_parse(re.sub(r'(<\|tool_call>\s*call)[ ,]+', r'\1:', x['text'], count=1)):
            if n != 'edit_file':
                continue
            C['edit_file once the separator is corrected'] += 1
            if not REQ['edit_file'] <= set(a):
                C['missing a parameter, strings between <|"|>' if x['text'].count(ctx.Q) >= 2 else 'missing a parameter, plain quotes and no <|"|>'] += 1
    return C


def one_token_short(ctx: Ctx, args: dict):
    """A raw text well formed except for ONE missing closing <|"|> that the parser turns into exactly `args`
    (the parser keeps raw order, so the recorded order is used)."""
    Q, items = ctx.Q, list(args.items())
    k = next((i for i, (kk, v) in enumerate(items) if isinstance(v, str) and SWALLOWED.search(v)), None)
    if k is None:
        return None
    head = ','.join(f'{kk}:{Q}{v}{Q}' for kk, v in items[:k + 1])
    for forms in itertools.product((0, 1), repeat=min(len(items) - k - 1, 8)):
        rest = [f'{kk}:{Q}{v}{Q}' if f else f'{kk}:{v}' for (kk, v), f in zip(items[k + 1:], forms)]
        raw = ','.join([head] + rest)
        if ctx.PARSE(raw) == args:
            return raw, items[k]
    return None


def replay(ctx: Ctx, traces: list) -> tuple[collections.Counter, tuple | None]:
    C, example = collections.Counter(), None
    for t in traces:
        for name, args in t:
            if name not in EDIT or not isinstance(args, dict):
                continue
            back = ctx.server_parse(ctx.template_writes(name, args))
            back = back[0][1] if back else None
            if not (REQ[name] - set(args) or set(args) - KNOWN[name]):
                C['complete calls'] += 1
                C['T2 complete: the template writes it, the parser reads it back unchanged'] += back == args
                continue
            C['broken calls'] += 1
            C['T3 broken: the template writes it back, the parser reads the same broken call'] += back == args
            rv = one_token_short(ctx, args)
            if not rv:
                C['broken without a swallowed parameter name'] += 1
                continue
            C['T4 one missing <|"|> reproduces the recorded arguments exactly'] += 1
            raw, (kk, v) = rv
            m = SWALLOWED.search(v)
            fixed = raw.replace(f'{kk}:{ctx.Q}{v}{ctx.Q}', f'{kk}:{ctx.Q}{v[:m.start()]}{ctx.Q}{v[m.start():]}{ctx.Q}', 1)
            got = ctx.PARSE(fixed)
            C['T5 the token put back gives a complete call'] += not (REQ[name] - set(got)) and not (set(got) - KNOWN[name])
            if example is None:
                example = (name, args, raw, fixed)
    return C, example


def run(ctx: Ctx, sources: dict) -> dict:
    report = {'hashes': ctx.hashes, 'sources': {}}
    for name, S in sources.items():
        C, ex = replay(ctx, S['traces'])
        report['sources'][name] = {'traces': len(S['traces']), 'raw_replies': dict(raw_counts(ctx, S['raw'])), 'replay': dict(C)}
        if ex and 'example' not in report:
            n, args, raw, fixed = ex
            report['example'] = {'recorded keys': show_keys(args),
                                 'one token short': mask(f'<|tool_call>call:{n}' + '{' + raw + '}<tool_call|>', ctx.Q),
                                 'token put back': mask(f'<|tool_call>call:{n}' + '{' + fixed + '}<tool_call|>', ctx.Q),
                                 'template, next prompt': mask(ctx.template_writes(n, args), ctx.Q)}
    return report


def write(report: dict, out_dir: str) -> None:
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    with open(out / 'replay_counts.csv', 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['source', 'measure', 'count'])
        for name, S in report['sources'].items():
            for k, v in list(S['raw_replies'].items()) + list(S['replay'].items()):
                w.writerow([name, k, v])
    (out / 'summary.json').write_text(json.dumps(report, indent=1, ensure_ascii=False))
