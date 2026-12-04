#!/usr/bin/env python3
"""차곡 시연 영상(mp4)·README GIF·스크린샷 2장을 로컬 Docker 웹에서 녹화한다.

새 계정·새 사업장을 만들어 시나리오를 화면에서 그대로 진행한다. 데이터는 가상 이름만 쓰며
개발 DB에 남는다. 앱 코드는 건드리지 않고 자막·제목 화면은 이 스크립트가 페이지 위에 띄운다.
"""
import argparse
import asyncio
import datetime as dt
import pathlib
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import uuid

from playwright.async_api import async_playwright, expect

ROOT = pathlib.Path(__file__).resolve().parents[1]
VIEWPORT = {'width': 390, 'height': 844}
SCALE = 2  # 보이는 크기는 그대로, 녹화 해상도만 780x1688
VIDEO_SIZE = {'width': VIEWPORT['width'] * SCALE, 'height': VIEWPORT['height'] * SCALE}

READ_WAIT = 2.0   # 자막이 바뀐 뒤 동작 전 대기
HOLD = 4.0        # 핵심 장면은 동작이 끝난 뒤 이만큼 멈춤
CARD = 3.0        # 제목·마무리 화면
TYPE_DELAY = 55   # 글자 사이 간격(ms)
STEP = 0.2        # 스크롤·누르기 사이 짧은 대기

TITLE = '차곡 — 청구와 입금을 연결해 미수금을 보여 줍니다'
ENDING = '제안은 프로그램이, 확정은 사람이. 취소해도 기록은 남습니다'

TENANT = '온새미 스튜디오'
CUSTOMER = '푸른결 인테리어'  # 입금자명도 같은 이름이어야 금액이 달라도 후보가 된다.
CUSTOMER_CODE = 'PUREUN'
INVOICE_A, AMOUNT_A = '12월 매장 인테리어 설계', '1000000'
INVOICE_B, AMOUNT_B = '12월 간판 디자인', '500000'
PAYMENT = '1200000'
PARTIAL_B = '200000'
CANCEL_REASON = '입금처 재확인 후 다시 연결'

