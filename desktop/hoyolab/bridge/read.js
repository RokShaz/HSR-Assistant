(() => {
  if (location.origin!=="https://act.hoyolab.com" || !location.pathname.startsWith("/app/community-game-records-sea/rpg/")) return;
  if (window.__hsrRead?.progress) return;
  const state=window.__hsrRead={progress:"讀取中"};
  (async () => {
  const lines = () => document.body.innerText.split(/\n+/).map(s=>s.trim()).filter(Boolean);
  const button = label => [...document.querySelectorAll("span,p,div,button,a")].find(
    e => !Array.from(e.children).some(c=>c.innerText?.trim()===label) && e.getClientRects().length && e.innerText.trim()===label);
  async function waitFor(check, stage="角色清單") {
    for (let n=0;n<225;n++) {
      if (state.cancel) throw Error("已停止");
      const result = check(lines());
      if (result) return result;
      await new Promise(resolve=>setTimeout(resolve,200));
    }
    throw Error(stage+"載入逾時，請回繁中總覽展開詳細面板並關閉教學。");
  }
  const uid = a => a.join("\n").match(/UID\s*([0-9]{9,10})\b/)?.[1];
  try {
    const start = lines(), id = uid(start), count = +start[start.indexOf("已解鎖角色")-1];
    if (!id || !Number.isInteger(count) || count>300 || count<1 || !button("全部角色")) throw Error("請在已登入的繁中星鐵戰績總覽按下讀取，先展開詳細面板。");
    const note = start.indexOf("即時便箋");
    const rows = [];
    for (let i=0;i<count;i++) {
      state.progress = "已讀 "+i+" / "+count;
      if (uid(lines())!==id) throw Error("帳號或角色已變更");
      const all = await waitFor(a=>uid(a)===id && button("全部角色"));
      if (i===0 && start.includes("詳細") && !start.includes("角色屬性"))
        throw Error("請在「我的角色」按「詳細」展開面板，再重新讀取。");
      all.click();
      const list = await waitFor(a=>{
        const j=a.indexOf("我的角色")+1;
        if (!j || a.includes("全部角色")) return;
        const cards=a.slice(j).filter((_,k,arr)=>/^\d+級$/.test(arr[k+1]) && /^[0-6]$/.test(arr[k+2]));
        return cards.length===count && cards;
      });
      const name=list[i];
      const card=await waitFor(a=>button(name));
      const cards=lines(), pos=cards.indexOf(name), level=cards[pos+1], rank=+cards[pos+2];
      card.click();
      await waitFor(a=>{
        if (a.includes("我的角色") && !a.includes("全部角色") && a.includes("角色屬性") && a.includes("精簡"))
          throw Error("目前為手機獨立詳情頁，請切回電腦版總覽讀取。");
        const j=a.indexOf("全部角色")+1, k=a.indexOf("即時便箋",j);
        return uid(a)===id && j && a[j]===name && k>j && a.includes("角色屬性") &&
          (a.includes("連結繩") || a.includes("暫未裝備遺器")) && a.slice(j,k);
      },name+"詳細面板");
      if (rows.some(row=>row.panel[0]===name)) throw Error("角色清單順序改變，請重試。");
      await new Promise(resolve=>setTimeout(resolve,350));
      const again=lines(), begin=again.indexOf("全部角色")+1;
      const end=again.indexOf("即時便箋",begin);
      if(!begin || end<=begin || uid(again)!==id || again[begin]!==name || again[begin+1]!==level || !Number.isInteger(rank)) throw Error("帳號或角色已變更");
      rows.push({rank,panel:again.slice(begin,end)});
    }
    if (state.cancel || uid(lines())!==id) throw Error("已停止或帳號已改變");
    const file={format:"hsr-lab-1",uid:id,count,at:new Date().toISOString(),rows,
      notes:note<0?[]:start.slice(note+1,note+15).join("\n").replace(/(\d)\s*\/\s*(?=\d)/g,"$1/").split("\n")};

    state.done=file;
  } catch (e) { state.error=e.message; }
  finally { delete state.progress; }
  })();
})()
