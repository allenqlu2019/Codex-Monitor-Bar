// Standalone, synthetic composer. Requires Playwright and Chromium for development only.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const src = fs.readFileSync(path.join(__dirname, "../scripts/composer_status.js"), "utf8");
const id = "#codex-monitor-composer-status";
const fake = {
  thread:"11111111-1111-1111-1111-111111111111",
  metrics:{total:26503419, tps:120, cache:96.8, context:35.5},
  quota:{fiveHour:{remaining:34, resetsAt:1900001111}, weekly:{remaining:54, resetsAt:1900322222}}
};
(async () => {
  const browser = await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:560,height:408}, deviceScaleFactor:2, timezoneId:"Asia/Shanghai"});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.setContent(`<!doctype html><html lang="zh" class="light"><meta charset="utf-8">
      <style>body{font-family:"Segoe UI","Microsoft YaHei",sans-serif;margin:0;background:#f5f7fa;color:#444}
      main{position:absolute;bottom:15px;display:flex;justify-content:center;left:10px;right:10px}
      footer{border:1px solid #151c2e14;border-radius:20px;background:white;box-shadow:0 3px 14px #2332520a;
      padding:8px 12px;width:490px;display:flex;justify-content:center;align-items:center;}
      .dark body{background:#16181e} .dark footer{background:#24272e;border-color:#ffffff16}
      button{border:none;background:none;color:inherit;font-size:18px;padding:3px;display:none}
      </style><body><main data-codex-composer-root data-conversation-id="${fake.thread}"></main></body></html>`);
    const inject = data => page.evaluate(`(${src})(${JSON.stringify(data)})`);
    assert.equal((await inject(fake)).attached, false);
    await page.evaluate(()=>document.querySelector("main").innerHTML='<footer data-composer-trailing-controls><button>+</button><span style="display:contents"><i style="display:block"></i></span></footer>');
    const bar=page.locator(id), tip=page.locator(id+"-detail");
    const initial=await inject(fake);
    assert(initial.visible && !initial.clipped);
    assert.equal(await bar.getAttribute("title"), null);
    await bar.hover();
    await page.waitForTimeout(80);
    assert.equal(await tip.getAttribute("data-open"),null);
    await page.waitForTimeout(340);
    assert.equal(await tip.getAttribute("data-open"),"");
    assert.match(await tip.innerText(),/26,503,419/);
    assert.match(await tip.innerText(),/重置/);
    for(const theme of ["light","dark"]){
      await page.evaluate(theme => document.documentElement.className=theme, theme);
      await page.waitForTimeout(220);
      if(process.argv.includes("--preview")) await page.screenshot({path:path.join(__dirname,"../assets/composer-"+theme+".png")});
    }
    await tip.hover();
    await page.waitForTimeout(200);
    assert.equal(await tip.getAttribute("data-open"),"");
    await page.keyboard.press("Escape");
    assert.equal(await tip.getAttribute("data-open"),null);
    await page.mouse.move(5,5);
    await page.keyboard.press("Tab");
    await page.waitForTimeout(210);
    assert.equal(await tip.getAttribute("data-open"),"");
    await page.keyboard.press("Escape");
    await page.evaluate(()=>document.activeElement.blur());
    for (const width of [490,423,355,308,258,155,70,480]) {
      await page.evaluate(w=>document.querySelector("footer").style.width=w+"px",width);
      await page.waitForTimeout(50);
      const state = await inject(fake);
      assert.equal(state.clipped,false,"clipped at "+width);
      console.log(width,await bar.getAttribute("data-fit"),await bar.innerText());
    }
    await page.evaluate(()=>{document.querySelector("main").dataset.conversationId="22222222-2222-2222-2222-222222222222";});
    await page.waitForTimeout(80);
    assert.doesNotMatch(await bar.innerText(),/26.5M/);
    assert.match(await bar.innerText(),/54%/);
    await page.evaluate(()=>{document.documentElement.lang="en";const el=document.querySelector("footer");el.replaceWith(el.cloneNode(false));document.querySelector("footer").innerHTML="<i></i>";});
    const missing=await inject({thread:null,quota:{fiveHour:{remaining:9,resetsAt:1}},metrics:{}});
    assert(missing.visible);
    assert.equal(await bar.count(),1);
    assert.equal(await tip.count(),1);
    assert.doesNotMatch(await bar.innerText(),/9%|54%/);
    await page.evaluate(()=>window.__codexMonitorComposerStatus.dispose());
    assert.equal(await bar.count(),0);
    assert.equal(await tip.count(),0);
    assert.deepEqual(errors,[]);
    console.log("Composer checks passed.");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
