#!/usr/bin/env python3
"""Cắt giọng đọc Muse cho Giảng đường (chạy trên Mac của anh Lâm, qua Antigravity).

Muse nghỉ giữa các câu quá ngắn, nên không cắt theo khoảng lặng được. Công cụ cho máy nghe cả file,
nhận ra từng chữ tiếng Việt và thời điểm đọc, rồi khớp với kịch bản voice/scripts/<đợt>.json.
Câu có nhiều chữ Nhật (máy nghe tiếng Việt không nhận ra) được kẹp giữa hai câu đã khớp chắc hai bên.
Câu nào không chắc thì bỏ qua, app vẫn đọc câu đó bằng giọng máy như cũ.

Cài một lần trên Mac:
    brew install ffmpeg
    python3 -m pip install faster-whisper numpy
Chạy (lần đầu tự tải bộ nhận dạng khoảng 500 MB):
    python3 tools/voice-align.py <file zip, thư mục, hoặc các file âm thanh>
Tuỳ chọn:
    --model small|medium|large-v3   bộ nhận dạng (mặc định small; medium chính xác hơn, chậm hơn)
    --overwrite                     cắt lại cả câu đã có giọng trong app
    --dry                           chỉ in kết quả, không ghi gì
Kết quả: audio/thay/*.m4a, audio/tro/*.m4a, audio/manifest.json, voice/bao-cao-nhan-chu.md.
File âm thanh đặt tên như tệp kịch bản: gd-thay-01.m4a, gd-tro-01.mp3...
"""
import difflib, hashlib, json, os, re, subprocess, sys, tempfile, unicodedata, zipfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'voice', 'scripts')
OUT = os.path.join(ROOT, 'audio')
AUDIO = ('.m4a', '.mp3', '.wav', '.aac', '.caf', '.ogg', '.opus', '.flac', '.mp4')
SR, FRAME = 16000, 0.01
MIN_CONF = 0.6
JP = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff々〜ー]')


def latin(s):
    """Chỉ giữ chữ cái Latin và số, bỏ dấu tiếng Việt: máy nghe sai dấu vẫn khớp được."""
    s = unicodedata.normalize('NFD', str(s).lower().replace('đ', 'd'))
    return ''.join(c for c in s if c.isascii() and c.isalnum())


def weight(s):
    """Độ dài đọc ước tính (giây) để chia khoảng cho câu kẹp."""
    return 0.27 * len(re.findall(r'[^\W\d_]+', JP.sub(' ', s))) + 0.12 * len(JP.findall(s)) + 0.2


def load(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def frame_db(x):
    n = int(SR * FRAME); m = len(x) // n
    fr = x[: m * n].reshape(m, n)
    return 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)


def quiet_point(db, lo, hi):
    """Giữa đoạn lặng nhất trong [lo, hi] giây."""
    i0, i1 = max(0, int(lo / FRAME)), min(len(db), int(hi / FRAME) + 1)
    if i1 <= i0: return (lo + hi) / 2
    seg = db[i0:i1]; k = int(np.argmin(seg)); m = seg[k] + 1.5
    a = b = k
    while a > 0 and seg[a - 1] <= m: a -= 1
    while b + 1 < len(seg) and seg[b + 1] <= m: b += 1
    return (i0 + (a + b) / 2) * FRAME


def edges(t):
    """Thời gian ước tính của phần chữ Nhật đứng trước chữ Latin đầu tiên và sau chữ Latin cuối cùng."""
    m = [i for i, c in enumerate(t) if c.isascii() and c.isalpha() or unicodedata.normalize('NFD', c)[0].isascii() and c.isalpha()]
    if not m: return 0.0, 0.0
    return 0.12 * len(JP.findall(t[:m[0]])), 0.12 * len(JP.findall(t[m[-1]:]))


def encode(src, a, b, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    pad = 0.06
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-ss', f'{max(0, a - pad):.3f}', '-to', f'{b + pad:.3f}', '-i', src,
                    '-ac', '1', '-ar', '24000', '-c:a', 'aac', '-b:a', '48k', '-af', 'afade=t=in:d=0.02,areverse,afade=t=in:d=0.04,areverse', dst], check=True)


