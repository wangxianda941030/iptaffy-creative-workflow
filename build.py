"""Build a local, offline proposal from a project JSON file."""
import argparse
import base64
import csv
import html
import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
NAMES = ['选题策划', '编剧', '美术概念', '音乐音效', '导演构思', '分镜故事板']
COLORS = ['#f6bc7a', '#74bbbd', '#cc97ac']
esc = html.escape


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def strings(values, label, count=None):
    need(isinstance(values, list) and values and
         (count is None or len(values) == count) and
         all(isinstance(v, str) and v.strip() for v in values), label + ' 内容或数量错误')


def validate(d):
    p, a, s = d['plan'], d['art'], d['sound']
    acts, shots = d['story'], d['shots']
    strings([d[k] for k in ['subject', 'title', 'version', 'basis', 'format', 'adapt']], '项目说明')
    strings([p['choice'], a['concept'], s['idea'], s['music']], '创作说明')
    strings(p['idea'], '创作切口')
    strings(p['audience'], '受众', 3)
    strings(d['legend'], '构图主体', 3)
    strings(p['moods'], '情绪段落', len(acts))
    mix = p['mix']
    need(isinstance(mix, dict) and len(mix) == 3 and
         all(number(v) and 0 <= v <= 100 for v in mix.values()) and
         math.isclose(sum(mix.values()), 100), '戏份比例应为三项，合计 100')
    for label, rows, n in [('故事', acts, 2), ('导演构思', d['direction'], 2),
                           ('参考作品', a['refs'], 2), ('色板', a['colors'], 2),
                           ('资产', a['assets'], 3), ('人物线', d.get('drama', acts), 2)]:
        need(isinstance(rows, list) and rows, label + '不能为空')
        for row in rows:
            strings(row, label, n)
    need(all(re.fullmatch('#[0-9a-fA-F]{6}', c) for _, c in a['colors']), '颜色错误')
    need(isinstance(d['sources'], list), 'sources 应为链接列表')
    for url in d['sources']:
        parts = urlsplit(url)
        need(parts.scheme == 'https' and parts.hostname and parts.username is None and
             not re.search(r'[\s\\]', url), '参考资料请用公开的 HTTPS 链接')
    need(isinstance(shots, list) and shots, '分镜不能为空')
    for i, x in enumerate(shots, 1):
        label = f'镜头 {i}'
        strings([x[k] for k in ['visual', 'camera', 'scale', 'audio']], label)
        need(isinstance(x['caption'], str) and type(x['act']) is int, label + ' 字幕或段落错误')
        need(number(x['seconds']) and x['seconds'] > 0, label + ' 时长错误')
        need(number(x['intensity']) and 0 <= x['intensity'] <= 100, label + ' 情绪强度错误')
        pos = x['positions']
        need(isinstance(pos, list) and len(pos) == 3 and
             all(number(v) and 0 <= v <= 100 for v in pos), label + ' 构图坐标错误')
    order = [x['act'] for x in shots]
    need(order == sorted(order) and set(order) == set(range(1, len(acts) + 1)), '故事段与镜头未对齐')
    total = math.fsum(x['seconds'] for x in shots)
    need(isinstance(s['cues'], list) and s['cues'], '声音节点不能为空')
    prev = None
    for sec, sound, role in s['cues']:
        strings([sound, role], '声音节点')
        need(number(sec) and (sec == 0 if prev is None else prev < sec) and sec < total,
             '声音节点必须从 0 开始，严格递增，且早于片尾')
        prev = sec
    return total


def frame(x, src, legend):
    if x.get('image'):
        rel = Path(x['image'])
        need(not rel.anchor and '..' not in rel.parts and ':' not in str(rel), '图片仅限项目内相对路径')
        file = (src.parent / rel).resolve()
        need(src.parent in file.parents and file.is_file(), '未找到项目内图片')
        raw = file.read_bytes()
        ext = file.suffix.lower()
        valid = {'.jpg': raw.startswith(b'\xff\xd8\xff'), '.jpeg': raw.startswith(b'\xff\xd8\xff'),
                 '.png': raw.startswith(b'\x89PNG\r\n\x1a\n'), '.webp': raw[:4] == b'RIFF' and raw[8:12] == b'WEBP'}
        need(valid.get(ext), '图片文件或格式错误')
        mime = 'jpeg' if ext == '.jpg' else ext[1:]
        data = base64.b64encode(raw).decode()
        return f'<img alt="关键帧" src="data:image/{mime};base64,{data}">'
    marks = []
    for label, c, v in zip(legend, COLORS, x['positions']):
        if v:
            marks.append(f'<circle cx="{v:g}" cy="28" r="4" fill="{c}"><title>{esc(label)} · {v:g}%</title></circle>')
    return ('<svg viewBox="0 0 100 56" aria-label="构图示意" style="background:#182d34">'
            '<path d="M33 0V56M66 0V56M0 19H100M0 37H100" stroke="#ffffff30" stroke-width=".25"/>'
            + ''.join(marks) + '</svg>')


def card(content):
    return f'<div class="card">{content}</div>'


def grid(items):
    return '<div class="grid scenes">' + ''.join(items) + '</div>'


def head(label, title):
    return f'<div class="eyebrow">{esc(label)}</div><h2 class="sub">{esc(title)}</h2>'


def text(s):
    return f'<p>{esc(s)}</p>'


def blocks(rows):
    return grid(card(head(a, b)) for a, b in rows)


def cell(val):
    if isinstance(val, str) and val.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠')):
        return "'" + val
    return val