OVERLAY_SCRIPT = """
(() => {
  const line = 39, pad = 12;
  const ensure = () => {
    let el = document.getElementById('chagok-demo-caption');
    if (!el) {
      el = document.createElement('div');
      el.id = 'chagok-demo-caption';
      el.style.cssText = 'position:fixed;left:10px;right:10px;z-index:2147483646;pointer-events:none;display:none;'
        + `padding:${pad}px 14px;border-radius:14px;background:rgba(23,43,42,.90);color:#fff;`
        + `font:700 30px/${line}px system-ui,sans-serif;text-align:center;letter-spacing:-.6px;word-break:keep-all`;
      document.body.appendChild(el);
    }
    return el;
  };
  const put = (el, place) => {
    const home = [...document.querySelectorAll('[role="tab"]')].find(t => t.textContent.trim() === '홈');
    const navTop = home ? home.getBoundingClientRect().top - 9 : innerHeight - 80;
    if (place === 'top') { el.style.top = '86px'; el.style.bottom = ''; }
    else { el.style.top = ''; el.style.bottom = `${Math.round(innerHeight - navTop + 8)}px`; }
  };
  const visible = r => r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight;
  // 화면에 보이는 버튼·입력칸·금액 글자 중 자막과 겹치는 개수
  const hits = (el) => {
    const c = el.getBoundingClientRect();
    const rects = [...document.querySelectorAll('[role="button"], input, textarea')]
      .filter(n => !n.closest('#chagok-demo-caption')).map(n => n.getBoundingClientRect());
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let t = walker.nextNode(); t; t = walker.nextNode()) {
      if (/\\d[\\d,]*원/.test(t.textContent) && t.parentElement && !t.parentElement.closest('#chagok-demo-caption')) {
        rects.push(t.parentElement.getBoundingClientRect());
      }
    }
    return rects.filter(visible).filter(r => r.left < c.right && c.left < r.right && r.top < c.bottom && c.top < r.bottom).length;
  };
  // 탭 메뉴 바로 위(bottom) 또는 앱 머리글 바로 아래(top)에 띄운다. auto는 덜 가리는 쪽(같으면 아래)을 고른다.
  window.__chagokCaption = (text, place) => {
    const el = ensure();
    el.textContent = text;
    el.style.display = text ? 'block' : 'none';
    if (!text) return { lines: 0, place: '' };
    let chosen = place;
    if (place === 'auto') {
      put(el, 'bottom'); const bottom = hits(el);
      put(el, 'top'); const top = hits(el);
      chosen = top < bottom ? 'top' : 'bottom';
    }
    put(el, chosen);
    return { lines: Math.round((el.getBoundingClientRect().height - pad * 2) / line), place: chosen };
  };
  window.__chagokCard = (text) => {
    let el = document.getElementById('chagok-demo-card');
    if (!text) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement('div');
      el.id = 'chagok-demo-card';
      el.style.cssText = 'position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;'
        + 'padding:36px;background:#086255;color:#fff;font:800 30px/1.45 system-ui,sans-serif;text-align:center;'
        + 'letter-spacing:-.6px;word-break:keep-all';
      document.body.appendChild(el);
    }
    el.textContent = text;
  };
  // 앱 알림은 다음 등록 화면으로 갈 때 새로 마운트되므로 숨겨도 이후 알림 표시에 영향이 없다.
  window.__chagokHideNotice = (text) => {
    // 알림에는 아이콘 글자가 함께 들어 있어 포함 여부로 찾는다.
    const el = [...document.querySelectorAll('[aria-live]')].find(n => n.textContent.includes(text));
    if (el) el.style.display = 'none';
    return !!el;
  };
})();
"""


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web', default='http://localhost:18080', help='로컬 Docker 웹 주소')
    parser.add_argument('--out', type=pathlib.Path, default=pathlib.Path.home() / 'Videos' / 'chagok-demo',
                        help='mp4 저장 폴더 (레포 밖 권장)')
    parser.add_argument('--screenshots', type=pathlib.Path, default=ROOT / 'docs' / 'screenshots',
                        help='README 스크린샷·GIF 저장 폴더')
    parser.add_argument('--ffmpeg', help='ffmpeg 실행 파일 경로 (없으면 PATH에서 찾음)')
    parser.add_argument('--min-seconds', type=float, default=75)
    parser.add_argument('--max-seconds', type=float, default=90)
    args = parser.parse_args()
    u = urllib.parse.urlsplit(args.web)
    if u.scheme != 'http' or u.hostname not in ('localhost', '127.0.0.1') or u.path not in ('', '/') or u.query:
        raise SystemExit('로컬 HTTP 웹 주소만 사용할 수 있어요.')
    args.ffmpeg = args.ffmpeg or shutil.which('ffmpeg')
    if not args.ffmpeg:
        raise SystemExit('ffmpeg가 필요해요: winget install --id Gyan.FFmpeg -e (설치 후 새 터미널) 또는 --ffmpeg 경로 지정')
    return args


def overlaps(a, b):
    return bool(a and b) and a['x'] < b['x'] + b['width'] and b['x'] < a['x'] + a['width'] \
        and a['y'] < b['y'] + b['height'] and b['y'] < a['y'] + a['height']