def align(lines, words):
    """Khớp chữ Latin của kịch bản với chữ máy nghe ra. Trả về {câu: (đầu, cuối, độ khớp)}."""
    R, rl = [], []
    for i, t in enumerate(lines):
        for c in latin(t): R.append(c); rl.append(i)
    H, ht = [], []
    for w, a, b in words:
        cs = latin(w)
        for k, c in enumerate(cs):
            H.append(c); ht.append((a + (b - a) * k / len(cs), a + (b - a) * (k + 1) / len(cs)))
    if not R or not H: return {}
    hit = {}
    for blk in difflib.SequenceMatcher(None, ''.join(R), ''.join(H), autojunk=False).get_matching_blocks():
        for k in range(blk.size): hit[blk.a + k] = blk.b + k
    out, last = {}, -1.0
    for i in range(len(lines)):
        idx = [k for k in range(len(R)) if rl[k] == i]
        if len(idx) < 8: continue  # quá ít chữ Latin: để kẹp giữa hai câu bên cạnh
        js = [hit[k] for k in idx if k in hit]
        if not js: continue
        conf = len(js) / len(idx)
        if conf < MIN_CONF or idx[0] not in hit or idx[-1] not in hit: continue
        a, b = ht[min(js)][0], ht[max(js)][1]
        if a < last - 0.05 or b - a < 0.12: continue
        pa, pb = edges(lines[i])
        out[i] = (max(last, a - pa), b + pb, conf); last = b + pb
    return out


def fill(lines, got, total):
    """Câu chưa khớp nằm giữa hai câu đã khớp (tối đa 3 câu liền): chia khoảng giữa theo độ dài ước tính."""
    res = dict(got)
    ks = sorted(got)
    for p, q in zip(ks, ks[1:]):
        gap = list(range(p + 1, q))
        if not gap or len(gap) > 3: continue
        a, b = got[p][1], got[q][0]
        need = sum(weight(lines[i]) for i in gap)
        if b - a < 0.45 * need or b - a > 2.2 * need + 1.5: continue
        t = a
        for i in gap:
            d = (b - a) * weight(lines[i]) / need
            res[i] = (t, t + d, 0.0); t += d
    return res


def cuts(found, total, db):
    """Đặt dao cắt ở chỗ lặng nhất quanh ranh giới hai câu liền nhau (tìm trong khoảng ±0,45 giây,
    không lấn quá nửa câu bên cạnh)."""
    out, ks = [], sorted(found)
    mid = {i: (found[i][0] + found[i][1]) / 2 for i in ks}
    def cut(p, q):
        x, y = found[p][1], found[q][0]
        return quiet_point(db, max(mid[p], min(x, y) - 0.45), min(mid[q], max(x, y) + 0.45))
    for n, i in enumerate(ks):
        a, b, conf = found[i]
        pv = ks[n - 1] if n else None
        nx = ks[n + 1] if n + 1 < len(ks) else None
        s = cut(pv, i) if pv == i - 1 else quiet_point(db, max(0, a - 0.35), a)
        e = cut(i, nx) if nx == i + 1 else quiet_point(db, b, min(total, b + 0.45))
        if 0.15 <= e - s <= 20: out.append((i, s, e, conf))
    return out


def transcribe(model, path, lines):
    prompt = ' '.join(lines)[:400]
    segs, _ = model.transcribe(path, language='vi', word_timestamps=True, vad_filter=False, beam_size=5,
                               condition_on_previous_text=False, initial_prompt=prompt)
    return [(w.word, w.start, w.end) for s in segs for w in (s.words or [])]


