// Run after a production build against the served NYC demo. No map tiles leave localhost.
import { chromium } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
const root = path.resolve(import.meta.dirname, "../..");
const screens = path.join(root,"docs","screens");
const url=process.env.GEOMIND_URL||"http://127.0.0.1:8317";
const browser=await chromium.launch({channel:process.env.GEOMIND_BROWSER||undefined});
try{
 await mkdir(screens,{recursive:true});
 const runs=[],filter=[];
 const n=Number(process.env.GEOMIND_SAMPLES||10);
 if(!Number.isInteger(n)||n<1||n>100)throw Error("Choose one to 100 samples");
 for(let i=0;i<n;i++){
   const page=await browser.newPage({viewport:{width:1440,height:930},reducedMotion:"reduce",locale:"en-US"});
   const errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   const start=performance.now();
   await page.goto(url,{waitUntil:"domcontentloaded"});
   await page.locator('.map-area[data-renderer="canvas"]').waitFor();
   await page.locator('.map-bubble').first().waitFor();
   await page.locator('.summary .hero-count').waitFor();
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))));
   runs.push(Math.round(performance.now()-start));
   const button=name=>page.getByRole("button",{name,exact:true});
   async function save(name){
     await page.evaluate(()=>document.fonts.ready);
     await page.waitForTimeout(600);
     await page.mouse.move(1,1);
     await page.screenshot({path:path.join(screens,name+".png"),animations:"disabled"});
   }
   if(i===0)await save("overview");
   await page.getByLabel("Search zones").fill("Times Sq");
   const match=page.locator(".results button").first();
   await match.waitFor();
   const t=performance.now();
   await match.click();
   await page.locator(".summary h2").filter({hasText:"Times Sq"}).waitFor();
   await page.locator('.insights[aria-busy="false"]').waitFor();
   filter.push(Math.round(performance.now()-t));
   if(i===0){
     await button("Forecast").click();
     await page.getByRole("heading",{name:"Actual vs. forecast",exact:true}).waitFor();
     await save("forecast");
     await button("Clear selected zones").click();
     await button("Reset map").click();
     await button("Simulator").click();
     await button("Compare policies").click();
     await page.locator(".policy-results").waitFor();
     await save("simulator");
   }
   console.log(i+1,runs.at(-1),filter.at(-1));
   if(errors.length)throw Error(errors.join(", "));
   await page.close();
 }
 const stats=xs=>{
  const sorted=xs.toSorted((a,b)=>a-b);
  const median=(sorted[Math.ceil(xs.length/2)-1]+sorted[Math.floor(xs.length/2)])/2;
  return {samples_ms:xs,median_ms:median,p95_ms:sorted[Math.ceil(xs.length*.95)-1]};
 };
 const result={
  browser:browser.version(),time:new Date().toISOString(),viewport:"1440x930",concurrency:1,
  method:"Fresh headless browser context per navigation, shared browser process. Localhost production build. Navigation to canvas, value bubbles and total plus two frames. Selection from click to updated heading and idle data.",
  navigation:stats(runs),selection:stats(filter),
 };
 await writeFile(path.join(root,"reports","browser.json"),JSON.stringify(result,null,2)+"\n");
}finally{await browser.close();}