class Recorder:
    def __init__(self, page):
        self.page = page
        self.t0 = time.monotonic()
        self.marks = {}
        self.scenes = []
        self.caption_text = ''

    def now(self):
        return time.monotonic() - self.t0

    def mark(self, name):
        self.marks[name] = self.now()

    async def pause(self, seconds):
        await self.page.wait_for_timeout(int(seconds * 1000))

    async def _place(self, text, place):
        result = await self.page.evaluate('([t, p]) => window.__chagokCaption(t, p)', [text, place])
        if result['lines'] > 2:
            raise RuntimeError(f'자막이 두 줄을 넘어요({result["lines"]}줄): {text}')
        return result['place']

    async def _caption_box(self):
        return await self.page.locator('#chagok-demo-caption').bounding_box()

    async def keep_clear(self, *targets):
        """자막이 버튼·입력칸·금액을 가리지 않는 쪽에 두고, 지금 다룰 대상은 반드시 비켜 간다."""
        if not self.caption_text:
            return
        first = await self._place(self.caption_text, 'auto')
        for place in (first, 'top' if first == 'bottom' else 'bottom'):
            await self._place(self.caption_text, place)
            box = await self._caption_box()
            if not any([overlaps(box, await t.bounding_box()) for t in targets]):
                return
        raise RuntimeError(f'자막 위치를 옮겨도 대상을 가려요: {self.caption_text}')

    async def caption(self, text, wait=READ_WAIT, avoid=(), focus=None):
        """focus: 자막을 읽은 뒤 누를 대상. 먼저 화면 가운데로 옮겨 자막이 가리지 않게 한다."""
        if focus is not None:
            await self.center(focus)
            avoid = (*avoid, focus)
        self.caption_text = text
        await self.keep_clear(*avoid)
        self.scenes.append((text, self.now()))
        await self.pause(wait)

    async def card(self, text, name):
        await self.page.evaluate("() => window.__chagokCaption('', 'auto')")
        self.caption_text = ''
        await self.page.evaluate('t => window.__chagokCard(t)', text)
        await self.pause(0.1)
        self.mark(name)
        self.scenes.append((text, self.now()))
        await self.pause(CARD)

    async def center(self, locator):
        await locator.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'instant'})")
        await self.pause(STEP)

    async def top(self, text):
        await self.page.get_by_text(text, exact=True).first.evaluate(
            "e => e.scrollIntoView({block: 'start', behavior: 'instant'})")
        await self.pause(STEP)

    async def press(self, locator):
        await self.center(locator)
        await self.keep_clear(locator)
        await self.pause(STEP)
        await locator.click()

    def button(self, name):
        return self.page.get_by_role('button', name=name, exact=True)

    async def tab(self, name):
        await self.page.get_by_role('tab', name=name, exact=True).click()
        await self.pause(0.5)

    async def type(self, label, value):
        field = self.page.get_by_label(label, exact=True)
        await self.center(field)
        await self.keep_clear(field)
        await field.click()
        await field.press('Control+A')
        await field.press('Backspace')
        await field.press_sequentially(value, delay=TYPE_DELAY)
        await self.pause(0.3)
        return field

    async def notice_then_hide(self, text, seconds=1.2):
        await expect(self.page.get_by_text(text, exact=True)).to_be_visible()
        await self.pause(seconds)
        if not await self.page.evaluate('t => window.__chagokHideNotice(t)', text):
            raise RuntimeError(f'알림을 찾지 못했어요: {text}')
        await expect(self.page.get_by_text(text, exact=True)).to_be_hidden()

    async def screenshot(self, path):
        """자막을 바꾸는 사이에 찍어 영상에 깜빡임이 남지 않게 한다."""
        await self.page.evaluate("() => window.__chagokCaption('', 'auto')")
        await self.page.evaluate('document.activeElement?.blur()')
        await self.page.screenshot(path=str(path))