def collect(args):
    tmp = tempfile.mkdtemp(prefix='muse-')
    files = []
    for a in args:
        if a.lower().endswith('.zip'):
            with zipfile.ZipFile(a) as z:
                for nm in z.namelist():
                    base = os.path.basename(nm)
                    if base.lower().endswith(AUDIO) and not base.startswith('.') and '__MACOSX' not in nm:
                        p = os.path.join(tmp, base); open(p, 'wb').write(z.read(nm)); files.append(p)
        elif os.path.isdir(a):
            files += [os.path.join(a, f) for f in sorted(os.listdir(a)) if f.lower().endswith(AUDIO) and not f.startswith('.')]
        else:
            files.append(a)
    return sorted(files)


def main(argv):
    model_name, overwrite, dry = 'small', '--overwrite' in argv, '--dry' in argv
    if '--model' in argv:
        i = argv.index('--model'); model_name = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    argv = [a for a in argv if a not in ('--overwrite', '--dry')]
    if not argv: print(__doc__); return
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device='cpu', compute_type='int8')
    mp = os.path.join(OUT, 'manifest.json')
    man = json.load(open(mp, encoding='utf-8')) if os.path.exists(mp) else {'clips': {}}
    rep, total_new = [], 0
    for path in collect(argv):
        stem = os.path.splitext(os.path.basename(path))[0].strip().lower()
        js = os.path.join(SCRIPTS, stem + '.json')
        if not os.path.exists(js):
            rep.append((stem, None, 'bỏ qua: không có kịch bản trùng tên')); continue
        B = json.load(open(js, encoding='utf-8')); voice = B['voice']
        keys, says = [x['key'] for x in B['lines']], [x['say'] for x in B['lines']]
        todo = [i for i, k in enumerate(keys) if overwrite or f'{voice}|{k}' not in man['clips']]
        if not todo:
            rep.append((stem, (0, 0, [], 0), 'đã có đủ giọng')); continue
        words = transcribe(model, path, says)
        x = load(path); total = len(x) / SR; db = frame_db(x)
        found = fill(says, align(says, words), total)
        cs = cuts(found, total, db)
        got = {i for i, *_ in cs}
        new = kep = 0
        for i, s, e, conf in cs:
            if i not in todo: continue
            if dry:
                print(f'{stem} #{i + 1} {s:7.2f}-{e:7.2f} ({"kẹp" if conf == 0 else f"{conf:.0%}"}) {says[i]}')
            else:
                f = f'audio/{voice}/' + hashlib.sha1(f'{voice}|{keys[i]}'.encode()).hexdigest()[:12] + '.m4a'
                encode(path, s, e, os.path.join(ROOT, f)); man['clips'][f'{voice}|{keys[i]}'] = f
            new += 1; kep += conf == 0
        missed = [says[i] for i in todo if i not in got]
        total_new += new
        rep.append((stem, (new, len(todo), missed, kep), f'{new}/{len(todo)} câu' + (f' ({kep} câu kẹp giữa)' if kep else '')))
        print(f'{stem}: {new}/{len(todo)} câu', flush=True)
    if dry: return
    man['clips'] = dict(sorted(man['clips'].items()))
    os.makedirs(OUT, exist_ok=True)
    json.dump(man, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); open(mp, 'a').write('\n')
    out = ['# Báo cáo cắt giọng đọc Muse (Giảng đường)', '', f'- Bộ nhận dạng: {model_name}',
           f'- Câu mới gắn vào app lần này: **{total_new}**', f'- Tổng câu đã có giọng thu sẵn: **{len(man["clips"])}**', '', '## Từng đợt', '']
    for stem, r, why in rep:
        out.append(f'- {stem}: {why}')
        if r and r[2]:
            out.append('  - Chưa khớp chắc (vẫn đọc bằng giọng máy): ' + '; '.join(t[:40] for t in r[2][:12]) + (' …' if len(r[2]) > 12 else ''))
    open(os.path.join(ROOT, 'voice', 'bao-cao-nhan-chu.md'), 'w', encoding='utf-8').write('\n'.join(out) + '\n')
    print(f'Xong: thêm {total_new} câu, app có {len(man["clips"])} câu giọng thu sẵn. Báo cáo: voice/bao-cao-nhan-chu.md')


if __name__ == '__main__':
    main(sys.argv[1:])
