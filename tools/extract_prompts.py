"""Write every LLM prompt and JSON schema of an exported FlowPilot workflow to prompts/.

Usage:
    python tools/extract_prompts.py projects/<nn-name>

Reads projects/<nn-name>/workflow.json (the sanitized export) and, for each
Basic LLM Chain or Information Extractor node, writes:
    prompts/<node-slug>.md           model settings, system prompt, user prompt template
    prompts/<node-slug>.schema.json  the structured output schema, if the node has one

It also handles a request built in a Code node and sent by an HTTP Request node
(used when a file such as a PDF goes to the model). The Code node must define
`const system = ...;` and `const schema = {...};` and put the request into
`ai_request` with `response_format`. The prompt is named after the HTTP node.

Run it after every export, so the prompts in the repository always match the workflow.
"""
import json
import re
import sys
from pathlib import Path

CHAIN_TYPES = ('chainLlm', 'informationExtractor')


def slug(name: str) -> str:
    name = re.sub(r'\(ai\)', '', name, flags=re.I)
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def strip_expr(text: str) -> str:
    """n8n stores expressions with a leading '='."""
    return text[1:] if isinstance(text, str) and text.startswith('=') else (text or '')


JS_TOKEN = re.compile(r"'((?:[^'\\]|\\.)*)'|([A-Za-z_$][\w$.]*)|(\s+|[^'\w$\s])")


def js_string(raw: str) -> str:
    return re.sub(r"\\(.)", r"\1", raw)


def js_concat_to_text(expr: str) -> str:
    """'a ' + meta.client + ' b' -> 'a {client} b'. Only string literals and names."""
    out = []
    for lit, name, _ in JS_TOKEN.findall(expr):
        if lit or (not name and _ == ''):
            out.append(js_string(lit))
        elif name:
            out.append('{' + name.split('.')[-1] + '}')
    return ''.join(out)


def js_object_to_json(src: str):
    """Convert a plain JS object literal (single-quoted strings, bare keys) to Python data."""
    parts = []
    for lit, name, other in JS_TOKEN.findall(src):
        if lit or (name == '' and other == ''):
            parts.append(json.dumps(js_string(lit), ensure_ascii=False))
        elif name:
            parts.append(name if name in ('true', 'false', 'null') or name[0].isdigit() else json.dumps(name))
        else:
            parts.append(other)
    text = ''.join(parts)
    text = re.sub(r',\s*([}\]])', r'\1', text)
    return json.loads(text)


def balanced(src: str, start: int) -> str:
    """Return the {...} block that starts at src[start] == '{'."""
    depth, i, in_str = 0, start, False
    while i < len(src):
        c = src[i]
        if in_str:
            if c == '\\':
                i += 1
            elif c == "'":
                in_str = False
        elif c == "'":
            in_str = True
        elif c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return src[start:i + 1]
        i += 1
    raise ValueError('unbalanced braces')