async def scenario(r, web, shots, password):
    page = r.page

    # 계정 만들기: 영상에서는 잘라낸다.
    await page.goto(web, wait_until='networkidle')
    await r.button('회원가입 화면으로').click()
    await page.get_by_label('아이디', exact=True).fill('demo-' + uuid.uuid4().hex[:10])
    await page.get_by_label('비밀번호', exact=True).fill(password)
    await page.get_by_label('사업장 이름', exact=True).fill(TENANT)
    await r.button('가입').click()
    await expect(page.get_by_text('미수 잔액', exact=True)).to_be_visible(timeout=15000)
    await r.card(TITLE, 'start')
    await page.evaluate("() => window.__chagokCard('')")

    # 1. 거래처
    await r.caption('1. 거래처 1곳 등록', focus=r.button('거래처 등록'))
    await r.press(r.button('거래처 등록'))
    await r.type('거래처 이름', CUSTOMER)
    await r.type('거래처 코드', CUSTOMER_CODE)
    await r.press(r.button('거래처 등록하기'))
    await r.notice_then_hide('거래처를 등록했어요.')

    # 2. 청구 2건
    await r.caption('2. 청구 2건 등록 (100만원 · 50만원)', focus=r.button('청구 추가'))
    for index, (number, amount) in enumerate([(INVOICE_A, AMOUNT_A), (INVOICE_B, AMOUNT_B)]):
        await r.press(r.button('청구 추가'))
        if index:  # 첫 청구는 방금 등록한 거래처가 자동 선택된다.
            await r.press(page.get_by_role('radio', name=CUSTOMER))
        await r.type('청구 이름·번호', number)
        await r.type('금액 (원)', amount)  # 청구일·입금 기한은 기본값(오늘)을 쓴다.
        await r.press(r.button('청구 등록하기'))
        await r.notice_then_hide('청구를 등록했어요.')

    # 3. 입금 1건
    await r.tab('홈')
    # 홈 맨 위에서는 버튼이 이미 보이고, 가운데로 스크롤하면 미수 잔액 카드가 자막 밑으로 밀려 올라간다.
    await r.caption('3. 입금 1건 등록 (120만원)', avoid=[r.button('입금 추가'), page.get_by_text('1,500,000원', exact=True).first])
    await r.press(r.button('입금 추가'))
    await r.type('금액 (원)', PAYMENT)
    await r.type('입금자 이름 (선택)', CUSTOMER)
    await r.press(r.button('입금 등록하기'))
    await r.notice_then_hide('입금을 등록했어요.')

    # 4. 후보 찾기
    await r.tab('입금 연결')
    await expect(page.get_by_text('후보 찾기', exact=True)).to_be_visible()
    r.mark('gif_start')
    await r.caption('4. 후보 찾기', focus=r.button('찾기'))
    await r.press(r.button('찾기'))
    await expect(page.get_by_text('연결 후보', exact=True)).to_be_visible()
    await r.top('연결 후보')
    await r.screenshot(shots / 'mobile-matching-candidates.png')
    # 점수가 같으면 청구 ID 순으로 정렬돼 두 후보의 표시 순서가 실행마다 다를 수 있다.
    await r.caption('4. 청구 2건이 후보로 떠요', wait=HOLD, avoid=[page.get_by_text(re.compile(r'^제안 ')).first])

    # 5. 담기 → 둘째 줄 수정 → 확정
    add = {n: page.get_by_role('button', name=re.compile(re.escape(f'→ {n} 초안에 담기') + '$')) for n in (INVOICE_A, INVOICE_B)}
    await r.caption('5. 두 후보를 초안에 담기', focus=add[INVOICE_A])
    for number in (INVOICE_A, INVOICE_B):
        await r.press(add[number])
        await r.pause(0.6)
    second = page.get_by_label('2행 연결 금액 (원)', exact=True)
    await r.center(second)
    await r.caption('5. 제안은 50만원, 실제로는 20만원만 연결', avoid=[second])
    await r.type('2행 연결 금액 (원)', PARTIAL_B)
    await r.pause(HOLD)
    await r.caption('5. 잔액을 확인하고 확정', focus=r.button('잔액 확인'))
    await r.press(r.button('잔액 확인'))
    await expect(page.get_by_text('확정 전 확인', exact=True)).to_be_visible()
    await r.top('확정 전 확인')
    await r.pause(2.0)
    await r.press(r.button('연결 확정'))
    await expect(page.get_by_text('확정됨', exact=True)).to_be_visible()
    await expect(page.get_by_text('불러오는 중이에요.', exact=True)).to_have_count(0)
    await r.top('확정 결과')
    await r.screenshot(shots / 'mobile-matching-partial-confirm.png')
    await r.caption('5. 확정: 100만원 + 20만원 연결', wait=HOLD,
                    avoid=[page.get_by_text('확정됨', exact=True), page.get_by_text('200,000원', exact=True).first])

    # 6. 홈에서 미수 감소
    await r.tab('홈')
    amount = page.get_by_text('300,000원', exact=True).first
    await expect(amount).to_be_visible()
    await r.caption('6. 미수 잔액 150만원 → 30만원', wait=HOLD, avoid=[amount])
    r.mark('gif_end')

    # 7. 연결 취소 → 이력 남음 → 미수 복원
    await r.tab('입금 연결')
    reason = page.get_by_label('취소 사유 (필수)', exact=True)
    await r.center(reason)
    await r.caption('7. 사유를 적고 연결 취소', avoid=[reason])
    await r.type('취소 사유 (필수)', CANCEL_REASON)
    await r.press(r.button('연결 취소'))
    warning = page.get_by_text('이 연결 전체를 취소해요. 환불이나 실제 돈 이동은 없어요.', exact=True)
    await expect(warning).to_be_visible()
    await r.center(warning)
    await r.keep_clear(warning)
    await r.pause(2.0)
    await r.press(r.button('취소 확정'))
    await expect(page.get_by_text('취소됨', exact=True)).to_be_visible()
    await r.top('변경 이력')
    await r.caption('7. 취소해도 변경 이력은 남아요', wait=HOLD,
                    avoid=[page.get_by_text(re.compile(r'^취소 · ')).first])
    await r.tab('홈')
    restored = page.get_by_text('1,500,000원', exact=True).first
    await expect(restored).to_be_visible()
    await r.caption('7. 미수 잔액 다시 150만원', wait=HOLD, avoid=[restored])
    await r.card(ENDING, 'ending')
    r.mark('end')


