// Run with Node 18+ against a running viewer with the synthetic integration fixture.
// This uses the actual client JS and actual HTTP payloads with a minimal DOM stub;
// it checks interaction behavior, not browser layout.
const assert = require("node:assert/strict");
const root = process.argv[2] || "http://127.0.0.1:8877";
const fetch = (path, opts) => globalThis.fetch(root + path, opts);
class Element {
  constructor(){this.value=""; this.children=[]; this.classList={toggle(){},add(){}};}
  addEventListener(name,fn){this[name]=fn;}
  append(...x){this.children.push(...x);}
  setAttribute(){}
  replaceChildren(...x){this.children=x;}
  get options(){return this.children;}
}
const document = {getElementById:id=>document[id]??=new Element(),
  createElement:()=>new Element(),createTextNode:t=>({textContent:t})};
(async()=>{
  const js = await (await fetch("/app.js")).text();
  await eval("(async()=>{"+js.trimEnd().replace(/loadReport\(\);$/, "await loadReport();")+ `
    const table=()=>elements.table.children[1].children.map(tr=>tr.children.map(td=>td.textContent));
    assert(state.sheets.length>=15);
    assert(safeFilingUrl("https://nsearchives.nseindia.in/corporate/test.pdf"));
    assert(!safeFilingUrl("https://www.bseindia.com.evil.test/test.pdf"));
    assert(!safeFilingUrl("javascript:alert(1)"));
    assert(document.getElementById("freshness").textContent.includes("Latest stock close"));
    const section=state.sections.find(s=>s.title.startsWith("2."));
    document.getElementById("section-select").value=String(section.start);
    document.getElementById("section-select").change();
    let rows=table();
    assert(rows.some(row=>row[1]==="VALID"&&row[7]==="100.36"&&row[8]==="8.1%"&&row[9]==="1,137"));
    assert(!rows.some(row=>row[1]==="MISSED"));
    assert(elements.table.children[0].children[0].children.some(th=>th.children[0]?.title?.includes("Maximum study-entry")));
    elements.search.value="VALID"; elements.search.input(); assert.equal(table().length,1);
    elements.clear.click(); assert(table().length>1);
    await loadSheet("Signal Research");
    const checkbox=document.getElementById("plan-only");
    checkbox.checked=true; checkbox.change();
    assert(state.filteredRows.length>0);
    assert(state.filteredRows.every(r=>r.values[9]==="Listed"));
    for(const {name} of state.sheets){
      await loadSheet(name);
      assert(document.getElementById("sheet-help").textContent.length>20,name);
      assert(elements.tableScroll.hidden===false,name);
    }
    console.log("All "+state.sheets.length+" tabs, section scope, number formats, search, filter, help and source dates passed.");
  })()`);
})().catch(error=>{console.error(error);process.exitCode=1});
