#!/usr/bin/env python3
"""차곡 시연 영상·GIF·README 스크린샷을 로컬 Docker 웹에서 녹화한다.

새 계정·새 사업장을 만들어 시나리오를 화면에서 그대로 진행한다. 데이터는 가상 이름만 쓰며
개발 DB에 남는다. 앱 코드는 건드리지 않고 자막은 이 스크립트가 페이지 위에 띄운다.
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

TENANT = '온새미 스튜디오'
CUSTOMER = '푸른결 인테리어'  # 입금자명도 같은 이름이어야 금액이 달라도 후보가 된다.
CUSTOMER_CODE = 'PUREUN'
INVOICE_A, AMOUNT_A = '12월 매장 인테리어 설계', '1000000'
INVOICE_B, AMOUNT_B = '12월 간판 디자인', '500000'
PAYMENT = '1200000'
PARTIAL_B = '200000'

CAPTION_SCRIPT = """
window.__chagokCaption = (text) => {
  let el = document.getElementById('chagok-demo-caption');
  if (!el) {
    el = document.createElement('div');
    el.id = 'chagok-demo-caption';
    el.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;pointer-events:none;'
      + 'padding:14px 16px;background:rgba(23,43,42,.92);color:#fff;font:700 17px/1.4 system-ui,sans-serif;'
      + 'text-align:center;letter-spacing:-.2px';
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.style.display = text ? 'block' : 'none';
};
"""


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--web', default='http://localhost:18080', help='로컬 Docker 웹 주소')
    parser.add_argument('--out', type=pathlib.Path, default=pathlib.Path.home() / 'Videos' / 'chagok-demo',
                        help='영상 저장 폴더 (레포 밖 권장)')
    parser.add_argument('--screenshots', type=pathlib.Path, default=ROOT / 'docs' / 'screenshots',
                        help='README 스크린샷·GIF 저장 폴더')
    parser.add_argument('--ffmpeg', help='ffmpeg 실행 파일 경로 (없으면 PATH에서 찾음)')
    parser.add_argument('--max-seconds', type=float, default=90)
    args = parser.parse_args()
    u = urllib.parse.urlsplit(args.web)
    if u.scheme != 'http' or u.hostname not in ('localhost', '127.0.0.1') or u.path not in ('', '/') or u.query:
        raise SystemExit('로컬 HTTP 웹 주소만 사용할 수 있어요.')
    return args


def korea_today():
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=9)).date()


class Recorder:
    def __init__(self, page):
        self.page = page
        self.t0 = time.monotonic()
        self.marks = {}

    def mark(self, name):
        self.marks[name] = time.monotonic() - self.t0

    async def caption(self, text, hold=1.2):
        await self.page.evaluate('t => window.__chagokCaption(t)', text)
        await self.pause(hold)

    async def pause(self, seconds):
        await self.page.wait_for_timeout(int(seconds * 1000))

    async def show(self, text):
        await self.page.get_by_text(text, exact=True).first.evaluate(
            "e => e.scrollIntoView({block: 'start', behavior: 'instant'})")

    async def screenshot(self, path):
        await self.page.evaluate("() => window.__chagokCaption('')")
        await self.page.evaluate('document.activeElement?.blur()')
        await self.page.screenshot(path=str(path))

    def button(self, name):
        return self.page.get_by_role('button', name=name, exact=True)

    async def tab(self, name):
        await self.page.get_by_role('tab', name=name, exact=True).click()

    async def fill(self, label, value):
        await self.page.get_by_label(label, exact=True).fill(value)


async def scenario(r, password):
    page = r.page
    today = korea_today()
    due = (today + dt.timedelta(days=30)).isoformat()

    # 계정 만들기: 영상에서는 잘라낸다.
    await page.goto(WEB, wait_until='networkidle')
    await r.button('회원가입 화면으로').click()
    await r.fill('아이디', 'demo-' + uuid.uuid4().hex[:10])
    await r.fill('비밀번호', password)
    await r.fill('사업장 이름', TENANT)
    await r.button('가입').click()
    await expect(page.get_by_text('미수 잔액', exact=True)).to_be_visible(timeout=15000)
    await r.pause(0.8)
    r.mark('start')

    # 1. 거래처
    await r.caption('1. 거래처 1곳 등록')
    await r.button('거래처 등록').click()
    await r.fill('거래처 이름', CUSTOMER)
    await r.fill('거래처 코드', CUSTOMER_CODE)
    await r.pause(0.8)
    await r.button('거래처 등록하기').click()
    await expect(page.get_by_text('거래처를 등록했어요.', exact=True)).to_be_visible()
    await r.pause(0.8)

    # 2. 청구 2건
    await r.caption('2. 청구 2건 등록 (100만원 · 50만원)', hold=0.6)
    for index, (number, amount) in enumerate([(INVOICE_A, AMOUNT_A), (INVOICE_B, AMOUNT_B)]):
        await r.button('청구 추가').click()
        if index:  # 첫 청구는 방금 등록한 거래처가 자동 선택된다.
            await page.get_by_role('radio', name=CUSTOMER).click()
        await r.fill('청구 이름·번호', number)
        await r.fill('금액 (원)', amount)
        await r.fill('입금 기한', due)
        await r.pause(0.7)
        await r.button('청구 등록하기').click()
        await expect(page.get_by_text('청구를 등록했어요.', exact=True)).to_be_visible()
        await r.pause(0.7)

    # 3. 입금 1건
    await r.tab('홈')
    await r.caption('3. 입금 1건 등록 (120만원)', hold=0.6)
    await r.button('입금 추가').click()
    await r.fill('금액 (원)', PAYMENT)
    await r.fill('입금자 이름 (선택)', CUSTOMER)
    await r.pause(0.8)
    await r.button('입금 등록하기').click()
    await expect(page.get_by_text('입금을 등록했어요.', exact=True)).to_be_visible()
    await r.pause(0.8)

    # 4. 후보 찾기 (천천히)
    await r.tab('입금 연결')
    await expect(page.get_by_text('후보 찾기', exact=True)).to_be_visible()
    r.mark('gif_start')
    await r.caption('4. 후보 찾기', hold=1.5)
    await r.button('찾기').click()
    await expect(page.get_by_text('연결 후보', exact=True)).to_be_visible()
    await r.show('연결 후보')
    # 점수가 같으면 청구 ID 순으로 정렬돼 두 후보의 표시 순서가 실행마다 다를 수 있다.
    await r.caption('4. 청구 2건이 후보로 떠요', hold=3)
    await r.screenshot(SHOTS / 'mobile-matching-candidates.png')

    # 5. 담기 → 둘째 줄 수정 → 확정 (천천히)
    await r.caption('5. 두 후보를 초안에 담기', hold=0.8)
    for number in (INVOICE_A, INVOICE_B):
        await page.get_by_role('button', name=re.compile(re.escape(f'→ {number} 초안에 담기') + '$')).click()
        await r.pause(1)
    await r.show('연결 초안 · 2행')
    await r.caption('5. 제안은 50만원, 실제로는 20만원만 연결', hold=1.5)
    second = page.get_by_label('2행 연결 금액 (원)', exact=True)
    await second.click()
    await second.press('Control+A')
    await second.press_sequentially(PARTIAL_B, delay=140)
    await r.pause(1.5)
    await r.button('잔액 확인').click()
    await expect(page.get_by_text('확정 전 확인', exact=True)).to_be_visible()
    await r.show('확정 전 확인')
    await r.caption('5. 확정 전 확인: 100만원 + 20만원', hold=3)
    await r.button('연결 확정').click()
    await expect(page.get_by_text('확정됨', exact=True)).to_be_visible()
    await expect(page.get_by_text('불러오는 중이에요.', exact=True)).to_have_count(0)
    await r.show('확정 결과')
    await r.caption('5. 연결 확정', hold=2.5)
    await r.screenshot(SHOTS / 'mobile-matching-partial-confirm.png')

    # 6. 홈에서 미수 감소 (천천히)
    await r.tab('홈')
    await expect(page.get_by_text('300,000원', exact=True).first).to_be_visible()
    await r.caption('6. 미수 잔액 150만원 → 30만원', hold=3.5)
    r.mark('gif_end')

    # 7. 연결 취소 → 이력 남음 → 미수 복원
    await r.tab('입금 연결')
    await r.show('연결 상세')
    await r.caption('7. 연결 취소', hold=0.8)
    await r.fill('취소 사유 (필수)', '입금처 재확인 후 다시 연결')
    await r.pause(0.8)
    await r.button('연결 취소').click()
    await expect(page.get_by_text('이 연결 전체를 취소해요. 환불이나 실제 돈 이동은 없어요.', exact=True)).to_be_visible()
    await r.pause(1.8)
    await r.button('취소 확정').click()
    await expect(page.get_by_text('취소됨', exact=True)).to_be_visible()
    await r.show('변경 이력')
    await r.caption('7. 취소해도 변경 이력은 남아요', hold=3)
    await r.tab('홈')
    await expect(page.get_by_text('1,500,000원', exact=True).first).to_be_visible()
    await r.caption('7. 미수 잔액 다시 150만원', hold=3)
    r.mark('end')


def find_ffmpeg(explicit):
    if explicit:
        return explicit
    return shutil.which('ffmpeg')


def run_ffmpeg(ffmpeg, *args):
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-y', *args], check=True)


def make_gif(ffmpeg, video, start, end, target, limit_bytes=10 * 1024 * 1024):
    for fps, width in ((10, 360), (8, 320), (6, 280)):
        graph = (f'fps={fps},scale={width}:-1:flags=lanczos,split[a][b];'
                 '[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer:bayer_scale=4')
        run_ffmpeg(ffmpeg, '-ss', f'{start:.2f}', '-to', f'{end:.2f}', '-i', str(video), '-vf', graph, '-loop', '0', str(target))
        if target.stat().st_size <= limit_bytes:
            return fps, width
    raise SystemExit(f'GIF가 10MB를 넘어요: {target.stat().st_size / 1e6:.1f}MB')


async def main(args):
    args.out.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    errors = []
    raw_dir = pathlib.Path(tempfile.mkdtemp(prefix='chagok-demo-'))
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport=VIEWPORT, device_scale_factor=1, locale='ko-KR',
                                            timezone_id='Asia/Seoul', record_video_dir=str(raw_dir),
                                            record_video_size=VIEWPORT)
        await context.add_init_script(CAPTION_SCRIPT)
        page = await context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        recorder = Recorder(page)
        try:
            await scenario(recorder, 'Demo-' + uuid.uuid4().hex)
        except Exception:
            await page.screenshot(path=str(args.out / 'failure.png'))
            raise
        finally:
            await context.close()
            raw = pathlib.Path(await page.video.path())
            await browser.close()
    if errors:
        raise SystemExit(f'페이지 오류: {errors}')

    marks = recorder.marks
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    webm = args.out / f'chagok-demo-{stamp}.webm'
    shutil.move(str(raw), webm)
    length = marks['end'] - marks['start']
    print(f'시나리오 길이 {length:.1f}초 (로그인 {marks["start"]:.1f}초는 잘라냄)')

    ffmpeg = find_ffmpeg(args.ffmpeg)
    if not ffmpeg:
        print(f'ffmpeg가 없어 원본 webm만 남겼어요: {webm}')
        print('설치: winget install --id Gyan.FFmpeg -e  (이후 새 터미널에서 다시 실행)')
        return
    mp4 = args.out / f'chagok-demo-{stamp}.mp4'
    run_ffmpeg(ffmpeg, '-ss', f'{marks["start"]:.2f}', '-to', f'{marks["end"]:.2f}', '-i', str(webm),
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '23', '-movflags', '+faststart', str(mp4))
    gif = SHOTS / 'demo-matching.gif'
    fps, width = make_gif(ffmpeg, webm, marks['gif_start'], marks['gif_end'], gif)
    print(f'영상: {mp4}')
    print(f'원본: {webm}')
    print(f'GIF: {gif} ({gif.stat().st_size / 1e6:.1f}MB, {fps}fps, 폭 {width}px, '
          f'{marks["gif_end"] - marks["gif_start"]:.1f}초)')
    print(f'스크린샷: {SHOTS / "mobile-matching-candidates.png"}, {SHOTS / "mobile-matching-partial-confirm.png"}')
    if length > args.max_seconds:
        raise SystemExit(f'영상이 {args.max_seconds:.0f}초를 넘어요: {length:.1f}초')


if __name__ == '__main__':
    ARGS = parse_args()
    WEB = ARGS.web.rstrip('/')
    SHOTS = ARGS.screenshots
    asyncio.run(main(ARGS))
