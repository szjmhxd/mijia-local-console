/* 米家控制台前端
   页面：首页（设备卡片） → 养生壶（食谱） → 煮茶 / 保温
   其他设备：插座（开关 + 全量用电）/ 加湿器 / 温湿度计
*/

const DEVICE_HOME = "888001737526";   // 设备所在家庭 = 默认展示（离当前设备最近）
const DEFAULT_HOME_NAME = "杰作北辰办公室";

const S = {
  devices: [],
  data: {},
  energy: {},          // did -> 用电统计
  route: "home",
  did: null,
  openTemp: false,
  busy: false,
  sheet: false,        // 右上角「更多」菜单
  version: "",         // git 短提交号（页面底部版本序列号）
  families: [],        // 家庭列表
  famOpen: false,      // 家庭切换面板
  homeId: DEVICE_HOME,
  homeName: DEFAULT_HOME_NAME,
  kwEdit: null,         // 保温参数编辑缓冲 {did,temp,time,auto,dirty,saving}
};

const $ = (s) => document.querySelector(s);
const el = (id) => document.getElementById(id);

/* ---------------- 图标 ---------------- */
const I = {
  pot: `<svg viewBox="0 0 24 24"><path d="M6.2 9.5h11.6l-1 7.6a2.8 2.8 0 0 1-2.8 2.4h-4a2.8 2.8 0 0 1-2.8-2.4l-1-7.6Z"/><path d="M9.4 9.5V7.4A2.4 2.4 0 0 1 11.8 5h.4a2.4 2.4 0 0 1 2.4 2.4v2.1"/><path d="M4.6 9.5h14.8"/></svg>`,
  plug: `<svg viewBox="0 0 24 24"><rect x="4.8" y="4.8" width="14.4" height="14.4" rx="4.4"/><circle cx="9.6" cy="10.8" r="1.15" fill="currentColor" stroke="none"/><circle cx="14.4" cy="10.8" r="1.15" fill="currentColor" stroke="none"/><path d="M9.9 14.9h4.2"/></svg>`,
  humid: `<svg viewBox="0 0 24 24"><path d="M12 3.6c3 3.5 5.2 6.4 5.2 9.1A5.2 5.2 0 0 1 12 17.9a5.2 5.2 0 0 1-5.2-5.2C6.8 10 9 7.1 12 3.6Z"/><path d="M9.7 13a2.4 2.4 0 0 0 2.4 2.4"/></svg>`,
  th: `<svg viewBox="0 0 24 24"><rect x="4.6" y="3.6" width="14.8" height="16.8" rx="3.4"/><path d="M8.4 8.2h4.2M8.4 11.6h4.2"/><path d="M15.6 8.2v6.2"/></svg>`,
  power: `<svg viewBox="0 0 24 24"><path d="M12 3.8v7.6"/><path d="M17.5 7.4a7.6 7.6 0 1 1-11 0"/></svg>`,
  stop: `<svg viewBox="0 0 24 24"><rect x="6.5" y="6.5" width="11" height="11" rx="2"/></svg>`,
  back: `<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>`,
  more: `<svg viewBox="0 0 24 24"><circle cx="12" cy="5" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="12" cy="19" r="1.7"/></svg>`,
  chev: `<svg viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg>`,
  plus: `<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>`,
  bell: `<svg viewBox="0 0 24 24"><path d="M6.5 9.5a5.5 5.5 0 0 1 11 0c0 4 1.5 5.5 1.5 5.5H5s1.5-1.5 1.5-5.5Z"/><path d="M10 18a2 2 0 0 0 4 0"/></svg>`,
  clock: `<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.4"/><path d="M12 7.6V12l3 2"/></svg>`,
  search: `<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.4"/><path d="M16 16l4 4"/></svg>`,
  home: `<svg viewBox="0 0 24 24"><path d="M4 10.5 12 4l8 6.5V19a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 19v-8.5Z"/></svg>`,
  smart: `<svg viewBox="0 0 24 24"><path d="M12 3.5 14 9l5.5 2-5.5 2-2 5.5-2-5.5L4.5 11 10 9l2-5.5Z"/></svg>`,
  shop: `<svg viewBox="0 0 24 24"><path d="M5 8h14l-1.2 11H6.2L5 8Z"/><path d="M9 8V6.6a3 3 0 0 1 6 0V8"/></svg>`,
  me: `<svg viewBox="0 0 24 24"><circle cx="12" cy="9" r="3.4"/><path d="M5.6 19.5a6.6 6.6 0 0 1 12.8 0"/></svg>`,
  leaf: `<svg viewBox="0 0 48 48"><path d="M38 9C24 9 12 15.5 12 27.5c0 5 3.2 8.5 7.6 8.5C31 36 38 24 38 9Z" fill="#57b24a"/><path d="M34 13C26 19 20 26.5 18 36" stroke="#3f8f36" stroke-width="1.6" fill="none" stroke-linecap="round"/></svg>`,
  warm: `<svg viewBox="0 0 48 48"><path d="M24 8c0 6-7 8.5-7 15a7 7 0 0 0 14 0c0-3-1.6-4.8-3-6.6" fill="none" stroke="#f08a3c" stroke-width="3.2" stroke-linecap="round"/><path d="M24 40a12 12 0 0 0 12-12" stroke="#f6b26b" stroke-width="2.4" fill="none" stroke-linecap="round"/><path d="M24 40a12 12 0 0 1-12-12" stroke="#f6b26b" stroke-width="2.4" fill="none" stroke-linecap="round"/></svg>`,
  cup: `<svg viewBox="0 0 48 48"><path d="M13 18h20v9a9 9 0 0 1-9 9h-2a9 9 0 0 1-9-9v-9Z" fill="#cf7b52"/><path d="M33 21h3a4.5 4.5 0 0 1 0 9h-3" fill="none" stroke="#cf7b52" stroke-width="2.6"/><path d="M10 40h28" stroke="#cf7b52" stroke-width="2.6" stroke-linecap="round"/></svg>`,
};

