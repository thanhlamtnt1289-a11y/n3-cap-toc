#!/usr/bin/env python3
"""Soạn kịch bản Muse cho Giảng đường (bài soạn tay trong data/giang.js).

Mỗi câu app đọc trong 9 bài được gom theo giọng: thầy (giọng nam) và trò (giọng nữ),
chia đợt khoảng 60 câu, đúng thứ tự bài để giọng liền mạch. Kết quả:
  voice/scripts/<đợt>.json   câu app tìm (key) và câu đưa cho Muse đọc (say)
  voice/muse/<đợt>.txt       dán thẳng vào Muse, mỗi câu cách một dòng trống
Chạy:  python3 tools/voice-scripts.py [--kana]
  --kana  chữ Hán có cách đọc đi kèm ({chữ|cách đọc}) được viết bằng kana trong kịch bản,
          dùng khi giọng Việt của Muse đọc sai chữ Hán.
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_gd():
    s = open(os.path.join(ROOT, 'data', 'giang.js'), encoding='utf-8').read()
    return json.loads(s[s.index('window.GD=') + 10:].rstrip().rstrip(';'))


def pick3(a):
    idx = sorted({0, len(a) // 2, len(a) - 1})
    return [a[i] for i in idx if 0 <= i < len(a)]


def lines_of(GD):
    """Đúng các câu app đọc (xem gdX và gdStep trong index.html): (giọng, câu)."""
    out = []
    for i, l in enumerate(GD):
        prev = GD[i - 1] if i else None
        L = []
        if prev:
            L += ['T:Trước khi học, nhắc nhanh bài trước: %s.' % prev['t']] + ['T:' + x for x in pick3([s[2] for s in prev['seg']])]
        if l.get('hook'):
            L += [l['hook'], 'T:Nghe hết bài, em sẽ tự trả lời được câu này.']
        for s in l['seg']:
            L += [x if x.startswith('H:') else 'T:' + x for x in s[3]]
            if s[2]: L.append('T:' + s[2])
        q = l.get('quiz') or []
        if q:
            L.append('T:Giờ là %s câu hỏi nhanh. Mỗi câu thầy chờ bốn giây để em nghĩ.' % ['một', 'hai', 'ba', 'bốn', 'năm'][len(q) - 1])
            for a, b in q: L += ['T:Câu hỏi: ' + a, 'T:Đáp án: ' + b]
        p = pick3([s[2] for s in l['seg']])
        L += ['T:Tóm lại, bài hôm nay có %s ý.' % ['một', 'hai', 'ba'][len(p) - 1]] + ['T:' + ['Một', 'Hai', 'Ba'][j] + ', ' + x for j, x in enumerate(p)] + ['T:Hẹn em ở bài sau.']
        out += [(x[0], x[2:]) for x in L]
    return out


def say(t, kana):
    """Câu đưa cho Muse: bỏ dấu ngoặc nhọn; --kana thì chữ Hán có cách đọc viết bằng kana."""
    t = re.sub(r'\{([^{}|]*)\|([^{}]*)\}', (lambda m: m.group(2)) if kana else (lambda m: m.group(1)), t)
    t = re.sub(r'\{([^{}]*)\}', r'\1', t)
    return re.sub(r'\s+', ' ', t).strip()


def main(argv):
    kana = '--kana' in argv
    seen, by = set(), {'T': [], 'H': []}
    for who, t in lines_of(load_gd()):
        if (who, t) in seen: continue
        seen.add((who, t)); by[who].append(t)
    sd, md = os.path.join(ROOT, 'voice', 'scripts'), os.path.join(ROOT, 'voice', 'muse')
    for d in (sd, md):
        os.makedirs(d, exist_ok=True)
        for f in os.listdir(d):
            if f.startswith('gd-'): os.remove(os.path.join(d, f))
    names = []
    for who, voice in (('T', 'thay'), ('H', 'tro')):
        L = by[who]
        nb = max(1, -(-len(L) // 65)); size = -(-len(L) // nb)  # đợt đều nhau, mỗi đợt tối đa 65 câu
        for k in range(0, len(L), size):
            stem = 'gd-%s-%02d' % (voice, k // size + 1)
            part = [{'key': x, 'say': say(x, kana)} for x in L[k:k + size]]
            json.dump({'voice': voice, 'lang': 'vi', 'kana': kana, 'lines': part}, open(os.path.join(sd, stem + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            open(os.path.join(md, stem + '.txt'), 'w', encoding='utf-8').write('\n\n'.join(x['say'] for x in part) + '\n')
            names.append((stem, len(part)))
    for n, c in names: print(n, c, 'câu')
    print('thầy', len(by['T']), 'câu, trò', len(by['H']), 'câu')


if __name__ == '__main__':
    main(sys.argv[1:])
