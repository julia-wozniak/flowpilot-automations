"""Write every LLM prompt and JSON schema of an exported FlowPilot workflow to prompts/.

Usage:
    python tools/extract_prompts.py projects/<nn-name>

Reads projects/<nn-name>/workflow.json (the sanitized export) and, for each
Basic LLM Chain or Information Extractor node, writes:
    prompts/<node-slug>.md           model settings, system prompt, user prompt template
    prompts/<node-slug>.schema.json  the structured output schema, if the node has one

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

    print(f"OK: {out_dir} ({', '.join(written) or 'no LLM nodes found'})")


if __name__ == '__main__':
    main()
