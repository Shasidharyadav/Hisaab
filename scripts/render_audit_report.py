"""Render numeric audit JSON as an escaped, portable HTML report (no third-party assets)."""
import argparse
import html
import json
from pathlib import Path


def render(paths):
    sections=[]
    for path in paths:
        payload=json.loads(path.read_text(encoding='utf-8'))
        sections.append('<section><h2>'+html.escape(path.name)+'</h2><pre>'+
                        html.escape(json.dumps(payload,indent=2,ensure_ascii=False))+'</pre></section>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Hisaab offline audit</title><style>body{font:16px system-ui;margin:32px auto;max-width:960px;padding:0 16px}'
            'section{border-top:1px solid #ccc;margin:24px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f4f6;padding:16px}'
            '</style><h1>Hisaab offline audit</h1><p>Synthetic test evidence. Not cloud or provider performance.</p>'+
            ''.join(sections)+'</html>')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    paths=sorted(a.input.glob('*.json'))
    if not paths:p.error('No audit JSON found.')
    a.output.write_text(render(paths),encoding='utf-8')


if __name__=='__main__':main()
