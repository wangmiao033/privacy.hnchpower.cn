/**
 * 隐私政策生成与发布（子页面 /tools/privacy-policy/）
 * 与根目录 script.js 同源逻辑；正式链接须指向站点根目录下的 agreement.html。
 */
(function () {
  var PT = window.PolicyTemplate;
  if (!PT) return;

  var form = document.getElementById("gen-form");
  var fieldDate = document.getElementById("field-date");
  var fieldCompany = document.getElementById("field-company");
  var fieldGame = document.getElementById("field-game");
  var fieldEmail = document.getElementById("field-email");
  var previewBox = document.getElementById("preview-box");
  var btnPublish = document.getElementById("btn-publish");
  var btnCopyPreview = document.getElementById("btn-copy-preview");
  var btnPrint = document.getElementById("btn-print");
  var publishedUrlInput = document.getElementById("published-url");
  var btnCopyLink = document.getElementById("btn-copy-link");
  var publishTime = document.getElementById("publish-time");
  var toast = document.getElementById("toast");
  var SB_CFG = window.SupabaseConfig || {};
  var DEFAULT_COMPANY = "广州熊动科技有限公司";
  var DEFAULT_EMAIL = "pingce@dxyx6888.com";
  var GAME_CODE_MAP = {
    "仙魔变": "xmb",
    "仙帝神兵": "xdsb",
    "测试": "cs",
  };

  var hints = {
    date: document.getElementById("hint-date"),
    company: document.getElementById("hint-company"),
    game: document.getElementById("hint-game"),
    email: document.getElementById("hint-email"),
  };

  function todayISODate() {
    var n = new Date();
    var y = n.getFullYear();
    var m = String(n.getMonth() + 1).padStart(2, "0");
    var d = String(n.getDate()).padStart(2, "0");
    return y + "-" + m + "-" + d;
  }

  if (fieldDate && !fieldDate.value) {
    fieldDate.value = todayISODate();
  }
  if (fieldCompany && !fieldCompany.value) {
    fieldCompany.value = DEFAULT_COMPANY;
  }
  if (fieldEmail && !fieldEmail.value) {
    fieldEmail.value = DEFAULT_EMAIL;
  }

  function getValues() {
    return {
      date: (fieldDate && fieldDate.value) || "",
      company: (fieldCompany && fieldCompany.value.trim()) || "",
      game: (fieldGame && fieldGame.value.trim()) || "",
      email: (fieldEmail && fieldEmail.value.trim()) || "",
    };
  }

  function updatePreview() {
    var v = getValues();
    var dateDisplay = PT.formatDateParam(v.date);
    var html = PT.buildPolicyHtml(
      v.company || "（公司名称）",
      v.game || "（游戏 / 应用名称）",
      v.email || "（联系邮箱）",
      dateDisplay || "（更新日期）"
    );
    previewBox.innerHTML = html;
  }

  function clearHints() {
    Object.keys(hints).forEach(function (k) {
      if (hints[k]) hints[k].textContent = "";
    });
  }

  function simpleEmailOk(s) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s);
  }

  function validate() {
    clearHints();
    var v = getValues();
    var ok = true;
    if (!v.date) {
      hints.date.textContent = "请选择更新日期";
      ok = false;
    }
    if (!v.company) {
      hints.company.textContent = "请填写公司名称";
      ok = false;
    }
    if (!v.game) {
      hints.game.textContent = "请填写游戏 / 应用名称";
      ok = false;
    }
    if (!v.email) {
      hints.email.textContent = "请填写联系邮箱";
      ok = false;
    } else if (!simpleEmailOk(v.email)) {
      hints.email.textContent = "邮箱格式不正确";
      ok = false;
    }
    return ok;
  }

  function getFunctionsBaseUrl() {
    if (!SB_CFG.SUPABASE_URL) return "";
    return String(SB_CFG.SUPABASE_URL).replace(/\/+$/, "") + "/functions/v1";
  }

  function isPublishDebugEnabled() {
    return window.__PUBLISH_DEBUG__ === true;
  }

  async function getCurrentAccessToken() {
    try {
      var appSupabase = window.AppSupabaseClient;
      if (appSupabase && appSupabase.auth && appSupabase.auth.getSession) {
        var sessionRes = await appSupabase.auth.getSession();
        var session = sessionRes && sessionRes.data && sessionRes.data.session;
        var token = session && session.access_token || "";
        if (isPublishDebugEnabled()) {
          console.log("[publish] session exists:", !!session);
          console.log("[publish] access token exists:", !!token);
          console.log("[publish] access token length:", token ? token.length : 0);
          if (token) {
            console.log("[publish] access token prefix:", String(token).slice(0, 10) + "...");
          }
        }
        return token;
      }
      if (isPublishDebugEnabled()) {
        console.log("[publish] session exists:", false);
        console.log("[publish] access token exists:", false);
      }
      return "";
    } catch (_e) {
      if (isPublishDebugEnabled()) {
        console.log("[publish] getSession error");
      }
      return "";
    }
  }

  async function createShortPolicyLink(values, accessToken) {
    var base = getFunctionsBaseUrl();
    if (!base || !SB_CFG.SUPABASE_ANON_KEY) {
      throw new Error("Supabase 配置缺失，无法生成短链");
    }

    var headers = {
      "Content-Type": "application/json",
      apikey: SB_CFG.SUPABASE_ANON_KEY,
      Authorization: "Bearer " + accessToken,
    };

    var res = await fetch(base + "/create-policy-link", {
      method: "POST",
      headers: headers,
      body: JSON.stringify({
        company: values.company,
        game: values.game,
        email: values.email,
        date: values.date,
      }),
    });
    var rawText = await res.text();
    if (isPublishDebugEnabled()) {
      console.log("[publish] request url:", base + "/create-policy-link");
      console.log("[publish] response status:", res.status);
      console.log("[publish] response body:", rawText ? String(rawText).slice(0, 500) : "");
    }
    var json = {};
    try {
      json = rawText ? JSON.parse(rawText) : {};
    } catch (_e) {
      json = {};
    }
    if (!res.ok) {
      var reason = (json && json.error) || (json && json.message) || rawText || ("HTTP " + res.status);
      throw new Error(reason);
    }
    if (!json || !json.short_code) {
      throw new Error("返回格式错误：short_code 为空");
    }
    if (typeof json.short_code !== "string") {
      throw new Error("返回格式错误：short_code 类型无效");
    }
    return json.short_code;
  }

  function readablePublishError(msg) {
    var s = String(msg || "");
    if (/Missing authorization header|Invalid user token|Invalid JWT|Invalid Token|Protected Header formatting/i.test(s)) return "登录状态已失效，请重新登录后再发布";
    if (/Function not found|404/i.test(s)) return "发布服务暂不可用，请联系管理员";
    if (/Function env not configured/i.test(s)) return "发布服务配置异常，请联系管理员";
    if (/short_code/i.test(s)) return "发布服务返回异常，请稍后重试";
    if (/network|Failed to fetch|Load failed/i.test(s)) return "网络异常，请稍后重试";
    return "发布失败，请稍后重试";
  }

  /** 站点根路径前缀（支持部署在子目录，如 /repo/tools/privacy-policy/） */
  function getSiteRootPrefix() {
    var path = window.location.pathname || "/";
    var key = "/tools/privacy-policy";
    var i = path.indexOf(key);
    if (i !== -1) {
      var prefix = path.slice(0, i);
      return (prefix ? prefix.replace(/\/?$/, "") : "") + "/";
    }
    return "/";
  }

  function buildPublishUrlByCode(shortCode) {
    var rootBase = window.location.origin + getSiteRootPrefix();
    if (!rootBase.endsWith("/")) rootBase += "/";
    var url = new URL("agreement.html", rootBase);
    url.searchParams.set("id", shortCode);
    return url.href;
  }

  function nowTimeText() {
    var n = new Date();
    var hh = String(n.getHours()).padStart(2, "0");
    var mm = String(n.getMinutes()).padStart(2, "0");
    var ss = String(n.getSeconds()).padStart(2, "0");
    return hh + ":" + mm + ":" + ss;
  }

  function showToast(msg) {
    toast.textContent = msg;
    toast.hidden = false;
    clearTimeout(showToast._t);
    showToast._t = setTimeout(function () {
      toast.hidden = true;
    }, 3500);
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
        resolve();
      } catch (e) {
        reject(e);
      }
      document.body.removeChild(ta);
    });
  }

  ["input", "change"].forEach(function (ev) {
    form.addEventListener(ev, updatePreview);
  });
  updatePreview();

  if(document.getElementById("hn-export")){
  var statusEl=document.getElementById("hn-status");
  var db=window.AppSupabaseClient;
  var revision=0;
  async function refreshPermission(){
    var current=++revision;
    btnPublish.hidden=true;
    btnPublish.style.display="none";
    document.body.classList.remove("hn-internal");
    statusEl.textContent="下载后自行托管，已有链接不受影响。公司账号请登录。";
    try {
      if(!db || !(await getCurrentAccessToken()))return;
      var result=await db.rpc("hn_is_publisher");
      if(current!==revision)return;
      if(result.error)throw result.error;
      if(result.data===true){
        btnPublish.hidden=false;
        btnPublish.style.display="";
        document.body.classList.add("hn-internal");
        statusEl.textContent="内部账号 · 可直接发布，不限次数。";
      }else statusEl.textContent="外部账号 · 下载后上传至自己的站点，已有链接不变。";
    }catch(e){if(current===revision)statusEl.textContent="未能核实发布权限，请刷新重试。仍可下载。"}
  }
  if(db && db.auth && db.auth.onAuthStateChange)db.auth.onAuthStateChange(function(){setTimeout(refreshPermission,0)});
  refreshPermission();
  document.getElementById("hn-export").addEventListener("click",function(){
    if(!validate())return;
    updatePreview();
    var name=getValues().game+"隐私政策";
    var text=previewBox.innerText;
    if(!text.trim())return showToast("请先检查预览");
    function plain(v){return v.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")}
    var page='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+plain(name)+'</title><style>body{max-width:780px;margin:auto;padding:24px;line-height:1.85;font-family:system-ui;color:#183049;overflow-wrap:anywhere}article{white-space:pre-wrap}</style><article>'+plain(text)+'</article></html>';
    var a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([page],{type:"text/html;charset=utf-8"}));
    a.download=name.replace(/[^a-zA-Z0-9一-龥_-]/g,"_").slice(0,80)+".html";
    document.body.appendChild(a);a.click();a.remove();
    setTimeout(function(){URL.revokeObjectURL(a.href)},30000);
    showToast("已导出文字版网页，请核对排版后上传到自己的站点");
  });
  }
  btnPublish.addEventListener("click", async function () {
    if (!validate()) return;
    btnPublish.disabled = true;
    var values = getValues();
    var url = "";
    try {
      var token = await getCurrentAccessToken();
      if (!token) {
        showToast("请先登录后再发布");
        btnPublish.disabled = false;
        return;
      }
      if (String(token).split(".").length !== 3) {
        console.error("[publish] invalid token shape");
        showToast("请先重新登录后再发布");
        btnPublish.disabled = false;
        return;
      }
      var shortCode = await createShortPolicyLink(values, token);
      url = buildPublishUrlByCode(shortCode);
    } catch (e) {
      var detail = e && e.message ? e.message : "短链创建失败";
      console.error("[publish] create-policy-link failed");
      console.error("[publish] session exists:", !!window.AppSupabaseClient);
      console.error("[publish] request url:", getFunctionsBaseUrl() + "/create-policy-link");
      console.error("[publish] error detail:", detail);
      showToast("发布失败：" + readablePublishError(detail));
      btnPublish.disabled = false;
      return;
    }

    if (publishedUrlInput) publishedUrlInput.value = url;
    if (publishTime) publishTime.textContent = "最近一次生成：" + nowTimeText();
    // 仅发布成功：异步写入 policy_publish_logs；失败不影响主流程
    if (typeof window.logPolicyPublishDirect === "function") {
      void window.logPolicyPublishDirect({
        publish_url: url,
        company_name: values.company,
        app_name: values.game,
        publish_time: new Date().toISOString(),
      });
    }
    window.open(url, "_blank", "noopener,noreferrer");
    copyText(url).then(
      function () {
        showToast("发布成功，正式链接已复制");
      },
      function () {
        showToast("发布成功，请手动复制正式链接");
      }
    );
    btnPublish.disabled = false;
  });

  btnCopyPreview.addEventListener("click", function () {
    var text = previewBox.innerText || previewBox.textContent || "";
    if (!text.trim()) return;
    copyText(text).then(
      function () {
        showToast("预览文字已复制");
      },
      function () {
        showToast("复制失败，请手动选择复制");
      }
    );
  });

  btnPrint.addEventListener("click", function () {
    window.print();
  });

  if (btnCopyLink) {
    btnCopyLink.addEventListener("click", function () {
      var link = (publishedUrlInput && publishedUrlInput.value.trim()) || "";
      if (!link) {
        showToast("请先点击一键发布生成正式链接");
        return;
      }
      copyText(link).then(
        function () {
          showToast("正式链接已复制");
        },
        function () {
          showToast("复制失败，请手动选择复制");
        }
      );
    });
  }

  if (publishedUrlInput) {
    publishedUrlInput.addEventListener("click", function () {
      if (publishedUrlInput.value) publishedUrlInput.select();
    });
    publishedUrlInput.addEventListener("focus", function () {
      if (publishedUrlInput.value) publishedUrlInput.select();
    });
  }
})();
