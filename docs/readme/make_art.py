"""为「听见黎黄陂路」README 生成封面横幅（日/夜两版）、主预览卡和两张截图拼图卡。

用法（在仓库根目录）：
    python3 docs/readme/make_art.py . --fonts <字体目录>

字体目录里要有 MaShanZheng.ttf（马善政楷书）和 NotoSansSC-VF.ttf（思源黑体可变字重），
两者都是 SIL OFL 1.1，不随仓库分发。需要 Pillow。

素材只用本仓库已跟踪的图片：
- backend/assets/img/poster-street.png：海报插画，裁切自设计交接图 docs/design/*.png（AI 生成的视觉参考）；
- evidence/saig-real/*.png：2026-12-19 接真实 SAIG 网关（qwen4-max）的浏览器联调截图；
- evidence/03-register.png、evidence/04-registrations.png：2026-12-19 下午的真实应用截图。
配色取自 frontend/src/styles/tokens.css。
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument('root')
ap.add_argument('--fonts', required=True)
args = ap.parse_args()

ROOT = args.root
OUT = os.path.join(ROOT, 'docs', 'readme')
os.makedirs(OUT, exist_ok=True)
BRUSH = os.path.join(args.fonts, 'MaShanZheng.ttf')
SANS = os.path.join(args.fonts, 'NotoSansSC-VF.ttf')


def P(*parts):
    return os.path.join(ROOT, *parts)


def brush(size):
    return ImageFont.truetype(BRUSH, size)


def sans(size, weight=400):
    f = ImageFont.truetype(SANS, size)
    f.set_variation_by_axes([weight])
    return f


# tokens.css
TEAL = (18, 122, 104)
TEAL_700 = (11, 90, 76)
INK = (20, 60, 54)
TEXT = (43, 57, 52)
TEXT_2 = (76, 90, 85)
MUTED = (133, 140, 135)
PAPER = (248, 244, 238)
APRICOT = (243, 226, 204)
ORANGE = (232, 105, 44)
TEAL_100 = (227, 241, 236)

WARN = []


def check_fit(d, xy, text, font, right):
    w = d.textlength(text, font=font)
    if xy[0] + w > right:
        WARN.append(f'文字超出 {right}px：{text}（右端 {xy[0] + w:.0f}）')
    return w


def spaced(d, xy, text, font, fill, gap):
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=font, fill=fill)
        x += d.textlength(ch, font=font) + gap
    return x


def save(im, name, limit_kb):
    path = os.path.join(OUT, name)
    q = 86
    while True:
        im.convert('RGB').save(path, quality=q, optimize=True, progressive=True)
        kb = os.path.getsize(path) / 1024
        if kb <= limit_kb or q <= 70:
            break
        q -= 3
    print(f'{name}: {im.size[0]}×{im.size[1]}, {kb:.0f} KB, quality {q}')


def underline(d, x, y, w, color, width=5):
    # 和界面标题下的橙色笔触一样：一条略带弧度的短线
    pts = [(x + i, y + 3 * ((i / w) - 0.5) ** 2 * 4) for i in range(0, int(w) + 1, 4)]
    d.line(pts, fill=color, width=width, joint='curve')


# ---------- 封面横幅 1252×370 ----------
BW, BH = 1252, 370


def banner(dst, night):
    bg = (17, 46, 41) if night else PAPER
    canvas = Image.new('RGB', (BW, BH), bg)
    art = Image.open(P('backend/assets/img/poster-street.png')).convert('RGB')
    AH = 310                         # 插画贴右下角，飞起的磁带落在标题右侧，不和文字重叠
    art = art.resize((round(art.size[0] * AH / art.size[1]), AH), Image.LANCZOS)
    if night:
        art = Image.blend(art, Image.new('RGB', art.size, (10, 34, 30)), 0.36)
    ax, ay = BW - art.size[0], BH - AH
    # 插画左缘和上缘渐隐进底色，文字区保持干净
    fx, fy = 200, 56
    mask = Image.new('L', art.size, 0)
    px = mask.load()
    sm = lambda t: t * t * (3 - 2 * t)
    for i in range(art.size[0]):
        a = sm(min(1, i / fx))
        for j in range(AH):
            px[i, j] = round(255 * a * sm(min(1, j / fy)))
    canvas.paste(art, (ax, ay), mask)
    d = ImageDraw.Draw(canvas)

    title_c = APRICOT if night else INK
    sub_c = (236, 228, 214) if night else TEXT
    note_c = (170, 196, 186) if night else TEXT_2
    accent = (240, 130, 80) if night else ORANGE

    limit = ax + 160
    x0 = 66
    tf = brush(92)
    d.text((x0, 40), '听见黎黄陂路', font=tf, fill=title_c)
    check_fit(d, (x0, 40), '听见黎黄陂路', tf, limit)
    underline(d, x0 + 4, 152, 150, accent)
    end = spaced(d, (x0 + 2, 174), '文化活动策划和报名助手', sans(31, 600), sub_c, 4)
    if end > limit:
        WARN.append('横幅副标题过长')
    spaced(d, (x0 + 2, 232), '策划 · 文案 · 海报 · 报名 · 提醒 · 小结', sans(21, 400), note_c, 2)
    sf = sans(15, 400)
    line = 'SAIG 黑客松 · 赛题 #24　｜　插图为 AI 生成，活动与报名数据均为虚构'
    check_fit(d, (x0 + 2, 302), line, sf, ax + 130)
    d.text((x0 + 2, 302), line, font=sf, fill=note_c)
    save(canvas, dst, 350)


banner('banner-light.jpg', night=False)
banner('banner-dark.jpg', night=True)


# ---------- 预览卡通用 ----------
CW, CH = 1600, 900


def rounded(im, r):
    m = Image.new('L', im.size, 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, im.size[0] - 1, im.size[1] - 1), radius=r, fill=255)
    out = Image.new('RGBA', im.size)
    out.paste(im.convert('RGBA'), (0, 0), m)
    return out, m


def shot(path, crop=None):
    im = Image.open(P(path)).convert('RGB')
    return im.crop(crop) if crop else im


def place(card, im, xy, w=None, h=None, r=16, border=0):
    """等比缩放后放到 xy（不变形），带圆角和投影；border>0 时加深色手机边框。"""
    if w:
        im = im.resize((w, round(im.size[1] * w / im.size[0])), Image.LANCZOS)
    else:
        im = im.resize((round(im.size[0] * h / im.size[1]), h), Image.LANCZOS)
    if border:
        frame = Image.new('RGB', (im.size[0] + border * 2, im.size[1] + border * 2), (28, 36, 33))
        inner, m = rounded(im, r)
        frame.paste(inner, (border, border), m)
        im, r = frame, r + border
    img, m = rounded(im, r)
    sh = Image.new('RGBA', (img.size[0] + 80, img.size[1] + 80), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((40, 50, 40 + img.size[0], 50 + img.size[1]), radius=r, fill=(60, 45, 20, 64))
    sh = sh.filter(ImageFilter.GaussianBlur(16))
    card.alpha_composite(sh, (xy[0] - 40, xy[1] - 40))
    card.paste(img, xy, m)
    return img.size


def base_card():
    card = Image.new('RGBA', (CW, CH), PAPER + (255,))
    art = Image.open(P('backend/assets/img/poster-street.png')).convert('RGBA')
    art = art.resize((CW, round(art.size[1] * CW / art.size[0])), Image.LANCZOS)
    art.putalpha(Image.new('L', art.size, 26))
    card.alpha_composite(art, (0, CH - art.size[1] + 60))
    return card


def chip_no(d, x, y, label):
    d.rounded_rectangle((x, y, x + 92, y + 42), radius=21, fill=TEAL)
    f = sans(26, 700)
    w = d.textlength('#24', font=f)
    d.text((x + (92 - w) / 2, y + 3), '#24', font=f, fill='white')
    d.text((x + 108, y + 6), label, font=sans(22, 500), fill=MUTED)


def saig_chip(d, x, y, text):
    cf = sans(20, 600)
    cw = d.textlength(text, font=cf)
    d.rounded_rectangle((x, y, x + cw + 52, y + 42), radius=21, fill=TEAL_100, outline=(150, 205, 186))
    d.ellipse((x + 18, y + 16, x + 28, y + 26), fill=TEAL)
    d.text((x + 38, y + 8), text, font=cf, fill=TEAL_700)
    return cw + 52


def caption(d, x, y, no, text, right):
    f = sans(19, 500)
    d.ellipse((x, y + 2, x + 26, y + 28), fill=TEAL)
    nf = sans(16, 700)
    nw = d.textlength(no, font=nf)
    d.text((x + 13 - nw / 2, y + 4), no, font=nf, fill='white')
    check_fit(d, (x + 36, y), text, f, right)
    d.text((x + 36, y), text, font=f, fill=TEXT)


# ---------- 主预览卡 preview-24.jpg ----------
card = base_card()
d = ImageDraw.Draw(card)
x = 72
chip_no(d, x, 84, '文化活动策划和报名助手')
d.text((x - 4, 150), '策划报名', font=brush(104), fill=INK)
underline(d, x + 2, 270, 150, ORANGE)
sub = '一个活动主题，从策划、报名到小结'
check_fit(d, (x, 296), sub, sans(27, 600), 540)
d.text((x, 296), sub, font=sans(27, 600), fill=TEXT)
y = 362
for b in ['SAIG 写策划案、文案、海报标语和小结',
          '日期、人数、费用、预算逐项核对再保存',
          '30 抢 4 不超卖，提醒约 1 秒进本地信箱']:
    d.ellipse((x + 2, y + 13, x + 12, y + 23), fill=TEAL)
    check_fit(d, (x + 26, y), b, sans(22, 400), 540)
    d.text((x + 26, y), b, font=sans(22, 400), fill=TEXT_2)
    y += 50
saig_chip(d, x, 546, 'SAIG · qwen4-max 本地实时生成')
d.text((x, CH - 80), '截图来自本仓库 evidence/saig-real 和 evidence/', font=sans(15, 400), fill=MUTED)
d.text((x, CH - 56), '插图为 AI 生成 · 活动与报名数据均为虚构', font=sans(15, 400), fill=MUTED)
# 右侧：模型生成的策划案（真实联调）+ 手机报名页
place(card, shot('evidence/saig-real/02-plan-model-generated.png', (0, 0, 1440, 1170)), (668, 104), w=870, r=16)
place(card, shot('evidence/03-register.png', (0, 0, 912, 1728)), (566, 250), h=600, r=30, border=9)
save(card, 'preview-24.jpg', 450)


# ---------- 拼图卡 1：真实联调全链路 preview-24-flow.jpg ----------
card = base_card()
d = ImageDraw.Draw(card)
chip_no(d, 64, 56, '真实联调 · 2026-12-19 · SAIG qwen4-max')
d.text((62, 108), '从连通到扫码报名', font=brush(62), fill=INK)
H = 596
top = 200
s1 = shot('evidence/saig-real/01-ping-saig-ok.png', (440, 78, 1000, 882))
s2 = shot('evidence/saig-real/04-materials-ai-copy-poster.png', (258, 60, 1440, 1300))
s3 = shot('evidence/saig-real/05-register-from-qr-456.png')
widths = [round(s.size[0] * H / s.size[1]) for s in (s1, s2)] + [round(s3.size[0] * (H - 16) / s3.size[1]) + 16]
gap = (CW - 128 - sum(widths)) // 2      # 三张图左右贴齐 64px 边距
w1 = place(card, s1, (64, top), h=H, r=14)[0]
x2 = 64 + w1 + gap
w2 = place(card, s2, (x2, top), h=H, r=14)[0]
x3 = x2 + w2 + gap
w3 = place(card, s3, (x3, top), h=H - 16, r=24, border=8)[0]
if x3 + w3 > CW - 40:
    WARN.append(f'拼图卡 1 右侧超出：{x3 + w3}')
cy = top + H + 18
caption(d, 64, cy, '1', '连通测试：模型回复「SAIG OK」', x2 - 10)
caption(d, x2, cy, '2', '文案标「AI 生成 · qwen4-max」，海报服务端排版', x3 - 10)
caption(d, x3, cy, '3', '扫码报名成功，余 19 位', CW - 30)
d.text((64, CH - 38), '截图来自本仓库 evidence/saig-real · 浏览器 → 本应用后端 → SAIG 网关 · 活动与报名数据均为虚构',
       font=sans(15, 400), fill=MUTED)
save(card, 'preview-24-flow.jpg', 450)


# ---------- 拼图卡 2：名单、提醒与版本 preview-24-ops.jpg ----------
card = base_card()
d = ImageDraw.Draw(card)
chip_no(d, 64, 56, '报名管理 · 自动提醒 · 版本留痕')
d.text((62, 108), '名单、提醒与版本', font=brush(62), fill=INK)
top = 214
lw, lh = place(card, shot('evidence/04-registrations.png'), (64, top), w=880, r=14)
caption(d, 64, top + lh + 22, '1', '脱敏名单；报名确认和行前提醒各 20 条送达本地收件器', 64 + lw)
rx = 64 + lw + 40
rw = CW - 64 - rx
rw_, rh = place(card, shot('evidence/saig-real/03-plan-edited-versions.png', (270, 1150, 1422, 1880)), (rx, top), w=rw, r=14)
caption(d, rx, top + rh + 22, '2', '第 1 版模型生成，第 2 版人工编辑', CW - 30)
yy = top + rh + 76
for b in ['每版都过服务端可执行性校验（本例 10/10）', '可编辑、另存版本、恢复旧版', '校验由服务端计算，不采信模型自填']:
    d.ellipse((rx + 4, yy + 11, rx + 12, yy + 19), fill=TEAL)
    check_fit(d, (rx + 24, yy), b, sans(19, 400), CW - 30)
    d.text((rx + 24, yy), b, font=sans(19, 400), fill=TEXT_2)
    yy += 38
d.text((64, CH - 66), '左图来自 evidence/（2026-12-19 下午拍摄，早于去硬编码改动；这一页不涉及模型）',
       font=sans(15, 400), fill=MUTED)
d.text((64, CH - 42), '右图来自 evidence/saig-real 真实联调 · 活动与报名数据均为虚构', font=sans(15, 400), fill=MUTED)
save(card, 'preview-24-ops.jpg', 450)

for w in WARN:
    print('WARN', w)
print(sorted(f for f in os.listdir(OUT)))