const KIND_NAME = { pot: "养生壶", plug: "插座", humid: "加湿器", th: "温湿度计" };
const TEAL = "#4db6ac";
const ROOM = "科技部";

/* ---------------- 工具 ---------------- */
function toast(msg) {
  const t = el("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 2200);
}

async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: { "Content-Type": "application/json" } }, opts));
  if (!r.ok) throw new Error((await r.text()) || "HTTP " + r.status);
  return r.json();
}

const potDev = () => S.devices.find((d) => d.kind === "pot");
const stateOf = (did) => S.data[did] || {};
const energyOf = (did) => S.energy[did] || null;

/** 烹饪中 / 保温中 / 预约中 —— 这些状态下禁止再次点「开始」 */
function isCooking(s) { return !!s.running; }

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 乐观更新后的确认查询：取回该设备最新状态。
 *  不用 force —— 刚发的动作已在服务端把 pot 缓存置空，普通读即为最新；
 *  而 force 会连带强刷 BLE 温湿度计（走云端，很慢，会卡住确认）。 */
async function queryPot(did) {
  try {
    const list = await api("/api/state");
    return list.find((x) => x.did === did) || null;
  } catch (e) {
    return null;
  }
}

function fmtTime(ts) {
  if (!ts) return "--:--";
  const d = new Date(ts * 1000);
  return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

/** 时长格式化：最大单位「天」，最小单位「秒」（有秒才写秒）。
 *  输入为分钟，可带小数秒。例：
 *    481      -> 8小时1分钟
 *    120      -> 2小时
 *    1500     -> 1天1小时
 *    0.5      -> 30秒
 *    1.5      -> 1分钟30秒
 */
function fmtDur(min) {
  if (min == null || isNaN(min)) return "--";
  let sec = Math.round(min * 60);
  if (sec <= 0) return "0分钟";

  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;

  const out = [];
  if (d) out.push(d + "天");
  if (h) out.push(h + "小时");
  if (m) out.push(m + "分钟");
  else if (!d && !h && s) out.push("0分钟");   // 不足 1 分钟时补个 0 分钟，避免直接跳秒
  if (s && (d || h || m)) out.push(s + "秒");  // 有更大单位时秒才跟在后面
  else if (s && !d && !h && !m) out.push(s + "秒");
  return out.join("");
}

function homeSub(d) {
  const s = stateOf(d.did);
  if (s.ts == null) return s.error ? `${ROOM} · 连接异常` : `${ROOM} · 连接中…`;
  if (d.kind === "pot") {
    if (isCooking(s)) return `${ROOM} · ${s.status_text || "烹饪中"}`;
    return `${ROOM} · ${s.status_text || "空闲"}`;
  }
  if (d.kind === "plug") return s.on ? `${ROOM} · ${s.power_w ?? 0}W` : `${ROOM} · 已关闭`;
  if (d.kind === "humid") return `${ROOM} · ${s.on ? (s.rh ?? "--") + "%" : "已停止"}`;
  if (d.kind === "th") return s.temp == null ? `${ROOM} · 离线` : `${ROOM} · ${s.temp}°C ${s.rh}%`;
  return ROOM;
}

/** 室内温湿度：温湿度计在线优先；本家无蓝牙网关导致其离线时，改用加湿器内置传感器。 */
function climate() {
  const th = S.devices.find((d) => d.kind === "th");
  const hu = S.devices.find((d) => d.kind === "humid");
  const ts = th ? stateOf(th.did) : {};
  const hs = hu ? stateOf(hu.did) : {};
  if (ts.temp != null) {
    return { temp: ts.temp, rh: ts.rh, src: "温湿度计", note: "来自温湿度计（云端上报）" };
  }
  if (hs.temp != null) {
    return {
      temp: hs.temp, rh: hs.rh, src: "加湿器",
      note: "温湿度计离线（本家无蓝牙网关），改用加湿器内置传感器",
    };
  }
  return { temp: null, rh: null, src: "—", note: "暂无可用温湿度数据" };
}

/* ---------------- 首页 ---------------- */
function renderHome() {
  const cards = S.devices.map((d) => {
    const s = stateOf(d.did);
    const on = !!s.on;
    const quick = (d.kind === "plug" || d.kind === "humid");
    return `
      <div class="dev-card${on ? "" : " off"}" data-did="${d.did}">
        <div class="head">
          <span class="glyph">${I[d.kind] || I.pot}</span>
          ${quick ? `<button class="pwr${on ? " on" : ""}" data-toggle="${d.did}" title="开关">${I.power}</button>` : ""}
        </div>
        <div class="nm">${d.name}</div>
        <div class="sub">${homeSub(d)}</div>
      </div>`;
  }).join("");

  const isDefaultHome = S.homeId === DEVICE_HOME;
  const cl = climate();

  // 非设备所在家庭：功能未接入，只给占位 + 切回入口
  const grid = isDefaultHome ? `<div class="dev-grid">${cards}</div>` : `
      <div class="fam-empty">
        <div class="fe-t">${S.homeName}</div>
        <div class="fe-b">该家庭的设备接入暂未开放。<br>当前仅支持查看与切换家庭。</div>
        <button class="edit-pill" data-act="fam-back">切回「${DEFAULT_HOME_NAME}」</button>
      </div>`;

  const climatePanel = isDefaultHome ? `
      <div class="panel" style="margin-top:14px">
        <div class="panel-t">室内温湿度</div>
        <div class="kv-grid">
          <div class="kv"><div class="k">温度</div><div class="v">${cl.temp ?? "--"}<small>°C</small></div></div>
          <div class="kv"><div class="k">湿度</div><div class="v">${cl.rh ?? "--"}<small>%</small></div></div>
          <div class="kv"><div class="k">数据来源</div><div class="v" style="font-size:15px">${cl.src}</div></div>
        </div>
        <div class="meta-line" style="padding-bottom:0">${cl.note}</div>
      </div>` : "";

  return `
  <div class="home">
    <div class="home-inner">
      <div class="top-tools">
        <button class="tb" data-soon="定时">${I.clock}</button>
        <button class="tb badge-dot" data-soon="消息">${I.bell}</button>
        <button class="tb" data-soon="搜索">${I.search}</button>
        <button class="tb plus" data-soon="添加设备">${I.plus}</button>
      </div>

      <div class="home-title-row">
        <div class="home-name" data-act="fam" title="切换家庭">${S.homeName} <svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></div>
        <span class="spacer"></span>
        <div class="weather" title="室内温湿度 · 来源：${cl.src}">
          <svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.6"><circle cx="9" cy="9" r="3.2"/><path d="M9 2.6v1.8M9 13.6v1.8M2.6 9h1.8M13.6 9h1.8M4.5 4.5l1.3 1.3M12.2 12.2l1.3 1.3M13.5 4.5l-1.3 1.3M5.8 12.2l-1.3 1.3"/><path d="M17 18.5h-9a3 3 0 0 1 0-6 4.2 4.2 0 0 1 8 1.2 2.4 2.4 0 0 1 1 4.8Z"/></svg>
          ${cl.temp != null ? `${cl.temp}°${cl.rh != null ? " " + cl.rh + "%" : ""}` : "--"}
        </div>
      </div>

      <div class="home-tabs">
        <span class="t" data-soon="场景">场景</span>
        <span class="t" data-soon="全屋">全屋</span>
        <span class="t active">${ROOM}</span>
        <button class="menu" data-soon="房间管理">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
        </button>
      </div>

      ${grid}
      ${climatePanel}
      <button class="edit-pill" data-soon="编辑设备">编辑</button>
      <div class="ver-line">${S.version ? "build " + S.version : "build …"}</div>
    </div>

    <nav class="tabbar">
      <div class="it active">${I.home}<span>米家</span></div>
      <div class="it" data-soon="智能">${I.smart}<span>智能</span></div>
      <div class="it" data-soon="产品">${I.shop}<span>产品</span></div>
      <div class="it" data-soon="商城">${I.shop}<span>商城</span></div>
      <div class="it" data-soon="我的">${I.me}<span>我的</span></div>
    </nav>
  </div>
  ${famSheetHtml()}`;
}

/* ---------------- 共用：标题栏 + 更多菜单 ---------------- */
function pagebar(title, backTo) {
  return `
    <div class="pagebar">
      <button class="back" data-go="${backTo}" aria-label="返回">${I.back}</button>
      <div class="ttl">${title}</div>
      <button class="more" data-sheet="1" aria-label="更多">${I.more}</button>
    </div>`;
}

function sheetHtml() {
  if (!S.sheet) return "";
  const d = currentDev();
  const items = [];
  if (d) {
    const s = stateOf(d.did);
    items.push(`<div class="sh-i">设备名称<span class="mv">${d.name}</span></div>`);
    items.push(`<div class="sh-i">型号<span class="mv">${d.model}</span></div>`);
    items.push(`<div class="sh-i">连接方式<span class="mv">${s.channel === "local" ? "局域网直连" : s.channel === "cloud" ? "云端控制" : "连接异常"}</span></div>`);
    if (d.ip) items.push(`<div class="sh-i">IP 地址<span class="mv">${d.ip}</span></div>`);
    items.push(`<div class="sh-i">在线状态<span class="mv">${d.online ? "在线" : "离线"}</span></div>`);
  }
  items.push(`<div class="sh-i">版本<span class="mv">${S.version || "—"}</span></div>`);
  items.push(`<div class="sh-i danger" data-act="close-sheet">关闭</div>`);
  return `
  <div class="sheet-mask show" data-act="close-sheet-mask">
    <div class="sheet" onclick="event.stopPropagation()">
      <div class="sh-t">设备信息</div>
      ${items.join("")}
    </div>
  </div>`;
}

/** 家庭切换底部面板（首页点家庭名打开） */
function famSheetHtml() {
  if (!S.famOpen) return "";
  const rows = S.families.map((h) => `
    <div class="sh-i" data-fam="${h.id}">
      ${h.name}
      <span class="mv">${h.id === S.homeId ? "当前" : h.is_device_home ? "设备家庭" : h.rooms + " 个房间"}</span>
    </div>`).join("");
  return `
  <div class="sheet-mask show" data-act="fam-close-mask">
    <div class="sheet" onclick="event.stopPropagation()">
      <div class="sh-t">切换家庭</div>
      ${rows || `<div class="sh-i">家庭列表加载失败</div>`}
      <div class="sh-i danger" data-act="fam-close">取消</div>
    </div>
  </div>`;
}

function currentDev() {
  if (S.route === "pot" || S.route === "tea" || S.route === "warm") return potDev();
  return S.devices.find((x) => x.did === S.did) || null;
}

/* ---------------- 养生壶（食谱页） ---------------- */
function renderPot() {
  const d = potDev();
  if (!d) return `<div class="page"><div class="wrap"><p>未找到养生壶</p></div></div>`;
  const s = stateOf(d.did);
  const cooking = isCooking(s);

  const banner = cooking ? `
    <div class="cook-banner" data-act="cancel" data-confirm="1" title="点击终止烹饪"
         style="cursor:${S.busy ? "wait" : "pointer"};${S.busy ? "opacity:.75;pointer-events:none" : ""}">
      <div class="ic">${I.clock}</div>
      <div class="tx">
        <div class="t1">${s.status_text} · ${s.mode_text !== "-" ? s.mode_text : ""}</div>
        <div class="t2">${s.left_time ? `剩余 ${fmtDur(s.left_time)} · 预计 ${fmtTime(s.finish_at)} 完成` : "正在运行"} · 点击终止</div>
      </div>
      <div class="cd">${s.left_time != null ? fmtDur(s.left_time) : "--"}</div>
      <div class="stop">${I.stop}</div>
    </div>` : "";

  return `
  <div class="page">
    ${pagebar("米家智能多功能养生壶", "home")}

    <div class="wrap">
      ${banner}

      <div class="panel">
        <div class="panel-t">设备上的食谱</div>
        <div class="recipes">
          <div class="recipe" data-go="tea">
            <div class="cir" style="background:#e9f6e4">${I.leaf}</div>
            <div class="lb">煮茶</div>
          </div>
          <div class="recipe" data-go="warm">
            <div class="cir" style="background:#fdeee0">${I.warm}</div>
            <div class="lb">保温</div>
          </div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-t">设备状态</div>
        <div class="kv-grid">
          <div class="kv"><div class="k">当前水温</div><div class="v">${s.temp ?? "--"}<small>°C</small></div></div>
          <div class="kv"><div class="k">状态</div><div class="v" style="font-size:16px">${s.status_text || "—"}</div></div>
          <div class="kv"><div class="k">保温温度</div><div class="v">${s.kw_temp ?? "--"}<small>°C</small></div></div>
          <div class="kv"><div class="k">保温时长</div><div class="v">${s.kw_time != null ? fmtDur(s.kw_time) : "--"}</div></div>
          <div class="kv"><div class="k">火力档位</div><div class="v">${s.power ?? "--"}<small>档</small></div></div>
          <div class="kv"><div class="k">自动保温</div><div class="v" style="font-size:16px">${s.auto_keepwarm ? "开" : "关"}</div></div>
        </div>
        <div class="meta-line" style="padding-bottom:2px">
          ${s.channel === "local" ? "局域网直连" : s.channel === "cloud" ? "云端控制" : "连接异常"}${s.error ? " · " + s.error : ""}
        </div>
      </div>
    </div>
    ${sheetHtml()}
  </div>`;
}

/* ---------------- 保温参数编辑（cook-data 写入） ----------------
   保温温度 / 保温时长 / 烹饪后自动保温 在 spec 里是 read/notify，
   云端写直接报「Property不可写」。真正路径是米家 App 的做法：
   把参数编进 cook-data，经 set-menu 静默装载（cookdata.py）。
   这里维护一个编辑缓冲：未保存时跟随轮询值，已修改时保留用户输入。 */
function kwEdit(did, s) {
  if (!S.kwEdit || S.kwEdit.did !== did) {
    S.kwEdit = { did, temp: 50, time: 120, auto: false, dirty: false, saving: false };
  }
  const e = S.kwEdit;
  if (!e.dirty && !e.saving) {
    if (s.kw_temp != null) e.temp = s.kw_temp;
    if (s.kw_time != null) e.time = s.kw_time;
    if (s.auto_keepwarm != null) e.auto = !!s.auto_keepwarm;
  }
  return e;
}

function kwPanelHtml(s, cooking) {
  const e = kwEdit(potDev().did, s);
  const dis = cooking ? "disabled" : "";
  const gate = cooking
    ? `设备正在<b>${s.status_text || "运行"}</b>，固件拒绝装载 cook-data（-9998 状态门控）。结束烹饪后即可写入。`
    : `这三项在 spec 里是 <b>read/notify</b>，云端写返回「Property不可写」、本地 set_props 是假成功。
       这里改用米家 App 的路径：参数编进 cook-data，经 <code>set-menu</code> 静默装载，不响铃、不启动烹饪。`;

  return `
        <div class="row kw-row">
          <div class="rl"><div class="a">保温温度</div><div class="b">范围 45–85°C</div></div>
          <div class="stepper">
            <button class="stp" data-kw="temp" data-d="-1" ${dis}>−</button>
            <span class="stv">${e.temp}<small>°C</small></span>
            <button class="stp" data-kw="temp" data-d="1" ${dis}>+</button>
          </div>
        </div>

        <div class="row kw-row">
          <div class="rl"><div class="a">保温时长</div><div class="b">0–12 小时，步进 30 分钟</div></div>
          <div class="stepper">
            <button class="stp" data-kw="time" data-d="-30" ${dis}>−</button>
            <span class="stv">${fmtDur(e.time)}</span>
            <button class="stp" data-kw="time" data-d="30" ${dis}>+</button>
          </div>
        </div>

        <div class="row kw-row" data-kw="auto" ${dis}>
          <div class="rl"><div class="a">烹饪后自动保温</div><div class="b">点此切换</div></div>
          <div class="rv">${e.auto ? "开" : "关"}${I.chev}</div>
        </div>

        <div class="kw-actions">
          <button class="btn primary" data-act="kw-save"
            ${(!e.dirty || e.saving || cooking) ? "disabled" : ""}>
            ${e.saving ? "写入中…" : (e.dirty ? "应用参数" : "参数未修改")}
          </button>
        </div>

        <div class="ro-note">${gate}</div>`;
}

/* ---------------- 煮茶 ---------------- */
function renderTea() {
  const d = potDev();
  const s = stateOf(d.did);
  const cooking = isCooking(s);
  const temp = s.kw_temp ?? 50;

  // 烹饪中：只给「结束」，不给「开始」
  const actions = cooking ? `
    <div class="actionbar">
      <button class="btn ghost" data-go="pot">返回</button>
      <button class="btn primary" style="background:#e5484d" data-act="cancel" ${S.busy ? "disabled" : ""}>结束烹饪</button>
    </div>` : `
    <div class="actionbar">
      <button class="btn ghost" data-go="pot">取消</button>
      <button class="btn primary" data-act="start" data-mode="0" ${S.busy ? "disabled" : ""}>开始</button>
    </div>`;

  return `
  <div class="page">
    ${pagebar("煮茶", "pot")}

    <div class="wrap">
      <div class="hero-card">
        <div class="art">${I.leaf}</div>
        <div class="dur">${cooking ? `正在煮茶 · 预计 ${fmtTime(s.finish_at)} 完成` : "大约需要 15 分钟"}</div>
        ${cooking && s.left_time ? `<div class="meta-line" style="padding-bottom:0">剩余 ${fmtDur(s.left_time)}</div>` : ""}
      </div>

      <div class="meta-line">当前烹饪位置：天津市</div>

      <div class="panel">
        ${kwPanelHtml(s, cooking)}
      </div>
    </div>

    ${actions}
    ${sheetHtml()}
  </div>`;
}

/* ---------------- 保温 ---------------- */
function renderWarm() {
  const d = potDev();
  const s = stateOf(d.did);
  const cooking = isCooking(s);
  const temp = s.kw_temp ?? 50;

  const actions = cooking ? `
    <div class="actionbar">
      <button class="btn ghost" data-go="pot">返回</button>
      <button class="btn primary" style="background:#e5484d" data-act="cancel" ${S.busy ? "disabled" : ""}>结束保温</button>
    </div>` : `
    <div class="actionbar">
      <button class="btn ghost" data-go="pot">取消</button>
      <button class="btn primary" data-act="start" data-mode="5" ${S.busy ? "disabled" : ""}>开始保温</button>
    </div>`;

  return `
  <div class="page">
    ${pagebar("保温", "pot")}

    <div class="wrap">
      <div class="hero-card">
        <div class="art">${I.warm}</div>
        <div class="dur">保持水温 ${temp}°C</div>
        <div class="meta-line" style="padding-bottom:0">
          ${cooking ? `保温中 · 已设 ${s.kw_time != null ? fmtDur(s.kw_time) : "--"}` : "待机"}
        </div>
      </div>

      <div class="panel">
        ${kwPanelHtml(s, cooking)}
        <div class="row static">
          <div class="rl"><div class="a">当前水温</div></div>
          <div class="rv">${s.temp ?? "--"}°C</div>
        </div>
        <div class="row static">
          <div class="rl"><div class="a">火力档位</div></div>
          <div class="rv">${s.power ?? "--"} 档</div>
        </div>
      </div>
    </div>

    ${actions}
    ${sheetHtml()}
  </div>`;
}

/* ---------------- 插座：开关 + 全量用电 ---------------- */
function renderPlug(d, s) {
  const e = energyOf(d.did);
  const on = !!s.on;

  // 用电统计（云端按天拉取）
  let energyBlock;
  if (e && !e.error) {
    const series = e.series || [];
    const max = Math.max(...series.map((x) => x.v), 0.01);
    const bars = series.map((x, i) => `
      <div class="b${i === series.length - 1 ? " max" : ""}"
           style="height:${Math.max(4, (x.v / max) * 100)}%"
           title="${x.d}: ${x.v} 度"><span>${x.d.slice(3)}</span></div>`).join("");

    energyBlock = `
      <div class="panel">
        <div class="panel-t">用电信息</div>
        <div class="energy-grid">
          <div class="kv wide"><div class="k">当前功率</div><div class="v">${s.power_w ?? "--"}<small>W</small></div></div>
          <div class="kv"><div class="k">今日用电</div><div class="v">${e.today ?? "--"}<small>度</small></div></div>
          <div class="kv"><div class="k">昨日用电</div><div class="v">${e.yesterday ?? "--"}<small>度</small></div></div>
          <div class="kv"><div class="k">近 7 日</div><div class="v">${e.week ?? "--"}<small>度</small></div></div>
          <div class="kv"><div class="k">近 30 日</div><div class="v">${e.month ?? "--"}<small>度</small></div></div>
          <div class="kv"><div class="k">累计电量</div><div class="v">${s.energy ?? "--"}<small>度</small></div></div>
          <div class="kv"><div class="k">今日开关次数</div><div class="v">${s.switch_count ?? "--"}<small>次</small></div></div>
          <div class="kv"><div class="k">设备温度</div><div class="v">${s.plug_temp ?? "--"}<small>°C</small></div></div>
          <div class="kv"><div class="k">故障状态</div><div class="v" style="font-size:16px">${s.fault ? "异常" : "正常"}</div></div>
        </div>
        ${series.length > 1 ? `
        <div class="bars">${bars}</div>
        <div class="bars-legend"><span>${series[0].d} 用电趋势</span><span>单位：度</span></div>` : ""}
        <div class="meta-line" style="padding-bottom:2px">
          统计来自米家云 · 实时值来自${s.channel === "local" ? "局域网" : "云端"}
        </div>
      </div>`;
  } else {
    energyBlock = `
      <div class="panel">
        <div class="panel-t">用电信息</div>
        <div class="energy-grid">
          <div class="kv wide"><div class="k">当前功率</div><div class="v">${s.power_w ?? "--"}<small>W</small></div></div>
          <div class="kv"><div class="k">累计电量</div><div class="v">${s.energy ?? "--"}<small>度</small></div></div>
          <div class="kv"><div class="k">今日开关次数</div><div class="v">${s.switch_count ?? "--"}<small>次</small></div></div>
        </div>
        <div class="meta-line" style="padding-bottom:2px">${e && e.error ? "统计加载失败：" + e.error : "统计加载中…"}</div>
      </div>`;
  }

  return `
    <div class="panel">
      <div class="panel-t">电源</div>
      <div class="row" data-toggle="${d.did}" style="border-bottom:0;padding:6px 2px">
        <div class="rl"><div class="a">开关</div><div class="b">${on ? "已通电" : "已断电"}</div></div>
        <button class="sw${on ? " on" : ""}"><i></i></button>
      </div>
    </div>
    ${energyBlock}`;
}

/* ---------------- 其他设备 ---------------- */
function renderDevice() {
  const d = S.devices.find((x) => x.did === S.did) || S.devices[1];
  if (!d) return `<div class="page"></div>`;
  const s = stateOf(d.did);
  const on = !!s.on;

  let body = "";
  if (d.kind === "plug") {
    body = renderPlug(d, s);
  } else if (d.kind === "humid") {
    body = `
      <div class="panel">
        <div class="dev-hero">
          <button class="big${on ? " on" : ""}" data-toggle="${d.did}">${I.power}</button>
          <div class="st">${on ? "已开启" : "已关闭"}</div>
        </div>
      </div>
      <div class="panel">
        <div class="panel-t">实时数据</div>
        <div class="kv-grid">
          <div class="kv"><div class="k">当前湿度</div><div class="v">${s.rh ?? "--"}<small>%</small></div></div>
          <div class="kv"><div class="k">当前温度</div><div class="v">${s.temp ?? "--"}<small>°C</small></div></div>
          <div class="kv"><div class="k">目标湿度</div><div class="v">${s.target_rh ?? "--"}<small>%</small></div></div>
          <div class="kv"><div class="k">雾量档位</div><div class="v">${s.fan_level ?? "--"}<small>档</small></div></div>
        </div>
        <div class="meta-line" style="padding-bottom:2px">${s.channel === "local" ? "局域网直连" : s.channel === "cloud" ? "云端控制" : "连接异常"}</div>
      </div>`;
  } else {
    body = `
      <div class="panel">
        <div class="dev-hero">
          <div class="big">${I.th}</div>
          <div class="st">${s.temp == null ? "设备离线（BLE 传感器需要网关）" : "在线"}</div>
        </div>
      </div>
      <div class="panel">
        <div class="panel-t">实时数据</div>
        <div class="kv-grid">
          <div class="kv"><div class="k">温度</div><div class="v">${s.temp ?? "--"}<small>°C</small></div></div>
          <div class="kv"><div class="k">湿度</div><div class="v">${s.rh ?? "--"}<small>%</small></div></div>
          <div class="kv"><div class="k">电量</div><div class="v">${s.battery ?? "--"}<small>%</small></div></div>
        </div>
        <div class="meta-line" style="padding-bottom:2px">${s.channel === "local" ? "局域网直连" : "云端控制"} · BLE 需网关中继</div>
      </div>`;
  }

  return `
  <div class="page">
    ${pagebar(d.name, "home")}
    <div class="wrap">${body}</div>
    ${sheetHtml()}
  </div>`;
}

/* ---------------- 渲染与交互 ---------------- */
function render() {
  const html = S.route === "home" ? renderHome()
    : S.route === "pot" ? renderPot()
    : S.route === "tea" ? renderTea()
    : S.route === "warm" ? renderWarm()
    : renderDevice();
  const scroller = window.scrollY;
  el("app").innerHTML = html;
  window.scrollTo(0, scroller);
  bind();
}

function bind() {
  /* 返回 / 食谱跳转 */
  document.querySelectorAll("[data-go]").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      S.route = b.dataset.go;
      S.openTemp = false;
      S.sheet = false;
      render();
    };
  });

  /* 右上角三个点 -> 设备信息菜单 */
  document.querySelectorAll("[data-sheet]").forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); S.sheet = true; render(); };
  });
  document.querySelectorAll('[data-act="close-sheet"], [data-act="close-sheet-mask"]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); S.sheet = false; render(); };
  });

  /* 装饰性按钮给出明确反馈，不再「点了没反应」 */
  document.querySelectorAll("[data-soon]").forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); toast(b.dataset.soon + "：本期未实现"); };
  });

  /* 家庭切换：点家庭名打开面板，选中即切，其他家庭只做占位展示 */
  document.querySelectorAll('[data-act="fam"]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); S.famOpen = true; render(); };
  });
  document.querySelectorAll('[data-act="fam-close"], [data-act="fam-close-mask"]').forEach((b) => {
    b.onclick = (e) => { e.stopPropagation(); S.famOpen = false; render(); };
  });
  document.querySelectorAll("[data-fam]").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      const id = b.dataset.fam;
      S.homeId = id;
      const h = S.families.find((x) => x.id === id);
      S.homeName = h ? h.name : (id === DEVICE_HOME ? DEFAULT_HOME_NAME : "");
      S.famOpen = false;
      render();
      toast(id === DEVICE_HOME
        ? "已切回「" + DEFAULT_HOME_NAME + "」"
        : "已切换到「" + S.homeName + "」· 设备接入未开放");
    };
  });
  document.querySelectorAll('[data-act="fam-back"]').forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      S.homeId = DEVICE_HOME;
      S.homeName = DEFAULT_HOME_NAME;
      render();
      toast("已切回「" + DEFAULT_HOME_NAME + "」");
    };
  });

  /* 首页卡片进入详情 */
  document.querySelectorAll(".dev-card").forEach((c) => {
    c.onclick = (e) => {
      if (e.target.closest("[data-toggle]")) return;
      S.did = c.dataset.did;
      S.route = c.dataset.did === potDev()?.did ? "pot" : "device";
      S.sheet = false;
      render();
      if (S.route === "device") loadEnergy(S.did);
    };
  });

  /* 开关（首页卡片 + 设备页行内） */
  document.querySelectorAll("[data-toggle]").forEach((b) => {
    b.onclick = async (e) => {
      e.stopPropagation();
      const did = b.dataset.toggle;
      b.disabled = true;
      try {
        const r = await api(`/api/device/${encodeURIComponent(did)}/toggle`, { method: "POST" });
        toast(r.ok ? "已切换" : "操作失败");
      } catch (err) { toast("失败：" + err.message); }
      b.disabled = false;
      setTimeout(refresh, 500);
    };
  });

  /* 烹饪中 -> 结束（乐观更新：指令发出即刻改状态，再查询确认，不符则补发一次）。
     触发源：页面顶部烹饪横条（带确认）+ 详情页「结束烹饪」按钮。 */
  document.querySelectorAll('[data-act="cancel"]').forEach((cancel) => {
    cancel.onclick = async (e) => {
      e.stopPropagation();
      if (cancel.dataset.confirm && !confirm("确定终止当前烹饪吗？")) return;
      const d = potDev();
      const prev = Object.assign({}, stateOf(d.did));
      // 乐观：本地先标记为已结束
      S.data[d.did] = Object.assign({}, prev, {
        running: false, on: false, status: 1, status_text: "空闲",
        left_time: 0, finish_at: null,
      });
      S.busy = true; render();

      let sent = false;
      try {
        const r = await api(`/api/device/${encodeURIComponent(d.did)}/pot`,
          { method: "POST", body: JSON.stringify({ op: "cancel" }) });
        sent = !!(r && r.ok);
      } catch (err) { sent = false; }

      if (!sent) {
        S.data[d.did] = prev; S.busy = false; render();
        toast("结束失败：" + "指令未发出");
        return;
      }

      await sleep(600);
      let st = await queryPot(d.did);
      if (st && st.running) {                     // 仍在运行 -> 补发一次
        try {
          await api(`/api/device/${encodeURIComponent(d.did)}/pot`,
            { method: "POST", body: JSON.stringify({ op: "cancel" }) });
        } catch (e) {}
        await sleep(600);
        st = await queryPot(d.did);
      }

      if (st && !st.running) {
        S.data[d.did] = st; toast("已结束烹饪");
      } else {
        S.data[d.did] = prev;                      // 回滚乐观状态
        toast(st ? "结束失败：设备仍在运行" : "结束失败：查询超时");
      }
      S.busy = false; render();
    };
  });

  /* 开始烹饪（乐观更新：先置为烹饪中，再查询确认，不符则补发一次或回滚报错） */
  const start = document.querySelector('[data-act="start"]');
  if (start) {
    start.onclick = async () => {
      const d = potDev();
      const s = stateOf(d.did);
      if (isCooking(s)) { toast("正在烹饪中，请先结束"); return; }
      const mode = Number(start.dataset.mode);
      const prev = Object.assign({}, s);
      // 乐观：本地先标记为烹饪中
      S.data[d.did] = Object.assign({}, s, {
        running: true, on: true, status: 2, status_text: "加热中", finish_at: null,
      });
      S.busy = true; render();

      let sent = false;
      try {
        const r = await api(`/api/device/${encodeURIComponent(d.did)}/pot`,
          { method: "POST", body: JSON.stringify({ op: "start", mode }) });
        sent = !!(r && r.ok);
      } catch (err) { sent = false; }

      if (!sent) {
        S.data[d.did] = prev; S.busy = false; render();
        toast("启动失败，请确认壶在底座上");
        return;
      }

      await sleep(700);
      let st = await queryPot(d.did);
      if (!(st && st.running)) {                  // 未进入烹饪 -> 补发一次
        try {
          await api(`/api/device/${encodeURIComponent(d.did)}/pot`,
            { method: "POST", body: JSON.stringify({ op: "start", mode }) });
        } catch (e) {}
        await sleep(700);
        st = await queryPot(d.did);
      }

      if (st && st.running) {
        S.data[d.did] = st; toast("已开始烹饪");
      } else {
        S.data[d.did] = prev;                      // 回滚乐观状态
        toast(st ? "启动失败：设备未进入烹饪" : "启动失败：查询超时");
      }
      S.busy = false; render();
    };
  }

  /* 保温参数：步进按钮 + 自动保温开关（只改编辑缓冲，点「应用参数」才下发） */
  document.querySelectorAll("[data-kw]").forEach((b) => {
    b.onclick = (e) => {
      e.stopPropagation();
      const d = potDev();
      const ed = kwEdit(d.did, stateOf(d.did));
      const k = b.dataset.kw;
      if (k === "auto") {
        ed.auto = !ed.auto;
      } else if (k === "temp") {
        ed.temp = Math.min(85, Math.max(45, ed.temp + Number(b.dataset.d)));
      } else if (k === "time") {
        ed.time = Math.min(720, Math.max(0, ed.time + Number(b.dataset.d)));
      }
      ed.dirty = true;
      render();
    };
  });

  /* 应用参数：POST set_kw -> 服务端经 set-menu 装载 cook-data 并回读校验 */
  const kwSave = document.querySelector('[data-act="kw-save"]');
  if (kwSave) {
    kwSave.onclick = async (e) => {
      e.stopPropagation();
      const d = potDev();
      const ed = kwEdit(d.did, stateOf(d.did));
      if (!ed.dirty || ed.saving) return;
      ed.saving = true; S.busy = true; render();
      try {
        const r = await api(`/api/device/${encodeURIComponent(d.did)}/pot`, {
          method: "POST",
          body: JSON.stringify({ op: "set_kw", kw_temp: ed.temp, kw_time: ed.time, auto: ed.auto }),
        });
        if (r && r.ok) {
          ed.dirty = false;
          // 服务端已回读校验，把新值同步进本地状态
          const st = await queryPot(d.did);
          if (st) S.data[d.did] = st;
          else {
            S.data[d.did] = Object.assign({}, stateOf(d.did), {
              kw_temp: ed.temp, kw_time: ed.time, auto_keepwarm: ed.auto,
            });
          }
          toast(`已写入（${r.menu_name || "菜谱" + r.menu_id}）：${ed.temp}°C · ${fmtDur(ed.time)} · 自动保温${ed.auto ? "开" : "关"}`);
        } else {
          toast("写入失败：" + ((r && r.error) || "未知错误"));
        }
      } catch (err) {
        toast("写入失败：" + err.message);
      }
      ed.saving = false; S.busy = false; render();
    };
  }
}