def build(src):
    src = src.resolve()
    need(src.suffix.lower() == '.json', '请传入 JSON 项目文件')
    d = json.loads(src.read_text('utf-8-sig'))
    total = validate(d)
    p, a, s = d['plan'], d['art'], d['sound']
    acts, shots = d['story'], d['shots']
    t = 0
    cards, points, rows, images = [], [], [], []
    for i, x in enumerate(shots, 1):
        n, v, act = x['seconds'], x['intensity'], x['act']
        points.append(f'{(t+n/2)*1000/total:g},{115-v:g}')
        art = frame(x, src, d['legend'])
        images.append(art)
        label = f'#{i:02}　{t:g}–{t+n:g}s　·　{acts[act-1][0]}'
        cards.append(card(art + head(label, x['scale'] + ' / ' + x['camera']) + text(x['visual'])
                          + '<p class="gold">♫ ' + esc(x['audio']) + '</p>'
                          + (text('「' + x['caption'] + '」') if x['caption'] else '')
                          + f'<div class="eyebrow">{esc(p["moods"][act-1])} · 强度 {v:g}</div>'))
        rows.append([i, round(t, 6), n, act, x['scale'], x['camera'], x['visual'], x['audio'], x['caption']])
        t += n

    curve = ('<svg viewBox="0 0 1000 130" role="img" aria-label="按镜头时长排列的情绪强度">'
             '<polyline points="' + ' '.join(points) +
             '" stroke="#f6bc7a" stroke-width="2" vector-effect="non-scaling-stroke" fill="none"/></svg>')
    audience = ''.join(text(label + ' · ' + value) for label, value in zip(['核心', '共鸣', '悬念'], p['audience']))
    bars = ''.join(f'<div class="line">{esc(k)}<b style="width:{v*.56:g}%;height:8px;background:{c}"></b>{v:g}%</div>'
                   for (k, v), c in zip(p['mix'].items(), COLORS))
    source = ''.join(f'<a class="source" href="{esc(url)}" rel="noreferrer">参考资料 {i} ↗</a>'
                     for i, url in enumerate(d['sources'], 1))
    palette = ''.join(f'<span style="border-top:48px solid {c};padding-top:8px">{esc(k)}<small>{c}</small></span>'
                      for k, c in a['colors'])
    legend = '构图示意　' + ''.join(f'<span style="color:{c}">● {esc(k)}　</span>' for k, c in zip(d['legend'], COLORS))
    pages = [
        head(d['basis'] + '　 /　' + d['format'] + f'　 /　{total:g} 秒', d['subject'] + ' · ' + d['title'])
        + '<h1>' + '<br>'.join(map(esc, p['idea'])) + '</h1>'
        + grid([card(head('01', '拍给谁看') + audience), card(head('02', '戏份预设') + bars),
                card(head('03', '创作取舍') + text(p['choice']))])
        + card(head('情绪强度 · 设计值', '　→　'.join(p['moods'])) + curve),
        head('编剧 · 人物线', d['title']) + (blocks(d['drama']) if 'drama' in d else '')
        + '<h2>故事结构</h2>' + blocks([(f'{i:02} · {k}', v) for i, (k, v) in enumerate(acts, 1)])
        + text(d['adapt']) + source,
        head('美术概念', a['concept']) + f'<div class="palette">{palette}</div>'
        + '<h2>参考作品</h2>' + blocks(a['refs']) + '<h2>重点资产</h2>'
        + grid(card(head(k, v) + text(z)) for k, v, z in a['assets']),
        head('声音设计', s['idea']) + text(s['music']) + blocks([(f'{sec:g}s · {k}', v) for sec, k, v in s['cues']]),
        head('导演构思', d['title']) + blocks(d['direction']) + head('首尾对照', '开场与落幅')
        + legend + '<div class="grid pair">' + images[0] + images[-1] + '</div>',
        head('分镜待确认 · 确认后进入制作', d['title'] + f'　 /　{len(shots)} 镜　 /　{total:g} 秒')
        + legend + grid(cards)
    ]
    sections = []
    for i, content in enumerate(pages, 1):
        back = f'<a href="#p{i-1}">← {NAMES[i-2]}</a>' if i > 1 else '<span></span>'
        onward = f'<a href="#p{i+1}">{NAMES[i]} →</a>' if i < 6 else '<a href="#p1">回到选题 ↑</a>'
        sections.append(f'<section class="proposal" id="p{i}">{content}<div class="next">{back}{onward}</div></section>')
    nav = ''.join(f'<a href="#p{i}"><small>0{i}</small>{k}</a>' for i, k in enumerate(NAMES, 1))
    doc = (ROOT / 'shell.html').read_text('utf8')
    doc = doc.replace('<nav></nav>', '<nav aria-label="创作流程">' + nav + '</nav>')
    doc = doc.replace('<div class=state></div>', '<div class=state>提案 ' + esc(d['version']) + ' · 待确认</div>')
    doc = doc.replace('<!--PAGES-->', '\n'.join(sections))
    page, sheet = src.with_suffix('.html'), src.with_suffix('.csv')
    need(not page.is_symlink() and not sheet.is_symlink(), '拒绝覆盖链接指向的文件')
    page.write_bytes(doc.encode('utf8'))
    with sheet.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow('镜号 入点秒 时长秒 段落 景别 运镜 画面 声音 字幕'.split())
        w.writerows([cell(v) for v in row] for row in rows)
    print('OK', len(rows), total)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    args = parser.parse_args()
    try:
        build(args.project)
    except (KeyError, ValueError, TypeError, OverflowError, OSError, AttributeError) as error:
        parser.error(str(error))
