// Standalone, synthetic composer. Requires Playwright and Chromium for development only.
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const src = fs.readFileSync(path.join(__dirname, "../src/composer_status.js"), "utf8");
const id = "#codex-monitor-composer-status";
const fake = {
  thread:"11111111-1111-1111-1111-111111111111",
  metrics:{total:26503419, tps:120.8, cache:96.8, context:35.5, cost:{usd:1.234, partial:false},
    contextUsedTokens:90880, contextWindow:256000, model:"gpt-6.2-sol"},
  quota:{fiveHour:{remaining:76, resetsAt:Date.parse("2030-12-29T18:31:00+08:00")/1000},
         weekly:{remaining:96, resetsAt:Date.parse("2031-01-05T13:31:00+08:00")/1000}}
};
(async () => {
  const browser = await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH || undefined});
  try {
    const page = await browser.newPage({viewport:{width:560,height:408}, deviceScaleFactor:2, timezoneId:"Asia/Shanghai"});
    await page.clock.setFixedTime(new Date("2030-12-29T14:10:00+08:00"));
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.setContent(`<!doctype html><html lang="zh" class="light"><meta charset="utf-8">
      <style>body{font-family:"Segoe UI","Microsoft YaHei",sans-serif;margin:0;background:#f0f4fb;color:#444}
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
    assert.match(await tip.innerText(),/API 预估费用（USD）\s+\$1\.23/);
    assert.match(await tip.innerText(),/12月29日 18:31 重置/);
    assert.match(await tip.innerText(),/64.5% 剩余/);
    assert.match(await tip.innerText(),/90.9K \/ 256K/);
    assert.deepEqual(await tip.locator(".cm-tick").allTextContents(), ["256K", "192K", "128K", "64K", "0"]);
    assert.equal(await tip.locator(".cm-water").evaluate(el=>el.style.getPropertyValue("--empty")), "64.5%");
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
    await page.evaluate(()=>{
      window.hostEscapes = 0;
      document.addEventListener("keydown", e=>{if(e.key==="Escape") window.hostEscapes++;});
      document.querySelector("main").style.bottom = "95px";
    });
    await inject(fake);
    const shifted = await tip.boundingBox();
    assert(shifted.y+shifted.height < (await bar.boundingBox()).y, "panel tracks a moving toolbar");
    await page.keyboard.press("Escape");
    assert.equal(await page.evaluate(()=>window.hostEscapes),0);
    await page.evaluate(()=>{
      document.activeElement.blur();
      document.querySelector("main").style.bottom="";
    });
    for (const width of [490,423,355,308,258,155,70,16,480]) {
      await page.evaluate(w=>document.querySelector("footer").style.width=w+"px",width);
      await page.waitForTimeout(50);
      const state = await inject(fake);
      assert.equal(state.clipped,false,"clipped at "+width);
      if (width === 258) {
        assert(await bar.locator(".context").isVisible(), "keep context at intermediate widths");
        assert(await bar.locator(".speed").isVisible(), "keep speed at intermediate widths");
      }
      if (width === 16) assert.equal(await bar.getAttribute("data-fit"),"mini");
      if (width === 480) assert.equal(await bar.getAttribute("data-fit"),null);
    }
    for (const [sessionState, hint] of [["awaiting-log","本地日志"],["awaiting-usage","首次用量"],["unavailable","重试"]]) {
      await inject({...fake, metrics:{}, sessionState});
      assert((await tip.locator(".cm-notice").textContent()).includes(hint));
      assert(await tip.locator(".cm-stats").isHidden());
      assert.doesNotMatch(await tip.textContent(), /26,503,419|gpt-6|35.5%/);
      assert.match(await bar.innerText(), /76%/);
    }
    await inject(fake);
    await page.evaluate(()=>{
      const old=document.querySelector("footer");
      old.replaceWith(old.cloneNode(true));
      document.querySelector('[role="tooltip"]').remove();
    });
    await page.waitForFunction(()=>document.querySelector('[role="tooltip"]')?.isConnected);
    assert.equal(await bar.count(),1,"cloning the host footer must not duplicate the bar");
    assert.match(await bar.innerText(),/26.5M/);
    await page.evaluate(()=>{document.querySelector("main").dataset.conversationId="22222222-2222-2222-2222-222222222222";});
    await page.waitForTimeout(80);
    assert.doesNotMatch(await bar.innerText(),/26.5M/);
    assert.match(await bar.innerText(),/96%/);
    await page.evaluate(()=>{document.documentElement.lang="en";const el=document.querySelector("footer");el.replaceWith(el.cloneNode(false));document.querySelector("footer").innerHTML="<i></i>";});
    const missing=await inject({thread:null,quota:{fiveHour:{remaining:9,resetsAt:1}},metrics:{}});
    assert(missing.visible);
    assert.equal(await bar.count(),1);
    assert.equal(await tip.count(),1);
    assert.doesNotMatch(await bar.innerText(),/9%|96%/);

    const otherThread = "abcdef12-2222-2222-2222-222222222222";
    await page.evaluate(({thread, otherThread}) => {
      const current = document.querySelector("main");
      delete current.dataset.conversationId;
      const portal = document.createElement("div");
      portal.dataset.aboveComposerPortal = "";
      portal.dataset.aboveComposerConversationId = "local:" + thread;
      portal.hidden = true;
      current.prepend(portal);

      const cached = current.cloneNode(true);
      cached.querySelector("[data-above-composer-portal]").dataset.aboveComposerConversationId =
        "local:" + otherThread.toUpperCase();
      cached.querySelector("#codex-monitor-composer-status")?.remove();
      cached.style.display = "none";
      current.before(cached);

      const sidebar = document.createElement("div");
      sidebar.dataset.appActionSidebarThreadRow = "";
      sidebar.dataset.appActionSidebarThreadActive = "true";
      sidebar.dataset.appActionSidebarThreadId = otherThread;
      current.before(sidebar);
    }, {thread: fake.thread, otherThread});

    const activeThread = async () => (await inject(null)).activeThreadId;
    assert.equal(await activeThread(), fake.thread);
    await page.evaluate(() => {
      const [cached, current] = document.querySelectorAll("main");
      cached.style.display = "";
      cached.style.transform = "translateX(-200vw)";
      const inner = document.createElement("div");
      inner.dataset.codexComposer = "";
      inner.append(current.querySelector("footer"));
      current.append(inner);
    });
    assert.equal(await activeThread(), fake.thread, "ignore an offscreen cached composer");
    await page.evaluate(() => {
      const cached = document.querySelector("main");
      cached.style.transform = "";
      cached.style.opacity = "0";
    });
    assert.equal(await activeThread(), fake.thread, "ignore a transparent cached composer");
    await page.evaluate(() => {
      const cached = document.querySelector("main");
      cached.style.opacity = "";
      cached.inert = true;
    });
    assert.equal(await activeThread(), fake.thread, "ignore an inert cached composer");
    await page.evaluate(otherThread=>{
      const current = document.querySelectorAll("main")[1];
      const inner = current.querySelector("[data-codex-composer]");
      inner.prepend(current.querySelector("[data-above-composer-portal]"));
      const old = inner.cloneNode(true);
      old.hidden = true;
      old.querySelector("#codex-monitor-composer-status")?.remove();
      old.querySelector("[data-above-composer-portal]").dataset.aboveComposerConversationId = otherThread;
      inner.before(old);
    }, otherThread);
    assert.equal(await activeThread(), fake.thread, "nested controls prefer their own portal");
    await page.evaluate(() => {
      const cached = document.querySelector("main");
      cached.style.display = "none";
      cached.inert = false;
    });
    await inject(fake);
    assert.equal(await bar.locator(".tokens .cm-value").textContent(), "26.5M");
    await page.evaluate(() => {
      const [cached, current] = document.querySelectorAll("main");
      current.style.display = "none";
      cached.style.display = "";
    });
    assert.equal(await activeThread(), otherThread);
    await page.waitForFunction(() => document.querySelector("#codex-monitor-composer-status .tokens .cm-value")?.textContent === "—");
    assert.match(await bar.innerText(), /96%/);
    await inject({...fake, thread: otherThread, metrics: {...fake.metrics, total: 3210}});
    assert.equal(await bar.locator(".tokens .cm-value").textContent(), "3.2K");
    await inject({...fake, thread: otherThread, metrics: {total:3210, cost:{usd:0.001, partial:true}}});
    assert.match(await bar.getAttribute("aria-label"), /Est\. API cost \(USD\) < \$0\.01 \(partial\)/);

    // A new conversation can have a portal before an ID is assigned.
    await page.evaluate(() => document.querySelector("main [data-above-composer-portal]").removeAttribute("data-above-composer-conversation-id"));
    assert.equal(await activeThread(), null);
    await page.waitForFunction(() => document.querySelector("#codex-monitor-composer-status .tokens .cm-value")?.textContent === "—");
    assert.match(await bar.getAttribute("aria-label"), /Est\. API cost \(USD\) —/);
    assert.match(await tip.locator(".cm-notice").textContent(), /Open a Codex conversation/);
    await page.evaluate(() => document.querySelector("main [data-above-composer-portal]").remove());
    assert.equal(await activeThread(), otherThread); // Legacy composer with only a sidebar ID.

    await page.emulateMedia({reducedMotion:"reduce"});
    const full = {...fake, thread:otherThread,
      metrics:{...fake.metrics, total:123456789, tps:1234.5, context:100, contextUsedTokens:256000,
               model:"very-long-model-name-".repeat(6), cost:{usd:0.009, partial:true}},
      quota:{weekly:fake.quota.weekly, fiveHour:{remaining:0, resetsAt:null}}};
    await inject(full);
    await bar.focus();
    assert.equal(await tip.locator(".cm-gauge").getAttribute("data-low"),"");
    assert.equal(await tip.locator(".cm-quota").first().getAttribute("data-low"),"");
    assert.equal(await tip.locator(".cm-water").evaluate(el=>el.style.getPropertyValue("--empty")), "0%");
    assert.match(await tip.innerText(), /123,456,789/);
    assert.match(await tip.innerText(), /0% left/);
    for (const width of [560,460,412,350,320,280]) {
      await page.setViewportSize({width,height:390});
      await page.waitForTimeout(50);
      const rect = await tip.boundingBox(), anchor = await bar.boundingBox();
      assert(rect && anchor && rect.x >= 9 && rect.x+rect.width <= width-9 && rect.y>=9 &&
             rect.y+rect.height <= anchor.y-6, "panel out of bounds at "+width);
      assert.equal(await tip.evaluate(el=>el.scrollWidth>el.clientWidth+1),false,"horizontal scroll at "+width);
      assert.equal(await tip.locator(".cm-gauge").isVisible(),width>455);
    }
    await page.setViewportSize({width:400,height:200});
    await page.waitForTimeout(60);
    await page.keyboard.press("PageDown");
    assert(await tip.evaluate(el=>el.scrollTop > 0), "short windows support keyboard scrolling");
    await page.keyboard.press("Escape");
    await page.setViewportSize({width:560,height:408});
    await inject({...full,metrics:{...fake.metrics,context:0,contextUsedTokens:0}});
    assert.equal(await tip.locator(".cm-water").evaluate(el=>el.style.getPropertyValue("--empty")), "100%");
    assert.equal(await tip.locator(".cm-gauge").getAttribute("data-low"),null);
    await inject({...full,metrics:null});
    assert.doesNotMatch(await tip.textContent(),/26,503,419|gpt-6/);
    await inject({...full,metrics:{contextUsedTokens:1427, model:"<img src=invalid>"}});
    assert.match(await tip.textContent(), /1,427 tok/);
    assert.equal(await tip.locator("img").count(),0);

    await page.evaluate(()=>window.__codexMonitorComposerStatus.dispose());
    assert.equal(await bar.count(),0);
    assert.equal(await tip.count(),0);
    assert.deepEqual(errors,[]);
    console.log("Composer checks passed.");
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
