"""Exercise the deployed UI and optionally capture a two-minute walkthrough."""
import argparse
import csv
import io
import os
import re
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

WRITE = {"X-Requested-With": "KinaseAtlas"}


def caption(page, text, seconds):
    if seconds == 0:
        return
    page.evaluate("""text => {
        let caption = document.getElementById('qa-caption')
        if (!caption) {
            caption = document.createElement('div')
            caption.id = 'qa-caption'
            Object.assign(caption.style, {
                position: 'fixed', left: '20px', bottom: '20px', padding: '12px 17px',
                background: '#12203a', color: 'white', zIndex: 1000, borderRadius: '8px',
                boxShadow: '0 5px 20px #10274e55', fontSize: '17px',
                pointerEvents: 'none', maxWidth: '80vw'
            })
            document.body.append(caption)
        }
        caption.textContent = text
    }""", text)
    page.wait_for_timeout(seconds * 1000)
    page.locator("#qa-caption").evaluate("element => element.remove()")


def checked(response, status):
    assert response.status == status, (response.url, response.status, response.text())
    return response


def verify_atlas(page, args, delay):
    region = page.locator("#protein-atlas")
    region.evaluate("element => element.scrollIntoView()")
    zoom = page.get_by_role("button", name="放大", exact=True)
    webgl = False
    try:
        expect(zoom).to_be_visible(timeout=8000)
        webgl = True
    except AssertionError:
        if args.require_webgl:
            raise

    canvas = region.locator(".molecular-canvas canvas")
    base_image = canvas.screenshot() if webgl else None
    region.get_by_label("特征类型").select_option("active")
    region.locator(".feature-item").get_by_text("活性位点", exact=True).click()
    expect(region.get_by_text("活性位点 · 149 aa", exact=True)).to_be_visible()
    if webgl:
        assert base_image != canvas.screenshot(), "residue highlighting did not change the render"
        page.get_by_role("button", name="旋转", exact=True).click()
        expect(page.get_by_role("button", name="暂停", exact=True)).to_be_visible()
        page.get_by_role("button", name="暂停", exact=True).click()
        page.get_by_role("button", name="复位", exact=True).click()
    if args.screens and webgl:
        page.screenshot(path=args.screens / "structure.png")
    caption(page, "MAPK1 · AlphaFold 预测结构按 pLDDT 着色，选中第 149 位后同步高亮", delay)

    page.get_by_role("button", name="基因组位置", exact=True).click()
    expect(page.get_by_role("heading", name="MAPK1 · Chr 22")).to_be_visible()
    expect(page.get_by_text("21,755,537 bp", exact=True)).to_be_visible()
    expect(page.get_by_text("ENST00000215832.11", exact=True)).to_be_visible()
    page.get_by_role("button", name="第 1 个外显子", exact=True).click()
    expect(page.get_by_text("第 1 个外显子 · 21,867,322–21,867,645 bp（324 bp）", exact=True)).to_be_visible()
    if args.screens:
        page.screenshot(path=args.screens / "genome.png")
    caption(page, "基因组位置 · MAPK1 位于 22 号染色体负链，可查看转录本外显子", delay)

    page.get_by_role("button", name="细胞定位", exact=True).click()
    cytosol = page.get_by_role("button", name="查看 cytosol GO:0005829 的注释证据")
    expect(cytosol.get_by_text("87 条", exact=True)).to_be_visible()
    if args.screens:
        page.screenshot(path=args.screens / "localization.png")
    caption(page, "细胞定位 · 按直接正向 GO 细胞组分证据计数，点击术语进入证据明细", delay)
    cytosol.click()
    expect(page.get_by_label("GO ID", exact=True)).to_have_value("GO:0005829")
    expect(page.get_by_text("87 条证据", exact=True)).to_be_visible()
    return webgl


