// 執行控制台真正的分享按鈕事件。模擬畫面與傳輸，不會開啟 Android 分享選單。
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const assert = require("node:assert/strict");
const html = fs.readFileSync(path.join(__dirname, "../app/web/index.html"), "utf8");
const script = html.split("<script>")[1].split("</script>")[0];
const nodes = new Map(), listeners = {};
function element(selector) {
  if (!nodes.has(selector)) nodes.set(selector, {
    querySelectorAll: () => [],
    contains: () => false,
    addEventListener(name, callback) { this[name + "Handler"] = callback; },
    showModal() { this.open = true; },
    close() { this.open = false; this.closeHandler(); }
  });
  return nodes.get(selector);
}
const scope = {
  document: {querySelector:element, addEventListener(name, cb) { listeners[name] = cb; }},
  location: {hostname:"127.0.0.1", port:"8722"}
};
const start = script.lastIndexOf('\ngo(["run"');
assert.ok(start > 0);
vm.runInNewContext(script.slice(0, start), scope, {timeout: 2000});
const click = (act,v) => listeners.click({target:{closest:() => ({dataset:{act, v}})}});
const body = () => element("#history-body").innerHTML;
const item = {date:"2026/12/17 20:45:39", size:1500000, kind:"執行紀錄",
  name:"hsr-report-20261217-204539.zip", revision:"r1",
  summary:{任務:"讀取角色並規劃", 類型:"執行紀錄", 版本:"3.7", 步驟:[{項目:"讀取角色", 狀態:"當時進行中"}]}};
const ok = data => ({ok:true, json:async () => data});

async function check() {
  const posts = [];
  scope.fetch = async (url, options) => {
    if (url === "/api/reports") return ok({reports:[item]});
    if (url === "/api/report?name=" + item.name) return ok(item);
    assert.equal(url, "/api/share");
    posts.push(JSON.parse(options.body));
    return ok({ok:true});
  };
  await click("history");
  assert.match(body(), /2026\/12\/17/);
  await click("preview-report", item.name);
  assert.match(body(), /只分享摘要/);
  assert.match(body(), /當時進行中/);
  assert.doesNotMatch(body(), /data-act="share-full"/);
  await click("review-full");
  assert.match(body(), /UID/);
  await click("back-summary");
  assert.equal(posts.length, 0);
  await Promise.all([click("share-summary"),click("share-summary")]);
  assert.deepEqual(posts,[{name:item.name, revision:"r1", mode:"summary", confirmed:false}]);
  await click("preview-report", item.name);
  await click("review-full");
  await click("share-full");
  assert.deepEqual(posts[1],{name:item.name, revision:"r1", mode:"full", confirmed:true});
  let resolve;
  scope.fetch = () => new Promise(done => { resolve = done; });
  const slow = click("preview-report",item.name);
  await click("close-history");
  scope.fetch = async () => ok({reports:[]});
  await click("history");
  resolve(ok(item));
  await slow;
  assert.match(body(), /還沒有可分享/);
  scope.fetch = async url => url === "/api/share" ? (posts.push("full"), ok({ok:true})) : ok({...item, summary:null});
  await click("preview-report", item.name);
  assert.match(body(), /整理不出摘要/);
  assert.doesNotMatch(body(), /data-act="share-summary"/);
  await click("review-full");
  await click("back-summary");
  assert.match(body(), /整理不出摘要/);
  await click("review-full");
  await click("share-full");
  assert.equal(posts.at(-1), "full");
  scope.fetch = async () => ({ok:false, json:async () => ({error:"紀錄已移除"})});
  await click("preview-report", item.name);
  assert.match(body(), /紀錄已移除/);
  assert.doesNotMatch(body(), /data-act="share-summary"/);
  console.log("最近紀錄、預覽、返回、分享確認、連點、過期回應及讀取錯誤通過");
}
check().catch(error => { console.error(error); process.exitCode=1; });
