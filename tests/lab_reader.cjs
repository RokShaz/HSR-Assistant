const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const src=fs.readFileSync(require("node:path").join(__dirname,"../desktop/hoyolab/bridge/read.js"),"utf8");
async function read(switchAccount,origin="https://act.hoyolab.com"){
  let id="800000001",list=false,who="甲";
  const panel=()=>switchAccount==="mobile" && who==="詳情"?["我的角色","精簡","行跡","甲","40級","角色屬性"]:["繁","UID"+id,"2","已解鎖角色","我的角色","全部角色",who,"40級","光錐","暫未裝備光錐","行跡","角色屬性","暫未裝備遺器","即時便箋","40/300"];
  const lines=()=>list?["繁","我的角色","甲","40級","0","乙","40級","3"]:panel();
  const document={body:{get innerText(){return lines().join("\n")}},querySelectorAll:()=>lines().map(innerText=>({
    innerText,children:[],getClientRects:()=>[1],click(){
      if(innerText==="全部角色")list=true;
      else {who=innerText;list=false;if(switchAccount==="mobile")who="詳情";else if(switchAccount)id="800000002"}
    }
  }))};
  const window={};
  vm.runInNewContext(src,{window,document,location:{origin,pathname:"/app/community-game-records-sea/rpg/index.html"},setTimeout:fn=>fn()});
  await new Promise(resolve=>setImmediate(resolve));
  return window.__hsrRead;
}
(async()=>{
  const data=(await read(false)).done;
  assert.deepEqual(Array.from(data.rows,r=>r.rank),[0,3]);
  assert.equal(data.rows[1].panel[0],"乙");
  assert.equal((await read(true)).done,undefined);
  assert.match((await read("mobile")).error,/獨立詳情頁/);
  assert.equal(await read(false,"https://example.com"),undefined);
})().catch(e=>{console.error(e);process.exitCode=1});