def code_built_prompts(wf: dict, nodes: dict, config_model: str, out_dir: Path) -> list[str]:
    written = []
    for node in wf['nodes']:
        code = node.get('parameters', {}).get('jsCode', '')
        if not node['type'].endswith('.code') or 'response_format' not in code or 'const system' not in code:
            continue
        targets = [l['node'] for g in wf.get('connections', {}).get(node['name'], {}).get('main', []) for l in g]
        sender = targets[0] if targets else node['name']
        name = slug(sender)
        system = js_concat_to_text(re.search(r'const system = (.*?);\n', code, re.S).group(1))
        user = re.search(r"type: 'text', text: (.*?) \}", code, re.S)
        user_text = js_concat_to_text(user.group(1)) if user else ''
        settings = {k: v for k, v in re.findall(r'\b(temperature|max_tokens): ([\d.]+)', code)}
        engine = re.search(r"engine: '(\w+)'", code)
        lines = [f'# {sender}', '',
                 f"Node type: `httpRequest` to the OpenRouter chat completions API. The request is built in the Code node `{node['name']}`.",
                 f"Model: `{config_model}` (set in the Config node, field `ai_model`)" if config_model else '',
                 'Settings: ' + ', '.join(f'`{k}: {v}`' for k, v in settings.items()) if settings else '',
                 'Input: the PDF, sent as a file (`type: file`, base64 data URL)' + (f", OpenRouter `file-parser` plugin with engine `{engine.group(1)}`" if engine else ''),
                 f'Output: JSON, enforced with `response_format: json_schema` (strict), schema in [`{name}.schema.json`]({name}.schema.json)',
                 '', '## System prompt', '', '`{...}` parts are filled in from the workflow data at run time.', '',
                 '```text', system.strip(), '```', '', '## User message', '', '```text', user_text.strip(), '[PDF file]', '```', '']
        (out_dir / f'{name}.md').write_text('\n'.join(l for l in lines if l is not None), encoding='utf-8')
        written.append(f'{name}.md')
        m = re.search(r'const schema = ', code)
        schema = js_object_to_json(balanced(code, code.index('{', m.end() - 1)))
        (out_dir / f'{name}.schema.json').write_text(json.dumps(schema, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        written.append(f'{name}.schema.json')
    return written


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    project = Path(sys.argv[1])
    wf = json.loads((project / 'workflow.json').read_text(encoding='utf-8'))
    nodes = {n['name']: n for n in wf['nodes']}

    # Sub-nodes (model, output parser) point at their chain through ai_* connections.
    attached: dict[str, dict[str, dict]] = {}
    for source, outputs in wf.get('connections', {}).items():
        for kind, groups in outputs.items():
            if not kind.startswith('ai_'):
                continue
            for group in groups:
                for link in group:
                    attached.setdefault(link['node'], {})[kind] = nodes[source]

    config_model = ''
    for a in nodes.get('Config', {}).get('parameters', {}).get('assignments', {}).get('assignments', []):
        if a.get('name') == 'ai_model':
            config_model = a.get('value', '')

    out_dir = project / 'prompts'
    out_dir.mkdir(exist_ok=True)
    written = []
    for node in wf['nodes']:
        if not node['type'].endswith(CHAIN_TYPES):
            continue
        p = node['parameters']
        subs = attached.get(node['name'], {})
        model = subs.get('ai_languageModel', {}).get('parameters', {})
        parser = subs.get('ai_outputParser')
        system = ''
        for m in p.get('messages', {}).get('messageValues', []):
            system += strip_expr(m.get('message', ''))
        system = system or strip_expr(p.get('options', {}).get('systemPromptTemplate', ''))
        name = slug(node['name'])

        lines = [f"# {node['name']}", '']
        lines.append(f"Node type: `{node['type'].split('.')[-1]}`")
        model_name = strip_expr(model.get('model', ''))
        if '{{' in model_name:
            # The model comes from the Config node, so show the value set there.
            model_name = config_model or model_name
            lines.append(f"Model: `{model_name}` (set in the Config node, field `ai_model`)")
        elif model_name:
            lines.append(f"Model: `{model_name}`")
        opts = model.get('options', {})
        if opts:
            lines.append('Settings: ' + ', '.join(f'`{k}: {v}`' for k, v in opts.items()))
        schema = None
        if parser:
            schema = parser['parameters'].get('inputSchema') or parser['parameters'].get('jsonSchemaExample')
        elif p.get('inputSchema'):
            schema = p['inputSchema']
        if schema:
            lines.append(f"Output: JSON, validated against [`{name}.schema.json`]({name}.schema.json)")
        else:
            lines.append('Output: plain text')
        lines += ['', '## System prompt', '', '```text', system.strip(), '```', '',
                  '## User prompt template', '',
                  '`{{ ... }}` parts are n8n expressions filled in at run time.', '',
                  '```text', strip_expr(p.get('text', '')).strip(), '```', '']
        (out_dir / f'{name}.md').write_text('\n'.join(lines), encoding='utf-8')
        written.append(f'{name}.md')
        if schema:
            parsed = json.loads(strip_expr(schema))
            (out_dir / f'{name}.schema.json').write_text(json.dumps(parsed, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
            written.append(f'{name}.schema.json')

    written += code_built_prompts(wf, nodes, config_model, out_dir)
    print(f"OK: {out_dir} ({', '.join(written) or 'no LLM nodes found'})")


if __name__ == '__main__':
    main()
