import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const dir=path.resolve(import.meta.dirname,"../../docs/screens");
const url=process.env.GEOMIND_URL||"http://127.0.0.1:8317";
const browser=await chromium.launch({channel:process.env.GEOMIND_BROWSER||undefined,args:["--enable-unsafe-swiftshader"]});
try {
 await mkdir(dir,{recursive:true});
 const page=await browser.newPage({viewport:{width:1440,height:930},reducedMotion:"reduce",locale:"en-US"});
 await page.goto(url);
 const click=label=>page.getByRole("button",{name:label,exact:true}).click();
 const save=async(name)=>{
   await page.evaluate(()=>document.fonts.ready);
   await page.waitForTimeout(600);
   await page.mouse.move(1,1);
   await page.screenshot({path:path.join(dir,name+".png"),animations:"disabled"});
   console.log(name);
 };
 const only=process.argv.slice(2);
 const requested=(name)=>!only.length||only.includes(name);
 if(requested("sources")){
   await click("Data");
   await page.getByRole("heading",{name:"Monthly quality"}).waitFor();
   await save("pickup-audit");
   await click("All sources");
   await page.getByLabel("Study area",{exact:true}).selectOption("Mobility");
   await page.getByText(/21 matches/).waitFor();
   await page.getByLabel("Checksum scope").selectOption("stream");
   await page.getByText(/6 matches/).waitFor();
   await page.getByLabel("Checksum scope").blur();
   await page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await save("sources");
 }
 if(requested("explorer")){
   await click("Map explorer");await click("Range");
   await page.getByLabel("Start · New York").fill("2024-03-10T00:00");
   await page.getByLabel("End · Exclusive").fill("2024-03-11T00:00");
   await page.getByText(/92 intervals · 23 elapsed hours/).waitFor();
   await page.getByLabel("End · Exclusive").blur();
   const top=()=>page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await top();await save("range");
   await click("Places");await page.getByTestId("place-totals").waitFor();
   const zoom=async(n)=>{for(let i=0;i<n;i++)await click("Zoom in");};
   await zoom(1);await top();await save("hexagons");
   await click("Clusters");await page.locator(".place-clusters button").first().waitFor();
   await save("clusters");
   await click("Heatmap");await page.getByRole("img",{name:/Estimated mapped/}).waitFor();
   await top();await save("place-heat");
   await click("Cells");await page.locator(".place-ranking button").first().click();
   await page.locator(".mapped-elements button").first().click();
   await page.getByTestId("chosen-place").evaluate(el=>el.scrollIntoView({block:"center"}));
   await save("cell");
   await click("People");await page.getByTestId("census-totals").waitFor();
   await page.getByLabel("Borough coverage").selectOption("Brooklyn");
   await top();await save("people");
   await click("Zones");await click("Reset map");
 }
 if(requested("preferences")){
   await click("Settings");
   await page.getByRole("heading",{name:"Settings"}).waitFor();
   await page.getByLabel("Light map",{exact:true}).check();
   await page.getByLabel("Light map",{exact:true}).blur();
   await page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await save("settings");
   await page.getByLabel("Light map",{exact:true}).uncheck();
 }
 if(requested("scale")){
   await click("Map explorer");await click("Civic");
   await click("Compare spatial resolutions");
   await page.locator(".scale-interval").waitFor();
   await page.locator(".scale-study").evaluate(el=>el.scrollIntoView({block:"start"}));
   await save("location-scale");
   await click("Zones");
 }
 if(requested("civic")){
   await click("Map explorer");await click("Civic");
   const top=()=>page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await page.getByTestId("city-totals").getByText("42,688").waitFor();
   await top();await save("collisions");
   await page.getByLabel("City layer").selectOption("permits");
   await page.getByTestId("city-totals").getByText("18,019").first().waitFor();
   await top();await save("permits");
   await page.getByLabel("City layer").selectOption("facilities");
   await page.getByLabel("Facility group").selectOption("HEALTH CARE");
   await page.getByTestId("city-date").waitFor();
   await top();await save("facilities");
   await click("Zones");
 }
 if(requested("services")){
   await click("Mobility");await click("Services");
   await page.getByTestId("service-totals").waitFor();
   const top=()=>page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await top();await save("services");
   await page.getByRole("button",{name:/Green Taxi/}).click();
   await click("Pickup count");
   await page.getByText("Green Taxi · pickups",{exact:true}).waitFor();
   await top();await save("green");
   await click("Interval");
 }
 if(requested("patterns")||requested("arcs")){
   await click("Mobility");await click("Patterns");
   await page.getByLabel("Day type").selectOption("weekend");
   await page.getByLabel("New York time").selectOption("evening");
   await click("Use NYC airports");
   await click("Destinations");
   await page.getByText("TOP DESTINATIONS").waitFor();
   const top=()=>page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await top();
   await save("patterns");
   await click("Flows");
   await page.getByRole("button",{name:/Queens to Manhattan/}).click();
   await page.getByTestId("flow-scope").getByText("Queens → Manhattan").waitFor();
   await top();
   await save("flows");
   const start=Date.now();
   await page.getByLabel("3D arcs").check();
   await page.locator(".journeys[data-engine=webgl]").waitFor({state:"attached",timeout:60000});
   console.log("3D first frame after",Date.now()-start,"ms");
   await top();
   await save("arcs");
   await click("Reset study filters");await click("Interval");
 }
 if(requested("expansion")){
   await click("Simulator");await click("Facilities");
   await page.locator(".domain-pin").first().waitFor({timeout:45000});
   await page.locator(".region-field").waitFor();
   await page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await save("expansion");
   await page.getByRole("table",{name:"Citywide access comparison"}).evaluate(el=>el.scrollIntoView({block:"center"}));
   await save("facility-results");
   await click("Fleet shocks");
 }
 if(requested("jobs")){
   await click("Reports");await click("Background jobs");
   await page.getByLabel("Analysis",{exact:true}).selectOption("forecast");
   await page.getByLabel("Issue times",{exact:true}).selectOption("12");
   await click("Queue forecast batch");
   await page.locator(".job-row.focused [data-status='succeeded']").waitFor({timeout:90000});
   await page.locator(".insights").evaluate(el=>el.scrollTo(0,0));
   await save("jobs");
 }
 if(requested("hardware")){
   await click("Models");await click("Hardware");
   await page.locator(".hw-plot .scatterlayer .trace").first().waitFor({timeout:45000});
   await save("hardware");
   await click("Benchmarks");
 }
 if(requested("monitoring")){
   await click("Models");await click("Monitoring");
   await page.getByTestId("operational-kpis").waitFor();
   await page.locator(".region-field").waitFor();
   await save("monitoring");
   await click("Registry");
   await page.getByTestId("native-served").waitFor({timeout:60000});
   await page.getByRole("combobox",{name:"Inspect a taxi zone"}).selectOption("132");
   await save("registry");
   await click("Benchmarks");
 }
 if(requested("routes")){
 await click("Routes");
 await click("Find routes");
 await page.getByText("Best path").waitFor();
 await save("routes");
 await click("Reach");
 await click("Map reach");
 await page.getByText(/H3 cells/).waitFor();
 await save("reach");
 }
 if(requested("traffic")){
 await click("Traffic");
 await page.getByText(/test coverage/).first().waitFor();
 await page.waitForTimeout(600);
 await save("traffic");
 }
 if(requested("locations")){
 await click("Locations");
 await page.locator(".region-field").waitFor();
 await save("locations");
 await click("Compare");
 await page.getByRole("img",{name:"Relative site comparison"}).waitFor();
 await page.getByLabel("Map layer").selectOption("nearby");
 await page.locator(".domain-layer path").first().waitFor();
 await page.locator(".radar").evaluate(el=>el.scrollIntoView({block:"center"}));
 await save("compare");
 }
 if(requested("satellite")){
 await click("Satellite");
 await page.getByRole("slider",{name:"Image divider"}).waitFor();
 await save("satellite");
 await click("Indices");
 await page.locator(".image-ramp").waitFor();
 await page.getByRole("slider",{name:"Image divider"}).waitFor();
 await save("indices");
 }
 if(requested("environment")){
   await click("Environment");
   await page.getByTestId("heat-comparison").waitFor();
   await page.locator(".region-field").waitFor();
   await save("environment");
   await click("Parks");
   await page.locator(".domain-key").getByText("Park area").waitFor();
   await save("parks");
 }
 if(requested("anomalies")){
   await click("Anomalies");
   await page.getByTestId("review-evidence").waitFor();
   await page.locator(".region-field").waitFor();
   await save("anomalies");
 }
 if(requested("replay")){
   await click("Replay");
   await page.getByTestId("replay-issue").waitFor();
   await page.getByLabel("Replay date").fill("2024-06-18");
   await page.getByText("Jun 18, 2024",{exact:true}).first().waitFor();
   await page.locator(".rp-marker").waitFor({state:"attached"});
   await save("replay");
 }
 if(requested("copilot")){
   await click("Copilot");
   const ask=page.getByLabel("Ask GeoMind");
   await ask.fill("Which zones have the highest predicted demand?");
   await ask.press("Enter");
   await page.getByTestId("copilot-response").waitFor();
   await page.locator(".region-field").waitFor();
   await save("copilot");
   await page.setViewportSize({width:390,height:844});
   await page.locator(".cp-query").evaluate(el=>el.scrollIntoView());
   await save("copilot-mobile");
 }
 await page.close();
} finally {await browser.close();}