/* ---------------- 用电统计 ---------------- */
async function loadEnergy(did) {
  if (S.energy[did]) return;                 // 已加载过就不再打
  try {
    S.energy[did] = await api(`/api/device/${encodeURIComponent(did)}/energy`);
    if (S.route === "device" && S.did === did) render();
  } catch (e) {
    S.energy[did] = { error: e.message };
  }
}

/* ---------------- 数据刷新 ---------------- */
let refreshing = false;
async function refresh() {
  if (refreshing || document.hidden || S.busy) return false;   // 乐观更新进行中：不覆盖本地状态
  refreshing = true;
  try {
    const list = await api("/api/state");
    list.forEach((s) => { S.data[s.did] = s; });
    const typing = document.activeElement && document.activeElement.tagName === "INPUT";
    if (!typing && !S.busy) render();
    return true;
  } catch (e) {
    console.warn(e);
    return false;
  } finally {
    refreshing = false;
  }
}

/* ---------------- 启动加载屏 ---------------- */
function loadingHtml(msg) {
  return `
  <div class="home">
    <div class="home-inner">
      <div class="load-wrap">
        <div class="spin"></div>
        <div class="load-t">${msg}</div>
      </div>
    </div>
  </div>`;
}

/** 首次状态拉取：不受 hidden/busy/refreshing 影响，boot 专用 */
async function firstState() {
  try {
    const list = await api("/api/state");
    list.forEach((s) => { S.data[s.did] = s; });
    return true;
  } catch (e) {
    return false;
  }
}