def run(browser, args):
    delay = 11 if args.record else 0
    context = browser.new_context(
        base_url=args.url,
        viewport={"width": 1440, "height": 900},
        accept_downloads=True,
        record_video_dir=args.record,
        record_video_size={"width": 1440, "height": 900} if args.record else None,
    )
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    sets = []
    try:
        checked(page.goto("/"), 200)
        expect(page.get_by_role("heading", name="人类激酶注释数据库")).to_be_visible()
        expect(page.get_by_text("49,625", exact=True)).to_be_visible()
        caption(page, "Kinase Atlas · BIO3514 · 冻结快照含 625 条审阅蛋白质和 49,625 条证据", delay)
        page.get_by_label("基因名、别名、HGNC 或 UniProt ID").fill("PDK1")
        page.get_by_role("button", name="搜索", exact=True).click()
        expect(page.get_by_text("2 个基因", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name="Q15118")).to_be_visible()
        expect(page.get_by_role("link", name="O15530")).to_be_visible()
        if args.screens:
            page.screenshot(path=args.screens / "search.png")
        caption(page, "搜索 PDK1 · 同一名称匹配主符号 PDK1 和别名对应的 PDPK1", delay)

        page.get_by_role("link", name="O15530").click()
        expect(page.get_by_role("heading", name="GO 注释证据")).to_be_visible()
        checked(page.reload(), 200)
        expect(page.get_by_role("heading", name="O15530")).to_be_visible()
        expect(page.get_by_text("115 条证据", exact=True)).to_be_visible()
        page.get_by_label("GO ID", exact=True).fill("GO:0004674")
        page.get_by_role("button", name="应用筛选").click()
        expect(page.get_by_role("link", name="GO:0004674").first).to_be_visible()
        page.get_by_role("link", name="返回列表").click()
        expect(page.get_by_text("2 个基因", exact=True)).to_be_visible()
        expect(page.get_by_label("基因名、别名、HGNC 或 UniProt ID")).to_have_value("PDK1")
        checked(page.goto("/protein/P28482?go=GO:0004674"), 200)
        expect(page.get_by_text("8 条证据", exact=True)).to_be_visible()
        if args.screens:
            page.locator("#go-evidence").evaluate("element => element.scrollIntoView()")
            page.screenshot(path=args.screens / "evidence.png")
        caption(page, "MAPK1 · 同一 GO 术语对应 8 条证据，逐条保留证据代码、文献和批次", delay)
        webgl = verify_atlas(page, args, delay)

        page.get_by_role("link", name=re.compile("GO 分析")).click()
        page.get_by_role("link", name="载入示例").click()
        expect(page.get_by_text("共 344 条", exact=False)).to_be_visible()
        page.get_by_role("button", name="下一页", exact=True).click()
        expect(page.get_by_text("第 2 /", exact=False)).to_be_visible()
        caption(page, "双 GO 交集 · SQL 按 accession 去重，共返回 344 条蛋白质记录", delay)

        checked(page.goto("/protein/Q9Y6S9?go=GO:0004672&polarity=negative"), 200)
        expect(page.get_by_text("3 条证据", exact=True)).to_be_visible()
        expect(page.get_by_text("NOT", exact=True)).to_have_count(3)
        caption(page, "Q9Y6S9 · 直接查看 3 条 NOT 证据；正向筛选排除这些记录", delay)
        checked(page.request.get("/api/v1/gene-sets"), 401)
        checked(page.request.get("/api/v1/no-such-route"), 404)
        page.get_by_role("link", name=re.compile("候选集合")).click()
        expect(page.get_by_role("heading", name="维护者登录")).to_be_visible()
        caption(page, "进入候选集合前需要登录；匿名请求受到 API 权限检查", delay)

        page.get_by_label("用户名").fill(args.user)
        page.get_by_label("密码").fill(args.password)
        page.get_by_role("button", name="登录", exact=True).click()
        expect(page.get_by_role("heading", name="我的集合")).to_be_visible()
        token = uuid4().hex[:5]
        for suffix in ("A", "B"):
            name = f"演示集合 {suffix} · {token}"
            page.get_by_label("新集合名称").fill(name)
            page.get_by_role("button", name="创建集合").click()
            expect(page.get_by_role("heading", name=f"集合成员 · {name}")).to_be_visible()
            sets.append(int(re.search(r"[?&]set=(\d+)", page.url).group(1)))

        ids = {}
        for symbol in ("PDK1", "PDPK1", "MAPK1"):
            items = checked(page.request.get("/api/v1/genes", params={"q": symbol}), 200).json()["items"]
            ids[symbol] = next(item["id"] for item in items if item["symbol"] == symbol)
        page.get_by_label("基因编号", exact=True).fill(f"{ids['PDK1']},{ids['PDPK1']}")
        page.get_by_role("button", name="加入成员").click()
        expect(page.get_by_text("加入 2 个成员，0 个已在集合内。")).to_be_visible()
        page.get_by_label("基因编号", exact=True).fill(str(ids["PDK1"]))
        page.get_by_role("button", name="加入成员").click()
        expect(page.get_by_text("加入 0 个成员，1 个已在集合内。")).to_be_visible()
        caption(page, "集合 B 加入 PDK1 和 PDPK1，再次加入 PDK1 时新增数为 0", delay)

        page.get_by_role("link", name=f"演示集合 A · {token}").click()
        page.get_by_label("基因编号", exact=True).fill(f"{ids['MAPK1']},{ids['PDK1']}")
        page.get_by_role("button", name="加入成员").click()
        expect(page.get_by_text("加入 2 个成员，0 个已在集合内。")).to_be_visible()
        page.get_by_label("集合 A 编号").fill(str(sets[0]))
        page.get_by_label("集合 B 编号").fill(str(sets[1]))
        page.get_by_role("button", name="比较集合").click()
        download_link = page.get_by_role("link", name="下载 CSV")
        expect(download_link).to_be_visible()
        with page.expect_download() as event:
            download_link.click()
        with event.value.path().open(encoding="utf-8-sig") as content:
            output = list(csv.DictReader(io.StringIO(content.read())))
        assert [row["source_id"] for row in output] == ["HGNC:8809"], output
        page.get_by_role("heading", name="比较与导出").scroll_into_view_if_needed()
        caption(page, "集合交集仅含 PDK1；导出的 CSV 同时包含 HGNC:8809 和 Q15118", delay)

        page.get_by_role("link", name=re.compile("导入溯源")).click()
        expect(page.get_by_role("heading", name="拒绝与未映射记录")).to_be_visible()
        page.get_by_label("记录类型").select_option("mapping")
        expect(page.get_by_text("P12532", exact=True)).to_be_visible()
        page.get_by_role("heading", name="拒绝与未映射记录").scroll_into_view_if_needed()
        if args.screens:
            page.screenshot(path=args.screens / "provenance.png")
        caption(page, "导入溯源保留数据版本、SHA-256 和拒绝原因；示例 P12532 未建立基因映射", delay)

        mobile = browser.new_page(viewport={"width": 390, "height": 844})
        try:
            checked(mobile.goto(args.url + "/?q=PDK1"), 200)
            expect(mobile.get_by_text("2 个基因", exact=True)).to_be_visible()
            assert mobile.locator("body").evaluate("el => el.scrollWidth") <= 390
        finally:
            mobile.close()

        assert not errors, errors
        print("PASS · 结构图谱已验证" + ("：WebGL 渲染与高亮、旋转、基因定位、细胞定位跳转" if webgl
                                      else "：残基轨道、基因定位、细胞定位跳转"))
        print("PASS · 浏览器检索、子路由刷新、证据筛选、GO 分页、匿名拒绝、登录写入、重复加入、CSV、批次溯源、390px 布局")
    finally:
        for set_id in sets:
            checked(page.request.delete(f"/api/v1/gene-sets/{set_id}", headers=WRITE), 200)
        video = page.video
        context.close()
        if video and args.record:
            video.save_as(args.record / "walkthrough.webm")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--user", default=os.getenv("MAINTAINER_USER", "maintainer"))
    parser.add_argument("--screens", type=Path)
    parser.add_argument("--record", type=Path)
    parser.add_argument("--chromium", default=os.getenv("CHROMIUM_EXECUTABLE"))
    parser.add_argument("--software-webgl", action="store_true", help="Use Chromium's software renderer")
    parser.add_argument("--require-webgl", action="store_true", help="Fail if the browser cannot render the local structure")
    args = parser.parse_args()
    args.password = os.environ["MAINTAINER_PASSWORD"]
    args.url = args.url.rstrip("/")
    if args.screens:
        args.screens.mkdir(parents=True, exist_ok=True)
    if args.record:
        args.record.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        flags = ["--enable-webgl", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] if args.software_webgl else []
        browser = playwright.chromium.launch(executable_path=args.chromium, args=flags)
        try:
            run(browser, args)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