def run_ffmpeg(ffmpeg, *args):
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', *args], check=True)


def make_gif(ffmpeg, video, start, end, target, limit_bytes=10 * 1024 * 1024):
    for fps, width in ((10, 360), (8, 360), (8, 320), (6, 300)):
        graph = (f'fps={fps},scale={width}:-1:flags=lanczos,split[a][b];'
                 '[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer:bayer_scale=4')
        run_ffmpeg(ffmpeg, '-ss', f'{start:.2f}', '-to', f'{end:.2f}', '-i', str(video), '-vf', graph, '-loop', '0', str(target))
        if target.stat().st_size <= limit_bytes:
            return fps, width
    raise SystemExit(f'GIF가 10MB를 넘어요: {target.stat().st_size / 1e6:.1f}MB')


async def record(args):
    args.out.mkdir(parents=True, exist_ok=True)
    args.screenshots.mkdir(parents=True, exist_ok=True)
    errors = []
    raw_dir = pathlib.Path(tempfile.mkdtemp(prefix='chagok-demo-'))
    async with async_playwright() as p:
        # Playwright 녹화는 CSS 픽셀 크기로 찍으므로 브라우저 자체 배율을 2로 올려야 780x1688 프레임이 나온다.
        browser = await p.chromium.launch(headless=True, args=[f'--force-device-scale-factor={SCALE}'])
        context = await browser.new_context(viewport=VIEWPORT, device_scale_factor=SCALE, locale='ko-KR',
                                            timezone_id='Asia/Seoul', record_video_dir=str(raw_dir),
                                            record_video_size=VIDEO_SIZE)
        await context.add_init_script(OVERLAY_SCRIPT)
        page = await context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        recorder = Recorder(page)
        try:
            await scenario(recorder, args.web.rstrip('/'), args.screenshots, 'Demo-' + uuid.uuid4().hex)
        except Exception:
            await page.screenshot(path=str(args.out / 'failure.png'))
            raise
        finally:
            await context.close()
            raw = pathlib.Path(await page.video.path())
            await browser.close()
    if errors:
        raise SystemExit(f'페이지 오류: {errors}')
    return recorder, raw, raw_dir


def main(args):
    recorder, raw, raw_dir = asyncio.run(record(args))
    marks, start = recorder.marks, recorder.marks['start']
    length = marks['end'] - start
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    mp4 = args.out / f'chagok-demo-{stamp}.mp4'
    gif = args.screenshots / 'demo-matching.gif'
    try:
        run_ffmpeg(args.ffmpeg, '-ss', f'{start:.2f}', '-to', f'{marks["end"]:.2f}', '-i', str(raw),
                   '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', '-movflags', '+faststart', str(mp4))
        fps, width = make_gif(args.ffmpeg, raw, marks['gif_start'], marks['gif_end'], gif)
    finally:
        shutil.rmtree(raw_dir, ignore_errors=True)  # mp4만 남기고 원본 webm은 지운다.

    print('| 장면 | 시작 |')
    print('| --- | --- |')
    for text, at in recorder.scenes:
        print(f'| {text} | {at - start:5.1f}초 |')
    print(f'| (끝) | {length:5.1f}초 |')
    print(f'영상: {mp4} ({mp4.stat().st_size / 1e6:.1f}MB, {VIDEO_SIZE["width"]}x{VIDEO_SIZE["height"]})')
    print(f'GIF: {gif} ({gif.stat().st_size / 1e6:.1f}MB, {fps}fps, 폭 {width}px, '
          f'{marks["gif_end"] - marks["gif_start"]:.1f}초)')
    print(f'스크린샷: {args.screenshots / "mobile-matching-candidates.png"}, '
          f'{args.screenshots / "mobile-matching-partial-confirm.png"}')
    if not args.min_seconds <= length <= args.max_seconds:
        raise SystemExit(f'영상 길이 {length:.1f}초가 {args.min_seconds:.0f}~{args.max_seconds:.0f}초를 벗어나요.')


if __name__ == '__main__':
    main(parse_args())