/* 自适应轮询：烹饪中 1 秒一刷（倒计时实时跳），空闲 2 秒一刷 */
let pollTimer = null;
function schedulePoll() {
  clearTimeout(pollTimer);
  const pot = potDev();
  const fast = !!(pot && isCooking(stateOf(pot.did)));
  pollTimer = setTimeout(async () => {
    await refresh();
    schedulePoll();
  }, fast ? 1000 : 2000);
}

async function boot() {
  el("app").innerHTML = loadingHtml("正在连接服务…");

  // 设备列表：拿不到就一直重试，绝不渲染「全部离线」的假状态
  for (let i = 0; ; i++) {
    try {
      S.devices = await api("/api/devices");
      break;
    } catch (e) {
      el("app").innerHTML = loadingHtml(i ? "连不上服务，正在重试…" : "正在连接服务…");
      await sleep(1500);
    }
  }

  // 首次状态：拿到真实数据前不进首页
  el("app").innerHTML = loadingHtml("正在读取设备状态…");
  for (let i = 0; ; i++) {
    if (await firstState()) break;
    el("app").innerHTML = loadingHtml(i ? "设备状态读取失败，正在重试…" : "正在读取设备状态…");
    await sleep(1500);
  }
  S.ready = true;
  render();

  // 版本号 / 家庭列表：失败不阻塞主流程
  api("/api/version").then((r) => {
    S.version = r.version || "";
    if (S.route === "home") render();
  }).catch(() => {});
  api("/api/families").then((r) => {
    S.families = r.homes || [];
    const cur = S.families.find((h) => h.id === (r.current || DEVICE_HOME));
    if (cur) { S.homeId = cur.id; S.homeName = cur.name; }
    if (S.route === "home") render();
  }).catch(() => {});

  render();
  schedulePoll();
}

boot();
