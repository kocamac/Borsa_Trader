/* Borsa_Trader web arayüzü: az miktarda saf JavaScript, derleme yok. */
(function () {
  "use strict";
  var csrf = (document.querySelector('meta[name="csrf"]') || {}).content || "";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var MARKET = { bist: "BIST", us: "ABD" };

  function api(method, url, body) {
    var opt = { method: method, headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" }, credentials: "same-origin" };
    if (body !== undefined) opt.body = JSON.stringify(body);
    return fetch(url, opt).then(function (r) {
      return r.json().catch(function () { return { ok: false, message: "Beklenmeyen yanıt (" + r.status + ")" }; })
        .then(function (j) { j._status = r.status; return j; });
    });
  }
  function show(el, text, kind) { if (!el) return; el.textContent = text; el.className = "msg " + (kind || ""); el.hidden = false; }
  function tr(n) { return Number(n).toLocaleString("tr-TR"); }

  var logout = $("#logout");
  if (logout) logout.addEventListener("click", function () { api("POST", "/api/cikis").then(function () { location.href = "/giris"; }); });

  /* ---- giriş */
  var lf = $("#login-form");
  if (lf) lf.addEventListener("submit", function (e) {
    e.preventDefault();
    api("POST", "/api/giris", { password: $("#password").value }).then(function (j) {
      if (j.ok) location.href = "/"; else show($("#login-msg"), j.message || "Giriş başarısız", "err");
    });
  });

  /* ---- ana sayfa */
  if (document.body.dataset.page === "ana") {
    var q = $("#q"), list = $("#results"), market = "all", items = [], idx = -1, picked = null, timer = null, seq = 0;
    var estimate = JSON.parse($("#estimate-data").textContent || "null");

    function render() {
      list.innerHTML = "";
      items.forEach(function (s, i) {
        var li = document.createElement("li");
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", i === idx ? "true" : "false");
        li.innerHTML = '<span class="code"></span><span class="name"></span><span class="badge"></span><span class="sec"></span>';
        li.children[0].textContent = s.code; li.children[1].textContent = s.name || "";
        li.children[2].textContent = s.manual ? "listede yok" : MARKET[s.market]; li.children[3].textContent = s.sector || (s.type === "etf" ? "ETF" : "");
        li.addEventListener("mousedown", function (e) { e.preventDefault(); choose(s); });
        list.appendChild(li);
      });
      list.hidden = items.length === 0; q.setAttribute("aria-expanded", String(items.length > 0));
    }
    function search() {
      var term = q.value.trim(); var my = ++seq;
      if (!term) { items = []; idx = -1; render(); return; }
      fetch("/api/ara?q=" + encodeURIComponent(term) + "&market=" + market, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (j) {
        if (my !== seq) return;
        items = j.results || [];
        var code = term.toUpperCase();
        if (/^[A-Z0-9.^=\-]{1,15}$/.test(code) && !items.some(function (s) { return s.code === code; })) {
          var ms = market === "all" ? ["bist", "us"] : [market];
          ms.forEach(function (m) { items.push({ code: code, market: m, name: "Listede yok; kodu elle kullan", manual: true }); });
        }
        idx = items.length ? 0 : -1; render();
      });
    }
    function choose(s) {
      picked = s; items = []; render(); q.value = "";
      $("#picked").hidden = false; $("#p-name").textContent = s.name && !s.manual ? s.name : s.code;
      $("#p-code").textContent = s.code; $("#p-market").textContent = MARKET[s.market]; $("#p-sector").textContent = s.sector || "";
      $("#p-last").textContent = ""; $("#p-cache").textContent = ""; $("#confirm").hidden = true; $("#start-msg").hidden = true;
      $("#social-note").hidden = !(s.market === "bist" && $('input[value="social"]').checked);
      fetch("/api/hisse/" + s.market + "/" + encodeURIComponent(s.code), { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (c) {
        if (!c.code) return;
        if (c.name && !$("#p-name").dataset.set) $("#p-name").textContent = c.name;
        if (c.sector) $("#p-sector").textContent = c.sector;
        if (c.last) { var d = c.last.date ? c.last.date.split("-").reverse().join(".") : "–"; $("#p-last").innerHTML = "Son analiz: " + d + " · karar: <b></b> · <a>raporu aç</a>"; $("#p-last b").textContent = c.last.rating_label || c.last.rating || "–"; $("#p-last a").href = "/rapor/" + c.last.dir;
          var sc = c.last.score;
          if (sc) { $("#p-last").appendChild(document.createTextNode(" · puan: " + sc.total + (sc.uncertainty ? " ±" + sc.uncertainty : "") + "/100 · bant: " + sc.band + " · veri güveni: " + sc.confidence)); }
          else { $("#p-last").appendChild(document.createTextNode(" · puan yok")); } }
        else $("#p-last").textContent = "Bu hisse daha önce analiz edilmedi.";
        if (c.market === "bist") $("#p-cache").textContent = c.statements_cached ? "Önbellekte mali tablo var (canlı çekim gerekmez)." : "Önbellekte mali tablo yok; ilk koşuda İş Yatırım'dan çekilir (1-3 dk sürebilir).";
      });
      $("#picked").scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(search, 120); });
    q.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); if (items.length) { idx = (idx + 1) % items.length; render(); } }
      else if (e.key === "ArrowUp") { e.preventDefault(); if (items.length) { idx = (idx - 1 + items.length) % items.length; render(); } }
      else if (e.key === "Enter") { e.preventDefault(); if (idx >= 0 && items[idx]) choose(items[idx]); }
      else if (e.key === "Escape") { items = []; render(); }
    });
    q.addEventListener("blur", function () { setTimeout(function () { items = []; render(); }, 150); });
    $$(".seg button").forEach(function (b) {
      b.addEventListener("click", function () { $$(".seg button").forEach(function (x) { x.classList.remove("on"); }); b.classList.add("on"); market = b.dataset.market; search(); q.focus(); });
    });
    $$("[data-pick]").forEach(function (b) {
      b.addEventListener("click", function () { var p = b.dataset.pick.split("|"); choose({ code: p[0], market: p[1], name: p[2] }); });
    });
    function updateNotes() {
      $("#social-note").hidden = !(picked && picked.market === "bist" && $('input[value="social"]').checked);
      $("#date-note").hidden = $("#date").value === $("#date").max || !$("#date").value;
    }
    $$("#opts input, #opts select").forEach(function (el) { el.addEventListener("change", updateNotes); });
    $("#fav").addEventListener("click", function () { if (picked) api("POST", "/api/favori", { code: picked.code, market: picked.market, on: true }).then(function () { $("#fav").textContent = "★ Eklendi"; }); });

    function payload(force) {
      var analysts = $$('input[name="analyst"]:checked').map(function (c) { return c.value; });
      return { code: picked.code, market: picked.market, date: $("#date").value, force: !!force,
        options: { analysts: analysts, model: $("#model").value, effort: $("#effort").value, refresh: $("#refresh").checked, no_borsa: $("#no_borsa").checked } };
    }
    $("#start").addEventListener("click", function () {
      if (!picked) return;
      if (!$$('input[name="analyst"]:checked').length) { show($("#start-msg"), "En az bir analist seçin.", "err"); return; }
      $("#start-msg").hidden = true;
      var pf = $("#preflight"); pf.hidden = false; pf.className = "msg"; pf.textContent = picked.market === "bist" ? "Durum kontrol ediliyor…" : "";
      $("#go").textContent = "Onayla ve başlat"; $("#go").disabled = false;
      if (picked.market === "bist") {
        $("#go").disabled = true;
        fetch("/api/onkontrol/bist/" + encodeURIComponent(picked.code), { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (c) {
          $("#go").disabled = false;
          if (!c.applicable) { pf.hidden = true; return; }
          pf.textContent = c.message; pf.className = "msg " + (c.state === "sorunlu" ? "warn" : c.state === "hazir" ? "ok" : "");
          if (c.state === "sorunlu") $("#go").textContent = "Yine de başlat";
        }).catch(function () { $("#go").disabled = false; pf.textContent = "Durum kontrolü yapılamadı; yine de başlatabilirsiniz."; pf.className = "msg warn"; });
      } else pf.hidden = true;
      $("#estimate").textContent = estimate
        ? "Tahmini süre ≈ " + Math.round(estimate.seconds / 60) + " dk, ≈ " + tr(estimate.tokens_in) + " giriş + " + tr(estimate.tokens_out) + " çıkış token (son " + estimate.runs + " koşunun ortalaması; Ekonomik modelde daha az maliyetli)."
        : "Tahmin için henüz geçmiş koşu yok. Bir koşu yaklaşık 5-10 dk sürer ve onbinlerce token kullanır.";
      $("#confirm").hidden = false;
    });
    $("#cancel").addEventListener("click", function () { $("#confirm").hidden = true; });
    function go(force) {
      $("#go").disabled = true;
      api("POST", "/api/analiz", payload(force)).then(function (j) {
        $("#go").disabled = false;
        if (j.ok) { location.href = "/calisma/" + j.job; return; }
        if (j.code === "bugun_var") {
          var m = $("#start-msg"); m.className = "msg warn"; m.hidden = false; m.textContent = j.message + " ";
          if (j.report) { var a = document.createElement("a"); a.href = "/rapor/" + j.report; a.textContent = "Raporu aç"; m.appendChild(a); m.appendChild(document.createTextNode(" · ")); }
          var b = document.createElement("button"); b.type = "button"; b.className = "link"; b.textContent = "Yine de çalıştır"; b.addEventListener("click", function () { go(true); }); m.appendChild(b);
          return;
        }
        show($("#start-msg"), j.message || "Başlatılamadı.", "err");
      });
    }
    $("#go").addEventListener("click", function () { $("#confirm").hidden = true; go(false); });
  }

  /* ---- koşu sayfası */
  var job = $("#job");
  if (job) {
    var id = job.dataset.id, fin = job.dataset.final === "1", stopBtn = $("#stop");
    var labels = { sirada: "Sırada", calisiyor: "Çalışıyor", bitti: "Bitti", durduruldu: "Durduruldu", hata: "Hata" };
    function fmt(s) { var m = Math.floor(s / 60); return m ? m + " dk " + String(s % 60).padStart(2, "0") + " sn" : s + " sn"; }
    function final0(s) { return ["bitti", "durduruldu", "hata"].indexOf(s) >= 0; }
    function paint(v) {
      var st = $("#status"); st.textContent = labels[v.status]; st.className = "badge st-" + v.status;
      $("#elapsed").textContent = v.started_at ? "Geçen süre: " + fmt(v.elapsed) : "";
      $("#position").textContent = v.status === "sirada" ? "Sıradaki yeri: " + v.position : "";
      $("#stages").innerHTML = v.stages.map(function (s) { return '<li class="' + s.state + '"><span class="dot"></span>' + s.name + "</li>"; }).join("");
      var log = $("#log"), atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
      log.textContent = v.log.join("\n"); if (atBottom) log.scrollTop = log.scrollHeight;
      $("#activity").textContent = v.activity.join("\n");
      var cw = v.core_warning || [], warn = $("#corewarn");
      if (warn) { warn.hidden = !(cw.length && !final0(v.status)); $("#corewarn-items").textContent = cw.join(", "); }
      var cov = v.coverage || [], cc = $("#covcard");
      if (cc) {
        cc.hidden = !cov.length;
        var tb = $("#covtable tbody"); tb.innerHTML = "";
        cov.forEach(function (c) { var tr_ = document.createElement("tr"); [c.item, c.source, c.status].forEach(function (t) { var td = document.createElement("td"); td.textContent = t; tr_.appendChild(td); });
          if (/yedek|^yok|^ulaşılamadı/.test(c.status)) tr_.className = "row-warn"; tb.appendChild(tr_); });
      }
      var final = ["bitti", "durduruldu", "hata"].indexOf(v.status) >= 0;
      stopBtn.hidden = final;
      if (v.error) show($("#error"), v.error, "err"); else $("#error").hidden = true;
      if (v.report_dir) { $("#open").hidden = false; $("#open").href = "/rapor/" + v.report_dir; }
      if (v.status === "bitti" && v.report_dir) { $("#suggest").hidden = false; $("#suggest-link").href = "/rapor/" + v.report_dir; }
      return final;
    }
    function poll() {
      fetch("/api/isler/" + id, { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (v) {
        if (!paint(v)) setTimeout(poll, 2000);
      }).catch(function () { setTimeout(poll, 4000); });
    }
    poll();
    stopBtn.addEventListener("click", function () {
      if (!confirm("Koşu durdurulsun mu? Yarım kalan çıktı rapor sayılmaz.")) return;
      api("POST", "/api/isler/" + id + "/durdur").then(function (j) { if (!j.ok) show($("#error"), j.message, "err"); });
    });
  }

  /* ---- rapor sayfası */
  var rep = $("#report");
  if (rep) {
    $$("[data-jump]").forEach(function (b) {
      b.addEventListener("click", function () { var f = $("#body"); if (f) f.src = "/rapor/" + rep.dataset.dir + "/govde#" + b.dataset.jump; });
    });
    $("#reanalyse").addEventListener("click", function () {
      api("POST", "/api/analiz", { code: rep.dataset.code, market: rep.dataset.market, force: true, options: {} }).then(function (j) {
        if (j.ok) location.href = "/calisma/" + j.job; else show($("#rmsg"), j.message || "Başlatılamadı", "err");
      });
    });
    $("#hide").addEventListener("click", function () {
      api("POST", "/api/rapor/" + rep.dataset.dir + "/gizle", { hidden: $("#hide").textContent.indexOf("kaldır") < 0 }).then(function () { location.reload(); });
    });
  }

  /* ---- takip işaretleri (arşiv, rapor, karar takibi) */
  $$(".track-btn").forEach(function (b) {
    b.addEventListener("click", function () { api("POST", "/api/rapor/" + b.dataset.dir + "/takip", { mode: b.dataset.mode }).then(function () { location.reload(); }); });
  });

  /* ---- arşiv */
  $$(".hide-btn").forEach(function (b) {
    b.addEventListener("click", function () { api("POST", "/api/rapor/" + b.dataset.dir + "/gizle", { hidden: b.dataset.hidden === "1" }).then(function () { location.reload(); }); });
  });

  /* ---- sistem */
  var ul = $("#update-list");
  if (ul) ul.addEventListener("click", function () { api("POST", "/api/liste/guncelle").then(function (j) { show($("#list-msg"), j.message, j.ok ? "ok" : "err"); }); });
  var sf = $("#settings-form");
  if (sf) sf.addEventListener("submit", function (e) {
    e.preventDefault();
    api("POST", "/api/ayarlar", { daily_limit: $("#daily_limit").value, default_model: $("#default_model").value,
      default_analysts: $$('input[name="d_analyst"]:checked').map(function (c) { return c.value; }) }).then(function (j) { show($("#settings-msg"), j.ok ? "Kaydedildi." : j.message, j.ok ? "ok" : "err"); });
  });
  var cf = $("#cache-form");
  if (cf) cf.addEventListener("submit", function (e) {
    e.preventDefault();
    api("POST", "/api/onbellek/temizle", { code: $("#cache-code").value }).then(function (j) { show($("#cache-msg"), j.ok ? j.deleted + " dosya silindi." : j.message, j.ok ? "ok" : "err"); });
  });
})();
